"""Automatic regions from clustered global thermal and seismic events.

Global FIRMS thermal clusters and USGS/EMSC earthquake events are grouped in
space and time. When a cluster crosses the tension rule, an automatic region
is created with a stable id, a small bounding polygon, and a scored alert.
The region is a collection cue only: thermal is never a strike attribution,
and seismicity has natural and industrial causes.

Only events marked ``scope == "global"`` are used. Points inside the static
region packs stay in the local PIR scoring path.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timedelta
from typing import Any

from .config import CATEGORY_META
from .exposure import build_area_exposure
from .normalize import from_iso, haversine_km, to_iso, utcnow
from .regions import region_id_for_point

CLUSTER_RADIUS_KM = 120.0
CLUSTER_WINDOW_HOURS = 24.0
GLOBAL_LOOKBACK_HOURS = 24.0
TENSION_THRESHOLD = 55
CONTEXT_RADIUS_KM = 150.0
CONTEXT_LOOKBACK_HOURS = 48.0
PLACE_MERGE_RADIUS_KM = 350.0

def _region_limit() -> int:
    try:
        return max(1, min(10, int(os.getenv("LATTICE_MAX_DYNAMIC_REGIONS", "3"))))
    except ValueError:
        return 3


MAX_ACTIVE_REGIONS = _region_limit()
THERMAL_STRONG_HOTSPOTS = 8
THERMAL_STRONG_FRP_MW = 30.0
SEISMIC_STRONG_EVENTS = 4
SEISMIC_STRONG_MAGNITUDE = 5.5
REGION_TTL_HOURS = 24.0


def _parse_raw(value: str | None) -> dict[str, Any]:
    try:
        raw = json.loads(value or "{}")
    except (TypeError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _event_from_row(row: sqlite3.Row, now: datetime) -> dict[str, Any] | None:
    keys = row.keys()
    scope = row["scope"] if "scope" in keys else "local"
    if scope != "global":
        return None
    if row["category"] not in {"thermal", "seismic"}:
        return None
    lat, lon = row["lat"], row["lon"]
    if lat is None or lon is None or row["location_precision"] != "point":
        return None
    try:
        observed_at = from_iso(row["observed_at"])
    except (TypeError, ValueError):
        return None
    age = (now - observed_at).total_seconds()
    if age > GLOBAL_LOOKBACK_HOURS * 3600 or age < -300:
        return None
    if region_id_for_point(lat, lon):
        return None
    raw = _parse_raw(row["raw_json"])
    try:
        hotspots = int(raw.get("hotspots", 1) or 1)
    except (TypeError, ValueError):
        hotspots = 1
    try:
        max_frp = float(raw.get("max_frp_mw", 0) or 0)
    except (TypeError, ValueError):
        max_frp = 0.0
    try:
        magnitude = float(raw.get("magnitude", 0) or 0)
    except (TypeError, ValueError):
        magnitude = 0.0
    return {
        "id": row["id"],
        "source": row["source"],
        "source_name": row["source_name"],
        "category": row["category"],
        "title": row["title"],
        "lat": float(lat),
        "lon": float(lon),
        "observed_at": observed_at,
        "location_name": str(row["location_name"] or "").strip(),
        "hotspots": max(1, hotspots),
        "max_frp_mw": max(0.0, max_frp),
        "magnitude": max(0.0, magnitude),
    }


def _context_lookback_hours(item: dict[str, Any]) -> float:
    """Return the per-item context lookback, capped for slow daily feeds."""
    raw = item.get("raw") if isinstance(item.get("raw"), dict) else {}
    try:
        requested = float(raw.get("context_lookback_hours") or 0)
    except (TypeError, ValueError):
        requested = 0.0
    return min(336.0, max(float(CONTEXT_LOOKBACK_HOURS), requested))


def _context_event_from_row(row: sqlite3.Row, now: datetime) -> dict[str, Any] | None:
    """Return non-core global point context (natural hazards, news, etc.)."""
    keys = row.keys()
    scope = row["scope"] if "scope" in keys else "local"
    if scope != "global":
        return None
    if row["category"] in {"thermal", "seismic"}:
        return None
    lat, lon = row["lat"], row["lon"]
    if lat is None or lon is None or row["location_precision"] != "point":
        return None
    try:
        observed_at = from_iso(row["observed_at"])
    except (TypeError, ValueError):
        return None
    raw = _parse_raw(row["raw_json"])
    lookback_hours = _context_lookback_hours({"raw": raw})
    age = (now - observed_at).total_seconds()
    if age > lookback_hours * 3600 or age < -300:
        return None
    natural_hazard = bool(raw.get("natural_hazard"))
    hazard_type = str(raw.get("hazard_type") or "").strip()
    return {
        "id": row["id"],
        "source": row["source"],
        "source_name": row["source_name"],
        "category": row["category"],
        "title": row["title"],
        "lat": float(lat),
        "lon": float(lon),
        "observed_at": observed_at,
        "location_name": str(row["location_name"] or "").strip(),
        "natural_hazard": natural_hazard,
        "hazard_type": hazard_type,
        "raw": raw,
        "context_lookback_hours": lookback_hours,
    }


def _cluster_place_hint(cluster: list[dict[str, Any]]) -> str:
    for item in sorted(cluster, key=lambda entry: entry["observed_at"], reverse=True):
        label = str(item.get("location_name") or "").strip()
        if item.get("category") == "seismic" and label and label.lower() not in {
            "aoi point", "global thermal point",
        }:
            return " ".join(label.lower().split())
    return ""


def _merge_clusters(clusters: list[list[dict[str, Any]]]) -> list[list[dict[str, Any]]]:
    """Join clusters linked inside the radius/window or sharing a named place."""
    if len(clusters) <= 1:
        return clusters
    parent = list(range(len(clusters)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(first: int, second: int) -> None:
        root_a, root_b = find(first), find(second)
        if root_a != root_b:
            parent[root_b] = root_a

    window_seconds = CLUSTER_WINDOW_HOURS * 3600
    centers: list[tuple[float, float]] = []
    hints: list[str] = []
    for cluster in clusters:
        centers.append(
            (
                sum(item["lat"] for item in cluster) / len(cluster),
                sum(item["lon"] for item in cluster) / len(cluster),
            )
        )
        hints.append(_cluster_place_hint(cluster))
    for i in range(len(clusters)):
        for j in range(i + 1, len(clusters)):
            linked = False
            for first in clusters[i]:
                for second in clusters[j]:
                    if (
                        haversine_km(first["lat"], first["lon"], second["lat"], second["lon"])
                        <= CLUSTER_RADIUS_KM
                        and abs((first["observed_at"] - second["observed_at"]).total_seconds())
                        <= window_seconds
                    ):
                        linked = True
                        break
                if linked:
                    break
            if not linked and hints[i] and hints[i] == hints[j]:
                if haversine_km(
                    centers[i][0], centers[i][1], centers[j][0], centers[j][1]
                ) <= PLACE_MERGE_RADIUS_KM:
                    linked = True
            if linked:
                union(i, j)
    groups: dict[int, list[dict[str, Any]]] = {}
    for index, cluster in enumerate(clusters):
        groups.setdefault(find(index), []).extend(cluster)
    merged = list(groups.values())
    merged.sort(
        key=lambda cluster: max(item["observed_at"] for item in cluster),
        reverse=True,
    )
    return merged


def _cluster_events(events: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Greedy seed clusters inside 120 km and 24 h."""
    remaining = sorted(events, key=lambda item: item["observed_at"], reverse=True)
    clusters: list[list[dict[str, Any]]] = []
    window_seconds = CLUSTER_WINDOW_HOURS * 3600
    while remaining:
        seed = remaining.pop(0)
        cluster = [seed]
        kept: list[dict[str, Any]] = []
        for candidate in remaining:
            distance = haversine_km(seed["lat"], seed["lon"], candidate["lat"], candidate["lon"])
            time_gap = abs((candidate["observed_at"] - seed["observed_at"]).total_seconds())
            if distance <= CLUSTER_RADIUS_KM and time_gap <= window_seconds:
                cluster.append(candidate)
            else:
                kept.append(candidate)
        remaining = kept
        clusters.append(cluster)
    return clusters


def _fmt_lat_lon(lat: float, lon: float) -> str:
    return (
        f"{abs(lat):.1f}°{'N' if lat >= 0 else 'S'} "
        f"{abs(lon):.1f}°{'E' if lon >= 0 else 'W'}"
    )


def _region_id(lat: float, lon: float) -> str:
    lat_code = f"{abs(lat):.1f}{'n' if lat >= 0 else 's'}"
    lon_code = f"{abs(lon):.1f}{'e' if lon >= 0 else 'w'}"
    return f"auto_{lat_code}_{lon_code}".replace(".", "p")


def _bbox_polygon(
    points: list[tuple[float, float]],
) -> tuple[dict[str, float], list[list[float]], dict[str, float]]:
    lats = [point[0] for point in points]
    lons = [point[1] for point in points]
    min_lat, max_lat = min(lats), max(lats)
    min_lon, max_lon = min(lons), max(lons)
    lat_pad = max(0.35, (max_lat - min_lat) * 0.25)
    lon_pad = max(0.35, (max_lon - min_lon) * 0.25)
    south = max(-85.0, round(min_lat - lat_pad, 4))
    north = min(85.0, round(max_lat + lat_pad, 4))
    west = max(-180.0, round(min_lon - lon_pad, 4))
    east = min(180.0, round(max_lon + lon_pad, 4))
    bbox = {"west": west, "south": south, "east": east, "north": north}
    polygon = [
        [south, west],
        [south, east],
        [north, east],
        [north, west],
        [south, west],
    ]
    center = {
        "lat": round(sum(lats) / len(lats), 4),
        "lon": round(sum(lons) / len(lons), 4),
    }
    return bbox, polygon, center


def _shape_cluster(
    cluster: list[dict[str, Any]],
    now: datetime,
    context_events: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    thermal = [item for item in cluster if item["category"] == "thermal"]
    seismic = [item for item in cluster if item["category"] == "seismic"]
    if not thermal and not seismic:
        return None
    hotspots = sum(item["hotspots"] for item in thermal)
    max_frp = max((item["max_frp_mw"] for item in thermal), default=0.0)
    max_magnitude = max((item["magnitude"] for item in seismic), default=0.0)
    categories = sorted(
        {item["category"] for item in cluster},
        key=lambda name: (CATEGORY_META.get(name, {}).get("label", name), name),
    )
    core_ids = {item["id"] for item in cluster}
    core_latest = max(item["observed_at"] for item in cluster)
    attached: list[dict[str, Any]] = []
    for candidate in context_events or []:
        if candidate["id"] in core_ids:
            continue
        lookback_hours = _context_lookback_hours(candidate)
        if abs((candidate["observed_at"] - core_latest).total_seconds()) > lookback_hours * 3600:
            continue
        if any(
            haversine_km(item["lat"], item["lon"], candidate["lat"], candidate["lon"])
            <= CONTEXT_RADIUS_KM
            for item in cluster
        ):
            attached.append(candidate)
    attached.sort(key=lambda item: item["observed_at"], reverse=True)
    hazard_context = [item for item in attached if item.get("natural_hazard")]
    hazard_labels = sorted(
        {str(item.get("hazard_type") or "Natural hazard") for item in hazard_context}
    )
    sources = sorted({item["source"] for item in cluster} | {item["source"] for item in attached})
    event_ids = sorted(core_ids | {item["id"] for item in attached})

    thermal_strong = (
        hotspots >= THERMAL_STRONG_HOTSPOTS
        or max_frp >= THERMAL_STRONG_FRP_MW
    )
    seismic_strong = (
        len(seismic) >= SEISMIC_STRONG_EVENTS
        or max_magnitude >= SEISMIC_STRONG_MAGNITUDE
    )
    thermal_score = 0
    if thermal:
        thermal_score = min(
            60,
            20
            + min(30, hotspots * 2)
            + min(10, (len(thermal) - 1) * 3)
            + min(10, int(max_frp / 10.0))
            + (20 if thermal_strong else 0),
        )
    seismic_score = 0
    if seismic:
        seismic_score = min(
            60,
            15
            + min(20, int(max_magnitude * 3))
            + min(10, (len(seismic) - 1) * 3)
            + (25 if seismic_strong else 0),
        )
    multi_bonus = 20 if thermal and seismic else 0
    score = min(100, thermal_score + seismic_score + multi_bonus)

    if score < TENSION_THRESHOLD:
        return None

    points = [(item["lat"], item["lon"]) for item in cluster]
    bbox, polygon, center = _bbox_polygon(points)
    lat, lon = center["lat"], center["lon"]
    exposure = build_area_exposure(lat, lon)

    # Prefer a named seismic place for the label; fall back to coordinates.
    place = ""
    for item in sorted(cluster, key=lambda entry: entry["observed_at"], reverse=True):
        label = item["location_name"]
        if item["category"] == "seismic" and label:
            place = label
            break
    if not place:
        for item in cluster:
            label = item["location_name"]
            if label and label.lower() not in {"aoi point", "global thermal point"} \
                    and not label.lower().startswith("global thermal cluster"):
                place = label
                break
    if not place:
        place = _fmt_lat_lon(lat, lon)

    if thermal and seismic:
        name = f"Thermal and seismic cluster near {place}"
    elif thermal:
        name = f"Thermal cluster near {place}"
    else:
        name = f"Seismic cluster near {place}"

    places: list[dict[str, Any]] = []
    seen_names: set[str] = set()
    for item in sorted(cluster, key=lambda entry: entry["observed_at"], reverse=True):
        label = item["location_name"] or _fmt_lat_lon(item["lat"], item["lon"])
        if label in seen_names:
            continue
        seen_names.add(label)
        places.append({"name": label, "lat": round(item["lat"], 4), "lon": round(item["lon"], 4)})
        if len(places) >= 4:
            break

    rationale = [
        (
            f"Automatic cluster rule: {len(cluster)} global point event(s) from linked clusters "
            f"outside the static region packs (links: <= {CLUSTER_RADIUS_KM:.0f} km / "
            f"{CLUSTER_WINDOW_HOURS:.0f} h; same-place links up to {PLACE_MERGE_RADIUS_KM:.0f} km)."
        ),
    ]
    if thermal:
        rationale.append(
            f"Thermal: {len(thermal)} FIRMS thermal cluster(s), {hotspots} hotspot(s), "
            f"max FRP {max_frp:.1f} MW (component score {thermal_score})."
        )
    if seismic:
        rationale.append(
            f"Seismic: {len(seismic)} USGS/EMSC event(s), max magnitude M{max_magnitude:.1f} "
            f"(component score {seismic_score})."
        )
    if multi_bonus:
        rationale.append(
            f"Two independent source domains (thermal and seismic) add +{multi_bonus}; "
            f"tension score {score} crosses the {TENSION_THRESHOLD} threshold."
        )
    else:
        rationale.append(
            f"Single-domain cluster crosses the automatic region rule; tension score {score}."
        )
    if attached:
        windows = sorted(
            f"{item['source_name']} {_context_lookback_hours(item):.0f} h"
            for item in attached
        )
        rationale.append(
            f"Local context: {len(attached)} nearby point event(s) within {CONTEXT_RADIUS_KM:.0f} km "
            f"from {', '.join(sorted({item['source_name'] for item in attached}))} "
            f"(context windows: {'; '.join(windows)}). "
            "Context supports interpretation only and does not add to the tension score."
        )
    if hazard_labels:
        rationale.append(
            f"Natural hazard context: {', '.join(hazard_labels)} reported by "
            f"{', '.join(sorted({item['source_name'] for item in hazard_context}))}. "
            "Natural hazards are context only, not strike or conflict attributions."
        )
    rationale.append(
        "Collection cue only. Thermal anomalies can be wildfire, flare, or industrial heat; "
        "earthquakes have natural and industrial causes. Neither is a strike attribution."
    )

    window_start = min(item["observed_at"] for item in cluster)
    window_end = max(item["observed_at"] for item in cluster)
    expires_at = now + timedelta(hours=REGION_TTL_HOURS)

    metrics = {
        "event_count": len(cluster),
        "thermal_events": len(thermal),
        "thermal_hotspots": hotspots,
        "max_frp_mw": round(max_frp, 2),
        "seismic_events": len(seismic),
        "max_magnitude": round(max_magnitude, 2),
        "radius_km": CLUSTER_RADIUS_KM,
        "window_hours": CLUSTER_WINDOW_HOURS,
        "context_events": len(attached),
        "natural_hazard_context": bool(hazard_labels),
        "hazard_labels": hazard_labels,
        "context_radius_km": CONTEXT_RADIUS_KM,
    }

    return {
        "id": _region_id(lat, lon),
        "pir_id": None,
        "name": name,
        "kind": "dynamic",
        "enabled": True,
        "priority": score,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            f"What is driving the clustered thermal or seismic activity near {place} "
            "in the last 24 hours?"
        ),
        "intent": (
            "Automatic region created from global FIRMS and USGS/EMSC clusters when "
            "tension rises. Collection cue only, not a strike attribution."
        ),
        "aoi_name": name,
        "bbox": bbox,
        "center": center,
        "polygon": polygon,
        "places": places,
        "local_gaps": [
            "Automatic region uses global FIRMS VIIRS thermal clusters and USGS/EMSC "
            "earthquake summaries only. No imagery, vehicle, or strike-confirmation feed is included.",
            "Thermal anomalies are never classified as strikes; seismic events have natural "
            "and industrial causes. This region fades out when the cluster falls below threshold.",
            "Area exposure uses static reference data only. Nearby ports, airports, power "
            "plants, hospitals, and population show proximity, not operating status, damage, "
            "or a current census count.",
        ],
        "exposure": exposure,
        "score": score,
        "categories": categories,
        "sources": sources,
        "event_ids": event_ids,
        "metrics": metrics,
        "rationale": rationale,
        "window_start": to_iso(window_start),
        "window_end": to_iso(window_end),
        "created_at": to_iso(now),
        "updated_at": to_iso(now),
        "expires_at": to_iso(expires_at),
    }


def build_dynamic_regions(
    event_rows: list[sqlite3.Row],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Cluster global thermal/seismic rows and return active automatic regions."""
    now = now or utcnow()
    events = []
    context_events = []
    for row in event_rows:
        event = _event_from_row(row, now)
        if event is not None:
            events.append(event)
        context_event = _context_event_from_row(row, now)
        if context_event is not None:
            context_events.append(context_event)
    if not events:
        return []
    regions: list[dict[str, Any]] = []
    for cluster in _merge_clusters(_cluster_events(events)):
        region = _shape_cluster(cluster, now, context_events)
        if region is not None:
            regions.append(region)
    # Keep only the highest-scoring combinations. Lower-scoring clusters do
    # not create regions, alerts, or map layers.
    regions.sort(key=lambda region: (region["score"], region["window_end"]), reverse=True)
    regions = regions[:MAX_ACTIVE_REGIONS]
    seen: set[str] = set()
    for index, region in enumerate(regions):
        if region["id"] in seen:
            region["id"] = f"{region['id']}_{index}"
        seen.add(region["id"])
    return regions


def build_dynamic_alerts(
    regions: list[dict[str, Any]],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build one scored alert per automatic region so it appears on the map."""
    now = now or utcnow()
    alerts: list[dict[str, Any]] = []
    for region in regions:
        categories = list(region.get("categories") or [])
        metrics = region.get("metrics") or {}
        tile = "multi-source" if len(categories) >= 2 else "unconfirmed"
        title = f"Automatic region: {region['name']}"
        context_note = ""
        if metrics.get("context_events"):
            context_note = (
                f" Nearby context: {metrics['context_events']} event(s)"
                + (
                    f" including natural hazard labels ({', '.join(metrics.get('hazard_labels') or [])})"
                    if metrics.get("natural_hazard_context")
                    else ""
                )
                + "."
            )
        summary = (
            f"Automatic region from {metrics.get('event_count', 0)} clustered global "
            f"event(s): {metrics.get('thermal_hotspots', 0)} FIRMS hotspot(s) and "
            f"{metrics.get('seismic_events', 0)} USGS/EMSC earthquake event(s)."
            f"{context_note} Collection cue only; thermal is never a strike attribution."
        )
        digest = hashlib.sha1(f"dynamic|{region['id']}".encode()).hexdigest()[:8].upper()
        alert_id = f"{'ALT' if tile == 'multi-source' else 'SIG'}-{digest}"
        newest_age = max(
            0,
            int((now - from_iso(region["window_end"])).total_seconds()),
        )
        alerts.append(
            {
                "id": alert_id,
                "tier": tile,
                "score": int(region.get("score", 0)),
                "title": title,
                "summary": summary,
                "lat": region["center"]["lat"],
                "lon": region["center"]["lon"],
                "region_id": region["id"],
                "location_name": region["name"],
                "primary_category": "thermal" if "thermal" in categories else "seismic",
                "categories": categories,
                "sources": list(region.get("sources") or []),
                "event_ids": list(region.get("event_ids") or []),
                "rationale": list(region.get("rationale") or []),
                "score_breakdown": {
                    "category_weights": {
                        category: int(metrics.get(f"{category}_events", 0) or 0)
                        for category in categories
                    },
                    "base": int(region.get("score", 0)),
                    "convergence": 0,
                    "proximity": 0,
                    "recency": 0,
                    "raw_total": int(region.get("score", 0)),
                    "capped": False,
                },
                "window_start": region["window_start"],
                "window_end": region["window_end"],
                "radius_km": CLUSTER_RADIUS_KM,
                "window_hours": CLUSTER_WINDOW_HOURS,
                "newest_age_seconds": newest_age,
            }
        )
    return alerts
