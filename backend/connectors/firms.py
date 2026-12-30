"""NASA FIRMS VIIRS 375 m thermal anomaly connector."""

from __future__ import annotations

import csv
import io
import math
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
MAX_GLOBAL_THERMAL_CLUSTERS = 120
GLOBAL_CLUSTER_MIN_HOTSPOTS = 3
GLOBAL_CLUSTER_MIN_FRP_MW = 15.0
_CLUSTER_CELL_DEG = 0.25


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


def _cell_key(lat: float, lon: float) -> tuple[int, int]:
    return (
        int(math.floor(lat / _CLUSTER_CELL_DEG)),
        int(math.floor(lon / _CLUSTER_CELL_DEG)),
    )


def _cluster_hotspots(hotspots: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Greedy 20 km / 2 h grouping with a grid index for the global file."""
    hotspots.sort(key=lambda item: item["observed_at"], reverse=True)
    clusters: list[list[dict[str, Any]]] = []
    bins: dict[tuple[int, int], list[int]] = {}
    for hotspot in hotspots:
        lat, lon = hotspot["lat"], hotspot["lon"]
        cell_lat, cell_lon = _cell_key(lat, lon)
        lon_span = min(
            8,
            max(1, int(math.ceil(20.0 / (111.0 * max(0.1, math.cos(math.radians(lat))) * _CLUSTER_CELL_DEG)))),
        )
        candidates: set[int] = set()
        for di in (-1, 0, 1):
            for dj in range(-lon_span, lon_span + 1):
                candidates.update(bins.get((cell_lat + di, cell_lon + dj), ()))
        placed = False
        for index in sorted(candidates):
            cluster = clusters[index]
            center_lat = sum(item["lat"] for item in cluster) / len(cluster)
            center_lon = sum(item["lon"] for item in cluster) / len(cluster)
            latest = max(item["observed_at"] for item in cluster)
            if (
                haversine_km(center_lat, center_lon, lat, lon) <= 20.0
                and abs((latest - hotspot["observed_at"]).total_seconds()) <= 2 * 3600
            ):
                cluster.append(hotspot)
                new_key = _cell_key(center_lat, center_lon)
                bins.setdefault(new_key, []).append(index)
                placed = True
                break
        if not placed:
            index = len(clusters)
            clusters.append([hotspot])
            bins.setdefault((cell_lat, cell_lon), []).append(index)
    return clusters


def _build_thermal_event(
    cluster: list[dict[str, Any]],
    *,
    scope: str,
) -> NormalizedEvent:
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
    if scope == "global":
        location_name = (
            f"{abs(center_lat):.1f}°{'N' if center_lat >= 0 else 'S'} "
            f"{abs(center_lon):.1f}°{'E' if center_lon >= 0 else 'W'}"
        )
    else:
        location_name = "AOI point"
    raw: dict[str, Any] = {
        "hotspots": count,
        "max_frp_mw": round(max_frp, 2),
        "confidence_counts": confidence_counts,
        "satellites": sorted({item["satellite"] for item in cluster}),
    }
    if scope == "local":
        raw["bbox"] = PIR["bbox"]
    return NormalizedEvent(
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
        location_name=location_name,
        location_precision="point",
        scope=scope,
        raw=raw,
    )


def normalize_firms_csv(
    csv_text: str,
    now: datetime | None = None,
    *,
    global_mode: bool = False,
) -> list[NormalizedEvent]:
    """Turn raw FIRMS CSV into clustered normalized thermal events.

    Keyless global files cover the whole world. Local clusters inside the
    static packs stay as before. Outside those packs, only significant
    clusters are emitted (3+ hotspots or FRP >= 15 MW), capped at 120, so
    global fire noise does not flood the event store.
    """
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"] + 2)
    reader = csv.DictReader(io.StringIO(csv_text))
    hotspots: list[dict[str, Any]] = []
    for row in reader:
        parsed = _parse_observation(row)
        if not parsed:
            continue
        observed_at, lat, lon, frp, confidence, satellite = parsed
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            continue
        if not global_mode and not in_bbox(lat, lon):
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

    clusters = _cluster_hotspots(hotspots)
    local_events: list[NormalizedEvent] = []
    global_candidates: list[tuple[int, float, datetime, list[dict[str, Any]]]] = []
    for cluster in clusters:
        center_lat = sum(item["lat"] for item in cluster) / len(cluster)
        center_lon = sum(item["lon"] for item in cluster) / len(cluster)
        max_frp = max(item["frp"] for item in cluster)
        scope = (
            "local"
            if not global_mode or in_bbox(center_lat, center_lon)
            else "global"
        )
        if scope == "global":
            count = len(cluster)
            if count < GLOBAL_CLUSTER_MIN_HOTSPOTS and max_frp < GLOBAL_CLUSTER_MIN_FRP_MW:
                continue
            observed_at = max(item["observed_at"] for item in cluster)
            global_candidates.append((count, max_frp, observed_at, cluster))
        else:
            local_events.append(_build_thermal_event(cluster, scope="local"))

    global_candidates.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    selected_global = [
        _build_thermal_event(cluster, scope="global")
        for _, _, _, cluster in global_candidates[:MAX_GLOBAL_THERMAL_CLUSTERS]
    ]
    events = local_events + selected_global
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def _fetch_global_events(client: HttpClient, now: datetime) -> tuple[list[NormalizedEvent], str | None]:
    """Pull the keyless global 24h file for local AOI and automatic-region clusters."""
    try:
        response = client.fetch_with_guard(
            "firms_viirs", FIRMS_KEYLESS_CSV_URL, None, FIRMS_KEYLESS_TTL_SECONDS
        )
    except Exception as exc:
        return [], f"{type(exc).__name__}: {str(exc)[:160]}"
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:180]
        return [], f"FIRMS returned HTTP {response.status_code}: {detail}"
    if "Invalid MAP_KEY" in response.text:
        return [], "FIRMS rejected MAP_KEY as invalid."
    return normalize_firms_csv(response.text, now, global_mode=True), None


def fetch_firms(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    keyless = not FIRMS_MAP_KEY
    if keyless:
        events, error = _fetch_global_events(client, now)
        if error:
            return ConnectorResult(
                status="error",
                message=(
                    f"{error}. The keyless NOAA-20 global 24h CSV failed. "
                    "A free FIRMS_MAP_KEY can use the smaller area query."
                ),
            )
        if not events:
            return ConnectorResult(
                status="empty",
                message=(
                    "FIRMS returned no VIIRS hotspots inside the AOI lookback. "
                    "Source: keyless NOAA-20 global 24h CSV fallback."
                ),
            )
        return ConnectorResult(
            status="ok",
            message=(
                f"{len(events)} thermal cluster(s) after 20 km / 2 h grouping from the "
                "keyless NOAA-20 global 24h CSV fallback (local AOI plus significant "
                "global clusters)."
            ),
            events=events,
            fetched=len(events),
        )

    bbox = PIR["bbox"]
    area = f"{bbox['west']},{bbox['south']},{bbox['east']},{bbox['north']}"
    url = (
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/"
        f"{FIRMS_MAP_KEY}/VIIRS_SNPP_NRT/{area}/1"
    )
    response = client.fetch_with_guard("firms_viirs", url, None, 1800)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:180]
        return ConnectorResult(
            status="error",
            message=f"FIRMS returned HTTP {response.status_code}: {detail}",
        )
    if "Invalid MAP_KEY" in response.text:
        return ConnectorResult(status="error", message="FIRMS rejected MAP_KEY as invalid.")
    local_events = normalize_firms_csv(response.text, now, global_mode=False)
    # Even with a key, keep the global keyless pull so automatic regions still form.
    global_events, global_error = _fetch_global_events(client, now)
    merged: dict[str, NormalizedEvent] = {event.external_id: event for event in local_events}
    for event in global_events:
        if event.scope == "global":
            merged.setdefault(event.external_id, event)
    events = sorted(merged.values(), key=lambda event: event.observed_at, reverse=True)
    if not events:
        message = "FIRMS returned no VIIRS hotspots inside the AOI lookback."
        if global_error:
            message += f" Global keyless pull failed: {global_error}"
        return ConnectorResult(status="empty", message=message)
    message = f"{len(events)} thermal cluster(s) after 20 km / 2 h grouping."
    if global_error:
        message += f" Global keyless pull failed: {global_error}"
    return ConnectorResult(
        status="ok",
        message=message,
        events=events,
        fetched=len(events),
    )
