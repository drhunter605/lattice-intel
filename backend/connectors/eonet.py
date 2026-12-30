"""NASA EONET v3 natural-event connector (keyless, global context only).

EONET reports wildfires, storms, volcanoes, ice and other natural events.
Point geometries become global context events with ``natural_hazard`` set.
They label natural hazards near automatic regions and are never strike cues.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
EONET_EVENTS_URL = "https://eonet.gsfc.nasa.gov/api/v3/events"
EONET_SITE_URL = "https://eonet.gsfc.nasa.gov/"
EONET_CACHE_SECONDS = 1800
EONET_LOOKBACK_DAYS = 7


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).astimezone(UTC)
    except (TypeError, ValueError):
        return None


def normalize_eonet_events(
    payload: Any,
    now: datetime | None = None,
    limit: int = 100,
) -> list[NormalizedEvent]:
    """Turn EONET events with recent point geometry into context events."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=48)
    events_payload = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(events_payload, list):
        return []
    rows: list[tuple[datetime, NormalizedEvent]] = []
    for item in events_payload:
        if not isinstance(item, dict):
            continue
        event_id = str(item.get("id") or "").strip()
        title = str(item.get("title") or "").strip()
        if not event_id or not title:
            continue
        categories = item.get("categories") or []
        category_titles = [
            str(cat.get("title") or cat.get("id") or "").strip()
            for cat in categories
            if isinstance(cat, dict)
        ]
        hazard_type = category_titles[0] if category_titles else "Natural event"
        geometries = [g for g in (item.get("geometry") or []) if isinstance(g, dict)]
        point_rows: list[tuple[datetime, float, float, dict[str, Any]]] = []
        for geometry in geometries:
            if str(geometry.get("type") or "") != "Point":
                continue
            coords = geometry.get("coordinates")
            if not isinstance(coords, (list, tuple)) or len(coords) < 2:
                continue
            try:
                lon, lat = float(coords[0]), float(coords[1])
            except (TypeError, ValueError):
                continue
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                continue
            observed_at = _parse_time(geometry.get("date"))
            if observed_at is None:
                continue
            point_rows.append((observed_at, lat, lon, geometry))
        if not point_rows:
            continue
        point_rows.sort(key=lambda row: row[0], reverse=True)
        observed_at, lat, lon, geometry = point_rows[0]
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=30):
            continue
        summaries = [str(s.get("url") or "") for s in (item.get("sources") or []) if isinstance(s, dict)]
        url = str(item.get("link") or (summaries[0] if summaries else "") or EONET_SITE_URL)
        magnitude_parts = []
        if geometry.get("magnitudeValue") is not None:
            magnitude_parts.append(str(geometry.get("magnitudeValue")))
            if geometry.get("magnitudeUnit"):
                magnitude_parts.append(str(geometry.get("magnitudeUnit")))
        magnitude_text = " ".join(magnitude_parts)
        summary = (
            f"NASA EONET natural event ({', '.join(category_titles) or hazard_type})"
            + (f", {magnitude_text}" if magnitude_text else "")
            + ". Context only; natural hazards are never classified as strikes."
        )
        event = NormalizedEvent(
            source="nasa_eonet",
            external_id=f"eonet:{event_id}",
            category="other",
            title=f"EONET {hazard_type}: {title}"[:300],
            summary=summary[:900],
            lat=lat,
            lon=lon,
            observed_at=observed_at,
            url=url,
            location_name=f"EONET {hazard_type.lower()} event",
            location_precision="point",
            scope="global",
            raw={
                "natural_hazard": True,
                "hazard_type": hazard_type,
                "categories": category_titles,
                "event_id": event_id,
                "magnitude": geometry.get("magnitudeValue"),
                "magnitude_unit": geometry.get("magnitudeUnit"),
                "geometry_type": geometry.get("type"),
                "source_feed": "NASA EONET v3",
                "note": "Natural hazard context only; not a strike attribution.",
            },
        )
        rows.append((observed_at, event))
    rows.sort(key=lambda row: row[0], reverse=True)
    return [event for _, event in rows[:limit]]


def fetch_nasa_eonet(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {"status": "open", "days": EONET_LOOKBACK_DAYS}
    try:
        response = client.fetch_with_guard("nasa_eonet", EONET_EVENTS_URL, params, EONET_CACHE_SECONDS)
    except Exception as exc:
        return ConnectorResult(status="error", message=f"NASA EONET request failed: {type(exc).__name__}: {str(exc)[:180]}")
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="NASA EONET not modified (cache hit).")
    if response.status_code >= 400:
        return ConnectorResult(status="error", message=f"NASA EONET returned HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="NASA EONET returned a non-JSON body.")
    events = normalize_eonet_events(payload, now)
    if not events:
        return ConnectorResult(status="empty", message="NASA EONET returned no usable point events inside the lookback.")
    return ConnectorResult(
        status="ok",
        message=f"{len(events)} NASA EONET natural-event context point(s); context only, never a strike attribution.",
        events=events,
        fetched=len(events),
        data={"kind": "natural_hazard_context", "source": "nasa_eonet", "count": len(events)},
    )
