"""Open-Meteo keyless 15-minute surface pressure connector (Part 7).

Provides a $0 barometric pressure proxy for AOI stations. Values are model
output, not a local barometer. No paid API key or sensor waveform is used.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
BARO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
BARO_URL = "https://open-meteo.com/"
BARO_STATIONS = [
    {"id": "bandar_abbas", "name": "Bandar Abbas", "lat": 27.183, "lon": 56.267},
    {"id": "qeshm", "name": "Qeshm", "lat": 26.850, "lon": 55.950},
    {"id": "fujairah", "name": "Fujairah", "lat": 25.120, "lon": 56.340},
    {"id": "kyiv", "name": "Kyiv", "lat": 50.45, "lon": 30.52},
    {"id": "odesa", "name": "Odesa", "lat": 46.48, "lon": 30.72},
    {"id": "kharkiv", "name": "Kharkiv", "lat": 49.99, "lon": 36.23},
    {"id": "dnipro", "name": "Dnipro", "lat": 48.46, "lon": 35.04},
    {"id": "lviv", "name": "Lviv", "lat": 49.84, "lon": 24.03},
    {"id": "sevastopol", "name": "Sevastopol", "lat": 44.62, "lon": 33.52},
    {"id": "rostov", "name": "Rostov-on-Don", "lat": 47.24, "lon": 39.71},
    {"id": "moscow", "name": "Moscow", "lat": 55.76, "lon": 37.62},
    {"id": "saint_petersburg", "name": "Saint Petersburg", "lat": 59.94, "lon": 30.3},
]


def _parse_time(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def normalize_baro_payload(
    payload: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Return latest 15-minute pressure observation for each AOI station."""
    now = now or utcnow()
    items = payload if isinstance(payload, list) else [payload]
    observations: list[dict[str, Any]] = []
    for index, station in enumerate(BARO_STATIONS):
        if index >= len(items) or not isinstance(items[index], dict):
            continue
        item = items[index]
        if item.get("error"):
            continue
        minutely = item.get("minutely_15")
        if not isinstance(minutely, dict):
            continue
        times = minutely.get("time") or []
        pressures = minutely.get("surface_pressure") or []
        winds = minutely.get("wind_speed_10m") or []
        precips = minutely.get("precipitation") or []
        slots: list[tuple[datetime, float, float, float, float | None]] = []
        for slot_index, time_value in enumerate(times):
            observed_at = _parse_time(time_value)
            if observed_at is None or observed_at > now + timedelta(minutes=15):
                continue
            try:
                pressure = float(pressures[slot_index])
            except (IndexError, TypeError, ValueError):
                continue
            try:
                wind = float(winds[slot_index])
            except (IndexError, TypeError, ValueError):
                wind = 0.0
            try:
                precip = float(precips[slot_index])
            except (IndexError, TypeError, ValueError):
                precip = 0.0
            previous = None
            if slot_index > 0:
                try:
                    previous_time = _parse_time(times[slot_index - 1])
                    previous_pressure = float(pressures[slot_index - 1])
                    if (
                        previous_time is not None
                        and (observed_at - previous_time).total_seconds() <= 30 * 60
                    ):
                        previous = previous_pressure
                except (IndexError, TypeError, ValueError):
                    previous = None
            delta = round(pressure - previous, 2) if previous is not None else None
            slots.append((observed_at, pressure, wind, precip, delta))
        if not slots:
            continue
        observed_at, pressure, wind, precip, delta = max(slots, key=lambda slot: slot[0])
        observations.append(
            {
                "observation_id": f"open_meteo_pressure:{station['id']}:{observed_at.strftime('%Y%m%dT%H%M')}",
                "module": "acoustic_blast",
                "domain": "pressure",
                "source": "open_meteo_pressure",
                "metric": "surface_pressure",
                "value": round(pressure, 2),
                "unit": "hPa",
                "lat": station["lat"],
                "lon": station["lon"],
                "observed_at": to_iso(observed_at),
                "role": "sensor",
                "synthetic": False,
                "raw": {
                    "station": station["id"],
                    "station_name": station["name"],
                    "wind_speed_10m_kmh": round(wind, 1),
                    "precipitation_mm": round(precip, 2),
                    "pressure_change_hpa": delta,
                    "model_lat": item.get("latitude"),
                    "model_lon": item.get("longitude"),
                    "elevation_m": item.get("elevation"),
                    "title": f"Open-Meteo 15-min surface pressure — {station['name']}",
                    "model_output": True,
                },
            }
        )
    return observations


def fetch_baro_pressure(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {
        "latitude": ",".join(str(station["lat"]) for station in BARO_STATIONS),
        "longitude": ",".join(str(station["lon"]) for station in BARO_STATIONS),
        "minutely_15": "surface_pressure,wind_speed_10m,precipitation",
        "past_hours": 2,
        "forecast_hours": 0,
        "timezone": "UTC",
    }
    response = client.fetch_with_guard("open_meteo_pressure", BARO_ENDPOINT, params, 1800)
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(
                status="error", message=f"Open-Meteo pressure {pause}."
            )
        detail = " ".join(response.text.split())[:180]
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="Open-Meteo returned a non-JSON body.")
    if isinstance(payload, dict) and payload.get("error"):
        return ConnectorResult(
            status="error",
            message=f"Open-Meteo error: {str(payload.get('reason') or 'unknown error')[:180]}",
        )
    observations = normalize_baro_payload(payload, now)
    if not observations:
        return ConnectorResult(
            status="empty",
            message="Open-Meteo returned no usable 15-minute surface pressure rows for monitored stations.",
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(observations)} station surface-pressure reading(s) from keyless "
            "Open-Meteo 15-minute data (Hormuz AOI and Ukraine/Russia)."
        ),
        fetched=len(observations),
        data={"kind": "baro_pressure", "observations": observations},
    )
