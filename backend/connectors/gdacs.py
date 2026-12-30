"""GDACS RSS natural-hazard connector (keyless, global context only).

GDACS publishes near-real-time natural disaster notifications. Events are
stored as global point context with ``natural_hazard`` set so automatic regions
can label nearby hazards. They are never scored as strike or conflict signals.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
GDACS_RSS_URL = "https://www.gdacs.org/xml/rss_24h.xml"
GDACS_SITE_URL = "https://www.gdacs.org/"
GDACS_CACHE_SECONDS = 1800

HAZARD_TYPES = {
    "EQ": "Earthquake",
    "TC": "Tropical cyclone",
    "FL": "Flood",
    "VO": "Volcano",
    "WF": "Wildfire",
    "DR": "Drought",
    "TS": "Tsunami",
}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except (TypeError, ValueError, IndexError):
        return None


def normalize_gdacs_rss(
    xml_text: str,
    now: datetime | None = None,
    limit: int = 60,
) -> list[NormalizedEvent]:
    """Parse GDACS RSS items into point context events."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=48)
    text = xml_text.lstrip("\ufeff").strip()
    if not text:
        return []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    events: list[NormalizedEvent] = []
    for item in root.iter():
        if _local(item.tag) != "item":
            continue
        fields: dict[str, str] = {}
        lat = lon = None
        for child in item:
            name = _local(child.tag)
            if name == "Point":
                for sub in child:
                    sub_name = _local(sub.tag)
                    if sub_name == "lat" and sub.text:
                        try:
                            lat = float(sub.text.strip())
                        except ValueError:
                            lat = None
                    elif sub_name in {"long", "lon"} and sub.text:
                        try:
                            lon = float(sub.text.strip())
                        except ValueError:
                            lon = None
            elif name == "point" and child.text:
                parts = child.text.split()
                if len(parts) >= 2:
                    try:
                        lat = float(parts[0])
                        lon = float(parts[1])
                    except ValueError:
                        pass
            elif child.text:
                fields.setdefault(name, " ".join(child.text.split()))
        if lat is None or lon is None:
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        if fields.get("temporary", "").lower() == "true":
            continue
        observed_at = _parse_time(fields.get("fromdate")) or _parse_time(fields.get("pubDate"))
        if observed_at is None:
            continue
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=30):
            continue
        event_code = str(fields.get("eventtype") or "").strip().upper()
        hazard_type = HAZARD_TYPES.get(event_code, event_code or "Natural hazard")
        event_id = str(fields.get("guid") or fields.get("eventid") or "").strip()
        if not event_id:
            continue
        title = str(fields.get("title") or f"{hazard_type} event").strip()
        alert_level = str(fields.get("alertlevel") or "").strip()
        link = str(fields.get("link") or GDACS_SITE_URL).strip()
        if link.startswith("http://"):
            link = "https://" + link[len("http://"):]
        summary_text = str(fields.get("description") or title).strip()
        summary = (
            f"{summary_text[:700]} GDACS natural hazard context ({hazard_type}"
            + (f", alert level {alert_level}" if alert_level else "")
            + "). Context only; not a strike or conflict attribution."
        )
        events.append(
            NormalizedEvent(
                source="gdacs_rss",
                external_id=f"gdacs:{event_id}",
                category="other",
                title=f"GDACS {hazard_type}: {title}"[:300],
                summary=summary[:900],
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=link,
                location_name=f"GDACS {hazard_type.lower()} event",
                location_precision="point",
                scope="global",
                raw={
                    "natural_hazard": True,
                    "hazard_type": hazard_type,
                    "event_type": event_code,
                    "event_id": event_id,
                    "alert_level": alert_level,
                    "alert_score": fields.get("alertscore"),
                    "source_feed": "GDACS RSS",
                    "note": "Natural hazard context only; not a strike attribution.",
                },
            )
        )
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events[:limit]


def fetch_gdacs_rss(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard("gdacs_rss", GDACS_RSS_URL, None, GDACS_CACHE_SECONDS)
    except Exception as exc:
        return ConnectorResult(status="error", message=f"GDACS RSS request failed: {type(exc).__name__}: {str(exc)[:180]}")
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="GDACS RSS not modified (cache hit).")
    if response.status_code >= 400:
        return ConnectorResult(status="error", message=f"GDACS RSS returned HTTP {response.status_code}.")
    events = normalize_gdacs_rss(response.text, now)
    if not events:
        return ConnectorResult(status="empty", message="GDACS RSS returned no usable natural-hazard items inside the lookback.")
    return ConnectorResult(
        status="ok",
        message=f"{len(events)} GDACS natural-hazard context point(s); context only, never a strike attribution.",
        events=events,
        fetched=len(events),
        data={"kind": "natural_hazard_context", "source": "gdacs_rss", "count": len(events)},
    )
