"""NASA FIRMS VIIRS 375 m thermal anomaly connector."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import FIRMS_MAP_KEY, PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import haversine_km, in_bbox, utcnow
from .base import ConnectorResult

UTC = timezone.utc
# Public global 24h CSV for NOAA-20 VIIRS. The Suomi NPP CSV path can be a
# header-only file, while this path carries real rows without a key. Poll it
# with a 6-hour client TTL because the file is about 6-7 MB.
FIRMS_KEYLESS_CSV_URL = (
    "https://firms.modaps.eosdis.nasa.gov/data/active_fire/"
    "noaa-20-viirs-c2/csv/J1_VIIRS_C2_Global_24h.csv"
)
FIRMS_KEYLESS_TTL_SECONDS = 6 * 3600


def _parse_observation(row: dict[str, str]) -> tuple[datetime, float, float, float, str, str] | None:
    try:
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        date_value = str(row["acq_date"]).strip()
        time_value = str(row["acq_time"]).strip().zfill(4)
        observed_at = datetime.strptime(
            f"{date_value} {time_value}", "%Y-%m-%d %H%M"
        ).replace(tzinfo=UTC)
        frp = float(row.get("frp") or 0)
        confidence = str(row.get("confidence") or "n").strip().lower()
        satellite = str(row.get("satellite") or "").strip()
        return observed_at, lat, lon, frp, confidence, satellite
    except (KeyError, TypeError, ValueError):
        return None


def normalize_firms_csv(csv_text: str, now: datetime | None = None) -> list[NormalizedEvent]:
    """Turn raw FIRMS area CSV into clustered normalized thermal events."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"] + 2)
    reader = csv.DictReader(io.StringIO(csv_text))
    hotspots: list[dict[str, Any]] = []
    for row in reader:
        parsed = _parse_observation(row)
        if not parsed:
            continue
        observed_at, lat, lon, frp, confidence, satellite = parsed
        if not in_bbox(lat, lon):
            continue
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=10):
            continue
        hotspots.append(
            {
                "lat": lat,
                "lon": lon,
                "frp": frp,
                "confidence": confidence,
                "satellite": satellite or "VIIRS",
                "observed_at": observed_at,
            }
        )

    if not hotspots:
        return []

    # Greedy grouping: one thermal pixel is noise, a nearby cluster is a cue.
    hotspots.sort(key=lambda item: item["observed_at"], reverse=True)
    clusters: list[list[dict[str, Any]]] = []
    for hotspot in hotspots:
        placed = False
        for cluster in clusters:
            center_lat = sum(item["lat"] for item in cluster) / len(cluster)
            center_lon = sum(item["lon"] for item in cluster) / len(cluster)
            latest = max(item["observed_at"] for item in cluster)
            if (
                haversine_km(center_lat, center_lon, hotspot["lat"], hotspot["lon"]) <= 20.0
                and abs((latest - hotspot["observed_at"]).total_seconds()) <= 2 * 3600
            ):
                cluster.append(hotspot)
                placed = True
                break
        if not placed:
            clusters.append([hotspot])

    events: list[NormalizedEvent] = []
    for cluster in clusters:
        center_lat = round(sum(item["lat"] for item in cluster) / len(cluster), 4)
        center_lon = round(sum(item["lon"] for item in cluster) / len(cluster), 4)
        observed_at = max(item["observed_at"] for item in cluster)
        max_frp = max(item["frp"] for item in cluster)
        confidence_counts: dict[str, int] = {}
        for item in cluster:
            confidence_counts[item["confidence"]] = confidence_counts.get(item["confidence"], 0) + 1
        count = len(cluster)
        date_key = observed_at.strftime("%Y%m%d")
        # Stable within a day and ~1 km; updated clusters overwrite the same row.
        external_id = f"firms:{date_key}:{center_lat:.2f}:{center_lon:.2f}"
        if count == 1:
            title = f"VIIRS thermal anomaly — FRP {max_frp:.1f} MW"
        else:
            title = f"VIIRS thermal cluster — {count} hotspots"
        confidence_text = ", ".join(f"{key}:{value}" for key, value in sorted(confidence_counts.items()))
        events.append(
            NormalizedEvent(
                source="firms_viirs",
                external_id=external_id,
                category="thermal",
                title=title,
                summary=(
                    f"VIIRS 375 m thermal anomalies grouped within 20 km. Max FRP {max_frp:.1f} MW; "
                    f"confidence classes {confidence_text}. Possible wildfire, gas flare, or "
                    "industrial heat — never treated as a strike indication."
                ),
                lat=center_lat,
                lon=center_lon,
                observed_at=observed_at,
                url="https://firms.modaps.eosdis.nasa.gov/map/",
                location_name="AOI point",
                location_precision="point",
                raw={
                    "hotspots": count,
                    "max_frp_mw": round(max_frp, 2),
                    "confidence_counts": confidence_counts,
                    "satellites": sorted({item["satellite"] for item in cluster}),
                    "bbox": PIR["bbox"],
                },
            )
        )
    return events


def fetch_firms(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    keyless = not FIRMS_MAP_KEY
    if keyless:
        url = FIRMS_KEYLESS_CSV_URL
        ttl_seconds = FIRMS_KEYLESS_TTL_SECONDS
    else:
        bbox = PIR["bbox"]
        area = f"{bbox['west']},{bbox['south']},{bbox['east']},{bbox['north']}"
        url = (
            "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
            f"{FIRMS_MAP_KEY}/VIIRS_SNPP_NRT/{area}/1"
        )
        ttl_seconds = 1800
    response = client.fetch_with_guard("firms_viirs", url, None, ttl_seconds)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:180]
        message = f"FIRMS returned HTTP {response.status_code}: {detail}"
        if keyless:
            message += (
                " The keyless NOAA-20 global 24h CSV failed. A free FIRMS_MAP_KEY "
                "can use the smaller area query."
            )
        return ConnectorResult(status="error", message=message)
    if "Invalid MAP_KEY" in response.text:
        return ConnectorResult(status="error", message="FIRMS rejected MAP_KEY as invalid.")
    events = normalize_firms_csv(response.text, now)
    if not events:
        message = "FIRMS returned no VIIRS hotspots inside the AOI lookback."
        if keyless:
            message += " Source: keyless NOAA-20 global 24h CSV fallback."
        return ConnectorResult(status="empty", message=message)
    message = f"{len(events)} thermal cluster(s) after 20 km / 2 h grouping"
    if keyless:
        message += " from the keyless NOAA-20 global 24h CSV fallback."
    else:
        message += "."
    return ConnectorResult(
        status="ok",
        message=message,
        events=events,
        fetched=len(events),
    )
