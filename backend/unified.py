"""Unify promoted Part 7/8/9 alerts into the main live alert stream.

Part 7 (proxy fusion), Part 8 (radar proxy), and Part 9 (context proxy) keep
their detailed tables and endpoints. This adapter copies only their promoted
cues into the main alert shape so one live map, list, and brief show them.
"""

from __future__ import annotations

import hashlib
from datetime import datetime
from typing import Any

from .config import PIR
from .normalize import from_iso, in_bbox, nearest_place, to_iso, utcnow
from .regions import GLOBAL_WATCH_REGION_ID, PRIMARY_REGION_ID, region_id_for_point

DOMAIN_CATEGORY = {
    "seismic": "seismic",
    "thermal": "thermal",
    "news": "news",
    "air": "air",
    "rf": "outage",
    "outage": "outage",
    "maritime": "maritime",
}
SOURCE_ALIASES = {
    "open_meteo_pressure": "baro_pressure",
    "lightning_potential": "open_meteo_lightning",
}
PROGRAM_LABEL = {
    "part7": "Part 7 cross-domain proxy",
    "part8": "Part 8 radar proxy",
    "part9": "Part 9 context proxy",
}


def _source_ids(alert: dict[str, Any]) -> list[str]:
    raw: list[str] = []
    for key in ("proxy_sources", "corroborated_sources", "trigger_sources", "sources"):
        value = alert.get(key)
        if isinstance(value, list):
            raw.extend(str(item) for item in value if item)
    for contributor in alert.get("contributors") or []:
        if isinstance(contributor, dict) and contributor.get("source"):
            raw.append(str(contributor["source"]))
    mapped = []
    for item in raw:
        item = SOURCE_ALIASES.get(item, item)
        if item and not item.startswith("demo_") and item not in mapped:
            mapped.append(item)
    return sorted(mapped)


def _categories(domains: list[str]) -> list[str]:
    categories = {
        DOMAIN_CATEGORY.get(str(domain).lower(), "other")
        for domain in domains
    }
    if not categories:
        categories.add("other")
    return sorted(categories)


def _contributors(alert: dict[str, Any], limit: int = 25) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in alert.get("contributors") or []:
        if not isinstance(item, dict):
            continue
        copy = dict(item)
        domain = str(copy.get("domain") or "").lower()
        copy["category"] = DOMAIN_CATEGORY.get(domain, "other")
        rows.append(copy)
        if len(rows) >= limit:
            break
    return rows


def _region_for(
    lat: float | None,
    lon: float | None,
    dynamic_regions: list[dict[str, Any]] | None,
) -> str:
    if lat is None or lon is None:
        return PRIMARY_REGION_ID
    static = region_id_for_point(lat, lon)
    if static:
        return static
    for region in dynamic_regions or []:
        bbox = region.get("bbox") or {}
        try:
            if (
                float(bbox["south"]) <= lat <= float(bbox["north"])
                and float(bbox["west"]) <= lon <= float(bbox["east"])
            ):
                return str(region["id"])
        except (KeyError, TypeError, ValueError):
            continue
    return GLOBAL_WATCH_REGION_ID


def _timestamp(value: Any, fallback: datetime) -> str:
    if isinstance(value, str) and value.strip():
        try:
            return to_iso(from_iso(value))
        except (TypeError, ValueError):
            pass
    return to_iso(fallback)


def _location_name(alert: dict[str, Any], lat: float | None, lon: float | None) -> str:
    explicit = str(alert.get("location_name") or "").strip()
    station = str(alert.get("station_id") or "").strip()
    if explicit:
        return f"{explicit} ({station})" if station and station not in explicit else explicit
    if station:
        return f"Station {station}"
    if lat is not None and lon is not None:
        if in_bbox(lat, lon, PIR.get("bbox")):
            return nearest_place(lat, lon)
        return f"{lat:.2f}, {lon:.2f}"
    return "AOI-scoped (Part 7/8/9)"


def _rationale(program: str, alert: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    summary = str(alert.get("summary") or "").strip()
    if summary:
        lines.append(summary)
    for key in ("domain_labels", "domains", "coverage_detail", "notice_status"):
        value = alert.get(key)
        if isinstance(value, list) and value:
            lines.append(f"{key.replace('_', ' ').title()}: {', '.join(str(item) for item in value)}.")
        elif isinstance(value, str) and value and key not in {"summary"}:
            lines.append(f"{key.replace('_', ' ').title()}: {value}.")
    checks = alert.get("disconfirmation_check")
    if isinstance(checks, dict):
        checks = checks.get("checks")
    if isinstance(checks, list):
        for check in checks:
            if not isinstance(check, dict):
                continue
            label = str(check.get("label") or check.get("id") or "check")
            detail = str(check.get("detail") or "").strip()
            if detail:
                lines.append(f"{label}: {detail}")
    lines.append(
        f"Promoted by {PROGRAM_LABEL.get(program, program)} under its own rule. "
        "This remains a collection cue, not confirmation or attribution."
    )
    return lines[:10]


def unify_part_alerts(
    part7_alerts: list[dict[str, Any]] | None,
    part8_alerts: list[dict[str, Any]] | None,
    part9_alerts: list[dict[str, Any]] | None,
    *,
    now: datetime | None = None,
    dynamic_regions: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Convert promoted Part 7/8/9 alerts to the main alert shape."""
    now = now or utcnow()
    groups = (
        ("part7", part7_alerts or []),
        ("part8", part8_alerts or []),
        ("part9", part9_alerts or []),
    )
    unified: list[dict[str, Any]] = []
    for program, alerts in groups:
        for alert in alerts:
            if not isinstance(alert, dict):
                continue
            if alert.get("status") == "suppressed" or alert.get("promoted") is False:
                continue
            raw_id = str(alert.get("alert_id") or alert.get("id") or "").strip()
            if not raw_id:
                continue
            lat = alert.get("lat")
            lon = alert.get("lon")
            try:
                lat = float(lat) if lat is not None else None
                lon = float(lon) if lon is not None else None
            except (TypeError, ValueError):
                lat = lon = None
            domains = [str(item) for item in (alert.get("domains") or []) if item]
            sources = _source_ids(alert)
            if not sources:
                sources = ["other"]
            categories = _categories(domains)
            contributors = _contributors(alert)
            score = alert.get("confidence_score")
            try:
                score_int = int(round(float(score if score is not None else 70)))
            except (TypeError, ValueError):
                score_int = 70
            score_int = max(0, min(100, score_int))
            timestamp = _timestamp(alert.get("timestamp"), now)
            digest = hashlib.sha1(f"{program}|{raw_id}".encode()).hexdigest()[:8].upper()
            alert_id = f"ALT-{program.upper()}-{digest}"
            domain_text = ", ".join(domains) if domains else ", ".join(categories)
            if program == "part8":
                station = str(alert.get("station_id") or "").strip()
                title = f"Part 8 radar cue{(' — ' + station) if station else ''}: {domain_text}"
            elif program == "part7":
                title = f"Part 7 proxy cue: {domain_text}"
            else:
                place = str(alert.get("location_name") or "").strip()
                title = f"Part 9 context cue{(' — ' + place) if place else ''}: {domain_text}"
            primary_category = categories[0] if categories else "other"
            # Prefer a physically meaningful primary category for the UI color.
            for candidate in ("thermal", "seismic", "air", "news", "outage", "maritime"):
                if candidate in categories:
                    primary_category = candidate
                    break
            place_name = _location_name(alert, lat, lon)
            unified.append(
                {
                    "id": alert_id,
                    "tier": "multi-source",
                    "score": score_int,
                    "title": title[:300],
                    "summary": str(alert.get("summary") or "")[:900],
                    "lat": lat,
                    "lon": lon,
                    "region_id": _region_for(lat, lon, dynamic_regions),
                    "location_name": place_name,
                    "primary_category": primary_category,
                    "categories": categories,
                    "sources": sources,
                    "event_ids": [],
                    "contributors": contributors,
                    "rationale": _rationale(program, alert),
                    "score_breakdown": {
                        "program": program,
                        "domains": domains,
                        "category_weights": {category: 0 for category in categories},
                        "base": score_int,
                        "convergence": 0,
                        "proximity": 0,
                        "recency": 0,
                        "raw_total": score_int,
                        "capped": False,
                    },
                    "window_start": timestamp,
                    "window_end": timestamp,
                    "radius_km": float(alert.get("radius_km") or 50.0),
                    "window_hours": float(alert.get("window_hours") or 6.0),
                    "newest_age_seconds": max(0, int((now - from_iso(timestamp)).total_seconds())),
                }
            )
    unified.sort(key=lambda item: (item["score"], item["window_end"]), reverse=True)
    return unified
