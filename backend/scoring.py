"""Corroboration scoring: one transparent rule, two confidence tiers.

Raw events stay unconfirmed. The alert builder groups point-located events
inside a spatial radius and time window, attaches AOI-scoped contextual feeds,
and promotes a cluster to ``multi-source`` only when two or more independent
source categories meet the rule. Seismic signals in a configured tectonic AOI
are carried as weak corroboration and never count toward the tier alone.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from typing import Any

from .config import (
    CATEGORY_META,
    CONVERGENCE_BONUS,
    PIR,
    RECENT_1H_BONUS,
    RECENT_3H_BONUS,
    RECENT_6H_BONUS,
    SCORE_WEIGHTS,
    TECTONIC_SEISMIC_WEIGHT,
    TIGHT_25KM_BONUS,
    TIGHT_50KM_BONUS,
    source_name,
)
from .normalize import (
    format_duration,
    from_iso,
    haversine_km,
    humanize_age,
    in_bbox,
    nearest_place,
    to_iso,
    utcnow,
)
from .regions import (
    GLOBAL_WATCH_REGION_ID,
    PRIMARY_REGION_ID,
    REGION_BY_ID,
    region_id_for_point,
)

CONTEXT_CATEGORIES = {"news", "outage"}
TITLE_NOUNS = {
    "thermal": "thermal anomaly",
    "news": "wire spike",
    "outage": "outage signal",
    "seismic": "seismic event",
    "maritime": "maritime signal",
    "air": "air track",
    "other": "signal",
}
CATEGORY_CAVEATS = {
    "thermal": (
        "A thermal anomaly is not a strike indicator. It may be a wildfire, "
        "gas flare, or industrial heat source."
    ),
    "seismic": "Shallow seismicity has natural and industrial causes; it is not a strike indicator.",
    "news": "A wire item or narrative spike reports claims; it does not verify the event.",
    "outage": "An outage signal can reflect maintenance, measurement gaps, or regional disruption.",
}


def _join_with_and(items: list[str]) -> str:
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f"{items[0]} and {items[1]}"
    return ", ".join(items[:-1]) + f", and {items[-1]}"


def _category_weight(category: str, aoi: dict[str, Any]) -> int:
    if category == "seismic" and aoi.get("tectonic_zone"):
        return TECTONIC_SEISMIC_WEIGHT
    return SCORE_WEIGHTS.get(category, SCORE_WEIGHTS["other"])


def _aoi_region_id(aoi: dict[str, Any]) -> str:
    for candidate in (aoi.get("region_id"), aoi.get("id")):
        if not isinstance(candidate, str) or not candidate:
            continue
        if candidate in REGION_BY_ID:
            return candidate
        for region_id, region in REGION_BY_ID.items():
            if region.get("pir_id") and region.get("pir_id") == candidate:
                return region_id
    return PRIMARY_REGION_ID


def _event_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "source": row["source"],
        "source_name": row["source_name"],
        "category": row["category"],
        "title": row["title"],
        "summary": row["summary"],
        "lat": row["lat"],
        "lon": row["lon"],
        "observed_at": from_iso(row["observed_at"]),
        "url": row["url"],
        "location_precision": row["location_precision"],
        "location_name": row["location_name"],
        "scope": row["scope"] if "scope" in row.keys() else "local",
        "raw": json.loads(row["raw_json"] or "{}"),
    }


def _seed_priority(event: dict[str, Any], aoi: dict[str, Any]) -> tuple[int, float, str]:
    """Prefer physically located, higher-weight events as cluster seeds."""
    located = 1 if event["location_precision"] == "point" else 0
    return (
        located,
        _category_weight(event["category"], aoi),
        event["observed_at"].timestamp(),
    )


def _cluster_points(
    point_events: list[dict[str, Any]],
    aoi: dict[str, Any],
    radius_km: float,
    window_hours: float,
) -> list[list[dict[str, Any]]]:
    """Greedy seed clusters. Every member is within radius/time of its seed."""
    remaining = sorted(point_events, key=lambda e: _seed_priority(e, aoi), reverse=True)
    clusters: list[list[dict[str, Any]]] = []
    window_seconds = window_hours * 3600
    while remaining:
        seed = remaining.pop(0)
        cluster = [seed]
        kept: list[dict[str, Any]] = []
        for candidate in remaining:
            distance = haversine_km(seed["lat"], seed["lon"], candidate["lat"], candidate["lon"])
            time_gap = abs((candidate["observed_at"] - seed["observed_at"]).total_seconds())
            if distance <= radius_km and time_gap <= window_seconds:
                cluster.append(candidate)
            else:
                kept.append(candidate)
        remaining = kept
        clusters.append(cluster)
    return clusters


def _context_region_id(event: dict[str, Any]) -> str:
    raw = event.get("raw")
    if isinstance(raw, dict):
        value = raw.get("region_id")
        if isinstance(value, str) and value in REGION_BY_ID:
            return value
    return ""


def _attach_context(
    clusters: list[list[dict[str, Any]]],
    context_events: list[dict[str, Any]],
    window_hours: float,
    aoi: dict[str, Any] | None = None,
) -> dict[int, list[dict[str, Any]]]:
    """Attach AOI-scoped feeds to the nearest eligible in-AOI point cluster in time."""
    aoi = aoi or PIR
    attached: dict[int, list[dict[str, Any]]] = {i: [] for i in range(len(clusters))}
    window_seconds = window_hours * 3600
    for event in sorted(context_events, key=lambda e: e["observed_at"], reverse=True):
        best_index = None
        best_gap = None
        for index, cluster in enumerate(clusters):
            # AOI-scoped feeds describe the PIR AOI only, and region-scoped
            # feeds describe one live area only. They must not corroborate
            # point clusters in another area (for example a CONUS contact).
            event_region = _context_region_id(event)
            if event_region:
                if not any(
                    region_id_for_point(item.get("lat"), item.get("lon")) == event_region
                    for item in cluster
                ):
                    continue
            elif not any(
                in_bbox(item.get("lat"), item.get("lon"), aoi.get("bbox"))
                for item in cluster
            ):
                continue
            reference_time = max(item["observed_at"] for item in cluster)
            gap = abs((event["observed_at"] - reference_time).total_seconds())
            if gap > window_seconds:
                continue
            # Prefer the closest cluster in time, then the stronger cluster.
            if best_gap is None or gap < best_gap:
                best_index = index
                best_gap = gap
        if best_index is not None:
            attached[best_index].append(event)
    return attached


def _make_alert(
    cluster: list[dict[str, Any]],
    context: list[dict[str, Any]],
    now: datetime,
    aoi: dict[str, Any],
) -> dict[str, Any]:
    events = sorted(cluster + context, key=lambda e: e["observed_at"], reverse=True)
    point_events = [event for event in cluster if event["location_precision"] == "point"]
    weak_categories = {"seismic"} if aoi.get("tectonic_zone") else set()
    categories = sorted(
        {event["category"] for event in events},
        key=lambda c: (_category_weight(c, aoi), c),
        reverse=True,
    )
    corroborating = [c for c in categories if c not in weak_categories]
    weak = [c for c in categories if c in weak_categories]
    tier = "multi-source" if len(corroborating) >= 2 else "unconfirmed"

    # Location: centroid of the point cluster, described by static gazetteer.
    lat = sum(event["lat"] for event in point_events) / len(point_events)
    lon = sum(event["lon"] for event in point_events) / len(point_events)
    location_name = nearest_place(lat, lon)
    if not in_bbox(lat, lon, aoi.get("bbox")):
        labels = [
            str(event.get("location_name") or "").strip()
            for event in point_events
        ]
        labels = [label for label in labels if label]
        location_name = labels[0] if labels else f"Outside PIR AOI ({lat:.2f}, {lon:.2f})"

    # Score ingredients.
    category_weights = {c: _category_weight(c, aoi) for c in categories}
    base = sum(category_weights.values())
    convergence = CONVERGENCE_BONUS if tier == "multi-source" else 0
    proximity = 0
    max_pair_km = 0.0
    if len(point_events) >= 2:
        for i, first in enumerate(point_events):
            for second in point_events[i + 1 :]:
                max_pair_km = max(
                    max_pair_km,
                    haversine_km(first["lat"], first["lon"], second["lat"], second["lon"]),
                )
        if max_pair_km <= 25:
            proximity = TIGHT_25KM_BONUS
        elif max_pair_km <= aoi["radius_km"]:
            proximity = TIGHT_50KM_BONUS
    newest_age = max(
        0.0, (now - max(event["observed_at"] for event in events)).total_seconds()
    )
    if newest_age <= 3600:
        recency = RECENT_1H_BONUS
    elif newest_age <= 3 * 3600:
        recency = RECENT_3H_BONUS
    elif newest_age <= 6 * 3600:
        recency = RECENT_6H_BONUS
    else:
        recency = 0
    raw_total = base + convergence + proximity + recency
    score = min(100, raw_total)

    # Primary category: strongest physical point category, then newest.
    primary_category = max(
        point_events, key=lambda e: (_category_weight(e["category"], aoi), e["observed_at"])
    )["category"]

    window_start = min(event["observed_at"] for event in events)
    window_end = max(event["observed_at"] for event in events)
    span = (window_end - window_start).total_seconds()

    # Title and summary.
    if tier == "multi-source":
        ordered_names = [TITLE_NOUNS.get(c, TITLE_NOUNS["other"]) for c in corroborating]
        title = f"Multi-source convergence: {_join_with_and(ordered_names)}"
        summary = (
            f"{_join_with_and([c for c in corroborating]).capitalize()} meet the PIR rule "
            f"within {format_duration(span)}. "
            + (
                "A nearby seismic event is carried as weak corroboration only. "
                if weak
                else ""
            )
            + "Treat this as a collection cue, not an attribution."
        )
    else:
        if len(point_events) >= 2:
            label = CATEGORY_META.get(primary_category, CATEGORY_META["other"])["label"]
            title = f"{label} cluster — {len(point_events)} nearby signals"
        else:
            title = point_events[0]["title"]
        caveat = CATEGORY_CAVEATS.get(primary_category, "Single-feed signal only.")
        summary = (
            "Single-source signal. No second independent feed meets the "
            f"{aoi['radius_km']:.0f} km / {aoi['window_hours']:.0f} h rule. {caveat}"
        )

    # Rationale bullets.
    rationale: list[str] = []
    if tier == "multi-source":
        rationale.append(
            f"{len(corroborating)} corroborating source types "
            f"({', '.join(corroborating)}) fall inside the {aoi['radius_km']:.0f} km / "
            f"{aoi['window_hours']:.0f} h rule."
        )
    elif weak and len(corroborating) == 1:
        rationale.append(
            f"Only one corroborating source type ({corroborating[0]}). "
            f"{', '.join(weak).capitalize()} does not count in this tectonic AOI."
        )
    else:
        rationale.append(
            "One source type is present. Raw signals stay unconfirmed until an "
            "independent feed converges."
        )
    # Per-category evidence lines.
    for category in categories:
        items = [event for event in events if event["category"] == category]
        sources = sorted({source_name(event["source"]) for event in items})
        if category == "thermal":
            hotspots = sum(int(event["raw"].get("hotspots", 1) or 1) for event in items)
            rationale.append(
                f"Thermal: {len(items)} clustered signal(s), {hotspots} VIIRS hotspot(s). "
                "Possible wildfire, flare, or industrial heat — not a strike attribution."
            )
        elif category == "seismic":
            affected = " Weak corroboration only; " + aoi["seismic_caveat"] if weak else ""
            rationale.append(f"Seismic: {len(items)} event(s) from {', '.join(sources)}.{affected}")
        elif category == "news":
            rationale.append(
                f"Wire: {len(items)} GDELT item(s). Multiple articles from one feed "
                "count as one source for tiering."
            )
        elif category == "outage":
            rationale.append(
                f"Outage: {len(items)} AOI-scoped signal(s) from {', '.join(sources)}. "
                "No point geometry, so it corroborates in time only."
            )
        else:
            rationale.append(f"{CATEGORY_META.get(category, CATEGORY_META['other'])['label']}: {len(items)} signal(s).")
    if len(point_events) >= 2:
        rationale.append(
            f"Point signals span {max_pair_km:.1f} km (proximity bonus {proximity:+d})."
        )
    deduped_total = sum(int(e["raw"].get("_deduped_count", 0) or 0) for e in point_events)
    if deduped_total > 0:
        rationale.append(
            f"Collapsed {deduped_total} duplicate mirrored report(s) of the same physical "
            "event so overlapping feeds do not double-count."
        )
    rationale.append(
        f"Timeline: {format_duration(span)} between first and latest contributing signal; "
        f"newest is {humanize_age(int(newest_age))} (recency bonus {recency:+d})."
    )
    rationale.append(
        "Independent feeds reduce single-feed error, but shared upstream reporting can "
        "still correlate. Absence of a feed is a data gap, not a negative finding."
    )

    source_ids = sorted({event["source"] for event in events})
    event_ids = sorted({event["id"] for event in events})
    digest = hashlib.sha1("|".join(event_ids).encode()).hexdigest()[:8].upper()
    alert_id = f"{'ALT' if tier == 'multi-source' else 'SIG'}-{digest}"

    return {
        "id": alert_id,
        "tier": tier,
        "score": score,
        "title": title,
        "summary": summary,
        "lat": lat,
        "lon": lon,
        "region_id": region_id_for_point(lat, lon) or GLOBAL_WATCH_REGION_ID,
        "location_name": location_name,
        "primary_category": primary_category,
        "categories": categories,
        "sources": source_ids,
        "event_ids": event_ids,
        "rationale": rationale,
        "score_breakdown": {
            "category_weights": category_weights,
            "base": base,
            "convergence": convergence,
            "proximity": proximity,
            "recency": recency,
            "raw_total": raw_total,
            "capped": raw_total > 100,
        },
        "window_start": to_iso(window_start),
        "window_end": to_iso(window_end),
        "radius_km": aoi["radius_km"],
        "window_hours": aoi["window_hours"],
        "newest_age_seconds": int(newest_age),
    }


def _make_context_alert(
    events: list[dict[str, Any]],
    now: datetime,
    aoi: dict[str, Any],
    region_id: str | None = None,
) -> dict[str, Any]:
    """Group leftover region- or AOI-scoped items from one feed as a signal.

    News and outage feeds have no point geometry here. They cannot form a
    spatial cluster on their own, but hiding them would make the live raw feed
    invisible. One source group stays explicitly unconfirmed.
    """
    events = sorted(events, key=lambda event: event["observed_at"], reverse=True)
    category = events[0]["category"]
    source = events[0]["source"]
    label = source_name(source)
    region = REGION_BY_ID.get(region_id) if region_id else None
    effective_aoi = region or aoi
    area_name = str(effective_aoi.get("aoi_name") or effective_aoi.get("name") or "")
    weight = _category_weight(category, effective_aoi)
    newest_age = max(
        0.0, (now - max(event["observed_at"] for event in events)).total_seconds()
    )
    if newest_age <= 3600:
        recency = RECENT_1H_BONUS
    elif newest_age <= 3 * 3600:
        recency = RECENT_3H_BONUS
    elif newest_age <= 6 * 3600:
        recency = RECENT_6H_BONUS
    else:
        recency = 0
    score = min(100, weight + recency)
    count = len(events)
    if region:
        if category == "news":
            title = f"{label} wire activity — {count} item(s) in {area_name}"
            summary = (
                f"Single-feed, region-scoped wire activity: {count} {label} item(s) in "
                f"{area_name} in the lookback. No point anchor meets the spatial rule and "
                "no second feed corroborates yet. Raw items are not confirmed events."
            )
        elif category == "outage":
            title = f"{label} outage signals — {count} item(s) in {area_name}"
            summary = (
                f"Single-feed, region-scoped outage activity: {count} {label} signal(s) in "
                f"{area_name} in the lookback. Country-level scope has no point geometry and "
                "no second feed corroborates yet."
            )
        else:
            title = f"{label} activity — {count} item(s) in {area_name}"
            summary = (
                f"Single-feed, region-scoped activity: {count} {label} item(s) in "
                f"{area_name} in the lookback. No point anchor meets the spatial rule and "
                "no second feed corroborates yet."
            )
        scope_phrase = f"region-scoped ({area_name})"
        location_name = f"{label} · {area_name}"
    elif category == "news":
        title = f"{label} wire activity — {count} AOI-scoped item{'s' if count != 1 else ''}"
        summary = (
            f"Single-feed, AOI-scoped wire activity: {count} {label} item(s) in the "
            "lookback. No point anchor meets the spatial rule and no second feed "
            "corroborates yet. Raw items are not confirmed events."
        )
        scope_phrase = "AOI-scoped"
        location_name = f"{label} · AOI-scoped"
    elif category == "outage":
        title = f"{label} outage signals — {count} AOI-scoped item{'s' if count != 1 else ''}"
        summary = (
            f"Single-feed, AOI-scoped outage activity: {count} {label} signal(s) in the "
            "lookback. Country-level scope has no point geometry and no second feed "
            "corroborates yet."
        )
        scope_phrase = "AOI-scoped"
        location_name = f"{label} · AOI-scoped"
    else:
        title = f"{label} activity — {count} AOI-scoped item{'s' if count != 1 else ''}"
        summary = (
            f"Single-feed, AOI-scoped activity: {count} {label} item(s) in the lookback. "
            "No point anchor meets the spatial rule and no second feed corroborates yet."
        )
        scope_phrase = "AOI-scoped"
        location_name = f"{label} · AOI-scoped"
    rationale = [
        (
            f"Single source type ({category}). The signal is {scope_phrase} and has no "
            "point geometry, so it cannot form a spatial cluster on its own."
        ),
        (
            f"{count} raw item(s) from {label} are stored. Repeated items from one feed "
            "count once for tiering."
        ),
        f"Newest item is {humanize_age(int(newest_age))} (recency bonus {recency:+d}).",
        (
            "Independent feeds reduce single-feed error. No second feed converged in the "
            "lookback; raw signals are not confirmed events."
        ),
    ]
    event_ids = sorted({event["id"] for event in events})
    digest = hashlib.sha1("|".join(event_ids).encode()).hexdigest()[:8].upper()
    window_start = min(event["observed_at"] for event in events)
    window_end = max(event["observed_at"] for event in events)
    return {
        "id": f"SIG-{digest}",
        "tier": "unconfirmed",
        "score": score,
        "title": title,
        "summary": summary,
        "lat": None,
        "lon": None,
        "region_id": region_id if region is not None else _aoi_region_id(aoi),
        "location_name": location_name,
        "primary_category": category,
        "categories": [category],
        "sources": [source],
        "event_ids": event_ids,
        "rationale": rationale,
        "score_breakdown": {
            "category_weights": {category: weight},
            "base": weight,
            "convergence": 0,
            "proximity": 0,
            "recency": recency,
            "raw_total": weight + recency,
            "capped": False,
        },
        "window_start": to_iso(window_start),
        "window_end": to_iso(window_end),
        "radius_km": effective_aoi["radius_km"],
        "window_hours": effective_aoi["window_hours"],
        "newest_age_seconds": int(newest_age),
    }


def _extract_icao24(event: dict[str, Any]) -> str:
    raw = event.get("raw") or {}
    for key in ("icao24", "hex"):
        val = str(raw.get(key) or "").strip().lower()
        if val:
            return val
    return ""


def _extract_mag(event: dict[str, Any]) -> float | None:
    raw = event.get("raw") or {}
    for key in ("mag", "magnitude"):
        val = raw.get(key)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                return None
    return None


def _deduplicate_physical_events(point_events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collapse mirrored reports of the same physical event across overlapping feeds.

    - Seismic (e.g. USGS + EMSC): within 30 km, 120 s, and magnitude delta <= 0.5.
    - Air (e.g. OpenSky + adsb.fi + adsb.lol): matching ICAO24/hex within 120 s.
    """
    ordered = sorted(point_events, key=lambda e: e["observed_at"].timestamp(), reverse=True)
    kept: list[dict[str, Any]] = []
    air_seen: dict[str, list[dict[str, Any]]] = {}
    seismic_kept: list[dict[str, Any]] = []

    for event in ordered:
        category = event.get("category")
        ts = event["observed_at"].timestamp()

        if category == "air":
            icao = _extract_icao24(event)
            if icao:
                matches = air_seen.get(icao) or []
                dup = next(
                    (
                        m
                        for m in matches
                        if m["source"] != event["source"]
                        and abs(m["observed_at"].timestamp() - ts) <= 120.0
                    ),
                    None,
                )
                if dup is not None:
                    dup["raw"] = dict(dup["raw"])
                    dup["raw"]["_deduped_count"] = int(dup["raw"].get("_deduped_count", 0)) + 1
                    merged = sorted(set(dup["raw"].get("_merged_sources", [dup["source"]])) | {event["source"]})
                    dup["raw"]["_merged_sources"] = merged
                    continue
                air_seen.setdefault(icao, []).append(event)
            kept.append(event)
            continue

        if category == "seismic":
            mag = _extract_mag(event)
            dup = None
            for existing in seismic_kept:
                if existing["source"] == event["source"]:
                    continue
                if abs(existing["observed_at"].timestamp() - ts) > 120.0:
                    continue
                ex_mag = _extract_mag(existing)
                if mag is not None and ex_mag is not None and abs(mag - ex_mag) > 0.5:
                    continue
                if (
                    haversine_km(existing["lat"], existing["lon"], event["lat"], event["lon"])
                    <= 30.0
                ):
                    dup = existing
                    break
            if dup is not None:
                dup["raw"] = dict(dup["raw"])
                dup["raw"]["_deduped_count"] = int(dup["raw"].get("_deduped_count", 0)) + 1
                merged = sorted(set(dup["raw"].get("_merged_sources", [dup["source"]])) | {event["source"]})
                dup["raw"]["_merged_sources"] = merged
                continue
            seismic_kept.append(event)
            kept.append(event)
            continue

        kept.append(event)

    return kept


def build_alerts_from_events(
    event_rows: list[sqlite3.Row],
    now: datetime | None = None,
    aoi: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Build scored alerts from event rows. Pure enough to unit test."""
    now = now or utcnow()
    aoi = aoi or PIR
    lookback_seconds = aoi["lookback_hours"] * 3600
    events = []
    for row in event_rows:
        event = _event_from_row(row)
        age = (now - event["observed_at"]).total_seconds()
        if age > lookback_seconds:
            continue
        if age < -300:  # tolerate five minutes of clock skew
            continue
        events.append(event)

    point_events = [
        event
        for event in events
        if event["location_precision"] == "point"
        and event["lat"] is not None
        and event["lon"] is not None
    ]
    point_ids = {event["id"] for event in point_events}
    point_events = _deduplicate_physical_events(point_events)
    context_events = [
        event
        for event in events
        if event["category"] in CONTEXT_CATEGORIES and event["id"] not in point_ids
    ]

    clusters = _cluster_points(
        point_events, aoi, float(aoi["radius_km"]), float(aoi["window_hours"])
    )
    attached = _attach_context(clusters, context_events, float(aoi["window_hours"]), aoi)
    alerts = [
        _make_alert(cluster, attached[index], now, aoi)
        for index, cluster in enumerate(clusters)
    ]
    attached_ids = {
        event["id"] for group in attached.values() for event in group
    }
    leftover_by_group: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in context_events:
        if event["id"] in attached_ids:
            continue
        group_key = (event["source"], _context_region_id(event))
        leftover_by_group.setdefault(group_key, []).append(event)
    for (_, region_id), group in leftover_by_group.items():
        alerts.append(_make_context_alert(group, now, aoi, region_id=region_id or None))
    alerts.sort(
        key=lambda alert: (
            1 if alert["tier"] == "multi-source" else 0,
            alert["score"],
            alert["window_end"],
        ),
        reverse=True,
    )
    return alerts
