"""Part 7 tests: free proxy feeds, baseline, disconfirmation, fusion, API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend.connectors.base import ConnectorResult
from backend.connectors.baro import fetch_baro_pressure, normalize_baro_payload
from backend.connectors.emsc import fetch_emsc, normalize_emsc_geojson
from backend.connectors.swpc_dst import fetch_swpc_dst, normalize_swpc_dst
from backend.db import list_proxy_alerts, list_proxy_observations
from backend.http_guard import HttpClient
from backend.main import app
from backend.models import NormalizedEvent
from backend.part6_config import PROVIDER_CONFIGS, validate_policy
from backend.part7 import get_part7, run_part7_analysis
from backend.part7_config import (
    ALERT_OUTPUT_FIELDS,
    CORRELATION_RADIUS_KM,
    CORRELATION_WINDOW_MINUTES,
    METRICS,
    MIN_BASELINE_DAYS,
    MODULES,
    PART7_SCHEMA,
    PROXY_SOURCES,
    ROLLING_BASELINE_DAYS,
    SIGMA_THRESHOLD,
    STATIC_THRESHOLDS,
)
from backend.part7_engine import analyze, evaluate_observations
from backend.scheduler import effective_interval

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def obs(
    observation_id: str,
    *,
    metric: str,
    domain: str,
    source: str,
    value: float,
    when: datetime,
    lat: float | None = 26.60,
    lon: float | None = 56.40,
    role: str = "sensor",
    raw: dict[str, Any] | None = None,
    synthetic: bool = False,
    module: str | None = None,
) -> dict[str, Any]:
    spec = METRICS[metric]
    return {
        "observation_id": observation_id,
        "module": module or spec["module"],
        "domain": domain,
        "source": source,
        "metric": metric,
        "value": float(value),
        "unit": spec["unit"],
        "lat": lat,
        "lon": lon,
        "observed_at": when.isoformat().replace("+00:00", "Z"),
        "role": role,
        "raw": raw or {},
        "synthetic": synthetic,
    }


def test_part7_rules_are_free_and_guard_locked():
    assert __version__ == "0.9.0"
    assert effective_interval(300) == 1800
    assert MIN_BASELINE_DAYS == 14
    assert ROLLING_BASELINE_DAYS == 30
    assert SIGMA_THRESHOLD == 2.5
    assert CORRELATION_RADIUS_KM == 50.0
    assert CORRELATION_WINDOW_MINUTES == 60
    assert len([module for module in MODULES if module["number"] in (1, 2)]) == 2
    assert ALERT_OUTPUT_FIELDS == [
        "timestamp", "lat", "lon", "proxy_sources", "confidence_score", "disconfirmation_check",
    ]
    assert all(source["cost_usd"] == 0 for source in PROXY_SOURCES)
    assert all(source["waveform_free"] is True for source in PROXY_SOURCES)
    assert all("30 min" in str(source["access"]) or source["status"] in {"reused", "stub", "demo"} for source in PROXY_SOURCES)
    # New free proxy providers are covered by the Part 6 fail-closed guard at 30 minutes.
    for provider in ("emsc_quake", "open_meteo_pressure"):
        policy = PROVIDER_CONFIGS[provider]
        assert policy["interval_seconds"] >= 1800
        ok, detail = validate_policy(policy)
        assert ok, detail
    assert "gnss_scintillation_index" in STATIC_THRESHOLDS
    assert "earthquake_magnitude" in STATIC_THRESHOLDS
    assert "surface_pressure" in STATIC_THRESHOLDS


def test_rolling_30_day_baseline_needs_14_distinct_days_and_2_5_sigma():
    observations: list[dict[str, Any]] = []
    for day in range(1, 17):
        for slot, offset in ((0, 10), (1, 40)):
            observations.append(
                obs(
                    f"base:{day}:{slot}",
                    metric="gnss_scintillation_index",
                    domain="rf",
                    source="sensor_a",
                    value=0.18 if (day + slot) % 2 else 0.22,
                    when=NOW - timedelta(days=day, minutes=offset),
                )
            )
    current = obs(
        "current:high",
        metric="gnss_scintillation_index",
        domain="rf",
        source="sensor_a",
        value=0.50,
        when=NOW,
    )
    quiet = obs(
        "current:quiet",
        metric="gnss_scintillation_index",
        domain="rf",
        source="sensor_a",
        value=0.21,
        when=NOW,
    )
    evaluated = {
        item["observation_id"]: item
        for item in evaluate_observations(observations + [current, quiet])
    }
    high = evaluated["current:high"]
    assert high["baseline_mode"] == "rolling"
    assert high["baseline_days"] >= 14
    assert high["z_score"] is not None and abs(high["z_score"]) > 2.5
    assert high["is_anomaly"] is True
    assert evaluated["current:quiet"]["z_score"] is not None
    assert abs(evaluated["current:quiet"]["z_score"]) < 2.5
    assert evaluated["current:quiet"]["is_anomaly"] is False


def test_static_threshold_used_until_14_days_of_history_accrue():
    observations: list[dict[str, Any]] = []
    for day in range(1, 6):
        observations.append(
            obs(
                f"short:{day}",
                metric="gnss_scintillation_index",
                domain="rf",
                source="sensor_a",
                value=0.22,
                when=NOW - timedelta(days=day),
            )
        )
    observations.append(
        obs(
            "current:static-high",
            metric="gnss_scintillation_index",
            domain="rf",
            source="sensor_a",
            value=0.70,
            when=NOW,
        )
    )
    evaluated = {
        item["observation_id"]: item
        for item in evaluate_observations(observations)
    }
    current = evaluated["current:static-high"]
    assert current["baseline_mode"] == "static"
    assert current["baseline_days"] < MIN_BASELINE_DAYS
    assert current["z_score"] is None
    assert current["is_anomaly"] is True
    assert "0.65" in current["static_threshold"]

    # Pressure static threshold is a >=3 hPa delta against the previous reading within 90 min.
    pressure_prior = obs(
        "pressure:prior",
        metric="surface_pressure",
        domain="pressure",
        source="baro_a",
        value=1010.0,
        when=NOW - timedelta(minutes=30),
        raw={"station": "s1", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
    )
    pressure_now = obs(
        "pressure:now",
        metric="surface_pressure",
        domain="pressure",
        source="baro_a",
        value=1016.4,
        when=NOW,
        raw={"station": "s1", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
    )
    pressure_eval = {
        item["observation_id"]: item
        for item in evaluate_observations([pressure_prior, pressure_now])
    }
    assert pressure_eval["pressure:now"]["baseline_mode"] == "static"
    assert pressure_eval["pressure:now"]["is_anomaly"] is True


def test_rf_storm_disconfirmation_suppresses_and_quiet_promotes():
    rf = obs(
        "rf:high",
        metric="gnss_scintillation_index",
        domain="rf",
        source="sensor_rf",
        value=0.82,
        when=NOW,
        raw={"title": "GNSS summary"},
    )
    thermal = obs(
        "thermal:signal",
        metric="thermal_anomaly",
        domain="thermal",
        source="firms_viirs",
        value=14.8,
        when=NOW - timedelta(minutes=5),
        lat=26.61,
        lon=56.41,
        role="signal",
        raw={"title": "Thermal cluster"},
    )
    quiet_context = [
        obs("kp:quiet", metric="kp_global", domain="rf", source="swpc_kp", value=2.0, when=NOW - timedelta(minutes=5), lat=None, lon=None, role="context"),
        obs("dst:quiet", metric="dst_global", domain="rf", source="swpc_dst", value=-8.0, when=NOW - timedelta(minutes=5), lat=None, lon=None, role="context"),
    ]
    promoted = analyze("test", [rf, thermal] + quiet_context, now=NOW)
    assert len(promoted["promoted_alerts"]) == 1
    alert = promoted["promoted_alerts"][0]
    assert alert["disconfirmation_check"]["pass"] is True
    storm_context = [
        obs("kp:storm", metric="kp_global", domain="rf", source="swpc_kp", value=6.0, when=NOW - timedelta(minutes=5), lat=None, lon=None, role="context"),
        obs("dst:storm", metric="dst_global", domain="rf", source="swpc_dst", value=-70.0, when=NOW - timedelta(minutes=5), lat=None, lon=None, role="context"),
    ]
    suppressed = analyze("test", [rf, thermal] + storm_context, now=NOW)
    assert suppressed["promoted_alerts"] == []
    assert len(suppressed["suppressed_alerts"]) == 1
    reasons = suppressed["suppressed_alerts"][0]["disconfirmation_check"]["suppressed_reasons"]
    assert any("Global solar / geomagnetic storm" in reason for reason in reasons)

    # Missing global context is also held for an RF candidate, not treated as quiet.
    held = analyze("test", [rf, thermal], now=NOW)
    assert held["promoted_alerts"] == []
    reasons = held["suppressed_alerts"][0]["disconfirmation_check"]["suppressed_reasons"]
    assert any("No fresh Kp or Dst context" in reason for reason in reasons)


def test_pressure_spike_is_suppressed_by_weather_front_and_promoted_when_calm():
    prior = obs(
        "pressure:prior",
        metric="surface_pressure",
        domain="pressure",
        source="baro_a",
        value=1010.0,
        when=NOW - timedelta(minutes=30),
        raw={"station": "s1", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
    )
    thermal = obs(
        "thermal:signal",
        metric="thermal_anomaly",
        domain="thermal",
        source="firms_viirs",
        value=14.8,
        when=NOW - timedelta(minutes=2),
        lat=26.61,
        lon=56.41,
        role="signal",
    )
    calm = obs(
        "pressure:calm",
        metric="surface_pressure",
        domain="pressure",
        source="baro_a",
        value=1016.4,
        when=NOW,
        raw={"station": "s1", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
    )
    promoted = analyze("test", [prior, calm, thermal], now=NOW)
    assert len(promoted["promoted_alerts"]) == 1

    front = obs(
        "pressure:front",
        metric="surface_pressure",
        domain="pressure",
        source="baro_a",
        value=1016.4,
        when=NOW,
        raw={"station": "s1", "wind_speed_10m_kmh": 45.0, "precipitation_mm": 0.8},
    )
    suppressed = analyze("test", [prior, front, thermal], now=NOW)
    assert suppressed["promoted_alerts"] == []
    reasons = suppressed["suppressed_alerts"][0]["disconfirmation_check"]["suppressed_reasons"]
    assert any("weather front" in reason.lower() for reason in reasons)


def test_single_source_suppressed_and_50km_60min_corroboration_boundaries():
    seismic = obs(
        "seismic:shallow",
        metric="earthquake_magnitude",
        domain="seismic",
        source="emsc_quake",
        value=3.6,
        when=NOW,
        lat=26.60,
        lon=56.40,
        raw={"depth_km": 4.0, "title": "Shallow event"},
    )
    alone = analyze("test", [seismic], now=NOW)
    assert alone["promoted_alerts"] == []
    assert len(alone["suppressed_alerts"]) == 1
    reasons = alone["suppressed_alerts"][0]["disconfirmation_check"]["suppressed_reasons"]
    assert any("Single-source noise" in reason for reason in reasons)

    # About 49 km north, 30 min later: inside 50 km / 60 min.
    near = obs(
        "ais:near",
        metric="ais_gap",
        domain="maritime",
        source="part3_ais_gate",
        value=1.0,
        when=NOW + timedelta(minutes=30),
        lat=26.60 + (49.0 / 111.195),
        lon=56.40,
        role="signal",
    )
    promoted = analyze("test", [seismic, near], now=NOW + timedelta(minutes=30))
    assert len(promoted["promoted_alerts"]) == 1
    assert set(promoted["promoted_alerts"][0]["domains"]) == {"seismic", "maritime"}

    # About 55 km north: outside 50 km.
    far = obs(
        "ais:far",
        metric="ais_gap",
        domain="maritime",
        source="part3_ais_gate",
        value=1.0,
        when=NOW + timedelta(minutes=30),
        lat=26.60 + (55.0 / 111.195),
        lon=56.40,
        role="signal",
    )
    outside = analyze("test", [seismic, far], now=NOW + timedelta(minutes=30))
    assert outside["promoted_alerts"] == []

    # 61 minutes later at the same location: outside the 60 min window.
    late = obs(
        "ais:late",
        metric="ais_gap",
        domain="maritime",
        source="part3_ais_gate",
        value=1.0,
        when=NOW + timedelta(minutes=61),
        lat=26.60,
        lon=56.40,
        role="signal",
    )
    late_result = analyze("test", [seismic, late], now=NOW + timedelta(minutes=61))
    assert late_result["promoted_alerts"] == []


def test_alert_output_tuple_and_disconfirmation_shape(isolated_db):
    payload = get_part7("demo", now=NOW)
    assert payload["version_tag"] == "v0.7"
    assert payload["synthetic"] is True
    alert = payload["alerts"][0]
    for field in ALERT_OUTPUT_FIELDS:
        assert field in alert
    assert isinstance(alert["lat"], float) and isinstance(alert["lon"], float)
    assert isinstance(alert["proxy_sources"], list) and len(alert["proxy_sources"]) >= 2
    assert isinstance(alert["confidence_score"], int) and 0 <= alert["confidence_score"] <= 100
    check = alert["disconfirmation_check"]
    assert check["overall"] == "pass"
    assert check["pass"] is True
    check_ids = {item["id"] for item in check["checks"]}
    assert {"global_space_weather", "weather_front", "tectonic_background", "single_source_noise", "free_public_only"} <= check_ids
    assert {"rf", "pressure", "air", "maritime", "thermal", "news"} <= set(alert["domains"])
    assert len(payload["suppressed"]) == 1
    assert "seismic" in payload["suppressed"][0]["domains"]


def test_proxy_observations_schema_and_upsert(isolated_db):
    import sqlite3

    with sqlite3.connect(isolated_db.DB_PATH) as conn:
        obs_cols = [row[1] for row in conn.execute("PRAGMA table_info(proxy_observations)")]
        alert_cols = [row[1] for row in conn.execute("PRAGMA table_info(proxy_alerts)")]
    assert obs_cols == PART7_SCHEMA["proxy_observations"]
    assert alert_cols == PART7_SCHEMA["proxy_alerts"]
    assert list_proxy_observations("live") == []
    row = obs(
        "live:test:pressure:1",
        metric="surface_pressure",
        domain="pressure",
        source="open_meteo_pressure",
        value=1012.3,
        when=NOW,
        raw={"station": "qeshm", "wind_speed_10m_kmh": 4.0},
    )
    assert isolated_db.upsert_proxy_observations("live", [row], NOW) == 1
    assert isolated_db.upsert_proxy_observations("live", [row], NOW) == 1
    stored = list_proxy_observations("live", now=NOW)
    assert len(stored) == 1
    assert stored[0]["metric"] == "surface_pressure"
    assert stored[0]["raw"]["station"] == "qeshm"
    assert stored[0]["synthetic"] is False


def test_new_free_connectors_normalize_and_use_guard_cache(isolated_db):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if "seismicportal" in request.url.host:
            payload = {
                "type": "FeatureCollection",
                "features": [
                    {
                        "id": "20261229_0000001",
                        "geometry": {"type": "Point", "coordinates": [56.40, 26.60, 8.0]},
                        "properties": {
                            "unid": "20261229_0000001",
                            "source_id": "123",
                            "source_catalog": "EMSC-RTS",
                            "time": "2026-12-29T11:50:00.000Z",
                            "flynn_region": "SOUTHERN IRAN",
                            "depth": 8.0,
                            "mag": 3.4,
                            "magtype": "mb",
                            "auth": "EMSC",
                        },
                    }
                ],
            }
            return httpx.Response(200, json=payload)
        if "open-meteo" in request.url.host:
            payload = [
                {
                    "latitude": 27.2,
                    "longitude": 56.3,
                    "elevation": 10.0,
                    "minutely_15": {
                        "time": ["2026-12-29T11:30", "2026-12-29T11:45"],
                        "surface_pressure": [1010.0, 1016.4],
                        "wind_speed_10m": [4.0, 6.0],
                        "precipitation": [0.0, 0.0],
                    },
                }
            ]
            return httpx.Response(200, json=payload)
        if "noaa.gov" in request.url.host:
            return httpx.Response(
                200,
                json=[{"time_tag": "2026-12-29T11:00:00", "dst": -12}, {"time_tag": "2026-12-29T12:00:00", "dst": -15}],
            )
        return httpx.Response(404, text="not found")

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as raw:
        with HttpClient(raw, now_fn=lambda: NOW) as client:
            emsc = fetch_emsc(client, NOW)
            assert emsc.status == "ok"
            assert len(emsc.events) == 1
            event = emsc.events[0]
            assert event.source == "emsc_quake"
            assert event.raw["depth_km"] == 8.0
            assert event.lat == 26.60 and event.lon == 56.40
            assert fetch_emsc(client, NOW).status == "ok"  # cache hit, no new request

            baro = fetch_baro_pressure(client, NOW)
            assert baro.status == "ok"
            baro_obs = baro.data["observations"]
            assert baro_obs[0]["source"] == "open_meteo_pressure"
            assert baro_obs[0]["value"] == 1016.4
            assert baro_obs[0]["raw"]["pressure_change_hpa"] == 6.4
            assert baro_obs[0]["raw"]["wind_speed_10m_kmh"] == 6.0
            assert fetch_baro_pressure(client, NOW).status == "ok"
            assert len(calls) == 2

            dst = fetch_swpc_dst(client, NOW)
            assert dst.status == "ok"
            assert dst.data["dst"] == -15.0
            assert dst.data["observations"][0]["metric"] == "dst_global"
            assert dst.data["observations"][0]["role"] == "context"
            assert fetch_swpc_dst(client, NOW).status == "ok"
            assert len(calls) == 3

    # Each new connector calls the shared guard; no raw HTTP call is present.
    root = Path(__file__).resolve().parents[1] / "backend" / "connectors"
    for name in ("emsc.py", "baro.py", "swpc_dst.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "fetch_with_guard(" in text
        assert "client.get(" not in text and "requests.get(" not in text


def test_baro_and_emsc_normalizers_handle_empty_or_bad_rows():
    assert normalize_emsc_geojson({"features": [{"geometry": {"coordinates": []}}]}, NOW) == []
    assert normalize_swpc_dst([{"time_tag": "bad", "dst": 3}], NOW) is None
    assert normalize_baro_payload([{"error": True}], NOW) == []
    assert normalize_baro_payload([], NOW) == []


def test_part7_api_demo_and_live_ingest_logs_observations(isolated_db, monkeypatch):
    with TestClient(app) as client:
        assert client.get("/api/health").json()["version"] == "0.9.0"
        demo = client.get("/api/part7?mode=demo")
        assert demo.status_code == 200
        data = demo.json()
        assert data["mode"] == "demo"
        assert data["synthetic"] is True
        assert data["summary"]["promoted_alerts"] == 1
        assert data["summary"]["suppressed_alerts"] == 1
        assert data["summary"]["free_only"] is True
        assert data["summary"]["paid_api_count"] == 0
        assert data["summary"]["raw_waveform_ingest"] is False
        assert data["summary"]["poll_interval_seconds"] == 1800
        assert data["thresholds"]["sigma"] == 2.5
        assert data["thresholds"]["radius_km"] == 50.0
        assert data["thresholds"]["window_minutes"] == 60
        assert len(data["baselines"]) == 3
        assert all(row["ready"] for row in data["baselines"])
        assert data["alerts"][0]["timestamp"]
        assert data["schema"] == PART7_SCHEMA
        assert list_proxy_alerts("demo")
        assert list_proxy_observations("demo")
        assert client.get("/api/part7?mode=invalid").status_code == 422
        with pytest.raises(ValueError, match="demo.*live"):
            get_part7("other")

    # Live ingest through mocked connectors logs readings and produces a promoted alert.
    now = datetime.now(UTC)

    def fake_empty(_client, _now):
        return ConnectorResult(status="empty", message="No rows in test.")

    def fake_swpc(_client, _now):
        return ConnectorResult(
            status="ok",
            message="Kp 2.0 quiet",
            data={
                "kind": "kp",
                "kp": 2.0,
                "observed_at": (now - timedelta(minutes=4)).isoformat().replace("+00:00", "Z"),
                "station": "planetary",
                "threshold": 5.0,
                "storm": False,
            },
        )

    def fake_emsc(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 EMSC event",
            events=[
                NormalizedEvent(
                    source="emsc_quake",
                    external_id="emsc:test-live",
                    category="seismic",
                    title="M 3.6 earthquake — test",
                    lat=26.60,
                    lon=56.40,
                    observed_at=now - timedelta(minutes=12),
                    url="https://www.seismicportal.eu/",
                    location_precision="point",
                    raw={"magnitude": 3.6, "depth_km": 4.0, "region": "test"},
                )
            ],
        )

    def fake_firms(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 thermal cluster",
            events=[
                NormalizedEvent(
                    source="firms_viirs",
                    external_id="firms:test-live",
                    category="thermal",
                    title="Test thermal cluster",
                    lat=26.61,
                    lon=56.41,
                    observed_at=now - timedelta(minutes=10),
                    url="https://firms.modaps.eosdis.nasa.gov/map/",
                    location_precision="point",
                    raw={"max_frp_mw": 14.8, "hotspots": 3},
                )
            ],
        )

    def fake_baro(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=2,
            message="2 pressure readings",
            data={
                "kind": "baro_pressure",
                "observations": [
                    {
                        "observation_id": "open_meteo_pressure:test_station:prior",
                        "module": "acoustic_blast",
                        "domain": "pressure",
                        "source": "open_meteo_pressure",
                        "metric": "surface_pressure",
                        "value": 1010.0,
                        "unit": "hPa",
                        "lat": 26.60,
                        "lon": 56.40,
                        "observed_at": (now - timedelta(minutes=40)).isoformat().replace("+00:00", "Z"),
                        "role": "sensor",
                        "raw": {"station": "test_station", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
                    },
                    {
                        "observation_id": "open_meteo_pressure:test_station:now",
                        "module": "acoustic_blast",
                        "domain": "pressure",
                        "source": "open_meteo_pressure",
                        "metric": "surface_pressure",
                        "value": 1016.4,
                        "unit": "hPa",
                        "lat": 26.60,
                        "lon": 56.40,
                        "observed_at": (now - timedelta(minutes=10)).isoformat().replace("+00:00", "Z"),
                        "role": "sensor",
                        "raw": {"station": "test_station", "wind_speed_10m_kmh": 5.0, "precipitation_mm": 0.0},
                    },
                ],
            },
        )

    monkeypatch.setattr(
        "backend.ingest.CONNECTORS",
        [
            ("firms_viirs", fake_firms),
            ("usgs_quake", fake_empty),
            ("emsc_quake", fake_emsc),
            ("gdelt_doc", fake_empty),
            ("ioda", fake_empty),
            ("swpc_kp", fake_swpc),
            ("swpc_dst", fake_empty),
            ("baro_pressure", fake_baro),
        ],
    )
    from backend.ingest import run_live_ingest

    summary = run_live_ingest()
    assert summary["proxy_observations_logged"] >= 4
    live_observations = list_proxy_observations("live", now=now)
    metrics = {row["metric"] for row in live_observations}
    assert {"earthquake_magnitude", "surface_pressure", "kp_global"} <= metrics
    live_alerts = list_proxy_alerts("live")
    assert live_alerts and live_alerts[0]["status"] == "promoted"
    assert any(alert["dataset"] == "live" for alert in live_alerts)
    live_payload = get_part7("live", now=now)
    assert live_payload["mode"] == "live"
    assert live_payload["summary"]["promoted_alerts"] >= 1
    assert any(row["metric"] == "surface_pressure" and row["source"] == "open_meteo_pressure" for row in live_payload["observations"])
