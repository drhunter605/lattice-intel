"""EPA AirNow public hourly-file connector (keyless; Part 9 ground sensors).

The AirNow API needs a free key, but AirNow also publishes hourly pipe-delimited
files at files.airnowtech.org without auth. This connector polls the latest
complete UTC hour file and keeps only the fixed target monitors near KVBX,
KAKQ, and KESX. The same file is cached by the Part 6 guard.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import haversine_km, to_iso, utcnow
from ..part9_config import AIRNOW_TARGETS, LOCATION_BY_ID
from .base import ConnectorResult

UTC = timezone.utc
AIRNOW_BASE = "https://files.airnowtech.org/airnow"
AIRNOW_URL = "https://www.airnow.gov/"
AIRNOW_CACHE_SECONDS = 1800
AIRNOW_METRIC_MAP = {
    "PM2.5": "pm2_5",
    "NO2": "nitrogen_dioxide",
    "SO2": "sulphur_dioxide",
}
# Convert ppb to ug/m3 at 25 C for the Part 9 metrics that use ug/m3.
AIRNOW_UNIT_FACTORS = {
    "pm2_5": {"UG/M3": 1.0},
    "nitrogen_dioxide": {"PPB": 1.88, "UG/M3": 1.0},
    "sulphur_dioxide": {"PPB": 2.62, "UG/M3": 1.0},
}
AIRNOW_UNIT = "ug/m3"


def airnow_hourly_url(hour: datetime) -> str:
    return f"{AIRNOW_BASE}/{hour:%Y}/{hour:%Y%m%d}/HourlyData_{hour:%Y%m%d%H}.dat"


def normalize_airnow_hourly(
    text: str,
    observed_at: datetime,
    targets: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Parse an AirNow HourlyData .dat file into Part 9 observations."""
    targets = targets or AIRNOW_TARGETS
    by_aqsid: dict[str, list[dict[str, Any]]] = {}
    for target in targets:
        by_aqsid.setdefault(str(target["aqsid"]), []).append(target)
    found: dict[tuple[str, str, str], dict[str, Any]] = {}
    for line in text.splitlines():
        parts = line.rstrip("\r\n").split("|")
        if len(parts) < 9:
            continue
        aqsid_raw = parts[2].strip()
        base_aqsid = aqsid_raw[-9:]
        matches = by_aqsid.get(base_aqsid)
        if not matches:
            continue
        parameter = parts[5].strip().upper()
        metric = AIRNOW_METRIC_MAP.get(parameter)
        if metric is None:
            continue
        unit = parts[6].strip().upper()
        factor = AIRNOW_UNIT_FACTORS.get(metric, {}).get(unit)
        if factor is None:
            continue
        try:
            original_value = float(parts[7])
        except (TypeError, ValueError):
            continue
        value = max(0.0, original_value * factor)
        for target in matches:
            if parameter not in target.get("parameters", ()):
                continue
            location_id = str(target["location_id"])
            location = LOCATION_BY_ID.get(location_id, {})
            monitor_lat = float(target["lat"])
            monitor_lon = float(target["lon"])
            location_lat = float(location.get("lat", monitor_lat))
            location_lon = float(location.get("lon", monitor_lon))
            distance_km = haversine_km(location_lat, location_lon, monitor_lat, monitor_lon)
            key = (location_id, str(target["aqsid"]), metric)
            found[key] = {
                "observation_id": (
                    f"part9:airnow:{location_id}:{target['aqsid']}:{metric}:"
                    f"{observed_at:%Y%m%dT%H}"
                ),
                "kind": "air_quality",
                "source": "airnow",
                "domain": "air_quality",
                "metric": metric,
                "value": round(value, 2),
                "unit": AIRNOW_UNIT,
                "lat": monitor_lat,
                "lon": monitor_lon,
                "location_id": location_id,
                "location_name": str(location.get("name") or location_id),
                "observed_at": to_iso(observed_at),
                "title": (
                    f"AirNow ground monitor {metric.replace('_', '.')} "
                    f"{value:.1f} {AIRNOW_UNIT} near {location.get('name') or location_id}"
                ),
                "summary": (
                    f"EPA AirNow ground monitor {target['site_name']} ({target['aqsid']}) "
                    f"near {location.get('name') or location_id}: {parameter} "
                    f"{original_value} {unit} = {value:.2f} {AIRNOW_UNIT}. "
                    f"Monitor is {distance_km:.1f} km from the monitored point. "
                    "Ground sensor proxy; a reading is a lead, not confirmation of a release."
                ),
                "raw": {
                    "location_id": location_id,
                    "aqsid": str(target["aqsid"]),
                    "aqsid_hourly": aqsid_raw,
                    "site_name": str(target["site_name"]),
                    "site_hourly_name": parts[3].strip(),
                    "agency": parts[8].strip(),
                    "parameter": parameter,
                    "original_value": original_value,
                    "original_unit": unit,
                    "factor_to_ug_m3": factor,
                    "value_ug_m3": round(value, 2),
                    "monitor_lat": monitor_lat,
                    "monitor_lon": monitor_lon,
                    "distance_km": round(distance_km, 1),
                    "file_hour": to_iso(observed_at),
                    "file_row_time": f"{parts[0].strip()} {parts[1].strip()}",
                    "file_gmt_offset": parts[4].strip(),
                    "source_url": AIRNOW_URL,
                    "synthetic": False,
                },
                "synthetic": False,
            }
    return sorted(found.values(), key=lambda row: (row["location_id"], row["metric"], row["raw"]["aqsid"]))


def fetch_airnow(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    # AirNow posts an hourly file about 50 minutes after the hour. Use the
    # hour before last, then step back once if that file is missing or short.
    latest_complete = (now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=2))
    candidates = [latest_complete, latest_complete - timedelta(hours=1)]
    errors: list[str] = []
    for hour in candidates:
        url = airnow_hourly_url(hour)
        try:
            response = client.fetch_with_guard("airnow", url, {}, AIRNOW_CACHE_SECONDS)
        except httpx.HTTPError as exc:
            return ConnectorResult(
                status="error",
                message=f"AirNow request failed: {type(exc).__name__}: {exc}",
            )
        if response.status_code == 404:
            errors.append(f"{hour:%Y%m%d%H}: HTTP 404")
            continue
        if response.status_code >= 400:
            errors.append(f"{hour:%Y%m%d%H}: HTTP {response.status_code}")
            continue
        observations = normalize_airnow_hourly(response.text, hour)
        if observations:
            points = len({row["location_id"] for row in observations})
            return ConnectorResult(
                status="ok",
                message=(
                    f"{len(observations)} AirNow ground reading(s) across {points} monitored "
                    f"point(s) from the {hour:%Y-%m-%d %H} UTC public file."
                ),
                fetched=len(observations),
                data={"kind": "context", "observations": observations},
            )
        errors.append(f"{hour:%Y%m%d%H}: no target monitor rows")
    return ConnectorResult(
        status="empty",
        message="AirNow returned no target monitor rows for recent hour files: " + "; ".join(errors),
    )
