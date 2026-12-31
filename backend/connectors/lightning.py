"""Open-Meteo lightning-potential connector (keyless Part 9 lightning proxy).

NOAA GOES GLM raw NetCDF files need a NetCDF reader and heavy bandwidth, and
Blitzortung's terms prohibit automatic download. This connector therefore uses
the keyless Open-Meteo hourly lightning_potential field as a lightning-activity
proxy for the 50 km / 30 min false-positive filter. It is model output, not an
observed flash sensor.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part9_config import MONITORED_LOCATIONS
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
LIGHTNING_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
LIGHTNING_URL = "https://open-meteo.com/en/docs"


def _parse_hour(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def normalize_lightning_payload(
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
        values = hourly.get("lightning_potential")
        if not times or not isinstance(values, list):
            continue
        valid = [i for i, dt in enumerate(times) if dt is not None and dt <= now + timedelta(hours=1)]
        hour_index = valid[-1] if valid else len(times) - 1
        window = [
            float(v)
            for v in values[max(0, hour_index - 1): hour_index + 1]
            if isinstance(v, (int, float)) and v > 0
        ]
        value = max(window) if window else 0.0
        hour = times[hour_index]
        loc_id = str(location["id"])
        active = value > 0
        observations.append(
            {
                "observation_id": f"part9:lightning:{loc_id}:{now.strftime('%Y%m%dT%H')}",
                "kind": "lightning",
                "source": "lightning_potential",
                "domain": "lightning",
                "metric": "lightning_potential",
                "value": round(value, 2),
                "unit": "J/kg",
                "lat": float(location["lat"]),
                "lon": float(location["lon"]),
                "location_id": loc_id,
                "location_name": str(location["name"]),
                "observed_at": to_iso(now),
                "title": (
                    f"Lightning potential {value:.1f} J/kg — {location['name']} (model proxy)"
                ),
                "summary": (
                    f"Open-Meteo hourly lightning-potential proxy at {location['name']}: "
                    f"{value:.1f} J/kg for hour {to_iso(hour) if hour else 'unknown'}. "
                    "Any positive value marks active convective potential for the 50 km / 30 min "
                    "false-positive filter. This is model output, not a NOAA GLM flash count."
                ),
                "raw": {
                    "location_id": loc_id,
                    "hour": to_iso(hour) if hour else None,
                    "last_values": values[max(0, hour_index - 1): hour_index + 1],
                    "active": active,
                    "model_proxy": True,
                    "source_url": LIGHTNING_URL,
                    "note": "Open-Meteo lightning-potential proxy; not observed flash data.",
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_open_meteo_lightning(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {
        "latitude": ",".join(f"{float(loc['lat']):.4f}" for loc in MONITORED_LOCATIONS),
        "longitude": ",".join(f"{float(loc['lon']):.4f}" for loc in MONITORED_LOCATIONS),
        "hourly": "lightning_potential",
        "past_days": 1,
        "forecast_days": 1,
        "timezone": "UTC",
    }
    try:
        response = client.fetch_with_guard("open_meteo_lightning", LIGHTNING_ENDPOINT, params, 1800)
    except httpx.HTTPError as exc:
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo lightning request failed: {type(exc).__name__}: {exc}",
        )
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(
                status="error", message=f"Open-Meteo lightning {pause}."
            )
        detail = " ".join(response.text.split())[:160]
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo lightning returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="Open-Meteo lightning returned a non-JSON body.")
    observations = normalize_lightning_payload(payload, now)
    if not observations:
        return ConnectorResult(status="empty", message="Open-Meteo lightning returned no usable readings.")
    active = sum(1 for row in observations if row["raw"].get("active"))
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(observations)} lightning-potential proxy reading(s) across monitored points; "
            f"{active} active reading(s). Model proxy, not GLM flash counts."
        ),
        fetched=len(observations),
        data={"kind": "context", "observations": observations},
    )
