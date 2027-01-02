"""NASA FIRMS VIIRS / MODIS thermal anomaly connector.

The keyless fallback reads the public global 24-hour CSVs for two VIIRS
satellites (NOAA-20 and NOAA-21) and MODIS (Aqua/Terra). The Suomi NPP CSV
path is skipped because it returns only a header row. Rows from all sources
are merged before clustering so one fire seen by two satellites becomes one
cluster with more hotspots.
"""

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
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
# Keyless global 24h CSV sources. Each file is polled with a 6-hour client TTL
# because the two VIIRS files are about 6.5 MB each and MODIS is about 0.6 MB.
FIRMS_KEYLESS_CSV_SOURCES: tuple[tuple[str, str], ...] = (
    (
        "NOAA-20 VIIRS",
        "https://firms.modaps.eosdis.nasa.gov/data/active_fire/"
        "noaa-20-viirs-c2/csv/J1_VIIRS_C2_Global_24h.csv",
    ),
    (
        "NOAA-21 VIIRS",
        "https://firms.modaps.eosdis.nasa.gov/data/active_fire/"
        "noaa-21-viirs-c2/csv/J2_VIIRS_C2_Global_24h.csv",
    ),
    (
        "MODIS C6.1",
        "https://firms.modaps.eosdis.nasa.gov/data/active_fire/"
        "modis-c6.1/csv/MODIS_C6_1_Global_24h.csv",
    ),
)
# Kept as a single-name alias for callers and tests that check the first file.
FIRMS_KEYLESS_CSV_URL = FIRMS_KEYLESS_CSV_SOURCES[0][1]
FIRMS_KEYLESS_CSV_URLS = tuple(url for _, url in FIRMS_KEYLESS_CSV_SOURCES)
FIRMS_KEYLESS_TTL_SECONDS = 6 * 3600
MAX_GLOBAL_THERMAL_CLUSTERS = 200
GLOBAL_CLUSTER_MIN_HOTSPOTS = 2
GLOBAL_CLUSTER_MIN_FRP_MW = 8.0
# A cluster with only low-confidence hotspots needs this much FRP to count.
GLOBAL_LOW_CONFIDENCE_MIN_FRP_MW = 15.0
LOW_CONFIDENCE_GLOBAL_MIN_FRP_MW = 5.0
_CLUSTER_CELL_DEG = 0.25

_SATELLITE_LABELS = {
    "N20": "NOAA-20 VIIRS",
    "J1": "NOAA-20 VIIRS",
    "N21": "NOAA-21 VIIRS",
    "J2": "NOAA-21 VIIRS",
    "N": "Suomi NPP VIIRS",
    "NPP": "Suomi NPP VIIRS",
    "A": "Aqua MODIS",
    "AQUA": "Aqua MODIS",
    "T": "Terra MODIS",
    "TERRA": "Terra MODIS",
}


def _confidence_class(value: Any) -> str:
    """Map VIIRS (l/n/h) and MODIS (0-100) confidence to low/nominal/high."""
    text = str(value or "").strip().lower()
    if text in {"l", "low"}:
        return "low"
    if text in {"n", "nominal"}:
        return "nominal"
    if text in {"h", "high"}:
        return "high"
    try:
        score = float(text)
    except (TypeError, ValueError):
        return "nominal"
    if score >= 80:
        return "high"
    if score >= 30:
        return "nominal"
    return "low"


def _satellite_label(value: Any, instrument: Any = "") -> str:
    code = str(value or "").strip()
    upper = code.upper()
    if upper in _SATELLITE_LABELS:
        return _SATELLITE_LABELS[upper]
    if code:
        if "MODIS" in instrument.upper() and "MODIS" not in upper:
            return f"{code} MODIS"
        return code
    if "MODIS" in str(instrument or "").upper():
        return "MODIS"
    return "VIIRS"


def _parse_observation(
    row: dict[str, str],
) -> tuple[datetime, float, float, float, str, str] | None:
    try:
        lat = float(row["latitude"])
        lon = float(row["longitude"])
        date_value = str(row["acq_date"]).strip()
        time_value = str(row["acq_time"]).strip().zfill(4)
        observed_at = datetime.strptime(
            f"{date_value} {time_value}", "%Y-%m-%d %H%M"
        ).replace(tzinfo=UTC)
        frp = float(row.get("frp") or 0)
        confidence = _confidence_class(row.get("confidence"))
        satellite = _satellite_label(row.get("satellite"), row.get("instrument"))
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


def _sensor_label(satellites: list[str]) -> str:
    has_modis = any("MODIS" in name for name in satellites)
    has_viirs = any("MODIS" not in name for name in satellites)
    if has_modis and has_viirs:
        return "VIIRS + MODIS"
    if has_modis:
        return "MODIS"
    return "VIIRS"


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
    satellites = sorted({item["satellite"] for item in cluster})
    sensor = _sensor_label(satellites)
    count = len(cluster)
    date_key = observed_at.strftime("%Y%m%d")
    # Stable within a day and ~1 km; updated clusters overwrite the same row.
    external_id = f"firms:{date_key}:{center_lat:.2f}:{center_lon:.2f}"
    if count == 1:
        title = f"{sensor} thermal anomaly — FRP {max_frp:.1f} MW"
    else:
        title = f"{sensor} thermal cluster — {count} hotspots"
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
        "satellites": satellites,
        "sensors": sensor,
        "context_lookback_hours": PIR["lookback_hours"] + 2,
    }
    if scope == "local":
        raw["bbox"] = PIR["bbox"]
    return NormalizedEvent(
        source="firms_viirs",
        external_id=external_id,
        category="thermal",
        title=title,
        summary=(
            f"{sensor} thermal anomalies grouped within 20 km. Max FRP {max_frp:.1f} MW; "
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


def _collect_hotspots(
    csv_text: str,
    now: datetime,
    *,
    global_mode: bool,
) -> list[dict[str, Any]]:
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
        # In the global view, drop weak low-confidence detections (sun glint,
        # hot roofs) before clustering so real fires rank higher.
        if (
            global_mode
            and confidence == "low"
            and frp < LOW_CONFIDENCE_GLOBAL_MIN_FRP_MW
        ):
            continue
        hotspots.append(
            {
                "lat": lat,
                "lon": lon,
                "frp": frp,
                "confidence": confidence,
                "satellite": satellite,
                "observed_at": observed_at,
            }
        )
    return hotspots


def _dedupe_hotspots(hotspots: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[Any, ...]] = set()
    unique: list[dict[str, Any]] = []
    for item in hotspots:
        key = (
            item["observed_at"],
            round(item["lat"], 5),
            round(item["lon"], 5),
            round(item["frp"], 2),
            item["satellite"],
        )
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique


def _events_from_hotspots(
    hotspots: list[dict[str, Any]],
    *,
    global_mode: bool,
) -> list[NormalizedEvent]:
    hotspots = _dedupe_hotspots(hotspots)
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
            if (
                count < GLOBAL_CLUSTER_MIN_HOTSPOTS
                and max_frp < GLOBAL_CLUSTER_MIN_FRP_MW
            ):
                continue
            has_strong_confidence = any(
                item["confidence"] in {"nominal", "high"} for item in cluster
            )
            if not has_strong_confidence and max_frp < GLOBAL_LOW_CONFIDENCE_MIN_FRP_MW:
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


def normalize_firms_csv(
    csv_text: str,
    now: datetime | None = None,
    *,
    global_mode: bool = False,
) -> list[NormalizedEvent]:
    """Turn one raw FIRMS CSV into clustered normalized thermal events."""
    now = now or utcnow()
    hotspots = _collect_hotspots(csv_text, now, global_mode=global_mode)
    return _events_from_hotspots(hotspots, global_mode=global_mode)


def normalize_firms_csv_sources(
    csv_texts: list[str],
    now: datetime | None = None,
    *,
    global_mode: bool = False,
) -> list[NormalizedEvent]:
    """Merge rows from several FIRMS CSVs before clustering them together."""
    now = now or utcnow()
    hotspots: list[dict[str, Any]] = []
    for csv_text in csv_texts:
        hotspots.extend(_collect_hotspots(csv_text, now, global_mode=global_mode))
    return _events_from_hotspots(hotspots, global_mode=global_mode)


def _fetch_keyless_global(
    client: HttpClient,
    now: datetime,
) -> tuple[list[NormalizedEvent], list[str], int]:
    """Pull every keyless global 24h CSV and return merged events."""
    texts: list[str] = []
    failures: list[str] = []
    for label, url in FIRMS_KEYLESS_CSV_SOURCES:
        try:
            response = client.fetch_with_guard(
                "firms_viirs", url, None, FIRMS_KEYLESS_TTL_SECONDS
            )
        except Exception as exc:
            failures.append(f"{label}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        if response.status_code >= 400:
            reason = guard_pause_reason(response) or f"HTTP {response.status_code}"
            failures.append(f"{label}: {reason}")
            if str(getattr(response, "error", "") or "") == "circuit_open":
                break
            continue
        if "Invalid MAP_KEY" in response.text:
            failures.append(f"{label}: rejected MAP_KEY")
            continue
        if not response.text.strip():
            failures.append(f"{label}: empty body")
            continue
        texts.append(response.text)
    if not texts:
        return [], failures, 0
    events = normalize_firms_csv_sources(texts, now, global_mode=True)
    return events, failures, len(texts)


def fetch_firms(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    keyless = not FIRMS_MAP_KEY
    if keyless:
        events, failures, ok_count = _fetch_keyless_global(client, now)
        if ok_count == 0:
            detail = "; ".join(failures)[:300] or "no keyless file returned data"
            return ConnectorResult(
                status="error",
                message=(
                    f"All keyless FIRMS global 24h CSVs failed ({detail}). "
                    "A free FIRMS_MAP_KEY can use the smaller area query."
                ),
            )
        if not events:
            return ConnectorResult(
                status="empty",
                message=(
                    "FIRMS returned no thermal hotspots inside the lookback. "
                    f"Sources: {ok_count} keyless global 24h CSV(s) "
                    "(NOAA-20 VIIRS, NOAA-21 VIIRS, MODIS)."
                ),
            )
        message = (
            f"{len(events)} thermal cluster(s) after 20 km / 2 h grouping from "
            f"{ok_count} keyless global 24h CSV source(s) "
            "(NOAA-20 VIIRS, NOAA-21 VIIRS, MODIS; local AOI plus significant "
            "global clusters)."
        )
        if failures:
            message += f" Partial failure: {'; '.join(failures)[:220]}."
        return ConnectorResult(
            status="ok",
            message=message,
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
    global_events, failures, ok_count = _fetch_keyless_global(client, now)
    merged: dict[str, NormalizedEvent] = {event.external_id: event for event in local_events}
    for event in global_events:
        if event.scope == "global":
            merged.setdefault(event.external_id, event)
    events = sorted(merged.values(), key=lambda event: event.observed_at, reverse=True)
    global_error = "; ".join(failures)[:220] if ok_count == 0 and failures else ""
    if not events:
        message = "FIRMS returned no thermal hotspots inside the AOI lookback."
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
