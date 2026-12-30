"""Part 9 context fusion engine.

Pure functions over context observations, Part 1 events, AIS rows, and radar
rows. No network calls. Promotes only when two or more independent domains and
two or more sources align inside 50 km / 60 minutes, with no lightning or
active-notice suppression.
"""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta, timezone
from typing import Any

from .normalize import from_iso, haversine_km, in_bbox, to_iso
from .part9_config import (
    ALERT_LOOKBACK_HOURS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    MIN_BASELINE_DAYS,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    ROLLING_BASELINE_DAYS,
    SIGMA_THRESHOLD,
    STATIC_THRESHOLDS,
    TRIGGER_DOMAINS,
)

UTC = timezone.utc


def _dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return from_iso(str(value))


def _raw(row: dict[str, Any]) -> dict[str, Any]:
    raw = row.get("raw")
    if not isinstance(raw, dict):
        try:
            import json

            raw = json.loads(row.get("raw_json") or "{}")
        except (TypeError, ValueError):
            raw = {}
    return raw if isinstance(raw, dict) else {}


def event_signal(event: dict[str, Any]) -> dict[str, Any] | None:
    """Convert a Part 1 event into a cross-domain physical signal."""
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
        if relevant:
            return {
                **base,
                "domain": "air",
                "metric": "flight_military_or_diverted",
                "value": float(raw.get("diversions") or 1.0),
            }
    if category == "seismic" and lat is not None and lon is not None:
        return {
            **base,
            "domain": "seismic",
            "metric": "earthquake",
            "value": float(raw.get("magnitude") or 1.0),
        }
    if category in {"maritime", "pressure", "rf", "radar"} and lat is not None and lon is not None:
        metric = {
            "maritime": "ais_gap",
            "pressure": "surface_pressure",
            "rf": "gnss_scintillation_index",
            "radar": "radar_return",
        }[category]
        return {**base, "domain": category, "metric": metric, "value": 1.0}
    return None


def _ais_signals(
    ais_anomalies: list[dict[str, Any]],
    ais_points: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_track: dict[str, list[dict[str, Any]]] = {}
    for point in ais_points:
        if point.get("lat") is None or point.get("lon") is None:
            continue
        by_track.setdefault(str(point.get("track_id") or ""), []).append(point)
    signals: list[dict[str, Any]] = []
    for anomaly in ais_anomalies:
        track_points = by_track.get(str(anomaly.get("track_id") or ""), [])
        if not track_points:
            continue
        stamp = anomaly.get("to_time") or anomaly.get("from_time") or anomaly.get("detected_at")
        try:
            anomaly_dt = _dt(stamp)
        except (TypeError, ValueError):
            continue
        nearest = min(
            track_points,
            key=lambda p: abs((_dt(p["observed_at"]) - anomaly_dt).total_seconds()),
        )
        raw_point = nearest.get("raw") if isinstance(nearest.get("raw"), dict) else {}
        signals.append(
            {
                "signal_id": f"ais:{anomaly.get('anomaly_id')}",
                "source": "part3_ais_gate",
                "domain": "maritime",
                "metric": "ais_gap",
                "value": 1.0,
                "observed_at": anomaly_dt,
                "lat": float(nearest["lat"]),
                "lon": float(nearest["lon"]),
                "title": f"AIS {anomaly.get('category', 'anomaly')}: {anomaly.get('kind', 'gap')}",
                "synthetic": bool(raw_point.get("synthetic") or raw_point.get("demo")),
                "contributor_type": "ais_anomaly",
                "raw": {
                    "anomaly_id": anomaly.get("anomaly_id"),
                    "kind": anomaly.get("kind"),
                    "category": anomaly.get("category"),
                },
            }
        )
    return signals


def physical_signals(
    events: list[dict[str, Any]],
    ais_anomalies: list[dict[str, Any]] | None = None,
    ais_points: list[dict[str, Any]] | None = None,
    radar_observations: list[dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build physical cross-domain signals from existing free feeds."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    signals: list[dict[str, Any]] = []
    for event in events:
        signal = event_signal(event)
        if signal is None:
            continue
        if signal["observed_at"] < cutoff or signal["observed_at"] > now + timedelta(minutes=10):
            continue
        signals.append(signal)
    signals.extend(_ais_signals(ais_anomalies or [], ais_points or []))
    for row in radar_observations or []:
        if abs(float(row.get("cc_value") or 1.0)) >= 0.80:
            continue
        if str(row.get("kind") or "") != "radar":
            continue
        if row.get("weather_status") == "active":
            continue
        try:
            observed = _dt(row["observed_at"])
        except (TypeError, ValueError):
            continue
        if observed < cutoff or observed > now + timedelta(minutes=10):
            continue
        if row.get("lat") is None or row.get("lon") is None:
            continue
        signals.append(
            {
                "signal_id": f"radar:{row.get('observation_id')}",
                "source": "nexrad_level2",
                "domain": "radar",
                "metric": "dual_pol_return",
                "value": float(row.get("reflectivity_dbz") or 1.0),
                "observed_at": observed,
                "lat": float(row["lat"]),
                "lon": float(row["lon"]),
                "title": f"NEXRAD low-CC return {row.get('station_id')}",
                "synthetic": bool(row.get("synthetic")),
                "contributor_type": "radar",
                "raw": {"station_id": row.get("station_id"), "cc_value": row.get("cc_value")},
            }
        )
    deduped: dict[str, dict[str, Any]] = {}
    for signal in signals:
        if signal["observed_at"] < cutoff:
            continue
        deduped.setdefault(str(signal["signal_id"]), signal)
    return list(deduped.values())


def rolling_baseline(
    history: list[dict[str, Any]],
    *,
    now: datetime,
    metric: str,
    location_id: str,
    source: str | None = None,
    exclude_recent_hours: int = 24,
) -> dict[str, Any]:
    """Compute a rolling 30-day baseline from older context rows."""
    start = now - timedelta(days=ROLLING_BASELINE_DAYS + 1)
    end = now - timedelta(hours=exclude_recent_hours)
    values: list[float] = []
    days: set[str] = set()
    for row in history:
        if str(row.get("metric") or "") != metric:
            continue
        if str(row.get("location_id") or "") != location_id:
            continue
        if source is not None and str(row.get("source") or "") != source:
            continue
        if row.get("value") is None:
            continue
        try:
            observed = _dt(row["observed_at"])
        except (TypeError, ValueError):
            continue
        if observed < start or observed > end:
            continue
        values.append(float(row["value"]))
        days.add(observed.date().isoformat())
    if not values:
        return {
            "baseline_mode": "static",
            "baseline_mean": None,
            "baseline_std": None,
            "baseline_days": 0,
            "baseline_samples": 0,
            "baseline_values": [],
        }
    mean = sum(values) / len(values)
    variance = sum((value - mean) ** 2 for value in values) / len(values)
    return {
        "baseline_mode": "rolling" if len(days) >= MIN_BASELINE_DAYS else "static",
        "baseline_mean": round(mean, 4),
        "baseline_std": round(math.sqrt(variance), 4),
        "baseline_days": len(days),
        "baseline_samples": len(values),
        "baseline_values": values,
    }


def evaluate_anomaly(
    row: dict[str, Any],
    *,
    history: list[dict[str, Any]],
    now: datetime,
) -> dict[str, Any] | None:
    """Evaluate one trigger observation against rolling baseline or static threshold."""
    metric = str(row.get("metric") or "")
    domain = str(row.get("domain") or "")
    if domain not in TRIGGER_DOMAINS or metric not in STATIC_THRESHOLDS:
        return None
    if row.get("value") is None:
        return None
    value = float(row["value"])
    config = STATIC_THRESHOLDS[metric]
    direction = str(config.get("direction") or "high")
    static_threshold = float(config["static_threshold"])
    raw = dict(_raw(row))
    location_id = str(row.get("location_id") or "")
    source = str(row.get("source") or "")
    baseline = rolling_baseline(
        history, now=now, metric=metric, location_id=location_id, source=source or None
    )
    mean = baseline.get("baseline_mean")
    std = baseline.get("baseline_std")
    mode = str(baseline["baseline_mode"])
    z_score: float | None = None
    flagged = False
    threshold = static_threshold
    reason = ""
    if mode == "rolling" and mean is not None and std is not None and std > 0:
        z_score = (value - float(mean)) / float(std)
        if direction == "below":
            flagged = z_score <= -SIGMA_THRESHOLD
            threshold = float(mean) - SIGMA_THRESHOLD * float(std)
            reason = (
                f"value {value:.2f} is {abs(z_score):.2f} sigma below the rolling 30-day "
                f"mean {float(mean):.2f} (std {float(std):.2f}); threshold is 2.5 sigma."
            )
        else:
            flagged = z_score >= SIGMA_THRESHOLD
            threshold = float(mean) + SIGMA_THRESHOLD * float(std)
            reason = (
                f"value {value:.2f} is {z_score:.2f} sigma above the rolling 30-day "
                f"mean {float(mean):.2f} (std {float(std):.2f}); threshold is 2.5 sigma."
            )
    else:
        if direction == "below":
            flagged = value < static_threshold
            reason = (
                f"static fallback: value {value:.2f} below {static_threshold:.2f} "
                f"(rolling baseline has {baseline['baseline_days']} distinct day(s); "
                f"{MIN_BASELINE_DAYS} needed)."
            )
        else:
            flagged = value > static_threshold
            reason = (
                f"static fallback: value {value:.2f} above {static_threshold:.2f} "
                f"(rolling baseline has {baseline['baseline_days']} distinct day(s); "
                f"{MIN_BASELINE_DAYS} needed)."
            )
    # Air quality needs persistence for spikes or sudden drops.
    if flagged and domain == "air_quality":
        recent = raw.get("recent_values")
        if not isinstance(recent, list):
            recent = []
        if len(recent) < 3:
            # AirNow is one hourly ground reading per cycle. Build the recent
            # series from stored same-source rows so a spike must persist.
            observed_now = _dt(row["observed_at"])
            prior: list[tuple[datetime, float]] = []
            for item in history:
                if str(item.get("metric") or "") != metric:
                    continue
                if str(item.get("location_id") or "") != location_id:
                    continue
                if source and str(item.get("source") or "") != source:
                    continue
                if str(item.get("observation_id") or "") == str(row.get("observation_id") or ""):
                    continue
                if item.get("value") is None:
                    continue
                try:
                    when = _dt(item["observed_at"])
                except (TypeError, ValueError):
                    continue
                if when >= observed_now or (observed_now - when) > timedelta(hours=6):
                    continue
                prior.append((when, float(item["value"])))
            prior.sort(key=lambda pair: pair[0])
            recent = [value for _, value in prior[-2:]] + [value]
            raw["recent_values"] = recent
            raw["persistence_from_history"] = True
        if direction == "high":
            persistent = raw.get("persistent_high")
            if persistent is None:
                persistent = (
                    not recent
                    or (
                        len(recent) >= 2
                        and all(float(v) >= static_threshold * 0.8 for v in recent[-3:])
                    )
                )
            if not persistent:
                flagged = False
                reason += " Not persistent across recent hours; held."
        elif mode == "rolling" and mean is not None:
            persistent_drop = (
                len(recent) >= 3 and all(float(v) <= float(mean) * 0.9 for v in recent[-3:])
            )
            persistent_drop = persistent_drop or bool(raw.get("sudden_drop"))
            if not persistent_drop:
                flagged = False
                reason += " Drop is not persistent across recent hours; held."
    return {
        "observation_id": str(row.get("observation_id") or ""),
        "location_id": location_id,
        "location_name": str(row.get("location_name") or location_id),
        "lat": float(row["lat"]) if row.get("lat") is not None else None,
        "lon": float(row["lon"]) if row.get("lon") is not None else None,
        "metric": metric,
        "value": round(value, 2),
        "unit": str(row.get("unit") or config.get("unit") or ""),
        "domain": domain,
        "source": str(row.get("source") or ""),
        "observed_at": to_iso(_dt(row["observed_at"])),
        "baseline_mode": mode,
        "baseline_mean": mean,
        "baseline_std": std,
        "baseline_days": baseline["baseline_days"],
        "baseline_samples": baseline["baseline_samples"],
        "z_score": round(z_score, 2) if z_score is not None else None,
        "threshold": round(threshold, 2),
        "static_threshold": static_threshold,
        "direction": direction,
        "flagged": flagged,
        "reason": reason,
        "raw": raw,
        "synthetic": bool(row.get("synthetic")),
        "observed_dt": _dt(row["observed_at"]),
    }


def _filter_context(
    observations: list[dict[str, Any]],
    *,
    now: datetime,
) -> dict[str, list[dict[str, Any]]]:
    cutoff = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    grouped: dict[str, list[dict[str, Any]]] = {
        "lightning": [],
        "notice": [],
        "space": [],
        "trigger": [],
    }
    for row in observations:
        domain = str(row.get("domain") or "")
        if row.get("observed_at") is None:
            continue
        try:
            observed = _dt(row["observed_at"])
        except (TypeError, ValueError):
            continue
        if observed < cutoff or observed > now + timedelta(minutes=10):
            continue
        if domain == "lightning":
            grouped["lightning"].append(row)
        elif domain == "notice":
            grouped["notice"].append(row)
        elif domain == "space":
            grouped["space"].append(row)
        elif domain in TRIGGER_DOMAINS:
            grouped["trigger"].append(row)
    return grouped


def _latest_triggers(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    latest: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in rows:
        key = (
            str(row.get("metric") or ""),
            str(row.get("location_id") or ""),
            str(row.get("source") or ""),
        )
        current = latest.get(key)
        if current is None or str(row.get("observed_at") or "") > str(current.get("observed_at") or ""):
            latest[key] = row
    return sorted(latest.values(), key=lambda row: str(row.get("observed_at") or ""), reverse=True)


def active_lightning(
    lat: float,
    lon: float,
    when: datetime,
    lightning_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for row in lightning_rows:
        raw = _raw(row)
        value = row.get("value")
        if not (raw.get("active") or (value is not None and float(value) > 0)):
            continue
        if row.get("lat") is None or row.get("lon") is None:
            continue
        try:
            gap = abs((_dt(row["observed_at"]) - when).total_seconds())
        except (TypeError, ValueError):
            continue
        if gap > 30 * 60:
            continue
        distance = haversine_km(lat, lon, float(row["lat"]), float(row["lon"]))
        if distance > 50.0:
            continue
        matches.append(
            {
                "observation_id": row.get("observation_id"),
                "location_id": row.get("location_id"),
                "location_name": row.get("location_name"),
                "distance_km": round(distance, 1),
                "age_minutes": round(gap / 60.0, 1),
                "value": float(value) if value is not None else None,
                "source": row.get("source"),
            }
        )
    return sorted(matches, key=lambda item: item["distance_km"])


def covering_notices(
    lat: float,
    lon: float,
    when: datetime,
    notice_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    matches: list[dict[str, Any]] = []
    for row in notice_rows:
        if row.get("lat") is None or row.get("lon") is None:
            continue
        try:
            gap = abs((_dt(row["observed_at"]) - when).total_seconds())
        except (TypeError, ValueError):
            continue
        if gap > ALIGNMENT_WINDOW_MINUTES * 60:
            continue
        distance = haversine_km(lat, lon, float(row["lat"]), float(row["lon"]))
        if distance > ALIGNMENT_RADIUS_KM:
            continue
        raw = _raw(row)
        matches.append(
            {
                "observation_id": row.get("observation_id"),
                "source": row.get("source"),
                "notice_type": raw.get("notice_type") or "TFR",
                "title": raw.get("title") or row.get("title"),
                "location_name": row.get("location_name"),
                "distance_km": round(distance, 1),
                "age_minutes": round(gap / 60.0, 1),
            }
        )
    return sorted(matches, key=lambda item: item["distance_km"])


def coverage_for(
    location_id: str,
    when: datetime,
    space_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    latest_by_sat: dict[str, dict[str, Any]] = {}
    for row in space_rows:
        if str(row.get("location_id") or "") != location_id:
            continue
        sat_id = str(_raw(row).get("satellite_id") or row.get("observation_id"))
        current = latest_by_sat.get(sat_id)
        if current is None or str(row.get("observed_at") or "") > str(current.get("observed_at") or ""):
            latest_by_sat[sat_id] = row
    if not latest_by_sat:
        return {
            "status": "unknown",
            "satellites": [],
            "detail": "No satellite pass-coverage rows for this point. Coverage is unknown.",
        }
    overhead: list[str] = []
    scheduled: list[str] = []
    details: list[dict[str, Any]] = []
    for sat_id, row in sorted(latest_by_sat.items()):
        raw = _raw(row)
        name = str(raw.get("object_name") or sat_id)
        is_overhead = bool(raw.get("overhead_now"))
        next_pass = raw.get("next_pass") if isinstance(raw.get("next_pass"), dict) else None
        if not is_overhead and next_pass:
            try:
                start = _dt(next_pass["start"])
                if abs((start - when).total_seconds()) <= 30 * 60:
                    is_overhead = True
            except (KeyError, TypeError, ValueError):
                is_overhead = False
        if is_overhead:
            overhead.append(name)
        elif next_pass:
            scheduled.append(name)
        details.append(
            {
                "satellite_id": sat_id,
                "name": name,
                "instrument": raw.get("instrument"),
                "overhead_now": is_overhead,
                "next_pass": next_pass,
                "observed_at": row.get("observed_at"),
            }
        )
    if overhead:
        status = "satellite_overhead"
        detail = "Overhead pass active for: " + ", ".join(overhead) + "."
    elif scheduled:
        status = "pass_scheduled"
        detail = (
            "No satellite overhead within +/-30 min. Next scheduled pass for: "
            + ", ".join(scheduled)
            + "."
        )
    else:
        status = "no_satellite_overhead"
        detail = "No satellite overhead now and no pass above 10 deg in the next 12 hours."
    return {"status": status, "satellites": details, "detail": detail}


def aligned_signals(
    lat: float,
    lon: float,
    when: datetime,
    signals: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    aligned: list[dict[str, Any]] = []
    window_seconds = ALIGNMENT_WINDOW_MINUTES * 60
    for signal in signals:
        domain = str(signal.get("domain") or "")
        if domain in {"lightning", "notice", "space", "outage", "air_quality"}:
            continue
        try:
            signal_dt = _dt(signal["observed_at"])
        except (TypeError, ValueError):
            continue
        gap = abs((signal_dt - when).total_seconds())
        if gap > window_seconds:
            continue
        if signal.get("lat") is None or signal.get("lon") is None:
            if domain == "news" and in_bbox(lat, lon):
                aligned.append(
                    {
                        **signal,
                        "observed_at": to_iso(signal_dt),
                        "distance_km": None,
                        "time_gap_minutes": round(gap / 60.0, 1),
                        "spatial_alignment": "aoi_time_only",
                    }
                )
            continue
        distance = haversine_km(lat, lon, float(signal["lat"]), float(signal["lon"]))
        if distance > ALIGNMENT_RADIUS_KM:
            continue
        aligned.append(
            {
                **signal,
                "observed_at": to_iso(signal_dt),
                "distance_km": round(distance, 1),
                "time_gap_minutes": round(gap / 60.0, 1),
                "spatial_alignment": "within_radius",
            }
        )
    aligned.sort(key=lambda item: (item.get("distance_km") is None, item.get("distance_km") or 9999))
    return aligned


def _alert_id(location_id: str, metric: str, timestamp: str) -> str:
    digest = hashlib.sha1(f"{location_id}:{metric}:{timestamp}".encode()).hexdigest()[:12]
    return f"ctx-{digest}"


def evaluate_context(
    observations: list[dict[str, Any]],
    *,
    signals: list[dict[str, Any]],
    history: list[dict[str, Any]] | None = None,
    now: datetime | None = None,
    dataset: str = "live",
) -> dict[str, Any]:
    """Evaluate triggers, apply filters, align domains, and return alerts."""
    now = now or datetime.now(UTC)
    history = history if history is not None else observations
    grouped = _filter_context(observations, now=now)
    triggers = _latest_triggers(grouped["trigger"])
    evaluated: list[dict[str, Any]] = []
    for row in triggers:
        result = evaluate_anomaly(row, history=history, now=now)
        if result is not None:
            evaluated.append(result)
    flagged = [row for row in evaluated if row["flagged"]]

    alerts: list[dict[str, Any]] = []
    for trigger in flagged:
        lat, lon = trigger.get("lat"), trigger.get("lon")
        if lat is None or lon is None:
            continue
        when = trigger["observed_dt"]
        location_id = trigger["location_id"]
        lightning_matches = active_lightning(float(lat), float(lon), when, grouped["lightning"])
        notices = covering_notices(float(lat), float(lon), when, grouped["notice"])
        coverage = coverage_for(location_id, when, grouped["space"])
        aligned = aligned_signals(float(lat), float(lon), when, signals)
        trigger_domains = {trigger["domain"]}
        for row in evaluated:
            if (
                row["domain"] in TRIGGER_DOMAINS
                and row["location_id"] == location_id
                and row["flagged"]
            ):
                trigger_domains.add(row["domain"])

        domains: set[str] = set(trigger_domains)
        sources: set[str] = {trigger["source"]} if trigger["source"] else set()
        for item in aligned:
            domain = str(item.get("domain") or "")
            if domain:
                domains.add(domain)
            if item.get("source"):
                sources.add(str(item["source"]))
        # Do not count the coverage/filter domains toward independent domains.
        domains.discard("space")
        domains.discard("lightning")
        domains.discard("notice")
        domain_list = sorted(domains)
        source_list = sorted(sources)
        suppressed_by: list[str] = []
        if lightning_matches:
            suppressed_by.append("lightning")
        if notices:
            suppressed_by.append("active_notice")
        if len(domain_list) < MIN_INDEPENDENT_DOMAINS:
            suppressed_by.append("insufficient_domains")
        if len(source_list) < MIN_CORROBORATING_SOURCES:
            suppressed_by.append("insufficient_corroboration")
        promoted = not suppressed_by
        score = 48 + 14 * len(domain_list) + 6 * max(0, len(source_list) - 2)
        if promoted:
            score = max(72, min(95, score))
        else:
            score = min(58, score - 12)
        notice_status = "scheduled_warned" if notices else "unannounced"
        checks = [
            {
                "id": "baseline_threshold",
                "label": "2.5 sigma or documented static threshold",
                "pass": True,
                "detail": trigger["reason"],
            },
            {
                "id": "lightning_filter",
                "label": "No active lightning within 50 km / 30 min",
                "pass": not lightning_matches,
                "detail": (
                    "Lightning proxy active within 50 km / 30 min: "
                    + "; ".join(
                        f"{item['location_name']} {item['distance_km']} km, {item['age_minutes']} min"
                        for item in lightning_matches
                    )
                    + ". Suppressed."
                    if lightning_matches
                    else "No active lightning proxy within 50 km / 30 min."
                ),
            },
            {
                "id": "notice_filter",
                "label": "No active TFR/MSI notice within 50 km / 60 min",
                "pass": not notices,
                "detail": (
                    "Active notice covers point: "
                    + "; ".join(
                        f"{item['notice_type']} {item['distance_km']} km, {item['age_minutes']} min"
                        for item in notices
                    )
                    + ". Tagged scheduled/warned and suppressed."
                    if notices
                    else "No geolocated active TFR/MSI notice within 50 km / 60 min; tagged unannounced."
                ),
            },
            {
                "id": "cross_domain",
                "label": "At least 2 independent domains and 2 sources within 50 km / 60 min",
                "pass": len(domain_list) >= MIN_INDEPENDENT_DOMAINS
                and len(source_list) >= MIN_CORROBORATING_SOURCES,
                "detail": (
                    f"{len(domain_list)} domain(s) [{', '.join(domain_list)}] and "
                    f"{len(source_list)} source(s) [{', '.join(source_list)}] aligned."
                ),
            },
            {
                "id": "satellite_coverage",
                "label": "Satellite pass coverage context",
                "pass": coverage["status"] != "unknown",
                "detail": coverage["detail"],
            },
        ]
        timestamp = to_iso(when)
        summary = (
            f"{trigger['location_name']} — {trigger['metric']} {trigger['value']} {trigger['unit']} "
            f"({trigger['baseline_mode']} baseline), domains: {', '.join(domain_list) or 'none'}, "
            f"coverage: {coverage['status']}, "
            + (
                "promoted after cross-domain alignment."
                if promoted
                else "suppressed by: " + ", ".join(suppressed_by) + "."
            )
        )
        alerts.append(
            {
                "alert_id": _alert_id(location_id, trigger["metric"], timestamp),
                "dataset": dataset,
                "timestamp": timestamp,
                "lat": round(float(lat), 4),
                "lon": round(float(lon), 4),
                "location_id": location_id,
                "location_name": trigger["location_name"],
                "trigger_metric": trigger["metric"],
                "trigger_value": trigger["value"],
                "trigger_unit": trigger["unit"],
                "baseline_mode": trigger["baseline_mode"],
                "baseline_mean": trigger["baseline_mean"],
                "baseline_std": trigger["baseline_std"],
                "baseline_days": trigger["baseline_days"],
                "z_score": trigger["z_score"],
                "threshold": trigger["threshold"],
                "trigger_sources": source_list,
                "domains": domain_list,
                "suppressed_by": suppressed_by,
                "coverage_status": coverage["status"],
                "coverage_detail": coverage["detail"],
                "satellites": coverage["satellites"],
                "confidence_score": int(score),
                "notice_status": notice_status,
                "notices": notices,
                "lightning_matches": lightning_matches,
                "disconfirmation_check": checks,
                "contributors": [
                    {
                        "id": trigger["observation_id"],
                        "kind": "trigger_observation",
                        "source": trigger["source"],
                        "domain": trigger["domain"],
                        "metric": trigger["metric"],
                        "value": trigger["value"],
                        "unit": trigger["unit"],
                        "observed_at": trigger["observed_at"],
                        "lat": trigger["lat"],
                        "lon": trigger["lon"],
                        "synthetic": trigger["synthetic"],
                    }
                ]
                + [
                    {
                        "id": item.get("signal_id") or "",
                        "kind": "aligned_signal",
                        "source": item.get("source"),
                        "domain": item.get("domain"),
                        "metric": item.get("metric"),
                        "value": item.get("value"),
                        "observed_at": item.get("observed_at"),
                        "lat": item.get("lat"),
                        "lon": item.get("lon"),
                        "distance_km": item.get("distance_km"),
                        "time_gap_minutes": item.get("time_gap_minutes"),
                        "spatial_alignment": item.get("spatial_alignment"),
                        "synthetic": bool(item.get("synthetic")),
                        "title": item.get("title", ""),
                    }
                    for item in aligned
                ],
                "summary": summary,
                "status": "promoted" if promoted else "suppressed",
                "promoted": promoted,
                "anchor_observation_id": trigger["observation_id"],
                "synthetic": bool(trigger["synthetic"])
                or any(bool(item.get("synthetic")) for item in aligned),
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
        "evaluated": evaluated,
        "flagged": flagged,
        "alerts": alerts,
        "promoted_alerts": [alert for alert in alerts if alert["promoted"]],
        "suppressed_alerts": [alert for alert in alerts if not alert["promoted"]],
        "lightning_active": [
            {
                "observation_id": row.get("observation_id"),
                "location_id": row.get("location_id"),
                "location_name": row.get("location_name"),
                "value": row.get("value"),
                "observed_at": row.get("observed_at"),
                "lat": row.get("lat"),
                "lon": row.get("lon"),
            }
            for row in grouped["lightning"]
            if _raw(row).get("active") or (row.get("value") is not None and float(row["value"]) > 0)
        ],
        "active_notices": [
            {
                "observation_id": row.get("observation_id"),
                "source": row.get("source"),
                "location_id": row.get("location_id"),
                "location_name": row.get("location_name"),
                "lat": row.get("lat"),
                "lon": row.get("lon"),
                "notice_type": _raw(row).get("notice_type"),
                "title": row.get("title"),
                "observed_at": row.get("observed_at"),
            }
            for row in grouped["notice"]
            if str(_raw(row).get("notice_type") or "") != ""
        ],
    }
