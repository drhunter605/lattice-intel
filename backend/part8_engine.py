"""Part 8 dual-polarization radar filter and cross-domain fusion engine.

Pure functions over normalized radar/NWS rows and Part 1 event signals.
The caller persists readings and alerts; this module makes no network calls.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from .normalize import from_iso, haversine_km, in_bbox, to_iso
from .part8_config import (
    ALERT_LOOKBACK_HOURS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    CC_THRESHOLD,
    CONTEXT_DOMAINS,
    DOMAINS,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    MIN_REFLECTIVITY_DBZ,
    NWS_MAX_AGE_MINUTES,
    PHYSICAL_DOMAINS,
)

UTC = timezone.utc


def _dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return from_iso(str(value))


def _raw(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("raw")
    return raw if isinstance(raw, dict) else {}


def weather_context_for(
    radar_row: dict[str, Any],
    weather_rows: list[dict[str, Any]],
    *,
    max_age_minutes: int = NWS_MAX_AGE_MINUTES,
) -> dict[str, Any]:
    """Pick the nearest fresh NWS row for the radar station. Missing is unknown."""
    station = str(radar_row.get("station_id") or "")
    radar_dt = _dt(radar_row["observed_at"])
    best: dict[str, Any] | None = None
    best_gap: float | None = None
    for row in weather_rows:
        if str(row.get("station_id") or "") != station:
            continue
        gap = abs((_dt(row["observed_at"]) - radar_dt).total_seconds())
        if gap > max_age_minutes * 60:
            continue
        if best_gap is None or gap < best_gap:
            best, best_gap = row, gap
    if best is None:
        return {
            "status": "unknown",
            "fresh": False,
            "age_minutes": None,
            "events": [],
            "detail": (
                f"No NWS weather context for {station} within {max_age_minutes} min. "
                "Fail closed: the radar candidate is held."
            ),
        }
    status = str(best.get("weather_status") or "unknown")
    events = best.get("weather_events") or []
    names = ", ".join(
        str(event.get("event") or "") for event in events if isinstance(event, dict)
    )
    if status == "clear":
        detail = f"NWS context for {station} is clear (no active precipitation or storm alert)."
    elif status == "active":
        detail = f"Active NWS alert for {station}: {names or 'precipitation or storm alert'}."
    else:
        detail = f"NWS context for {station} has unknown status. Fail closed."
    return {
        "status": status,
        "fresh": True,
        "age_minutes": round((best_gap or 0.0) / 60.0, 1),
        "events": events,
        "detail": detail,
    }


def dual_pol_flag(row: dict[str, Any]) -> bool:
    """Apply the dual-polarization filter to one radar row."""
    cc = row.get("cc_value")
    reflectivity = row.get("reflectivity_dbz")
    if cc is None or reflectivity is None:
        return False
    try:
        flagged_gates = int(row.get("flagged_gates") or 0)
    except (TypeError, ValueError):
        flagged_gates = 0
    return (
        flagged_gates >= 1
        and float(cc) < CC_THRESHOLD
        and float(reflectivity) >= MIN_REFLECTIVITY_DBZ
    )


def evaluate_radar(
    observations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Return enriched radar rows, weather rows, and synthetic context rows."""
    radar_rows = [row for row in observations if str(row.get("kind") or "radar") == "radar"]
    weather_rows = [row for row in observations if str(row.get("kind")) == "nws_weather"]
    context_rows = [row for row in observations if str(row.get("kind")) == "demo_context"]
    enriched: list[dict[str, Any]] = []
    for original in sorted(radar_rows, key=lambda row: (_dt(row["observed_at"]), str(row["observation_id"]))):
        row = dict(original)
        row["raw"] = _raw(original)
        row["synthetic"] = bool(original.get("synthetic"))
        row["observed_at"] = to_iso(_dt(row["observed_at"]))
        context = weather_context_for(row, weather_rows)
        row["weather_status"] = context["status"]
        row["weather_fresh"] = context["fresh"]
        row["weather_age_minutes"] = context["age_minutes"]
        row["weather_events"] = context["events"]
        row["dual_pol_flag"] = dual_pol_flag(row)
        row["is_anomaly"] = bool(row["dual_pol_flag"])
        row["weather_detail"] = context["detail"]
        enriched.append(row)
    return enriched, weather_rows, context_rows


def _event_signal(event: dict[str, Any]) -> dict[str, Any] | None:
    category = str(event.get("category") or "")
    source = str(event.get("source") or "")
    lat, lon = event.get("lat"), event.get("lon")
    raw = event.get("raw") if isinstance(event.get("raw"), dict) else {}
    observed_at = event.get("observed_at")
    if not observed_at:
        return None
    synthetic = bool(raw.get("demo") or raw.get("synthetic"))
    base = {
        "signal_id": f"event:{event.get('id') or event.get('external_id')}",
        "source": source,
        "observed_at": _dt(observed_at),
        "lat": lat,
        "lon": lon,
        "title": str(event.get("title") or ""),
        "synthetic": synthetic,
        "contributor_type": "event",
        "raw": raw,
    }
    if category == "thermal" and lat is not None and lon is not None:
        return {
            **base,
            "domain": "thermal",
            "metric": "thermal_anomaly",
            "value": float(raw.get("max_frp_mw") or 1.0),
        }
    if category == "news" and source == "gdelt_doc":
        return {
            **base,
            "domain": "news",
            "metric": "gdelt_alert",
            "value": 1.0,
            "spatial_scope": "aoi_time_only",
        }
    if category == "air" and lat is not None and lon is not None:
        title = str(event.get("title") or "").lower()
        relevant = bool(
            raw.get("military")
            or raw.get("diverted")
            or raw.get("diversion")
            or raw.get("diversions")
            or "military" in title
            or "divert" in title
        )
        if not relevant:
            return None
        return {
            **base,
            "domain": "air",
            "metric": "flight_diversion",
            "value": float(raw.get("diversions") or 1.0),
        }
    return None


def context_signals(
    context_rows: list[dict[str, Any]],
    events: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build active cross-domain signals from demo rows and Part 1 events."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    signals: list[dict[str, Any]] = []
    for row in context_rows:
        raw = _raw(row)
        domain = str(raw.get("domain") or "")
        if domain not in CONTEXT_DOMAINS:
            continue
        try:
            observed = _dt(row["observed_at"])
        except (TypeError, ValueError):
            continue
        if observed < cutoff or observed > now + timedelta(minutes=10):
            continue
        value = raw.get("value")
        if value is None or float(value) <= 0:
            continue
        signals.append(
            {
                "signal_id": f"context:{row['observation_id']}",
                "source": str(raw.get("source") or "demo_synthetic"),
                "domain": domain,
                "metric": str(raw.get("metric") or domain),
                "value": float(value),
                "observed_at": observed,
                "lat": row.get("lat"),
                "lon": row.get("lon"),
                "title": str(raw.get("title") or domain),
                "synthetic": bool(row.get("synthetic")),
                "contributor_type": "demo_context",
                "raw": raw,
            }
        )
    for event in events:
        signal = _event_signal(event)
        if signal is None:
            continue
        if signal["observed_at"] < cutoff or signal["observed_at"] > now + timedelta(minutes=10):
            continue
        signals.append(signal)
    deduped: dict[str, dict[str, Any]] = {}
    for signal in signals:
        deduped.setdefault(str(signal["signal_id"]), signal)
    return list(deduped.values())


def _cluster_anomalies(
    flagged: list[dict[str, Any]],
    *,
    radius_km: float = ALIGNMENT_RADIUS_KM,
    window_minutes: int = ALIGNMENT_WINDOW_MINUTES,
) -> list[list[dict[str, Any]]]:
    remaining = sorted(flagged, key=lambda row: _dt(row["observed_at"]), reverse=True)
    clusters: list[list[dict[str, Any]]] = []
    window_seconds = window_minutes * 60
    while remaining:
        seed = remaining.pop(0)
        cluster = [seed]
        kept: list[dict[str, Any]] = []
        for candidate in remaining:
            distance = haversine_km(
                float(seed["lat"]), float(seed["lon"]),
                float(candidate["lat"]), float(candidate["lon"]),
            )
            time_gap = abs((_dt(candidate["observed_at"]) - _dt(seed["observed_at"])).total_seconds())
            if distance <= radius_km and time_gap <= window_seconds:
                cluster.append(candidate)
            else:
                kept.append(candidate)
        remaining = kept
        clusters.append(cluster)
    return clusters


def _aligned_signals_for(
    members: list[dict[str, Any]],
    signals: list[dict[str, Any]],
    *,
    centroid_lat: float,
    centroid_lon: float,
) -> list[dict[str, Any]]:
    window_seconds = ALIGNMENT_WINDOW_MINUTES * 60
    aligned: list[dict[str, Any]] = []
    for signal in signals:
        signal_dt = signal["observed_at"]
        time_gap = min(abs((signal_dt - _dt(m["observed_at"])).total_seconds()) for m in members)
        if time_gap > window_seconds:
            continue
        if signal.get("lat") is None or signal.get("lon") is None:
            if str(signal.get("domain")) == "news" and in_bbox(centroid_lat, centroid_lon):
                aligned.append(
                    {
                        **signal,
                        "distance_km": None,
                        "time_gap_minutes": round(time_gap / 60.0, 1),
                        "spatial_alignment": "aoi_time_only",
                    }
                )
            continue
        distances = [
            haversine_km(
                float(member["lat"]), float(member["lon"]),
                float(signal["lat"]), float(signal["lon"]),
            )
            for member in members
        ]
        min_distance = min(distances)
        if min_distance > ALIGNMENT_RADIUS_KM:
            continue
        aligned.append(
            {
                **signal,
                "distance_km": round(min_distance, 1),
                "time_gap_minutes": round(time_gap / 60.0, 1),
                "spatial_alignment": "within_radius",
            }
        )
    return aligned


def _disconfirmation_check(
    members: list[dict[str, Any]],
    domains: list[str],
    sources: list[str],
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    dual_pass = all(bool(member.get("dual_pol_flag")) for member in members)
    worst_cc = min(float(member.get("cc_value") or 0.0) for member in members)
    peak_ref = max(float(member.get("reflectivity_dbz") or 0.0) for member in members)
    checks.append(
        {
            "id": "dual_polarization_filter",
            "label": "Dual-polarization filter",
            "pass": dual_pass,
            "detail": (
                f"Peak reflectivity {peak_ref:.1f} dBZ, minimum CC {worst_cc:.3f}; "
                f"trigger is reflectivity >= {MIN_REFLECTIVITY_DBZ:.0f} dBZ and "
                f"CC < {CC_THRESHOLD:.2f}."
            ),
        }
    )

    statuses = {str(member.get("weather_status") or "unknown") for member in members}
    if "active" in statuses:
        names = sorted(
            {
                str(event.get("event") or "")
                for member in members
                for event in (member.get("weather_events") or [])
                if isinstance(event, dict)
            }
        )
        checks.append(
            {
                "id": "nws_weather_context",
                "label": "No active precipitation alert",
                "pass": False,
                "detail": (
                    "Active NWS precipitation or storm alert for the station: "
                    + (", ".join(name for name in names if name) or "precipitation or storm alert")
                    + ". Weather explains the return."
                ),
            }
        )
    elif "unknown" in statuses:
        checks.append(
            {
                "id": "nws_weather_context",
                "label": "No active precipitation alert",
                "pass": False,
                "detail": (
                    f"NWS weather context is missing or older than {NWS_MAX_AGE_MINUTES} min. "
                    "Fail closed: cannot rule out normal weather."
                ),
            }
        )
    else:
        checks.append(
            {
                "id": "nws_weather_context",
                "label": "No active precipitation alert",
                "pass": True,
                "detail": "Fresh NWS context is clear; no active precipitation or storm alert.",
            }
        )

    enough_domains = len(domains) >= MIN_INDEPENDENT_DOMAINS
    enough_sources = len(sources) >= MIN_CORROBORATING_SOURCES
    checks.append(
        {
            "id": "single_source_noise",
            "label": "Single-source noise suppression",
            "pass": enough_domains and enough_sources,
            "detail": (
                f"Aligned domains: {', '.join(domains) or 'none'} ({len(domains)}); "
                f"corroborated sources: {', '.join(sources) or 'none'} ({len(sources)}). "
                "Need at least 2 independent domains and 2 sources within 50 km / 60 min."
            ),
        }
    )
    checks.append(
        {
            "id": "free_public_only",
            "label": "Free public radar and weather inputs only",
            "pass": True,
            "detail": "No paid API key or restricted data is used. NEXRAD is read with unsigned S3 requests.",
        }
    )
    suppressed = [check for check in checks if check["pass"] is False]
    overall_pass = not suppressed
    return {
        "pass": overall_pass,
        "overall": "pass" if overall_pass else "fail",
        "checks": checks,
        "suppressed_reasons": [f"{c['label']}: {c['detail']}" for c in suppressed],
        "aligned_domains": domains,
        "aligned_sources": sources,
    }


def _confidence_score(
    members: list[dict[str, Any]],
    aligned: list[dict[str, Any]],
    domains: list[str],
    latest: datetime,
    now: datetime,
    overall_pass: bool,
) -> int:
    cc = min(float(member.get("cc_value") or 1.0) for member in members)
    cc_bonus = 10 if cc <= 0.5 else (6 if cc <= 0.65 else 3)
    located = [s for s in aligned if s.get("lat") is not None and s.get("lon") is not None]
    distances = [float(s["distance_km"]) for s in located if s.get("distance_km") is not None]
    if distances and min(distances) <= 25:
        spatial_bonus = 4
    elif distances:
        spatial_bonus = 2
    else:
        spatial_bonus = 0
    age = max(0.0, (now - latest).total_seconds())
    recency_bonus = 4 if age <= 3600 else (2 if age <= 6 * 3600 else 0)
    domain_bonus = 18 * min(len(domains), 4)
    score = 20 + domain_bonus + cc_bonus + spatial_bonus + recency_bonus
    if not overall_pass:
        score = min(score, 49)
    return int(max(0, min(100, round(score))))


def analyze(
    dataset: str,
    observations: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate radar rows, align domains, and return enriched rows and alerts."""
    now = now or datetime.now(UTC)
    radar_rows, weather_rows, context_rows = evaluate_radar(observations)
    signals = context_signals(context_rows, events or [], now=now)
    lookback_start = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    flagged = [
        row
        for row in radar_rows
        if row.get("dual_pol_flag")
        and row.get("lat") is not None
        and row.get("lon") is not None
        and lookback_start <= _dt(row["observed_at"]) <= now + timedelta(minutes=10)
    ]
    clusters = _cluster_anomalies(flagged)
    alerts: list[dict[str, Any]] = []
    for members in clusters:
        centroid_lat = round(sum(float(m["lat"]) for m in members) / len(members), 4)
        centroid_lon = round(sum(float(m["lon"]) for m in members) / len(members), 4)
        latest = max(_dt(m["observed_at"]) for m in members)
        anchor = min(
            members,
            key=lambda m: (float(m.get("cc_value") or 1.0), -float(m.get("reflectivity_dbz") or 0.0)),
        )
        aligned = _aligned_signals_for(
            members, signals, centroid_lat=centroid_lat, centroid_lon=centroid_lon
        )
        domains = sorted(
            {str(m["domain"]) if m.get("domain") else "radar" for m in members}
            | {str(s["domain"]) for s in aligned},
            key=lambda d: list(DOMAINS).index(d) if d in DOMAINS else 99,
        )
        sources = sorted(
            {str(m["source"]) if m.get("source") else "nexrad_level2" for m in members}
            | {str(s["source"]) for s in aligned}
        )
        checks = _disconfirmation_check(members, domains, sources)
        promoted = bool(checks["pass"])
        score = _confidence_score(members, aligned, domains, latest, now, promoted)
        station_id = str(anchor.get("station_id") or "")
        cc_value = round(min(float(m["cc_value"]) for m in members), 3)
        reflectivity_dbz = round(max(float(m["reflectivity_dbz"]) for m in members), 2)
        domain_labels = [str(DOMAINS.get(d, {}).get("label") or d) for d in domains]
        summary = (
            f"{station_id} radar return with CC {cc_value:.3f} and {reflectivity_dbz:.1f} dBZ "
            f"aligns with {len(domains)} domain(s) within {ALIGNMENT_RADIUS_KM:.0f} km / "
            f"{ALIGNMENT_WINDOW_MINUTES} min: {', '.join(domain_labels)}. "
            "Treat this as a collection cue, not confirmation of an event."
        )
        alert_id = "p8_" + hashlib.sha1(
            f"{dataset}|{to_iso(latest)}|{station_id}|{centroid_lat:.3f}|{centroid_lon:.3f}|"
            f"{','.join(domains)}".encode()
        ).hexdigest()[:16]
        contributors: list[dict[str, Any]] = []
        for member in members:
            contributors.append(
                {
                    "id": member["observation_id"],
                    "kind": "radar_return",
                    "source": "nexrad_level2",
                    "domain": "radar",
                    "station_id": member.get("station_id"),
                    "metric": "radar_dual_pol",
                    "value": member.get("reflectivity_dbz"),
                    "unit": "dBZ",
                    "cc_value": member.get("cc_value"),
                    "flagged_gates": member.get("flagged_gates"),
                    "observed_at": member["observed_at"],
                    "lat": member.get("lat"),
                    "lon": member.get("lon"),
                    "weather_status": member.get("weather_status"),
                    "synthetic": bool(member.get("synthetic")),
                    "title": str(_raw(member).get("title") or f"NEXRAD {member.get('station_id')}"),
                }
            )
        for signal in aligned:
            contributors.append(
                {
                    "id": signal.get("signal_id") or "",
                    "kind": "aligned_signal",
                    "source": signal.get("source"),
                    "domain": signal.get("domain"),
                    "metric": signal.get("metric"),
                    "value": signal.get("value"),
                    "observed_at": to_iso(signal["observed_at"]),
                    "lat": signal.get("lat"),
                    "lon": signal.get("lon"),
                    "distance_km": signal.get("distance_km"),
                    "time_gap_minutes": signal.get("time_gap_minutes"),
                    "spatial_alignment": signal.get("spatial_alignment"),
                    "synthetic": bool(signal.get("synthetic")),
                    "title": signal.get("title", ""),
                }
            )
        alerts.append(
            {
                "alert_id": alert_id,
                "dataset": dataset,
                "status": "promoted" if promoted else "suppressed",
                "promoted": promoted,
                "timestamp": to_iso(latest),
                "station_id": station_id,
                "lat": centroid_lat,
                "lon": centroid_lon,
                "cc_value": cc_value,
                "reflectivity_dbz": reflectivity_dbz,
                "corroborated_sources": sources,
                "domains": domains,
                "confidence_score": score,
                "disconfirmation_check": checks,
                "anchor_observation_id": anchor["observation_id"],
                "summary": summary,
                "contributors": contributors,
                "synthetic": bool(
                    any(bool(m.get("synthetic")) for m in members)
                    or any(bool(s.get("synthetic")) for s in aligned)
                ),
            }
        )
    alerts.sort(
        key=lambda alert: (
            0 if alert["promoted"] else 1,
            -int(alert["confidence_score"]),
            alert["timestamp"],
        )
    )
    return {
        "observations": radar_rows,
        "weather_rows": weather_rows,
        "context_rows": context_rows,
        "signals": signals,
        "flagged_count": len(flagged),
        "alerts": alerts,
        "promoted_alerts": [a for a in alerts if a["promoted"]],
        "suppressed_alerts": [a for a in alerts if not a["promoted"]],
    }
