"""Shared geometry, time, and location helpers."""

from __future__ import annotations

import math
from datetime import datetime, timezone

from .config import PIR

UTC = timezone.utc


def utcnow() -> datetime:
    return datetime.now(UTC)


def to_iso(value: datetime) -> str:
    return _as_utc(value).isoformat(timespec="seconds").replace("+00:00", "Z")


def from_iso(value: str) -> datetime:
    return _as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def freshness_seconds(observed_at: datetime, now: datetime | None = None) -> int:
    now = _as_utc(now or utcnow())
    return max(0, int((now - _as_utc(observed_at)).total_seconds()))


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    radius = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    )
    return 2 * radius * math.asin(min(1.0, math.sqrt(a)))


def compass_label(lat1: float, lon1: float, lat2: float, lon2: float) -> str:
    """Initial bearing from point 1 to point 2, as a short compass label."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlambda = math.radians(lon2 - lon1)
    x = math.sin(dlambda) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlambda)
    bearing = (math.degrees(math.atan2(x, y)) + 360) % 360
    directions = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    return directions[int((bearing + 22.5) // 45) % 8]


def nearest_place(lat: float, lon: float, max_km: float = 95.0) -> str:
    """Describe a point using the static gazetteer; never moves the point."""
    best = None
    for place in PIR["places"]:
        distance = haversine_km(lat, lon, place["lat"], place["lon"])
        if best is None or distance < best[0]:
            best = (distance, place)
    if best is None or best[0] > max_km:
        return PIR["aoi_name"]
    distance, place = best
    if distance < 3:
        return place["name"]
    # Bearing from the named place to the point describes where the point is.
    direction = compass_label(place["lat"], place["lon"], lat, lon)
    return f"{distance:.0f} km {direction} of {place['name']}"


def in_bbox(lat: float | None, lon: float | None, bbox: dict | None = None) -> bool:
    if lat is None or lon is None:
        return False
    box = bbox or PIR["bbox"]
    return (
        box["south"] <= lat <= box["north"] and box["west"] <= lon <= box["east"]
    )


def humanize_age(seconds: int) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m old"
    hours, minutes = divmod(minutes, 60)
    if hours < 24:
        return f"{hours}h {minutes:02d}m old" if minutes else f"{hours}h old"
    days, hours = divmod(hours, 24)
    return f"{days}d {hours}h old" if hours else f"{days}d old"


def format_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} m"
