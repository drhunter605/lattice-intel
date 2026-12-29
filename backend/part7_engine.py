"""Part 7 baseline and cross-domain fusion engine.

Pure functions over normalized proxy observations and existing Part 1/3 rows.
The caller persists readings and alerts; this module makes no network calls.
"""

from __future__ import annotations

import hashlib
import statistics
from datetime import datetime, timedelta, timezone
from typing import Any

from .normalize import from_iso, haversine_km, in_bbox, to_iso
from .part7_config import (
    ALERT_LOOKBACK_HOURS,
    CORRELATION_RADIUS_KM,
    CORRELATION_WINDOW_MINUTES,
    DOMAINS,
    METRICS,
    MIN_BASELINE_DAYS,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    PHYSICAL_DOMAINS,
    ROLLING_BASELINE_DAYS,
    SIGMA_THRESHOLD,
)

UTC = timezone.utc


def _dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)
    return from_iso(str(value))


def _raw(obs: dict[str, Any]) -> dict[str, Any]:
    raw = obs.get("raw")
    return raw if isinstance(raw, dict) else {}


def _obs_html_id(obs: dict[str, Any]) -> str:
    return str(obs.get("observation_id") or obs.get("alert_id") or "")


def baseline_key(obs: dict[str, Any]) -> str:
    """Group baseline history by metric, source and sensor scope."""
    metric = str(obs.get("metric") or "")
    spec = METRICS.get(metric, {})
    source = str(obs.get("source") or "")
    scope = str(spec.get("baseline_scope") or "aoi")
    if scope == "station":
        station = _raw(obs).get("station")
        if not station and obs.get("lat") is not None and obs.get("lon") is not None:
            station = f"{float(obs['lat']):.2f}:{float(obs['lon']):.2f}"
        return f"{metric}|{source}|station:{station or 'unknown'}"
    if scope == "site" and obs.get("lat") is not None and obs.get("lon") is not None:
        lat_bucket = round(float(obs["lat"]) / 0.25) * 0.25
        lon_bucket = round(float(obs["lon"]) / 0.25) * 0.25
        return f"{metric}|{source}|site:{lat_bucket:.2f}:{lon_bucket:.2f}"
    if scope == "global":
        return f"{metric}|{source}|global"
    return f"{metric}|{source}|aoi"


def _previous_same_metric(
    target: dict[str, Any],
    prior: list[dict[str, Any]],
    *,
    max_gap_minutes: int = 90,
) -> dict[str, Any] | None:
    target_dt = _dt(target["observed_at"])
    candidates = []
    for item in prior:
        if item.get("metric") != target.get("metric"):
            continue
        gap = (target_dt - _dt(item["observed_at"])).total_seconds()
        if 0 < gap <= max_gap_minutes * 60:
            candidates.append((gap, item))
    if not candidates:
        return None
    candidates.sort(key=lambda pair: pair[0])
    return candidates[0][1]


def static_threshold_check(
    target: dict[str, Any],
    prior: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return the static-threshold decision used before 14 days of history accrue."""
    metric = str(target.get("metric") or "")
    spec = METRICS.get(metric, {})
    label = str(spec.get("static_threshold") or "")
    value = float(target["value"])
    raw = _raw(target)
    flag = False
    direction = ""
    detail = f"Static threshold {label or 'not defined'}; value {value:g}."

    if metric == "gnss_scintillation_index":
        flag = value >= 0.65
        direction = "high" if flag else ""
        detail = f"GNSS scintillation index {value:.2f}; static trigger >= 0.65."
    elif metric == "kp_global":
        flag = value >= 5.0
        direction = "high" if flag else ""
        detail = f"Kp {value:.1f}; storm trigger >= 5.0."
    elif metric == "dst_global":
        flag = value <= -50.0
        direction = "low" if flag else ""
        detail = f"Dst {value:.0f} nT; storm trigger <= -50 nT."
    elif metric == "earthquake_magnitude":
        depth = raw.get("depth_km")
        shallow = depth is not None and float(depth) <= 10.0
        flag = shallow and value >= 3.0
        direction = "high" if flag else ""
        detail = (
            f"Magnitude {value:.1f} at depth {float(depth):.1f} km; "
            "static trigger >= 3.0 and depth <= 10 km."
            if depth is not None
            else f"Magnitude {value:.1f}; depth missing, static trigger not met."
        )
    elif metric == "surface_pressure":
        previous = _previous_same_metric(target, prior or [])
        if previous is None:
            detail = "No prior pressure reading within 90 min; static delta trigger not met."
        else:
            delta = value - float(previous["value"])
            flag = abs(delta) >= 3.0
            direction = "high" if delta > 0 else ("low" if delta < 0 else "")
            detail = f"Pressure delta {delta:+.1f} hPa; static trigger abs(delta) >= 3.0 hPa."
    elif metric in {"flight_diversion", "ais_gap", "gdelt_alert"}:
        flag = value >= 1.0
        direction = "high" if flag else ""
        detail = f"{spec.get('label', metric)} value {value:g}; static trigger >= 1."
    elif metric == "thermal_anomaly":
        flag = value >= 10.0
        direction = "high" if flag else ""
        detail = f"Thermal FRP {value:.1f} MW; static trigger >= 10 MW."

    return {
        "flag": flag,
        "direction": direction,
        "threshold": label,
        "detail": detail,
    }


def _prior_for(
    target: dict[str, Any],
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    target_dt = _dt(target["observed_at"])
    window_start = target_dt - timedelta(days=ROLLING_BASELINE_DAYS)
    key = baseline_key(target)
    target_id = _obs_html_id(target)
    prior = []
    for item in observations:
        if str(item.get("role") or "sensor") != "sensor":
            continue
        if item.get("metric") != target.get("metric"):
            continue
        if _obs_html_id(item) == target_id:
            continue
        item_dt = _dt(item["observed_at"])
        if item_dt >= target_dt or item_dt < window_start:
            continue
        if baseline_key(item) != key:
            continue
        prior.append(item)
    prior.sort(key=lambda item: _dt(item["observed_at"]))
    return prior


def evaluate_observations(
    observations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Attach rolling/static baseline fields and anomaly flags to every reading."""
    enriched: list[dict[str, Any]] = []
    for original in sorted(observations, key=lambda item: (_dt(item["observed_at"]), _obs_html_id(item))):
        obs = dict(original)
        obs["raw"] = _raw(original)
        obs["synthetic"] = bool(original.get("synthetic"))
        dt = _dt(obs["observed_at"])
        obs["observed_at"] = to_iso(dt)
        metric = str(obs.get("metric") or "")
        spec = METRICS.get(metric, {})
        role = str(obs.get("role") or spec.get("role") or "sensor")
        obs["role"] = role
        obs["static_threshold"] = str(spec.get("static_threshold") or "")
        obs["baseline_mode"] = "static"
        obs["baseline_days"] = 0.0
        obs["baseline_mean"] = None
        obs["baseline_std"] = None
        obs["z_score"] = None
        obs["is_anomaly"] = False
        obs["anomaly_direction"] = ""

        if role != "sensor":
            # SWPC Kp/Dst are context/disconfirmation inputs, not alert sources.
            enriched.append(obs)
            continue

        prior = _prior_for(obs, observations)
        values = [float(item["value"]) for item in prior]
        days = {_dt(item["observed_at"]).date() for item in prior}
        obs["baseline_days"] = float(len(days))
        mean = statistics.fmean(values) if values else None
        std = statistics.pstdev(values) if len(values) > 1 else 0.0
        obs["baseline_mean"] = round(mean, 4) if mean is not None else None
        obs["baseline_std"] = round(std, 4) if values else None

        ready = len(days) >= MIN_BASELINE_DAYS and len(values) >= 8 and mean is not None
        if ready:
            obs["baseline_mode"] = "rolling"
            scale = std if std > 1e-9 else max(abs(mean) * 0.05, 0.01)
            z = (float(obs["value"]) - mean) / scale
            obs["z_score"] = round(z, 3)
            flagged = abs(z) > SIGMA_THRESHOLD
            obs["is_anomaly"] = flagged
            obs["anomaly_direction"] = ("high" if z > 0 else "low") if flagged else ""
        else:
            decision = static_threshold_check(obs, prior)
            obs["is_anomaly"] = bool(decision["flag"])
            obs["anomaly_direction"] = str(decision["direction"])
        enriched.append(obs)
    return enriched


def space_weather_state(
    observations: list[dict[str, Any]],
    at_time: datetime,
) -> dict[str, Any]:
    """Latest global Kp/Dst context near at_time. Unknown is not quiet."""
    latest: dict[str, dict[str, Any]] = {}
    for obs in observations:
        if obs.get("metric") not in {"kp_global", "dst_global"}:
            continue
        obs_dt = _dt(obs["observed_at"])
        gap = abs((obs_dt - at_time).total_seconds())
        if gap > 2 * 3600:
            continue
        current = latest.get(obs["metric"])
        if current is None or _dt(current["observed_at"]) < obs_dt:
            latest[str(obs["metric"])] = obs
    kp = float(latest["kp_global"]["value"]) if "kp_global" in latest else None
    dst = float(latest["dst_global"]["value"]) if "dst_global" in latest else None
    reasons: list[str] = []
    if kp is not None and kp >= 5.0:
        reasons.append(f"Kp {kp:.1f} >= 5.0")
    if dst is not None and dst <= -50.0:
        reasons.append(f"Dst {dst:.0f} nT <= -50 nT")
    if reasons:
        status = "storm"
    elif kp is not None or dst is not None:
        status = "quiet"
    else:
        status = "unknown"
    return {
        "status": status,
        "kp": kp,
        "dst": dst,
        "observed_at": to_iso(_dt(latest["kp_global"]["observed_at"]))
        if "kp_global" in latest
        else (to_iso(_dt(latest["dst_global"]["observed_at"])) if "dst_global" in latest else None),
        "reasons": reasons,
    }


def weather_front_state(obs: dict[str, Any]) -> dict[str, Any]:
    """Check whether wind/precipitation context suggests a weather front."""
    raw = _raw(obs)
    wind = raw.get("wind_speed_10m_kmh")
    if wind is None:
        wind = raw.get("wind_speed_10m")
    precip = raw.get("precipitation_mm")
    if precip is None:
        precip = raw.get("precipitation")
    if wind is None and precip is None:
        return {
            "status": "unknown",
            "wind_speed_10m_kmh": None,
            "precipitation_mm": None,
            "reasons": ["No wind or precipitation context on the pressure reading."],
        }
    wind_value = float(wind) if wind is not None else 0.0
    precip_value = float(precip) if precip is not None else 0.0
    reasons: list[str] = []
    if wind_value >= 35.0:
        reasons.append(f"Wind {wind_value:.1f} km/h >= 35 km/h")
    if precip_value >= 0.5:
        reasons.append(f"Precipitation {precip_value:.1f} mm >= 0.5 mm")
    return {
        "status": "front" if reasons else "calm",
        "wind_speed_10m_kmh": wind_value,
        "precipitation_mm": precip_value,
        "reasons": reasons,
    }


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
        return {
            **base,
            "domain": "air",
            "metric": "flight_diversion",
            "value": float(raw.get("diversions") or 1.0),
        }
    if category == "maritime" and lat is not None and lon is not None:
        return {
            **base,
            "domain": "maritime",
            "metric": "ais_gap",
            "value": 1.0,
        }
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
        synthetic = bool(raw_point.get("synthetic") or raw_point.get("demo"))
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
                "synthetic": synthetic,
                "contributor_type": "ais_anomaly",
                "raw": {
                    "anomaly_id": anomaly.get("anomaly_id"),
                    "kind": anomaly.get("kind"),
                    "category": anomaly.get("category"),
                },
            }
        )
    return signals


def context_signals(
    observations: list[dict[str, Any]],
    events: list[dict[str, Any]],
    ais_anomalies: list[dict[str, Any]] | None = None,
    ais_points: list[dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build active cross-domain signals from observations, Part 1 events and AIS rows."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    signals: list[dict[str, Any]] = []
    for obs in observations:
        if str(obs.get("role") or "") != "signal":
            continue
        if str(obs.get("domain") or "") not in {"air", "maritime", "thermal", "news"}:
            continue
        try:
            obs_dt = _dt(obs["observed_at"])
        except (TypeError, ValueError):
            continue
        if obs_dt < cutoff or obs_dt > now + timedelta(minutes=10):
            continue
        if float(obs.get("value") or 0) <= 0:
            continue
        signals.append(
            {
                "signal_id": f"obs:{obs['observation_id']}",
                "source": str(obs.get("source") or "unknown"),
                "domain": str(obs.get("domain")),
                "metric": str(obs.get("metric")),
                "value": float(obs.get("value") or 0),
                "observed_at": obs_dt,
                "lat": obs.get("lat"),
                "lon": obs.get("lon"),
                "title": str(_raw(obs).get("title") or obs.get("metric") or ""),
                "synthetic": bool(obs.get("synthetic")),
                "contributor_type": "proxy_observation",
                "raw": _raw(obs),
            }
        )
    for event in events:
        signal = _event_signal(event)
        if signal is None:
            continue
        if signal["observed_at"] < cutoff or signal["observed_at"] > now + timedelta(minutes=10):
            continue
        signals.append(signal)
    signals.extend(_ais_signals(ais_anomalies or [], ais_points or []))
    # Drop duplicate ids while preserving the first (observation > event > aisle).
    deduped: dict[str, dict[str, Any]] = {}
    for signal in signals:
        deduped.setdefault(str(signal["signal_id"]), signal)
    return list(deduped.values())


def _cluster_anomalies(
    flagged: list[dict[str, Any]],
    *,
    radius_km: float = CORRELATION_RADIUS_KM,
    window_minutes: int = CORRELATION_WINDOW_MINUTES,
) -> list[list[dict[str, Any]]]:
    remaining = sorted(flagged, key=lambda obs: _dt(obs["observed_at"]), reverse=True)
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
    window_seconds = CORRELATION_WINDOW_MINUTES * 60
    aligned: list[dict[str, Any]] = []
    latest = max(_dt(member["observed_at"]) for member in members)
    for signal in signals:
        signal_dt = signal["observed_at"]
        time_gap = min(abs((signal_dt - _dt(m["observed_at"])).total_seconds()) for m in members)
        if time_gap > window_seconds:
            continue
        if signal.get("lat") is None or signal.get("lon") is None:
            # GDELT has no point geometry: time window plus AOI membership only.
            if str(signal.get("domain")) == "news" and in_bbox(centroid_lat, centroid_lon):
                distance = None
                aligned.append(
                    {
                        **signal,
                        "distance_km": distance,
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
        if min_distance > CORRELATION_RADIUS_KM:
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
    aligned: list[dict[str, Any]],
    domains: list[str],
    sources: list[str],
    observations: list[dict[str, Any]],
    latest: datetime,
) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    modes = {str(m.get("baseline_mode") or "static") for m in members}
    static_count = sum(1 for m in members if str(m.get("baseline_mode")) == "static")
    if modes == {"rolling"}:
        checks.append(
            {
                "id": "baseline_maturity",
                "label": "Rolling 30-day baseline",
                "pass": True,
                "detail": "All flagged physical readings use a rolling 30-day baseline (14+ distinct days).",
            }
        )
    else:
        checks.append(
            {
                "id": "baseline_maturity",
                "label": "Static threshold fallback",
                "pass": True,
                "detail": (
                    f"{static_count} of {len(members)} flagged reading(s) use a static threshold "
                    "because fewer than 14 distinct days of history exist. Treat as provisional."
                ),
            }
        )

    if "rf" in domains:
        state = space_weather_state(observations, latest)
        if state["status"] == "storm":
            checks.append(
                {
                    "id": "global_space_weather",
                    "label": "Global solar / geomagnetic storm",
                    "pass": False,
                    "detail": (
                        "Global storm correlation: "
                        + "; ".join(state["reasons"])
                        + ". The RF anomaly may be explained by a global storm."
                    ),
                }
            )
        elif state["status"] == "unknown":
            checks.append(
                {
                    "id": "global_space_weather",
                    "label": "Global solar / geomagnetic storm",
                    "pass": False,
                    "detail": (
                        "No fresh Kp or Dst context within 2 hours. Cannot separate a local RF "
                        "anomaly from a global storm; RF candidate held."
                    ),
                }
            )
        else:
            checks.append(
                {
                    "id": "global_space_weather",
                    "label": "Global solar / geomagnetic storm",
                    "pass": True,
                    "detail": (
                        f"Global space weather is quiet (Kp {state['kp'] if state['kp'] is not None else 'n/a'}, "
                        f"Dst {state['dst'] if state['dst'] is not None else 'n/a'}); no storm correlation."
                    ),
                }
            )
    else:
        checks.append(
            {
                "id": "global_space_weather",
                "label": "Global solar / geomagnetic storm",
                "pass": None,
                "detail": "Not applicable: no RF domain in this candidate.",
            }
        )

    if "pressure" in domains:
        pressure_members = [m for m in members if m.get("domain") == "pressure"]
        states = [weather_front_state(m) for m in pressure_members]
        if any(state["status"] == "front" for state in states):
            reasons = [reason for state in states for reason in state["reasons"]]
            checks.append(
                {
                    "id": "weather_front",
                    "label": "Corresponding weather front",
                    "pass": False,
                    "detail": "Weather front context present: " + "; ".join(reasons),
                }
            )
        elif any(state["status"] == "unknown" for state in states):
            checks.append(
                {
                    "id": "weather_front",
                    "label": "Corresponding weather front",
                    "pass": False,
                    "detail": "Weather context is missing; cannot confirm the pressure spike is absent a front.",
                }
            )
        else:
            wind = max(float(state["wind_speed_10m_kmh"] or 0.0) for state in states)
            precip = max(float(state["precipitation_mm"] or 0.0) for state in states)
            checks.append(
                {
                    "id": "weather_front",
                    "label": "Corresponding weather front",
                    "pass": True,
                    "detail": (
                        f"Weather context is calm (max wind {wind:.1f} km/h, max precipitation "
                        f"{precip:.1f} mm); no weather front explains the pressure spike."
                    ),
                }
            )
    else:
        checks.append(
            {
                "id": "weather_front",
                "label": "Corresponding weather front",
                "pass": None,
                "detail": "Not applicable: no pressure domain in this candidate.",
            }
        )

    if "seismic" in domains:
        other_domains = [domain for domain in domains if domain != "seismic"]
        checks.append(
            {
                "id": "tectonic_background",
                "label": "Tectonic background",
                "pass": bool(other_domains),
                "detail": (
                    "AOI sits in the Zagros-Makran fold belt; shallow quakes are common and count "
                    "as weak corroboration only. "
                    + (f"Independent domain present: {', '.join(other_domains)}." if other_domains else "No independent domain present.")
                ),
            }
        )
    else:
        checks.append(
            {
                "id": "tectonic_background",
                "label": "Tectonic background",
                "pass": None,
                "detail": "Not applicable: no seismic domain in this candidate.",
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
                f"sources: {', '.join(sources) or 'none'} ({len(sources)}). "
                "Need at least 2 independent domains and 2 sources within 50 km / 60 min."
            ),
        }
    )
    checks.append(
        {
            "id": "free_public_only",
            "label": "Free public proxy inputs only",
            "pass": True,
            "detail": "No paid API, raw high-frequency waveform, restricted telecom or subsea input is used.",
        }
    )
    suppressed = [c for c in checks if c["pass"] is False]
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
    member_z = [abs(float(m["z_score"])) for m in members if m.get("z_score") is not None]
    z_bonus = min(8.0, max(member_z, default=0.0) * 2.0)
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
    rolling_bonus = 3 if all(m.get("baseline_mode") == "rolling" for m in members) else 0
    domain_bonus = 18 * min(len(domains), 4)
    score = 20 + domain_bonus + z_bonus + spatial_bonus + recency_bonus + rolling_bonus
    if not overall_pass:
        score = min(score, 49)
    return int(max(0, min(100, round(score))))


def analyze(
    dataset: str,
    observations: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
    ais_anomalies: list[dict[str, Any]] | None = None,
    ais_points: list[dict[str, Any]] | None = None,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Evaluate baselines, correlate domains, and return enriched observations and alerts."""
    now = now or datetime.now(UTC)
    enriched = evaluate_observations(observations)
    signals = context_signals(
        enriched, events or [], ais_anomalies or [], ais_points or [], now=now
    )
    lookback_start = now - timedelta(hours=ALERT_LOOKBACK_HOURS)
    flagged = [
        obs for obs in enriched
        if obs.get("is_anomaly")
        and obs.get("domain") in PHYSICAL_DOMAINS
        and obs.get("lat") is not None
        and obs.get("lon") is not None
        and lookback_start <= _dt(obs["observed_at"]) <= now + timedelta(minutes=10)
    ]
    clusters = _cluster_anomalies(flagged)
    alerts: list[dict[str, Any]] = []
    for members in clusters:
        centroid_lat = round(sum(float(m["lat"]) for m in members) / len(members), 4)
        centroid_lon = round(sum(float(m["lon"]) for m in members) / len(members), 4)
        latest = max(_dt(m["observed_at"]) for m in members)
        anchor = max(
            members,
            key=lambda m: (abs(float(m.get("z_score") or 0.0)), _dt(m["observed_at"])),
        )
        aligned = _aligned_signals_for(
            members, signals, centroid_lat=centroid_lat, centroid_lon=centroid_lon
        )
        domains = sorted(
            {str(m["domain"]) for m in members}
            | {str(s["domain"]) for s in aligned},
            key=lambda d: list(DOMAINS).index(d) if d in DOMAINS else 99,
        )
        sources = sorted(
            {str(m["source"]) for m in members}
            | {str(s["source"]) for s in aligned}
        )
        checks = _disconfirmation_check(
            members, aligned, domains, sources, enriched, latest
        )
        promoted = bool(checks["pass"])
        score = _confidence_score(members, aligned, domains, latest, now, promoted)
        domain_labels = [str(DOMAINS.get(d, {}).get("label") or d) for d in domains]
        summary = (
            f"{len(domains)} independent domains align within {CORRELATION_RADIUS_KM:.0f} km / "
            f"{CORRELATION_WINDOW_MINUTES} min: {', '.join(domain_labels)}. "
            "Treat this as a collection cue, not attribution or confirmation of an event."
        )
        alert_id = "p7_" + hashlib.sha1(
            f"{dataset}|{to_iso(latest)}|{centroid_lat:.3f}|{centroid_lon:.3f}|{','.join(domains)}"
            .encode()
        ).hexdigest()[:16]
        contributors: list[dict[str, Any]] = []
        for member in members:
            contributors.append(
                {
                    "id": member["observation_id"],
                    "kind": "physical_anomaly",
                    "source": member["source"],
                    "domain": member["domain"],
                    "metric": member["metric"],
                    "value": member["value"],
                    "unit": member.get("unit", ""),
                    "observed_at": member["observed_at"],
                    "lat": member.get("lat"),
                    "lon": member.get("lon"),
                    "z_score": member.get("z_score"),
                    "baseline_mode": member.get("baseline_mode"),
                    "synthetic": bool(member.get("synthetic")),
                    "title": str(_raw(member).get("title") or member.get("metric") or ""),
                }
            )
        for signal in aligned:
            contributors.append(
                {
                    "id": signal.get("signal_id") or signal.get("observation_id") or "",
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
                "lat": centroid_lat,
                "lon": centroid_lon,
                "proxy_sources": sources,
                "proxy_sources_detail": [
                    {
                        "source": source,
                        "domain": next(
                            (
                                item["domain"]
                                for item in contributors
                                if item.get("source") == source
                            ),
                            "",
                        ),
                    }
                    for source in sources
                ],
                "domains": domains,
                "confidence_score": score,
                "disconfirmation_check": checks,
                "z_score": round(
                    max(abs(float(m["z_score"])) for m in members if m.get("z_score") is not None),
                    3,
                )
                if any(m.get("z_score") is not None for m in members)
                else None,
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
        "observations": enriched,
        "alerts": alerts,
        "signals": signals,
        "flagged_count": len(flagged),
        "promoted_alerts": [a for a in alerts if a["promoted"]],
        "suppressed_alerts": [a for a in alerts if not a["promoted"]],
    }


def summarize_baselines(
    observations: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Summarize rolling baseline readiness for each sensor metric/source key."""
    now = now or datetime.now(UTC)
    cutoff = now - timedelta(days=ROLLING_BASELINE_DAYS)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for obs in observations:
        if str(obs.get("role") or "sensor") != "sensor":
            continue
        obs_dt = _dt(obs["observed_at"])
        if obs_dt < cutoff or obs_dt > now + timedelta(minutes=10):
            continue
        grouped.setdefault(baseline_key(obs), []).append(obs)
    rows: list[dict[str, Any]] = []
    for key, items in sorted(grouped.items()):
        items.sort(key=lambda item: _dt(item["observed_at"]))
        latest = items[-1]
        prior = items[:-1]
        values = [float(item["value"]) for item in prior]
        days = len({_dt(item["observed_at"]).date() for item in prior})
        mean = statistics.fmean(values) if values else None
        std = statistics.pstdev(values) if len(values) > 1 else 0.0
        ready = days >= MIN_BASELINE_DAYS and len(values) >= 8 and mean is not None
        latest_spec = METRICS.get(str(latest.get("metric")), {})
        rows.append(
            {
                "key": key,
                "metric": latest.get("metric"),
                "label": latest_spec.get("label", latest.get("metric")),
                "domain": latest.get("domain"),
                "source": latest.get("source"),
                "unit": latest.get("unit", ""),
                "sample_count": len(prior),
                "distinct_days": days,
                "ready": ready,
                "mode": "rolling" if ready else "static",
                "baseline_days": ROLLING_BASELINE_DAYS,
                "min_days": MIN_BASELINE_DAYS,
                "mean": round(mean, 4) if mean is not None else None,
                "std": round(std, 4) if values else None,
                "latest_value": latest.get("value"),
                "latest_observed_at": latest.get("observed_at"),
                "latest_z_score": latest.get("z_score"),
                "latest_is_anomaly": bool(latest.get("is_anomaly")),
                "static_threshold": latest_spec.get("static_threshold", ""),
                "synthetic": bool(latest.get("synthetic")),
            }
        )
    return sorted(rows, key=lambda row: (str(row["domain"]), str(row["metric"]), str(row["source"])))
