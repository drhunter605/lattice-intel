"""USGS ComCat earthquake connector."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
USGS_ENDPOINT = "https://earthquake.usgs.gov/fdsnws/event/1/query"


def normalize_usgs_geojson(payload: dict[str, Any], now: datetime | None = None) -> list[NormalizedEvent]:
    events: list[NormalizedEvent] = []
    for feature in payload.get("features") or []:
        try:
            props = feature["properties"]
            coords = feature["geometry"]["coordinates"]
            observed_at = datetime.fromtimestamp(props["time"] / 1000, tz=UTC)
            mag = float(props["mag"])
            lon, lat = float(coords[0]), float(coords[1])
            depth = float(coords[2]) if len(coords) > 2 and coords[2] is not None else None
        except (KeyError, TypeError, ValueError):
            continue
        place = str(props.get("place") or PIR["aoi_name"])
        mag_type = str(props.get("magType") or "M")
        title = str(props.get("title") or f"M {mag:.1f} earthquake — {place}")
        depth_text = f"{depth:.0f} km depth" if depth is not None else "unknown depth"
        events.append(
            NormalizedEvent(
                source="usgs_quake",
                external_id=str(feature.get("id") or f"{observed_at.isoformat()}:{lat}:{lon}"),
                category="seismic",
                title=title,
                summary=(
                    f"Magnitude {mag:.1f} {mag_type} earthquake at {depth_text} near {place}. "
                    "Shallow seismicity is not a strike indicator; in this AOI it is weak "
                    "corroboration because regional tectonism is common."
                ),
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=str(props.get("url") or "https://earthquake.usgs.gov/earthquakes/map/"),
                location_name=place,
                location_precision="point",
                raw={
                    "magnitude": mag,
                    "mag_type": mag_type,
                    "depth_km": depth,
                    "place": place,
                    "status": props.get("status"),
                    "tsunami": props.get("tsunami"),
                    "significance": props.get("sig"),
                    "usgs_url": props.get("url"),
                },
            )
        )
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def fetch_usgs(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    bbox = PIR["bbox"]
    start = now - timedelta(hours=PIR["lookback_hours"])
    params = {
        "format": "geojson",
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "minlatitude": bbox["south"],
        "maxlatitude": bbox["north"],
        "minlongitude": bbox["west"],
        "maxlongitude": bbox["east"],
        "minmagnitude": 2.5,
        "orderby": "time",
        "limit": 50,
    }
    response = client.fetch_with_guard("usgs_quake", USGS_ENDPOINT, params, 1800)
    response.raise_for_status()
    payload = response.json()
    events = normalize_usgs_geojson(payload, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message="USGS returned no M≥2.5 earthquakes inside the AOI lookback.",
        )
    return ConnectorResult(
        status="ok",
        message=f"{len(events)} earthquake(s) at or above M2.5 in the AOI.",
        events=events,
        fetched=len(events),
    )
