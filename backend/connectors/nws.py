"""NWS Context API connector for the Part 8 weather gate.

Queries api.weather.gov active alerts by point with a custom User-Agent.
Every station request goes through the Part 6 guarded HTTP client.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part8_config import (
    NWS_ALERTS_ENDPOINT,
    NWS_API_URL,
    NWS_MAX_AGE_MINUTES,
    NWS_PRECIPITATION_KEYWORDS,
    NWS_USER_AGENT,
    POLL_INTERVAL_SECONDS,
    RADAR_STATIONS,
)
from .base import ConnectorResult


def _matched_keywords(event_name: str) -> list[str]:
    lowered = event_name.lower()
    return [word for word in NWS_PRECIPITATION_KEYWORDS if word in lowered]


def normalize_nws_payload(
    payload: Any,
    station: dict[str, Any],
    observed_at: datetime,
) -> dict[str, Any]:
    """Turn one GeoJSON alerts response into a per-station weather context row."""
    features = payload.get("features") if isinstance(payload, dict) else None
    events: list[dict[str, Any]] = []
    for feature in features or []:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties")
        if not isinstance(props, dict):
            continue
        event_name = str(props.get("event") or "").strip()
        if not event_name:
            continue
        keywords = _matched_keywords(event_name)
        if not keywords:
            continue
        events.append(
            {
                "id": str(feature.get("id") or props.get("id") or ""),
                "event": event_name,
                "severity": str(props.get("severity") or ""),
                "headline": str(props.get("headline") or ""),
                "area": str(props.get("areaDesc") or ""),
                "expires": str(props.get("expires") or ""),
                "keywords": keywords,
            }
        )
    status = "active" if events else "clear"
    return {
        "observation_id": f"nws:{station['id']}:{observed_at.strftime('%Y%m%dT%H%M')}",
        "kind": "nws_weather",
        "station_id": str(station["id"]),
        "station_name": str(station.get("name") or station["id"]),
        "lat": float(station["lat"]),
        "lon": float(station["lon"]),
        "station_lat": float(station["lat"]),
        "station_lon": float(station["lon"]),
        "observed_at": to_iso(observed_at),
        "weather_status": status,
        "weather_events": events,
        "synthetic": False,
        "raw": {
            "title": f"NWS active alerts — {station.get('name') or station['id']}",
            "source_url": NWS_API_URL,
            "alerts_endpoint": NWS_ALERTS_ENDPOINT,
            "weather_status": status,
            "alert_count": len(events),
            "max_age_minutes": NWS_MAX_AGE_MINUTES,
        },
    }


def fetch_nws_alerts(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    failures: list[str] = []
    for station in RADAR_STATIONS:
        params = {
            "status": "actual",
            "point": f"{float(station['lat']):.4f},{float(station['lon']):.4f}",
        }
        try:
            response = client.fetch_with_guard(
                "nws_api",
                NWS_ALERTS_ENDPOINT,
                params,
                POLL_INTERVAL_SECONDS,
                headers={
                    "User-Agent": NWS_USER_AGENT,
                    "Accept": "application/geo+json",
                },
            )
        except Exception as exc:  # one station must not stop the cycle
            failures.append(f"{station['id']}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        if response.status_code >= 400:
            failures.append(f"{station['id']}: HTTP {response.status_code}")
            continue
        try:
            payload = response.json()
        except ValueError:
            failures.append(f"{station['id']}: non-JSON body")
            continue
        observations.append(normalize_nws_payload(payload, station, now))

    if not observations:
        detail = "; ".join(failures)[:200] if failures else "no station responses"
        return ConnectorResult(
            status="error",
            message=f"NWS Context API returned no usable weather context ({detail}).",
        )
    message = (
        f"{len(observations)} station weather-context row(s) from api.weather.gov "
        "active alerts."
    )
    if failures:
        message += f" Skipped {len(failures)} station(s): {'; '.join(failures)[:160]}"
    return ConnectorResult(
        status="ok",
        message=message,
        fetched=len(observations),
        data={
            "kind": "nws_weather",
            "observations": observations,
            "station_failures": failures,
            "user_agent_required": True,
        },
    )
