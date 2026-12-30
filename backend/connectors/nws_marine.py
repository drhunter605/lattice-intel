"""US NWS marine alert connector (keyless proxy for part of the NGA MSI gap).

Queries api.weather.gov active alerts at three fixed offshore proxy points
near the CONUS coastal monitored locations (KVBX, KAKQ, KAMX). Every request
goes through the Part 6 guard under the shared nws_api policy with a custom
User-Agent. Marine weather warnings are logged as Part 9 notice observations.
This is a US coastal weather-warning proxy, not an NGA MSI replacement.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part8_config import (
    NWS_ALERTS_ENDPOINT,
    NWS_API_URL,
    NWS_USER_AGENT,
    POLL_INTERVAL_SECONDS,
)
from .base import ConnectorResult

UTC = timezone.utc
NWS_MARINE_ENDPOINT = NWS_ALERTS_ENDPOINT
NWS_MARINE_URL = NWS_API_URL
NWS_MARINE_CACHE_SECONDS = POLL_INTERVAL_SECONDS

# Fixed offshore proxy points in US marine forecast zones near the coastal
# Part 9 monitored locations. Zone-level alerts often have no polygon, so the
# proxy point coordinates are used and labelled in every row.
NWS_MARINE_PROXY_POINTS: list[dict[str, Any]] = [
    {
        "station_id": "KVBX",
        "station_name": "Vandenberg SFB / Western Range offshore proxy",
        "lat": 34.75,
        "lon": -120.65,
    },
    {
        "station_id": "KAKQ",
        "station_name": "Hampton Roads / Norfolk offshore proxy",
        "lat": 36.98,
        "lon": -76.50,
    },
    {
        "station_id": "KAMX",
        "station_name": "South Florida / Homestead offshore proxy",
        "lat": 25.55,
        "lon": -80.15,
    },
]

NWS_MARINE_EVENT_KEYWORDS: tuple[str, ...] = (
    "small craft",
    "gale",
    "storm warning",
    "hurricane force",
    "special marine",
    "marine weather",
    "hazardous seas",
    "dense fog",
    "freezing spray",
    "brisk wind",
    "low water",
    "high surf",
    "rip current",
    "beach hazards",
    "coastal flood",
    "tsunami",
    "waterspout",
    "ashfall",
)


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def is_marine_alert_event(event_name: str) -> bool:
    lowered = str(event_name or "").lower()
    return any(keyword in lowered for keyword in NWS_MARINE_EVENT_KEYWORDS)


def _notice_type(event_name: str) -> str:
    slug = re.sub(r"[^A-Z0-9]+", "_", str(event_name or "").upper()).strip("_")
    return slug or "MARINE_WEATHER_WARNING"


def normalize_nws_marine_payload(
    payload: Any,
    point: dict[str, Any],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Turn one NWS point-alert GeoJSON response into Part 9 notice rows."""
    now = now or utcnow()
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        return []
    station_id = str(point["station_id"])
    station_name = str(point.get("station_name") or station_id)
    lat = float(point["lat"])
    lon = float(point["lon"])
    observations: list[dict[str, Any]] = []
    for feature in features:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
        event_name = str(props.get("event") or "").strip()
        if not event_name or not is_marine_alert_event(event_name):
            continue
        message_type = str(props.get("messageType") or "").strip()
        status = str(props.get("status") or "").strip()
        if message_type.lower() in {"cancel", "test"} or status.lower() in {"test", "draft"}:
            continue
        expires_dt = _parse_time(props.get("expires") or props.get("ends"))
        if expires_dt is not None and expires_dt < now:
            continue
        area = str(props.get("areaDesc") or "US coastal waters").strip()
        alert_id = str(
            props.get("id")
            or feature.get("id")
            or f"{station_id}:{event_name}:{area}"
        )
        affected_zones: list[str] = []
        raw_zones = props.get("affectedZones")
        if isinstance(raw_zones, list):
            for zone in raw_zones:
                zone_text = str(zone).rstrip("/")
                affected_zones.append(zone_text.rsplit("/", 1)[-1])
        keywords = [kw for kw in NWS_MARINE_EVENT_KEYWORDS if kw in event_name.lower()]
        notice_type = _notice_type(event_name)
        headline = str(props.get("headline") or "").strip()
        sender = str(props.get("senderName") or "").strip()
        sent = _parse_time(props.get("sent"))
        observed_at = (
            sent
            or _parse_time(props.get("onset"))
            or _parse_time(props.get("effective"))
            or now
        )
        observations.append(
            {
                "observation_id": f"part9:nws_marine:{station_id}:{alert_id}",
                "kind": "notice",
                "source": "nws_marine",
                "domain": "notice",
                "metric": "notice_active",
                "value": 1.0,
                "unit": "active",
                "lat": lat,
                "lon": lon,
                "location_id": station_id,
                "location_name": station_name,
                "observed_at": to_iso(observed_at),
                "title": f"Active NWS marine alert — {event_name} — {area[:120]}",
                "summary": (
                    f"US NWS marine alert ({notice_type}) for {area}. "
                    f"{headline or 'Active marine weather warning.'} "
                    "This is a US coastal waters weather-warning proxy for part of the "
                    "missing NGA MSI gap, not an NGA MSI broadcast. "
                    "An active alert is a warning, not confirmation of an event."
                ),
                "raw": {
                    "notice_type": notice_type,
                    "keywords": keywords,
                    "event": event_name,
                    "headline": headline,
                    "sender": sender,
                    "area": area,
                    "severity": str(props.get("severity") or ""),
                    "urgency": str(props.get("urgency") or ""),
                    "certainty": str(props.get("certainty") or ""),
                    "status": status,
                    "message_type": message_type,
                    "sent": str(props.get("sent") or ""),
                    "onset": str(props.get("onset") or ""),
                    "expires": str(props.get("expires") or props.get("ends") or ""),
                    "affected_zones": affected_zones,
                    "station_id": station_id,
                    "station_name": station_name,
                    "proxy_point": {"lat": lat, "lon": lon},
                    "proxy_for": "nga_msi",
                    "marine_alert": True,
                    "us_waters_only": True,
                    "scheduled_warned": True,
                    "source_url": NWS_MARINE_URL,
                    "endpoint": NWS_MARINE_ENDPOINT,
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_nws_marine(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    failures: list[str] = []
    alerted_points: set[str] = set()
    for point in NWS_MARINE_PROXY_POINTS:
        station_id = str(point["station_id"])
        params = {
            "status": "actual",
            "message_type": "alert",
            "point": f"{float(point['lat']):.4f},{float(point['lon']):.4f}",
        }
        try:
            response = client.fetch_with_guard(
                "nws_api",
                NWS_MARINE_ENDPOINT,
                params,
                NWS_MARINE_CACHE_SECONDS,
                headers={
                    "User-Agent": NWS_USER_AGENT,
                    "Accept": "application/geo+json",
                },
            )
        except Exception as exc:  # one point must not stop the cycle
            failures.append(f"{station_id}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        if response.status_code >= 400:
            failures.append(f"{station_id}: HTTP {response.status_code}")
            continue
        try:
            payload = response.json()
        except ValueError:
            failures.append(f"{station_id}: non-JSON body")
            continue
        rows = normalize_nws_marine_payload(payload, point, now)
        if rows:
            alerted_points.add(station_id)
        observations.extend(rows)

    if not observations:
        if failures:
            detail = "; ".join(failures)[:200]
            return ConnectorResult(
                status="error",
                message=f"US NWS marine alert proxy returned no usable alerts ({detail}).",
            )
        return ConnectorResult(
            status="empty",
            message=(
                "US NWS marine alert proxy returned no active marine alerts at "
                "KVBX, KAKQ, or KAMX offshore proxy points."
            ),
        )
    message = (
        f"{len(observations)} active US NWS marine alert(s) at {len(alerted_points)} of "
        f"{len(NWS_MARINE_PROXY_POINTS)} offshore proxy point(s). US coastal waters only; "
        "proxy for part of the missing NGA MSI gap."
    )
    if failures:
        message += f" Skipped {len(failures)} point(s): {'; '.join(failures)[:160]}"
    return ConnectorResult(
        status="ok",
        message=message,
        fetched=len(observations),
        data={
            "kind": "context",
            "observations": observations,
            "proxy_points": len(NWS_MARINE_PROXY_POINTS),
            "point_failures": failures,
            "proxy_for": "nga_msi",
            "user_agent_required": True,
        },
    )
