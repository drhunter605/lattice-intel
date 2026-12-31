"""Part 8 tests: NEXRAD dual-pol filter, NWS gate, fusion, guards, API."""

from __future__ import annotations

import bz2
import struct
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend.connectors.base import ConnectorResult
from backend.connectors.nexrad import (
    fetch_nexrad_level2,
    parse_archive_level2,
    parse_s3_list_keys,
)
from backend.connectors.nws import fetch_nws_alerts, normalize_nws_payload
from backend.db import (
    delete_dataset,
    list_radar_alerts,
    list_radar_observations,
    upsert_events,
)
from backend.http_guard import HttpClient
from backend.main import app
from backend.normalize import to_iso
from backend.part6_config import PROVIDER_CONFIGS, validate_policy
from backend.part7 import log_connector_proxy_observations
from backend.part8 import (
    get_part8,
    log_connector_radar_observations,
    run_part8_analysis,
)
from backend.part8_config import (
    ALERT_OUTPUT_FIELDS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    CC_THRESHOLD,
    MIN_REFLECTIVITY_DBZ,
    NEXRAD_ARCHIVE_ENDPOINT,
    NEXRAD_BUCKET,
    NEXRAD_CHUNKS_BUCKET,
    NWS_USER_AGENT,
    PART8_SCHEMA,
    PROXY_SOURCES,
    RADAR_STATIONS,
)
from backend.part8_engine import analyze, evaluate_radar, weather_context_for
from backend.part8_seed import build_demo_radar_observations

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self, start: datetime = NOW):
        self.value = start

    def now(self) -> datetime:
        return self.value


def make_client(handler, now: datetime = NOW) -> HttpClient:
    transport = httpx.MockTransport(handler)
    raw = httpx.Client(transport=transport)
    return HttpClient(raw, now_fn=lambda: now)


def radar_row(
    observation_id: str,
    *,
    station_id: str = "KVBX",
    when: datetime | None = None,
    cc: float | None = 0.42,
    reflectivity: float | None = 48.0,
    flagged_gates: int = 20,
    lat: float = 34.86,
    lon: float = -120.42,
    synthetic: bool = False,
    kind: str = "radar",
    raw: dict | None = None,
) -> dict:
    return {
        "observation_id": observation_id,
        "kind": kind,
        "station_id": station_id,
        "station_name": station_id,
        "lat": lat,
        "lon": lon,
        "station_lat": lat,
        "station_lon": lon,
        "observed_at": to_iso(when or NOW),
        "cc_value": cc,
        "reflectivity_dbz": reflectivity,
        "flagged_gates": flagged_gates,
        "weather_status": "",
        "weather_events": [],
        "synthetic": synthetic,
        "raw": raw or {},
    }


def weather_row(
    station_id: str,
    *,
    status: str = "clear",
    when: datetime | None = None,
    events: list | None = None,
) -> dict:
    return {
        "observation_id": f"nws:{station_id}:{int((when or NOW).timestamp())}",
        "kind": "nws_weather",
        "station_id": station_id,
        "station_name": station_id,
        "lat": 34.83855,
        "lon": -120.39792,
        "station_lat": 34.83855,
        "station_lon": -120.39792,
        "observed_at": to_iso(when or NOW),
        "weather_status": status,
        "weather_events": events or [],
        "synthetic": False,
        "raw": {},
    }


def thermal_event(
    when: datetime,
    *,
    lat: float = 34.87,
    lon: float = -120.43,
    source: str = "firms_viirs",
) -> dict:
    return {
        "id": f"thermal-{int(when.timestamp())}",
        "source": source,
        "category": "thermal",
        "title": "Thermal anomaly",
        "lat": lat,
        "lon": lon,
        "observed_at": to_iso(when),
        "raw": {"max_frp_mw": 15.2},
    }


def air_event(when: datetime, *, lat: float = 34.85, lon: float = -120.40) -> dict:
    return {
        "id": "air-1",
        "source": "opensky",
        "category": "air",
        "title": "Military flight diversion",
        "lat": lat,
        "lon": lon,
        "observed_at": to_iso(when),
        "raw": {"military": True, "diverted": True, "diversions": 2},
    }


def test_part8_rules_are_free_guarded_and_use_open_buckets():
    assert __version__ == "0.9.0"
    assert NEXRAD_BUCKET == "unidata-nexrad-level2"
    assert NEXRAD_CHUNKS_BUCKET == "unidata-nexrad-level2-chunks"
    assert "noaa-nexrad-level2" not in NEXRAD_ARCHIVE_ENDPOINT
    assert CC_THRESHOLD == 0.80
    assert MIN_REFLECTIVITY_DBZ == 20.0
    assert ALIGNMENT_RADIUS_KM == 50.0
    assert ALIGNMENT_WINDOW_MINUTES == 60
    assert ALERT_OUTPUT_FIELDS == [
        "timestamp", "station_id", "lat", "lon", "cc_value",
        "reflectivity_dbz", "corroborated_sources",
    ]
    assert {row["id"] for row in RADAR_STATIONS} == {"KVBX", "KAKQ", "KAMX", "KESX"}
    assert all(source["cost_usd"] == 0 for source in PROXY_SOURCES)
    assert all(source["waveform_free"] is True for source in PROXY_SOURCES)
    assert all(source["status"] != "wired" or "30 min" in str(source["access"]) for source in PROXY_SOURCES)
    assert NWS_USER_AGENT.startswith("LATTICE-OSINT/0.9")
    for provider in ("nexrad_level2", "nws_api"):
        policy = PROVIDER_CONFIGS[provider]
        assert policy["interval_seconds"] >= 1800
        ok, detail = validate_policy(policy)
        assert ok, detail
    assert len(PROVIDER_CONFIGS) == 42
    root = Path(__file__).resolve().parents[1] / "backend" / "connectors"
    for name in ("nexrad.py", "nws.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "fetch_with_guard(" in text
        assert "client.get(" not in text and "requests.get(" not in text
        assert "noaa-nexrad-level2.s3" not in text and "s3://noaa-nexrad-level2" not in text


def test_dual_polarization_filter_and_weather_gate_fail_closed():
    good = radar_row("good", cc=0.42, reflectivity=48.0, flagged_gates=10)
    high_cc = radar_row("high-cc", cc=0.95, reflectivity=48.0, flagged_gates=10)
    low_ref = radar_row("low-ref", cc=0.40, reflectivity=15.0, flagged_gates=10)
    no_gates = radar_row("no-gates", cc=0.40, reflectivity=48.0, flagged_gates=0)

    rows, weather, context = evaluate_radar(
        [good, high_cc, low_ref, no_gates, weather_row("KVBX", status="clear")]
    )
    by_id = {row["observation_id"]: row for row in rows}
    assert by_id["good"]["dual_pol_flag"] is True
    assert by_id["high-cc"]["dual_pol_flag"] is False
    assert by_id["low-ref"]["dual_pol_flag"] is False
    assert by_id["no-gates"]["dual_pol_flag"] is False
    assert by_id["good"]["weather_status"] == "clear"
    assert weather and context == []

    # Missing weather context is unknown and fails closed.
    missing_rows, _, _ = evaluate_radar([good])
    assert missing_rows[0]["weather_status"] == "unknown"
    assert missing_rows[0]["weather_fresh"] is False
    # Stale weather context (> 90 min) is discarded.
    stale = weather_context_for(
        good,
        [weather_row("KVBX", status="clear", when=NOW - timedelta(minutes=91))],
    )
    assert stale["status"] == "unknown"
    # Active precipitation/storm alert is reported as active.
    active = weather_context_for(
        good,
        [
            weather_row(
                "KVBX",
                status="active",
                events=[{"event": "Flood Warning"}],
            )
        ],
    )
    assert active["status"] == "active"
    assert "Flood Warning" in active["detail"]


def test_50km_60min_alignment_and_two_domain_promotion():
    base = radar_row("radar-1", when=NOW - timedelta(minutes=20))
    clear = weather_row("KVBX", status="clear", when=NOW - timedelta(minutes=5))

    # Two domains (radar + thermal) and two sources -> promoted.
    promoted = analyze(
        "test",
        [base, clear],
        [thermal_event(NOW - timedelta(minutes=10))],
        now=NOW,
    )
    assert len(promoted["promoted_alerts"]) == 1
    alert = promoted["promoted_alerts"][0]
    assert alert["station_id"] == "KVBX"
    assert alert["corroborated_sources"] == ["firms_viirs", "nexrad_level2"]
    assert alert["cc_value"] == 0.42
    assert alert["reflectivity_dbz"] == 48.0
    for field in ALERT_OUTPUT_FIELDS:
        assert field in alert

    # Just outside 50 km: no alignment, stays suppressed.
    far = analyze(
        "test",
        [base, clear],
        [thermal_event(NOW - timedelta(minutes=10), lat=35.40, lon=-120.43)],
        now=NOW,
    )
    assert far["promoted_alerts"] == []
    assert len(far["suppressed_alerts"]) == 1
    failed = {
        check["id"]
        for check in far["suppressed_alerts"][0]["disconfirmation_check"]["checks"]
        if check["pass"] is False
    }
    assert "single_source_noise" in failed

    # Just outside 60 min: no alignment, stays suppressed.
    late = analyze(
        "test",
        [base, clear],
        [thermal_event(NOW - timedelta(minutes=81))],
        now=NOW,
    )
    assert late["promoted_alerts"] == []

    # Radar + thermal + air promotes with three sources.
    three = analyze(
        "test",
        [base, clear],
        [
            thermal_event(NOW - timedelta(minutes=10)),
            air_event(NOW - timedelta(minutes=12)),
        ],
        now=NOW,
    )
    assert len(three["promoted_alerts"]) == 1
    assert three["promoted_alerts"][0]["domains"] == ["radar", "air", "thermal"]
    assert three["promoted_alerts"][0]["corroborated_sources"] == [
        "firms_viirs", "nexrad_level2", "opensky",
    ]


def test_active_or_missing_weather_suppresses_even_with_two_domains():
    base = radar_row("radar-1", when=NOW - timedelta(minutes=20))
    contexts = [thermal_event(NOW - timedelta(minutes=10))]
    active = analyze(
        "test",
        [
            base,
            weather_row(
                "KVBX",
                status="active",
                when=NOW - timedelta(minutes=5),
                events=[{"event": "Flood Warning"}],
            ),
        ],
        contexts,
        now=NOW,
    )
    assert active["promoted_alerts"] == []
    failed = {
        check["id"]
        for check in active["suppressed_alerts"][0]["disconfirmation_check"]["checks"]
        if check["pass"] is False
    }
    assert failed == {"nws_weather_context"}

    missing = analyze("test", [base], contexts, now=NOW)
    assert missing["promoted_alerts"] == []
    failed = {
        check["id"]
        for check in missing["suppressed_alerts"][0]["disconfirmation_check"]["checks"]
        if check["pass"] is False
    }
    assert failed == {"nws_weather_context"}


def test_nws_normalizer_and_connector_guard_cache_user_agent(isolated_db):
    payload = {
        "features": [
            {"id": "u1", "properties": {"event": "Flood Warning", "severity": "Severe"}},
            {"id": "u2", "properties": {"event": "Air Quality Alert", "severity": "Unknown"}},
            {"id": "u3", "properties": {"event": "Wind Advisory", "severity": "Minor"}},
        ]
    }
    station = {"id": "KAMX", "name": "South Florida", "lat": 25.61108, "lon": -80.41267}
    observation = normalize_nws_payload(payload, station, NOW)
    assert observation["weather_status"] == "active"
    assert {event["event"] for event in observation["weather_events"]} == {
        "Flood Warning", "Wind Advisory",
    }
    clear = normalize_nws_payload({"features": []}, station, NOW)
    assert clear["weather_status"] == "clear"

    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert "LATTICE-OSINT" in request.headers.get("user-agent", "")
        assert "Authorization" not in request.headers
        point = request.url.params.get("point", "")
        if point.startswith("25.6111"):
            features = [{"id": "u1", "properties": {"event": "Flood Warning"}}]
        else:
            features = []
        return httpx.Response(200, json={"features": features})

    client = make_client(handler)
    result = fetch_nws_alerts(client, NOW)
    assert result.status == "ok"
    assert result.data["kind"] == "nws_weather"
    assert len(result.data["observations"]) == 4
    by_station = {obs["station_id"]: obs for obs in result.data["observations"]}
    assert by_station["KAMX"]["weather_status"] == "active"
    assert by_station["KVBX"]["weather_status"] == "clear"
    assert len(calls) == 4
    again = fetch_nws_alerts(client, NOW)
    assert again.status == "ok"
    assert len(calls) == 4  # guard cache, no new network calls
    client.close()


def build_archive(station_id: str, when: datetime, radials: list[tuple[float, list, list]]) -> bytes:
    """Build a minimal Archive II volume with type-31 REF and RHO blocks."""
    julian = (when.date() - date(1970, 1, 1)).days + 1
    time_ms = (
        (when.hour * 3600 + when.minute * 60 + when.second) * 1000
        + when.microsecond // 1000
    )
    header = (
        b"AR2V0006.001"
        + struct.pack(">II", julian, time_ms)
        + station_id.encode("ascii")[:4].ljust(4, b" ")
    )
    chunks = []
    for azimuth, refs, rhos in radials:
        def data_block(name: str, values: list, scale: float, offset: float) -> bytes:
            raw_values = []
            for value in values:
                if value is None:
                    raw_values.append(0)
                else:
                    raw_values.append(max(2, int(round(value * scale + offset))))
            head = struct.pack(
                ">B3sIHHHHhBBff",
                ord("D"),
                name.encode("ascii"),
                0,
                len(raw_values),
                2000,  # first gate 2.0 km
                250,   # gate width 0.25 km
                0,
                0,
                0,
                16,    # 2 bytes per gate
                scale,
                offset,
            )
            return head + b"".join(struct.pack(">H", item) for item in raw_values)

        ref_block = data_block("REF", refs, 2.0, 66.0)
        rho_block = data_block("RHO", rhos, 300.0, -60.5)
        base_header = struct.pack(
            ">4sIHHfBBHBBBBfBBH",
            station_id.encode("ascii")[:4].ljust(4, b" "),
            time_ms,
            julian & 0xFFFF,
            1,
            float(azimuth),
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0.5,
            0,
            0,
            2,
        )
        pointers = struct.pack(">II", 40, 40 + len(ref_block))
        total_size = 12 + 16 + len(base_header) + len(pointers) + len(ref_block) + len(rho_block)
        size_hw = (total_size - 12) // 2
        msg_header = struct.pack(
            ">HBBHHIHH",
            size_hw,
            0,
            31,
            0,
            julian & 0xFFFF,
            time_ms,
            1,
            1,
        )
        msg = b"\x00" * 12 + msg_header + base_header + pointers + ref_block + rho_block
        assert len(msg) == total_size
        chunks.append(msg)
    compressed = bz2.compress(b"".join(chunks))
    return header + struct.pack(">I", len(compressed)) + compressed


def test_archive_parser_flags_low_cc_high_reflectivity_only():
    station = {"id": "KVBX", "name": "Vandenberg", "lat": 34.83855, "lon": -120.39792}
    archive = build_archive(
        "KVBX",
        NOW,
        [
            # Gate 0: 50 dBZ, CC 0.4 -> flag. Gate 1: low reflectivity. Gate 2: high CC.
            (90.0, [50.0, 10.0, 50.0, 50.0], [0.40, 0.90, 0.98, 0.70]),
            # Clear radial: 35 dBZ but high CC.
            (180.0, [35.0, 25.0], [0.97, 0.99]),
        ],
    )
    scan = parse_archive_level2(archive, station)
    assert scan is not None
    assert scan["station_id"] == "KVBX"
    assert scan["blocks_parsed"] == 1
    assert scan["radials_parsed"] == 2
    assert scan["flagged_gates"] == 2
    assert scan["cc_value"] == pytest.approx(0.40, abs=0.01)
    assert scan["reflectivity_dbz"] == 50.0
    assert scan["lon"] > station["lon"]
    assert abs(scan["lat"] - station["lat"]) < 0.01

    clear_archive = build_archive(
        "KVBX", NOW, [(180.0, [35.0, 25.0], [0.97, 0.99])]
    )
    clear_scan = parse_archive_level2(clear_archive, station)
    assert clear_scan["flagged_gates"] == 0
    assert clear_scan["cc_value"] is None
    assert parse_archive_level2(b"not-nexrad", station) is None


def test_nexrad_connector_uses_unsigned_s3_guard_and_cache(isolated_db):
    station = {"id": "KVBX", "name": "Vandenberg", "lat": 34.83855, "lon": -120.39792}
    key_old = "2026/12/30/KVBX/KVBX20261230_110000_V06"
    key_new = "2026/12/30/KVBX/KVBX20261230_114000_V06"
    archive = build_archive(
        "KVBX",
        NOW,
        [(90.0, [50.0, 50.0], [0.40, 0.98])],
    )
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert "Authorization" not in request.headers
        assert request.url.host == "unidata-nexrad-level2.s3.amazonaws.com"
        if request.url.params.get("list-type") == "2":
            prefix = request.url.params.get("prefix", "")
            if "/KVBX/" in prefix and "_11" in prefix:
                root = ET.Element("ListBucketResult")
                for key in (key_old, key_new, "2026/12/30/KVBX/KVBX20261230_114000_MDM"):
                    node = ET.SubElement(root, "Contents")
                    ET.SubElement(node, "Key").text = key
                return httpx.Response(
                    200,
                    content=ET.tostring(root),
                    headers={"Content-Type": "application/xml"},
                )
            return httpx.Response(
                200,
                content=b"<ListBucketResult></ListBucketResult>",
                headers={"Content-Type": "application/xml"},
            )
        if request.url.path.endswith(key_new):
            return httpx.Response(200, content=archive)
        return httpx.Response(404, text="not found")

    client = make_client(handler)
    result = fetch_nexrad_level2(client, NOW)
    assert result.status == "ok"
    assert result.data["kind"] == "radar"
    assert len(result.data["observations"]) == 1
    obs = result.data["observations"][0]
    assert obs["station_id"] == "KVBX"
    assert obs["flagged_gates"] == 1
    assert obs["cc_value"] == pytest.approx(0.40, abs=0.01)
    assert obs["raw"]["archive_key"] == key_new
    assert obs["raw"]["unsigned_s3"] is True
    assert len(result.data["station_failures"]) == 3
    first_calls = len(calls)
    again = fetch_nexrad_level2(client, NOW)
    assert again.status == "ok"
    assert len(calls) == first_calls  # list and object responses came from cache
    client.close()

    keys = parse_s3_list_keys(
        b"<ListBucketResult><Contents><Key>a</Key></Contents>"
        b"<Contents><Key>b</Key></Contents></ListBucketResult>"
    )
    assert keys == ["a", "b"]


def test_connectors_log_to_radar_tables_not_part7_proxy(isolated_db):
    now = NOW
    radar_result = ConnectorResult(
        status="ok",
        message="ok",
        data={
            "kind": "radar",
            "observations": [radar_row("nexrad:KVBX:live-1", when=now - timedelta(minutes=10))],
        },
    )
    nws_result = ConnectorResult(
        status="ok",
        message="ok",
        data={
            "kind": "nws_weather",
            "observations": [weather_row("KVBX", status="clear", when=now - timedelta(minutes=2))],
        },
    )
    assert log_connector_proxy_observations("live", "nexrad_level2", radar_result, now) == []
    assert log_connector_proxy_observations("live", "nws_alerts", nws_result, now) == []
    assert log_connector_radar_observations("live", "nexrad_level2", radar_result, now)
    assert log_connector_radar_observations("live", "nws_alerts", nws_result, now)
    stored = list_radar_observations("live", since_hours=24, now=now)
    assert {row["kind"] for row in stored} == {"radar", "nws_weather"}
    analysis = run_part8_analysis("live", now=now)
    assert len(analysis["suppressed_alerts"]) == 1
    assert analysis["promoted_alerts"] == []
    assert list_radar_alerts("live")


def test_demo_has_promoted_single_source_weather_and_clear_cases(isolated_db):
    data = get_part8("demo", now=NOW)
    assert data["mode"] == "demo" and data["synthetic"] is True
    summary = data["summary"]
    assert summary["stations"] == 4
    assert summary["radar_scans"] == 4
    assert summary["weather_context_rows"] == 4
    assert summary["flagged_scans"] == 3
    assert summary["promoted_alerts"] == 1
    assert summary["suppressed_alerts"] == 2
    assert summary["free_only"] is True
    assert summary["poll_interval_seconds"] == 1800
    assert data["thresholds"]["cc_threshold"] == 0.8
    assert data["thresholds"]["radius_km"] == 50.0
    assert data["thresholds"]["window_minutes"] == 60
    alert = data["alerts"][0]
    assert alert["station_id"] == "KVBX"
    assert alert["cc_value"] == 0.42
    assert alert["reflectivity_dbz"] == 48.0
    assert set(alert["corroborated_sources"]) == {
        "nexrad_level2", "firms_viirs", "synthetic_flight",
    }
    assert set(alert["domains"]) == {"radar", "air", "thermal"}
    assert alert["status"] == "promoted"
    assert all(field in alert for field in ALERT_OUTPUT_FIELDS)
    suppressed = {item["station_id"]: item for item in data["suppressed"]}
    assert set(suppressed) == {"KAKQ", "KAMX"}
    kamx_failed = {
        check["id"]
        for check in suppressed["KAMX"]["disconfirmation_check"]["checks"]
        if check["pass"] is False
    }
    assert "nws_weather_context" in kamx_failed
    kakq_failed = {
        check["id"]
        for check in suppressed["KAKQ"]["disconfirmation_check"]["checks"]
        if check["pass"] is False
    }
    assert kakq_failed == {"single_source_noise"}
    stations = {row["id"]: row for row in data["stations"]}
    assert stations["KESX"]["flagged_gates"] == 0
    assert stations["KAMX"]["weather_status"] == "active"
    assert data["schema"] == PART8_SCHEMA
    assert any("synthetic" in gap.lower() for gap in data["gaps"])
    assert any("CONUS only" in gap for gap in data["gaps"])


def test_part8_api_demo_live_version_and_delete(isolated_db):
    with TestClient(app) as client:
        assert client.get("/api/health").json()["version"] == "0.9.0"
        demo = client.get("/api/part8?mode=demo")
        assert demo.status_code == 200
        data = demo.json()
        assert data["version_tag"] == "v0.8"
        assert data["summary"]["promoted_alerts"] == 1
        assert data["alerts"][0]["station_id"] == "KVBX"
        assert len(list_radar_alerts("demo")) == 3
        assert list_radar_observations("demo", since_hours=48, now=NOW + timedelta(days=1))
        live = client.get("/api/part8?mode=live")
        assert live.status_code == 200
        live_data = live.json()
        assert live_data["mode"] == "live"
        assert live_data["synthetic"] is False
        assert live_data["alerts"] == []
        assert client.get("/api/part8?mode=invalid").status_code == 422
    delete_dataset("demo")
    assert list_radar_alerts("demo") == []
    assert list_radar_observations("demo", since_hours=48, now=NOW) == []
    with pytest.raises(ValueError, match="demo.*live"):
        get_part8("other")


def test_demo_seed_is_deterministic_and_live_does_not_mix(isolated_db):
    rows = build_demo_radar_observations(NOW)
    assert len(rows) == 11
    assert all(row["synthetic"] is True for row in rows)
    assert {row["station_id"] for row in rows} == {"KVBX", "KAKQ", "KAMX", "KESX"}
    live = get_part8("live", now=NOW)
    assert live["summary"]["observations_total"] == 0
    assert live["alerts"] == []
    assert any("No live radar observations" in gap for gap in live["gaps"])
    assert all(not row["synthetic"] for row in live["stations"] if row["last_scan_at"])


def test_event_signal_filters_military_or_diverted_flights():
    base = [radar_row("radar-1", when=NOW - timedelta(minutes=20)), weather_row("KVBX")]
    civilian = {
        "id": "air-civ",
        "source": "opensky",
        "category": "air",
        "title": "Scheduled airline flight",
        "lat": 34.85,
        "lon": -120.40,
        "observed_at": to_iso(NOW - timedelta(minutes=10)),
        "raw": {},
    }
    result = analyze("test", base, [civilian], now=NOW)
    assert result["promoted_alerts"] == []
    result = analyze("test", base, [air_event(NOW - timedelta(minutes=10))], now=NOW)
    assert len(result["promoted_alerts"]) == 1
