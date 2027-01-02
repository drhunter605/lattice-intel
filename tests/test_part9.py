"""Part 9 tests: context feeds, baselines, filters, fusion, guards, API."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend.connectors.airnow import (
    AIRNOW_BASE,
    airnow_hourly_url,
    fetch_airnow,
    normalize_airnow_hourly,
)
from backend.connectors.celestrak import (
    CELESTRAK_ENDPOINT,
    elevation_deg,
    fetch_celestrak_passes,
    normalize_celestrak_gp,
    passes_for_location,
)
from backend.connectors.drap import (
    DRAP_URL,
    fetch_noaa_drap,
    normalize_drap_text,
)
from backend.connectors.faa_tfr import TFR_ENDPOINT, classify_notice, fetch_faa_tfr, normalize_tfr_payload
from backend.connectors.goes import (
    GOES_XRAY_URL,
    fetch_noaa_goes,
    normalize_goes_xray,
    xray_class,
)
from backend.connectors.ioda import build_ioda_context_observations, fetch_ioda, normalize_ioda_payload
from backend.connectors.lightning import (
    LIGHTNING_ENDPOINT,
    fetch_open_meteo_lightning,
    normalize_lightning_payload,
)
from backend.connectors.nga_msi import NGA_MSI_ENDPOINT, fetch_nga_msi, normalize_nga_msi_payload
from backend.connectors.ooni import fetch_ooni, normalize_ooni_aggregation
from backend.connectors.nws_marine import (
    NWS_MARINE_ENDPOINT,
    NWS_MARINE_PROXY_POINTS,
    fetch_nws_marine,
    normalize_nws_marine_payload,
)
from backend.connectors.open_meteo_air import (
    AIR_ENDPOINT,
    fetch_open_meteo_air,
    normalize_air_quality_payload,
)
from backend.db import (
    delete_dataset,
    list_context_alerts,
    list_context_observations,
    upsert_context_observations,
    upsert_events,
)
from backend.main import app
from backend.models import NormalizedEvent
from backend.normalize import to_iso
from backend.part6_config import PROVIDER_CONFIGS, validate_policy
from backend.part9 import (
    get_part9,
    log_connector_context_observations,
    run_part9_analysis,
)
from backend.part9_config import (
    ALERT_OUTPUT_FIELDS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    MIN_INDEPENDENT_DOMAINS,
    MODULES,
    MONITORED_LOCATIONS,
    PART9_SCHEMA,
    PROXY_SOURCES,
    SATELLITES,
    SIGMA_THRESHOLD,
    STATIC_THRESHOLDS,
)
from backend.part9_engine import (
    active_lightning,
    aligned_signals,
    covering_notices,
    coverage_for,
    evaluate_anomaly,
    evaluate_context,
    physical_signals,
    rolling_baseline,
)
from backend.part8_seed import seed_part8_demo_if_needed
from backend.part9_seed import build_demo_context_observations
from backend.seed import seed_demo_if_needed

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)

KVBX = {"lat": 34.83855, "lon": -120.39792, "id": "KVBX", "name": "Vandenberg SFB / Western Range"}
KAMX = {"lat": 25.61108, "lon": -80.41267, "id": "KAMX", "name": "South Florida / Homestead"}
KESX = {"lat": 35.7013, "lon": -115.2352, "id": "KESX", "name": "Nellis AFB / Nevada range"}


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class FakeClient:
    def __init__(self, responses):
        self.responses = responses if isinstance(responses, list) else [responses]
        self.calls = []
        self.kwargs = []

    def fetch_with_guard(self, provider, url, params, ttl_s, **kwargs):
        self.calls.append((provider, url, params, ttl_s))
        self.kwargs.append(kwargs)
        if len(self.responses) == 1:
            return self.responses[0]
        return self.responses.pop(0)


def ctx_obs(
    observation_id,
    *,
    location,
    domain,
    metric,
    value,
    source,
    when=None,
    raw=None,
    synthetic=False,
):
    return {
        "observation_id": observation_id,
        "kind": domain,
        "source": source,
        "domain": domain,
        "metric": metric,
        "value": float(value),
        "unit": "ug/m3" if domain == "air_quality" else "unit",
        "lat": location["lat"],
        "lon": location["lon"],
        "location_id": location["id"],
        "location_name": location["name"],
        "observed_at": to_iso(when or NOW),
        "title": f"{metric} at {location['id']}",
        "summary": "test row",
        "raw": raw or {"synthetic": synthetic},
        "synthetic": synthetic,
    }


def air_history(location, metric="pm2_5", base=16.5, spread=1.5, days=20):
    rows = []
    for day in range(2, days + 2):
        rows.append(
            ctx_obs(
                f"hist:{location['id']}:{metric}:{day}",
                location=location,
                domain="air_quality",
                metric=metric,
                value=base + ((day % 5) - 2) * spread,
                source="open_meteo_air",
                when=NOW - timedelta(days=day),
            )
        )
    return rows


def air_trigger(location, value=54.0, *, metric="pm2_5", persistent=True, recent=None, when=None):
    return ctx_obs(
        f"trigger:{location['id']}:{metric}",
        location=location,
        domain="air_quality",
        metric=metric,
        value=value,
        source="open_meteo_air",
        when=when or NOW,
        raw={
            "persistent_high": persistent,
            "recent_values": recent if recent is not None else [value - 8, value - 4, value],
        },
    )


def thermal_signal(location, when=None):
    return {
        "signal_id": f"event:thermal:{location['id']}",
        "source": "firms_viirs",
        "domain": "thermal",
        "metric": "thermal_anomaly",
        "value": 18.0,
        "observed_at": when or NOW,
        "lat": location["lat"] + 0.05,
        "lon": location["lon"] + 0.05,
        "title": "Thermal anomaly",
        "synthetic": False,
        "raw": {},
    }


def test_part9_rules_are_free_guarded_and_registered():
    assert __version__ == "0.9.0"
    assert SIGMA_THRESHOLD == 2.5
    assert ALIGNMENT_RADIUS_KM == 50.0
    assert ALIGNMENT_WINDOW_MINUTES == 60
    assert MIN_INDEPENDENT_DOMAINS == 2
    assert ALERT_OUTPUT_FIELDS == [
        "timestamp", "lat", "lon", "trigger_sources",
        "suppressed_by", "coverage_status", "confidence_score",
    ]
    assert len(MODULES) == 6
    assert len(MONITORED_LOCATIONS) == 16
    assert len(SATELLITES) == 5
    assert {row["id"] for row in MONITORED_LOCATIONS} == {
        "AOI_HORMUZ", "BANDAR_ABBAS", "RAS_TANURA", "KVBX", "KAKQ", "KAMX", "KESX",
        "KYIV", "ODESA", "KHARKIV", "DNIPRO", "LVIV", "SEVASTOPOL", "ROSTOV",
        "MOSCOW", "SAINT_PETERSBURG",
    }
    assert len(PROXY_SOURCES) == 16
    assert all(source["cost_usd"] == 0 for source in PROXY_SOURCES)
    assert all(source["waveform_free"] is True for source in PROXY_SOURCES)
    statuses = {source["id"]: source["status"] for source in PROXY_SOURCES}
    for wired in ("ioda", "ooni", "faa_tfr", "nga_msi", "nws_marine", "lightning_potential", "celestrak", "open_meteo_air", "airnow", "noaa_goes", "noaa_drap"):
        assert statuses[wired] == "wired"
    for stub in ("cloudflare_radar", "noaa_glm", "openaq", "sentinel5p_tropomi"):
        assert statuses[stub] == "stub"
    assert statuses["demo_synthetic"] == "demo"
    assert all(status in {"wired", "reused"} for status in statuses.values() if status not in {"stub", "demo"})
    assert len(PROVIDER_CONFIGS) == 45
    for provider in ("faa_tfr", "nga_msi", "nws_api", "open_meteo_air", "airnow", "open_meteo_lightning", "celestrak_gp", "noaa_goes", "noaa_drap", "ooni"):
        policy = PROVIDER_CONFIGS[provider]
        assert policy["interval_seconds"] >= 1800
        ok, detail = validate_policy(policy)
        assert ok, detail
    root = Path(__file__).resolve().parents[1] / "backend" / "connectors"
    for name in ("faa_tfr.py", "nga_msi.py", "nws_marine.py", "open_meteo_air.py", "airnow.py", "lightning.py", "celestrak.py", "goes.py", "drap.py", "ooni.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "fetch_with_guard(" in text
        assert "client.get(" not in text and "requests.get(" not in text
    assert all(table in PART9_SCHEMA for table in ("context_observations", "context_alerts"))


def test_tfr_notice_parser_and_connector_use_six_hour_ttl():
    payload = {
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "GID": 1, "NOTAM_KEY": "6/1234", "STATE": "CA",
                    "CNS_LOCATION_ID": "KVBX", "LEGAL": "SECURITY",
                    "TITLE": "SPACEX ROCKET LAUNCH AND GPS TESTING VANDENBERG",
                },
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [[[-120.5, 34.7], [-120.3, 34.7], [-120.3, 34.9], [-120.5, 34.9], [-120.5, 34.7]]],
                },
            }
        ]
    }
    rows = normalize_tfr_payload(payload, NOW)
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "faa_tfr" and row["domain"] == "notice"
    assert row["raw"]["notice_type"] == "ROCKET_LAUNCH"
    assert "GPS" in row["raw"]["keywords"]
    assert row["raw"]["scheduled_warned"] is True
    assert row["lat"] == pytest.approx(34.8, abs=0.05)
    assert row["lon"] == pytest.approx(-120.4, abs=0.05)
    assert classify_notice("NAVAL LIVE FIRE EXERCISE")[0] == "NAVAL_LIVE_FIRE"
    client = FakeClient(FakeResponse(200, payload))
    result = fetch_faa_tfr(client, NOW)
    assert result.status == "ok" and result.fetched == 1
    provider, url, params, ttl = client.calls[0]
    assert provider == "faa_tfr" and url == TFR_ENDPOINT and ttl == 6 * 3600
    assert params["typeName"] == "TFR:V_TFR_LOC"
    assert result.data["kind"] == "context"


def test_nga_msi_connector_records_503_as_error():
    client = FakeClient(FakeResponse(503, text="<html>Service Unavailable</html>"))
    result = fetch_nga_msi(client, NOW)
    assert result.status == "error"
    assert "503" in result.message
    provider, url, _params, ttl = client.calls[0]
    assert provider == "nga_msi" and url == NGA_MSI_ENDPOINT and ttl == 6 * 3600
    rows = normalize_nga_msi_payload(
        {"warnings": [{"id": "MSI-1", "title": "Naval live fire warning", "lat": 26.5, "lon": 56.5, "area": "Gulf of Oman"}]},
        NOW,
    )
    assert rows[0]["domain"] == "notice"
    assert rows[0]["raw"]["notice_type"] in {"NAVAL_LIVE_FIRE", "MSI_MARITIME_WARNING"}


def test_nws_marine_proxy_uses_guard_and_records_us_only_limits(isolated_db):
    point = NWS_MARINE_PROXY_POINTS[0]
    payload = {
        "features": [
            {
                "id": "urn:oid:test-marine-1",
                "properties": {
                    "id": "urn:oid:test-marine-1",
                    "event": "Gale Warning",
                    "messageType": "Alert",
                    "status": "Actual",
                    "severity": "Severe",
                    "urgency": "Expected",
                    "certainty": "Likely",
                    "areaDesc": "Coastal waters off Vandenberg",
                    "headline": "Gale Warning issued for coastal waters",
                    "sent": "2026-12-30T11:30:00+00:00",
                    "expires": "2026-12-31T00:00:00+00:00",
                    "affectedZones": ["https://api.weather.gov/zones/forecast/PZZ673"],
                },
            },
            {
                "id": "non-marine",
                "properties": {
                    "id": "non-marine",
                    "event": "Flood Warning",
                    "areaDesc": "Inland county",
                    "expires": "2026-12-31T00:00:00+00:00",
                },
            },
            {
                "id": "expired",
                "properties": {
                    "id": "expired",
                    "event": "Small Craft Advisory",
                    "areaDesc": "Old zone",
                    "expires": "2026-12-29T00:00:00+00:00",
                },
            },
        ]
    }
    rows = normalize_nws_marine_payload(payload, point, NOW)
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "nws_marine" and row["domain"] == "notice"
    assert row["metric"] == "notice_active" and row["value"] == 1.0
    assert row["location_id"] == point["station_id"]
    assert row["lat"] == pytest.approx(point["lat"])
    assert row["lon"] == pytest.approx(point["lon"])
    assert row["raw"]["notice_type"] == "GALE_WARNING"
    assert row["raw"]["proxy_for"] == "nga_msi"
    assert row["raw"]["affected_zones"] == ["PZZ673"]
    assert row["raw"]["scheduled_warned"] is True
    assert "NGA MSI" in row["summary"]
    assert "US coastal waters" in row["summary"]

    client = FakeClient(
        [
            FakeResponse(200, payload),
            FakeResponse(200, {"features": []}),
            FakeResponse(200, {"features": []}),
        ]
    )
    result = fetch_nws_marine(client, NOW)
    assert result.status == "ok" and result.fetched == 1
    assert len(client.calls) == len(NWS_MARINE_PROXY_POINTS)
    provider, url, params, ttl = client.calls[0]
    assert provider == "nws_api" and url == NWS_MARINE_ENDPOINT and ttl == 1800
    assert params["status"] == "actual" and params["message_type"] == "alert"
    assert params["point"] == f"{point['lat']:.4f},{point['lon']:.4f}"
    assert all("User-Agent" in extra.get("headers", {}) for extra in client.kwargs)
    assert result.data["kind"] == "context"
    assert result.data["proxy_for"] == "nga_msi"
    logged = log_connector_context_observations("live", result, NOW)
    assert len(logged) == 1

    empty = fetch_nws_marine(
        FakeClient([FakeResponse(200, {"features": []})] * len(NWS_MARINE_PROXY_POINTS)),
        NOW,
    )
    assert empty.status == "empty"


def test_air_quality_and_lightning_connectors_normalize():
    payload = []
    for location in MONITORED_LOCATIONS:
        payload.append(
            {
                "hourly": {
                    "time": [to_iso(NOW - timedelta(hours=2)), to_iso(NOW - timedelta(hours=1)), to_iso(NOW)],
                    "pm2_5": [40.0, 46.0, 54.0] if location["id"] == "KVBX" else [14.0, 15.0, 16.0],
                    "pm10": [60.0, 60.0, 60.0],
                    "nitrogen_dioxide": [20.0, 22.0, 24.0],
                    "sulphur_dioxide": [7.0, 8.0, 9.0],
                    "carbon_monoxide": [150.0, 150.0, 150.0],
                }
            }
        )
    rows = normalize_air_quality_payload(payload, NOW)
    assert len(rows) == len(MONITORED_LOCATIONS) * 3
    kvbx_pm = next(
        row for row in rows if row["location_id"] == "KVBX" and row["metric"] == "pm2_5"
    )
    assert kvbx_pm["value"] == 54.0
    assert kvbx_pm["raw"]["persistent_high"] is True
    client = FakeClient(FakeResponse(200, payload))
    result = fetch_open_meteo_air(client, NOW)
    assert result.status == "ok" and len(result.data["observations"]) == len(MONITORED_LOCATIONS) * 3
    provider, url, params, ttl = client.calls[0]
    assert provider == "open_meteo_air" and url == AIR_ENDPOINT and ttl == 1800
    assert params["timezone"] == "UTC" and "," in params["latitude"]

    lightning_payload = []
    for location in MONITORED_LOCATIONS:
        active = location["id"] == "KAMX"
        lightning_payload.append(
            {
                "hourly": {
                    "time": [to_iso(NOW - timedelta(hours=1)), to_iso(NOW)],
                    "lightning_potential": [0.0, 4.5] if active else [0.0, 0.0],
                }
            }
        )
    lrows = normalize_lightning_payload(lightning_payload, NOW)
    assert len(lrows) == len(MONITORED_LOCATIONS)
    by_loc = {row["location_id"]: row for row in lrows}
    assert by_loc["KAMX"]["raw"]["active"] is True and by_loc["KAMX"]["value"] == 4.5
    assert by_loc["KVBX"]["raw"]["active"] is False
    client = FakeClient(FakeResponse(200, lightning_payload))
    lresult = fetch_open_meteo_lightning(client, NOW)
    assert lresult.status == "ok"
    provider, url, _params, ttl = client.calls[0]
    assert provider == "open_meteo_lightning" and url == LIGHTNING_ENDPOINT and ttl == 1800


def test_celestrak_connector_uses_six_hour_cache_and_builds_passes():
    gp = {
        "OBJECT_NAME": "TERRA",
        "NORAD_CAT_ID": 25994,
        "EPOCH": to_iso(NOW),
        "MEAN_MOTION": 15.2,
        "ECCENTRICITY": 0.0002,
        "INCLINATION": 98.2,
        "RA_OF_ASC_NODE": 45.0,
        "ARG_OF_PERICENTER": 90.0,
        "MEAN_ANOMALY": 10.0,
    }
    assert elevation_deg(gp, KVBX["lat"], KVBX["lon"], NOW) is not None
    passes = passes_for_location(gp, KVBX["lat"], KVBX["lon"], NOW)
    assert isinstance(passes, list)
    for item in passes:
        assert {"start", "end", "max_elevation_deg"} <= set(item)
    rows = normalize_celestrak_gp(gp, NOW)
    assert len(rows) == len(MONITORED_LOCATIONS)
    row = next(item for item in rows if item["location_id"] == "KVBX")
    assert row["source"] == "celestrak" and row["domain"] == "space"
    assert "overhead_now" in row["raw"] and "passes" in row["raw"]
    client = FakeClient(FakeResponse(200, [gp]))
    result = fetch_celestrak_passes(client, NOW)
    assert result.status == "ok"
    assert all(call[0] == "celestrak_gp" and call[3] == 6 * 3600 for call in client.calls)
    assert len(client.calls) == len(SATELLITES)
    assert all(call[1] == CELESTRAK_ENDPOINT for call in client.calls)


def test_goes_xray_connector_uses_guard_and_logs_rf_context(isolated_db):
    payload = [
        {"time_tag": "2026-12-30T11:50:00Z", "satellite": 18, "flux": 2.0e-7, "observed_flux": 2.5e-7, "electron_correction": 5e-8, "electron_contaminaton": False, "energy": "0.1-0.8nm"},
        {"time_tag": "2026-12-30T11:55:00Z", "satellite": 18, "flux": 6.5e-6, "observed_flux": 7.0e-6, "electron_correction": 5e-7, "electron_contaminaton": True, "energy": "0.1-0.8nm"},
        {"time_tag": "2026-12-30T11:55:00Z", "satellite": 18, "flux": 3.0e-7, "observed_flux": 3.2e-7, "electron_correction": 2e-8, "electron_contaminaton": False, "energy": "0.05-0.4nm"},
        {"time_tag": "2026-12-20T00:00:00Z", "satellite": 18, "flux": 1.0e-9, "energy": "0.05-0.4nm"},
        {"time_tag": "2026-12-30T11:55:00Z", "satellite": 18, "flux": 1.0, "energy": "other"},
    ]
    assert xray_class(6.5e-6) == "C" and xray_class(2.0e-4) == "X"
    rows = normalize_goes_xray(payload, NOW)
    assert len(rows) == 2
    by_metric = {row["metric"]: row for row in rows}
    assert by_metric["xray_flux_long"]["value"] == 6.5e-6
    assert by_metric["xray_flux_long"]["domain"] == "rf"
    assert by_metric["xray_flux_long"]["location_id"] == "GLOBAL"
    assert by_metric["xray_flux_long"]["raw"]["flare_class"] == "C"
    assert by_metric["xray_flux_short"]["value"] == 3.0e-7

    class FakeGoesClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(payload=payload)

    client = FakeGoesClient()
    result = fetch_noaa_goes(client, NOW)
    assert result.status == "ok" and len(result.data["observations"]) == 2
    assert client.calls[0][0] == "noaa_goes" and client.calls[0][1] == GOES_XRAY_URL
    assert client.calls[0][3] == 1800
    logged = log_connector_context_observations("live", result, NOW)
    assert len(logged) == 2
    saved = list_context_observations("live", since_hours=24, now=NOW)
    assert len(saved) == 2
    assert all(row["source"] == "noaa_goes" and row["domain"] == "rf" for row in saved)


def test_drap_hf_absorption_connector_uses_guard_and_logs_rf_context(isolated_db):
    lons = [-178 + 4 * i for i in range(90)]
    lon_line = " ".join(str(lon) for lon in lons)
    aoi_lat_index = lons.index(58)
    zero_row = " ".join("0.0" for _ in lons)
    aoi_values = ["0.0"] * len(lons)
    aoi_values[aoi_lat_index] = "7.5"
    lines = [
        "# DRAP Tabular Values",
        "# Product Valid At : 2026-12-30 11:30 UTC",
        "# Estimated Recovery Time : No Estimate",
        "#  X-RAY Message : M1 flare in progress",
        "#  X-RAY Warning : ",
        "#  Proton Message : Normal Proton Background",
        "#  Proton Warning : ",
        "# Frequency (MHz) as a function of Latitude and Longitude",
        "#",
        f" {lon_line}",
        "-" * 60,
        f" 31 | {zero_row}",
        f" 27 | {' '.join(aoi_values)}",
        f"-89 | {' '.join(['0.0'] * 10 + ['12.0'] + ['0.0'] * 79)}",
    ]
    text = "\n".join(lines)
    rows = normalize_drap_text(text, NOW)
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "noaa_drap" and row["domain"] == "rf"
    assert row["metric"] == "drap_1db_freq_mhz"
    assert row["value"] == 7.5
    assert row["location_id"] == "AOI_HORMUZ"
    assert row["raw"]["source_role"] == "model_prediction"
    assert row["raw"]["xray_message"] == "M1 flare in progress"
    assert row["raw"]["global_max_freq_mhz"] == 12.0
    assert row["raw"]["cells_at_or_above_5mhz"] == 2
    stale = normalize_drap_text(text.replace("11:30", "01:30"), NOW)
    assert stale == []

    class FakeDrapClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(200, text=text)

    client = FakeDrapClient()
    result = fetch_noaa_drap(client, NOW)
    assert result.status == "ok" and len(result.data["observations"]) == 1
    assert client.calls[0][0] == "noaa_drap" and client.calls[0][1] == DRAP_URL
    assert client.calls[0][3] == 1800
    logged = log_connector_context_observations("live", result, NOW)
    assert len(logged) == 1
    saved = list_context_observations("live", since_hours=24, now=NOW)
    assert all(item["source"] == "noaa_drap" and item["domain"] == "rf" for item in saved)
    # D-RAP is model RF context, not a Part 9 trigger metric.
    assert evaluate_anomaly(rows[0], history=[], now=NOW) is None



def test_ooni_blocking_ratio_connector_uses_guard_and_logs_connectivity(isolated_db):
    payloads = {
        "IR": {"result": [
            {"measurement_start_day": "2026-12-29T00:00:00Z", "measurement_count": 100, "anomaly_count": 30, "confirmed_count": 10, "failure_count": 5, "ok_count": 55},
            {"measurement_start_day": "2026-12-29T06:00:00Z", "measurement_count": 100, "anomaly_count": 20, "confirmed_count": 10, "failure_count": 5, "ok_count": 65},
            {"measurement_start_day": "2026-12-30T00:00:00Z", "measurement_count": 500, "anomaly_count": 0, "confirmed_count": 0, "failure_count": 0, "ok_count": 500},
            {"measurement_start_day": "2026-12-28T00:00:00Z", "measurement_count": 5, "anomaly_count": 5, "confirmed_count": 0, "failure_count": 0, "ok_count": 0},
        ]},
        "AE": {"result": []},
    }
    rows = normalize_ooni_aggregation(payloads, NOW)
    assert len(rows) == 1
    row = rows[0]
    assert row["source"] == "ooni" and row["domain"] == "connectivity"
    assert row["metric"] == "ooni_blocking_ratio"
    assert row["raw"]["day"] == "2026-12-29"
    assert row["value"] == 0.35
    assert row["raw"]["measurement_count"] == 200
    assert row["location_id"] == "IR"
    assert evaluate_anomaly(row, history=[], now=NOW) is None

    class FakeOoniClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(200, payload=payloads[params["probe_cc"]])

    client = FakeOoniClient()
    result = fetch_ooni(client, NOW)
    assert result.status == "ok" and len(result.data["observations"]) == 1
    assert len(client.calls) == 3
    assert all(call[0] == "ooni" and call[3] == 1800 for call in client.calls)
    assert {call[2]["probe_cc"] for call in client.calls} == {"IR", "AE", "OM"}
    logged = log_connector_context_observations("live", result, NOW)
    assert len(logged) == 1
    saved = list_context_observations("live", since_hours=24, now=NOW)
    assert all(item["source"] == "ooni" and item["domain"] == "connectivity" for item in saved)


def test_ioda_empty_response_logs_availability_context_and_part9_observations(isolated_db):
    payloads = {
        "IRN": {"data": []},
        "ARE": {"data": []},
        "OMN": {"data": []},
    }
    events = normalize_ioda_payload(payloads, NOW)
    rows = build_ioda_context_observations(events, list(payloads), NOW)
    assert len(rows) == 3
    assert all(row["value"] == 1.0 for row in rows)
    assert all(row["metric"] == "ioda_availability_index" for row in rows)

    class IodaClient:
        def __init__(self):
            self.codes = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            assert provider == "ioda"
            self.codes.append(params["entityCode"])
            return FakeResponse(200, {"data": []})

    ioda_client = IodaClient()
    result = fetch_ioda(ioda_client, NOW)
    assert result.status == "empty"
    assert ioda_client.codes == ["IRN", "ARE", "OMN", "UKR", "RUS"]
    assert len(result.data["observations"]) == 5
    assert len(log_connector_context_observations("live", result, NOW)) == 5
    saved = list_context_observations("live", since_hours=24, now=NOW)
    assert len(saved) == 5 and all(row["source"] == "ioda" for row in saved)
    by_loc = {row["location_id"]: row for row in result.data["observations"]}
    assert by_loc["UKR"]["lat"] == 50.45 and by_loc["UKR"]["lon"] == 30.52
    assert by_loc["UKR"]["raw"]["region_id"] == "black_sea"
    assert by_loc["RUS"]["location_name"] == "Russia"
    assert "region_id" not in by_loc["IRN"]["raw"]


def test_rolling_baseline_and_static_fallback():
    history = air_history(KVBX)
    baseline = rolling_baseline(history, now=NOW, metric="pm2_5", location_id="KVBX")
    assert baseline["baseline_mode"] == "rolling"
    assert baseline["baseline_days"] >= 14
    assert baseline["baseline_std"] > 0
    trigger = air_trigger(KVBX)
    result = evaluate_anomaly(trigger, history=history, now=NOW)
    assert result["flagged"] is True
    assert result["baseline_mode"] == "rolling"
    assert result["z_score"] > 2.5

    # Current anomaly must not dilute its own baseline.
    with_current = history + [trigger]
    baseline_again = rolling_baseline(with_current, now=NOW, metric="pm2_5", location_id="KVBX")
    assert baseline_again["baseline_mean"] == pytest.approx(baseline["baseline_mean"])
    assert baseline_again["baseline_samples"] == baseline["baseline_samples"]

    # Short history falls back to the static threshold.
    result_static = evaluate_anomaly(trigger, history=history[:4], now=NOW)
    assert result_static["flagged"] is True
    assert result_static["baseline_mode"] == "static"
    assert result_static["z_score"] is None
    assert result_static["static_threshold"] == STATIC_THRESHOLDS["pm2_5"]["static_threshold"]

    # Persistence is required for air-quality spikes.
    not_persistent = air_trigger(KVBX, persistent=False, recent=[20.0, 24.0, 54.0])
    result_hold = evaluate_anomaly(not_persistent, history=history, now=NOW)
    assert result_hold["flagged"] is False
    assert "Not persistent" in result_hold["reason"]


def test_lightning_and_notice_filters_suppress_and_tag_scheduled_warned():
    lightning = ctx_obs(
        "lightning:kamx",
        location=KAMX,
        domain="lightning",
        metric="lightning_potential",
        value=4.5,
        source="lightning_potential",
        raw={"active": True, "model_proxy": True},
    )
    assert active_lightning(KAMX["lat"], KAMX["lon"], NOW, [lightning])
    far = active_lightning(KAMX["lat"] + 2.0, KAMX["lon"], NOW, [lightning])
    assert far == []
    old = active_lightning(KAMX["lat"], KAMX["lon"], NOW + timedelta(minutes=31), [lightning])
    assert old == []

    notice = ctx_obs(
        "notice:kesx",
        location=KESX,
        domain="notice",
        metric="notice_active",
        value=1.0,
        source="faa_tfr",
        raw={"notice_type": "GPS_TESTING", "scheduled_warned": True},
    )
    assert covering_notices(KESX["lat"], KESX["lon"], NOW, [notice])
    assert covering_notices(KVBX["lat"], KVBX["lon"], NOW, [notice]) == []

    kamx_history = air_history(KAMX)
    kamx_trigger = air_trigger(KAMX, 49.0)
    result = evaluate_context([kamx_trigger, lightning] + kamx_history, signals=[], now=NOW)
    alert = result["alerts"][0]
    assert "lightning" in alert["suppressed_by"]
    assert alert["status"] == "suppressed"

    kesx_history = air_history(KESX, metric="nitrogen_dioxide", base=24.0, spread=2.6)
    kesx_trigger = air_trigger(KESX, 96.0, metric="nitrogen_dioxide")
    result = evaluate_context([kesx_trigger, notice] + kesx_history, signals=[], now=NOW)
    alert = result["alerts"][0]
    assert "active_notice" in alert["suppressed_by"]
    assert alert["notice_status"] == "scheduled_warned"
    assert alert["status"] == "suppressed"


def test_promotion_needs_two_domains_and_outputs_tuple_with_coverage():
    history = air_history(KVBX)
    trigger = air_trigger(KVBX)
    single = evaluate_context([trigger] + history, signals=[], now=NOW)
    alert = single["alerts"][0]
    assert alert["status"] == "suppressed"
    assert "insufficient_domains" in alert["suppressed_by"]
    assert alert["coverage_status"] == "unknown"

    pass_row = ctx_obs(
        "space:terra:kvbx",
        location=KVBX,
        domain="space",
        metric="satellite_pass",
        value=1.0,
        source="celestrak",
        raw={
            "satellite_id": "terra", "object_name": "TERRA", "instrument": "MODIS",
            "overhead_now": True, "next_pass": {"start": to_iso(NOW), "end": to_iso(NOW + timedelta(minutes=8)), "max_elevation_deg": 60},
        },
    )
    coverage = coverage_for("KVBX", NOW, [pass_row])
    assert coverage["status"] == "satellite_overhead"
    assert coverage_for("KVBX", NOW, [])["status"] == "unknown"

    signals = physical_signals(
        [
            {
                "id": "thermal-kvbx", "source": "firms_viirs", "category": "thermal",
                "title": "Thermal anomaly", "lat": KVBX["lat"] + 0.04, "lon": KVBX["lon"] + 0.04,
                "observed_at": to_iso(NOW), "raw": {"max_frp_mw": 15.0},
            }
        ],
        now=NOW,
    )
    aligned = aligned_signals(KVBX["lat"], KVBX["lon"], NOW, signals)
    assert aligned and aligned[0]["domain"] == "thermal"
    promoted = evaluate_context([trigger, pass_row] + history, signals=signals, now=NOW)
    alert = promoted["alerts"][0]
    assert alert["status"] == "promoted"
    assert alert["suppressed_by"] == []
    assert alert["notice_status"] == "unannounced"
    assert alert["coverage_status"] == "satellite_overhead"
    assert set(alert["domains"]) == {"air_quality", "thermal"}
    assert set(alert["trigger_sources"]) == {"firms_viirs", "open_meteo_air"}
    assert alert["confidence_score"] >= 72
    assert all(field in alert for field in ALERT_OUTPUT_FIELDS)
    assert all(check["pass"] for check in alert["disconfirmation_check"])


def test_part9_demo_api_live_api_and_db_helpers(isolated_db):
    demo_rows = build_demo_context_observations(NOW)
    assert len(demo_rows) > 700
    assert all(row["synthetic"] is True for row in demo_rows)
    with TestClient(app) as client:
        assert client.get("/api/health").json()["version"] == "0.9.0"
        demo = client.get("/api/part9?mode=demo")
        assert demo.status_code == 200
        data = demo.json()
        assert data["version_tag"] == "v0.9"
        assert data["synthetic"] is True
        assert data["summary"]["free_only"] is True
        assert data["summary"]["paid_api_count"] == 0
        assert data["summary"]["wired_sources"] == 11
        assert data["summary"]["stub_sources"] == 4
        assert data["summary"]["promoted_alerts"] == 1
        assert data["summary"]["suppressed_alerts"] == 2
        assert data["summary"]["lightning_suppressed"] == 1
        assert data["summary"]["notice_suppressed"] == 1
        promoted = data["alerts"][0]
        assert promoted["location_id"] == "KVBX"
        assert promoted["coverage_status"] == "satellite_overhead"
        assert promoted["notice_status"] == "unannounced"
        assert set(promoted["domains"]) == {"air_quality", "radar"}
        suppressed = {row["location_id"]: row for row in data["suppressed"]}
        assert set(suppressed) == {"KAMX", "KESX"}
        assert "lightning" in suppressed["KAMX"]["suppressed_by"]
        assert "active_notice" in suppressed["KESX"]["suppressed_by"]
        assert suppressed["KESX"]["notice_status"] == "scheduled_warned"
        assert len(list_context_alerts("demo")) == 3
        locations = {row["id"]: row for row in data["locations"]}
        assert locations["KVBX"]["latest_alert_status"] == "promoted"
        assert locations["KVBX"]["lightning_active"] is False
        assert locations["KAMX"]["lightning_active"] is True
        assert data["baselines"] and all("z_score" in row for row in data["baselines"])
        assert data["schema"] == PART9_SCHEMA
        assert any("synthetic" in gap.lower() for gap in data["gaps"])
        assert any("503" in gap for gap in data["gaps"])
        assert any("Open-Meteo" in gap for gap in data["gaps"])

        live = client.get("/api/part9?mode=live")
        assert live.status_code == 200
        live_data = live.json()
        assert live_data["mode"] == "live" and live_data["synthetic"] is False
        assert live_data["summary"]["promoted_alerts"] == 0
        assert live_data["alerts"] == []
        assert any("14 distinct days" in gap for gap in live_data["gaps"])

    # Dataset separation and delete cleanup.
    assert list_context_observations("live") == []
    delete_dataset("demo")
    assert list_context_alerts("demo") == []
    assert list_context_observations("demo") == []


def test_part9_analysis_persists_and_marks_demo_seed_synthetic(isolated_db):
    seed_demo_if_needed(now=NOW, force=True)
    seed_part8_demo_if_needed(NOW, force=True)
    rows = build_demo_context_observations(NOW)
    upsert_context_observations("demo", rows, NOW)
    expected_demo_rows = (3 + 1 + len(SATELLITES)) * len(MONITORED_LOCATIONS) + 4
    assert len(list_context_observations("demo", since_hours=24, now=NOW)) == expected_demo_rows
    result = run_part9_analysis("demo", now=NOW)
    assert len(result["promoted_alerts"]) == 1
    assert len(list_context_alerts("demo")) == 3
    saved = list_context_alerts("demo")
    assert all(row["synthetic"] is True for row in saved)
    assert all({"timestamp", "lat", "lon", "trigger_sources", "suppressed_by", "coverage_status", "confidence_score"} <= set(row) for row in saved)


def test_airnow_public_hourly_file_connector_parses_ground_monitors():
    observed_at = datetime(2026, 12, 30, 0, 0, tzinfo=UTC)
    text = "\n".join(
        [
            "12/30/26|00:00|840060831009|Santa Maria|-8|PM2.5|UG/M3|3.0|Santa Barbara County APCD",
            "12/30/26|00:00|840060794002|NRP|-8|NO2|PPB|12.5|San Luis Obispo APCD",
            "12/30/26|00:00|510360002|SHIRLEY PLANTATION|-5|PM2.5|UG/M3|4.9|Virginia DEQ",
            "12/30/26|00:00|510360002|SHIRLEY PLANTATION|-5|NO2|PPB|4.2|Virginia DEQ",
            "12/30/26|00:00|510360002|SHIRLEY PLANTATION|-5|SO2|PPB|1.0|Virginia DEQ",
            "12/30/26|00:00|840320031019|Jean|-8|PM2.5|UG/M3|1.2|Nevada DEP",
            "12/30/26|00:00|840320031501|RT|-8|NO2|PPB|6.0|Clark County DAQEM",
            "12/30/26|00:00|060370113|West Los Angeles - V|-8|NO2|PPB|5.4|South Coast AQMD",
        ]
    )
    rows = normalize_airnow_hourly(text, observed_at)
    assert len(rows) == 7
    assert all(row["source"] == "airnow" and row["domain"] == "air_quality" for row in rows)
    by_key = {(row["location_id"], row["metric"]): row for row in rows}
    assert by_key[("KVBX", "pm2_5")]["value"] == 3.0
    assert by_key[("KVBX", "nitrogen_dioxide")]["value"] == pytest.approx(23.5, abs=0.01)
    assert by_key[("KAKQ", "pm2_5")]["value"] == 4.9
    assert by_key[("KAKQ", "nitrogen_dioxide")]["value"] == pytest.approx(7.9, abs=0.02)
    assert by_key[("KAKQ", "sulphur_dioxide")]["value"] == pytest.approx(2.62, abs=0.02)
    assert by_key[("KESX", "pm2_5")]["value"] == 1.2
    assert by_key[("KESX", "nitrogen_dioxide")]["value"] == pytest.approx(11.28, abs=0.02)
    assert by_key[("KAKQ", "pm2_5")]["raw"]["aqsid"] == "510360002"
    assert by_key[("KAKQ", "pm2_5")]["raw"]["distance_km"] > 40

    client = FakeClient([FakeResponse(404, text="NoSuchKey"), FakeResponse(200, text=text)])
    result = fetch_airnow(client, NOW)
    assert result.status == "ok"
    assert result.fetched == 7
    assert len(client.calls) == 2
    assert all(call[0] == "airnow" and call[3] == 1800 for call in client.calls)
    assert client.calls[0][1] == airnow_hourly_url(NOW - timedelta(hours=2))
    assert AIRNOW_BASE in client.calls[0][1]
    assert result.data["kind"] == "context"


def test_airnow_spike_uses_persistent_history():
    previous = [
        ctx_obs(
            "airnow:prev:2", location=KVBX, domain="air_quality", metric="pm2_5",
            value=90.0, source="airnow", when=NOW - timedelta(hours=2), raw={},
        ),
        ctx_obs(
            "airnow:prev:1", location=KVBX, domain="air_quality", metric="pm2_5",
            value=92.0, source="airnow", when=NOW - timedelta(hours=1), raw={},
        ),
    ]
    trigger = ctx_obs(
        "airnow:now", location=KVBX, domain="air_quality", metric="pm2_5",
        value=96.0, source="airnow", when=NOW, raw={},
    )
    evaluated = evaluate_anomaly(trigger, history=previous, now=NOW)
    assert evaluated["flagged"] is True
    assert evaluated["baseline_mode"] == "static"
    assert evaluated["raw"]["persistence_from_history"] is True
    assert evaluated["raw"]["recent_values"] == [90.0, 92.0, 96.0]

    low_history = [
        {**previous[0], "observation_id": "airnow:low:2", "value": 20.0},
        {**previous[1], "observation_id": "airnow:low:1", "value": 24.0},
    ]
    held = evaluate_anomaly(trigger, history=low_history, now=NOW)
    assert held["flagged"] is False
    assert "Not persistent" in held["reason"]
