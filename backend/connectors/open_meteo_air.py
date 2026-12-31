"""Open-Meteo air-quality connector (keyless; Part 9 industrial proxy).

OpenAQ and EPA AirNow need free API keys that are not configured, so this
connector uses the keyless Open-Meteo air-quality API as the live air-quality
proxy. One multi-location request covers two PIR port/refinery points, the
AOI center, and the four radar stations.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part9_config import MONITORED_LOCATIONS, STATIC_THRESHOLDS
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
AIR_ENDPOINT = "https://air-quality-api.open-meteo.com/v1/air-quality"
AIR_URL = "https://open-meteo.com/en/docs/air-quality-api"
AIR_VARIABLES = "pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide"
AIR_METRICS = ("pm2_5", "nitrogen_dioxide", "sulphur_dioxide")


def _parse_hour(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def normalize_air_quality_payload(
    payload: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    rows = payload if isinstance(payload, list) else [payload]
    observations: list[dict[str, Any]] = []
    for index, location in enumerate(MONITORED_LOCATIONS):
        if index >= len(rows) or not isinstance(rows[index], dict):
            continue
        hourly = rows[index].get("hourly") if isinstance(rows[index].get("hourly"), dict) else {}
        times = [_parse_hour(item) for item in hourly.get("time") or []]
        if not times:
            continue
        valid_indices = [i for i, dt in enumerate(times) if dt is not None and dt <= now + timedelta(hours=1)]
        hour_index = valid_indices[-1] if valid_indices else len(times) - 1
        hour = times[hour_index]
        if hour is None:
            continue
        values_now = {
            metric: (
                float(hourly[metric][hour_index])
                if isinstance(hourly.get(metric), list)
                and hour_index < len(hourly[metric])
                and isinstance(hourly[metric][hour_index], (int, float))
                else None
            )
            for metric in AIR_METRICS
        }
        for metric in AIR_METRICS:
            value = values_now.get(metric)
            if value is None:
                continue
            series = hourly.get(metric) or []
            recent = [
                float(v)
                for v in series[max(0, hour_index - 3): hour_index + 1]
                if isinstance(v, (int, float))
            ]
            threshold = float(STATIC_THRESHOLDS[metric]["static_threshold"])
            persistent_high = len(recent) >= 3 and all(v >= threshold * 0.8 for v in recent[-3:])
            observed_at = now if abs((now - hour).total_seconds()) <= 90 * 60 else hour
            loc_id = str(location["id"])
            unit = "ug/m3"
            observations.append(
                {
                    "observation_id": f"part9:air:{loc_id}:{metric}:{hour.strftime('%Y%m%dT%H')}",
                    "kind": "air_quality",
                    "source": "open_meteo_air",
                    "domain": "air_quality",
                    "metric": metric,
                    "value": round(value, 2),
                    "unit": unit,
                    "lat": float(location["lat"]),
                    "lon": float(location["lon"]),
                    "location_id": loc_id,
                    "location_name": str(location["name"]),
                    "observed_at": to_iso(observed_at),
                    "title": (
                        f"Air quality {metric.replace('_', '.')} {value:.1f} {unit} — {location['name']}"
                    ),
                    "summary": (
                        f"Open-Meteo air-quality proxy at {location['name']}: "
                        f"{metric.replace('_', '.')} {value:.1f} {unit} for hour {to_iso(hour)} "
                        f"(PM2.5 {values_now.get('pm2_5')}, NO2 {values_now.get('nitrogen_dioxide')}, "
                        f"SO2 {values_now.get('sulphur_dioxide')}). Model/station-assimilated proxy, "
                        "not a local regulatory sensor. Persistent spikes or drops are leads only."
                    ),
                    "raw": {
                        "location_id": loc_id,
                        "kind": str(location.get("kind")),
                        "purpose": str(location.get("purpose")),
                        "hour": to_iso(hour),
                        "metric": metric,
                        "value": round(value, 2),
                        "unit": unit,
                        "values": values_now,
                        "recent_values": recent,
                        "persistent_high": persistent_high,
                        "source_url": AIR_URL,
                        "note": "Open-Meteo keyless air-quality proxy; not a local sensor.",
                        "synthetic": False,
                    },
                    "synthetic": False,
                }
            )
    return observations


def fetch_open_meteo_air(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {
        "latitude": ",".join(f"{float(loc['lat']):.4f}" for loc in MONITORED_LOCATIONS),
        "longitude": ",".join(f"{float(loc['lon']):.4f}" for loc in MONITORED_LOCATIONS),
        "hourly": AIR_VARIABLES,
        "past_days": 2,
        "forecast_days": 1,
        "timezone": "UTC",
    }
    try:
        response = client.fetch_with_guard("open_meteo_air", AIR_ENDPOINT, params, 1800)
    except httpx.HTTPError as exc:
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo air quality request failed: {type(exc).__name__}: {exc}",
        )
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(
                status="error", message=f"Open-Meteo air quality {pause}."
            )
        detail = " ".join(response.text.split())[:160]
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo air quality returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="Open-Meteo air quality returned a non-JSON body.")
    observations = normalize_air_quality_payload(payload, now)
    if not observations:
        return ConnectorResult(status="empty", message="Open-Meteo air quality returned no usable readings.")
    points = len({row["location_id"] for row in observations})
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(observations)} air-quality reading(s) across {points} monitored point(s) "
            "from keyless Open-Meteo data."
        ),
        fetched=len(observations),
        data={"kind": "context", "observations": observations},
    )
