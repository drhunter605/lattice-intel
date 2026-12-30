"""Part 7 payload and live observation logging for cross-domain proxy fusion."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .db import (
    get_meta,
    init_db,
    list_ais_anomalies,
    list_ais_points,
    list_events,
    list_proxy_observations,
    replace_proxy_alerts,
    save_proxy_observation_analysis,
    upsert_proxy_observations,
)
from .normalize import to_iso, utcnow
from .part7_config import (
    ALERT_LOOKBACK_HOURS,
    ALERT_OUTPUT_FIELDS,
    CORRELATION_RADIUS_KM,
    CORRELATION_WINDOW_MINUTES,
    DOMAINS,
    MIN_BASELINE_DAYS,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    MODULES,
    PART7_GUARDRAILS,
    PART7_SCHEMA,
    PART7_STANDARD,
    PART7_VERSION,
    PHYSICAL_DOMAINS,
    PROXY_SOURCES,
    ROLLING_BASELINE_DAYS,
    SIGMA_THRESHOLD,
    STATIC_THRESHOLDS,
    MAX_OBSERVATION_ROWS_RETURNED,
)
from .part7_engine import analyze, summarize_baselines
from .part7_seed import seed_part7_demo_if_needed
from .seed import seed_demo_if_needed


def _event_observation(dataset: str, event: Any) -> dict[str, Any] | None:
    if str(getattr(event, "category", "")) != "seismic":
        return None
    raw = getattr(event, "raw", {}) or {}
    magnitude = raw.get("magnitude")
    if magnitude is None:
        return None
    try:
        value = float(magnitude)
    except (TypeError, ValueError):
        return None
    observed = getattr(event, "observed_at", None)
    if observed is None:
        return None
    observed_iso = to_iso(observed) if isinstance(observed, datetime) else str(observed)
    return {
        "observation_id": f"{dataset}:{event.source}:{event.external_id}",
        "module": "acoustic_blast",
        "domain": "seismic",
        "source": str(event.source),
        "metric": "earthquake_magnitude",
        "value": value,
        "unit": "Mw",
        "lat": getattr(event, "lat", None),
        "lon": getattr(event, "lon", None),
        "observed_at": observed_iso,
        "role": "sensor",
        "synthetic": False,
        "raw": {
            "depth_km": raw.get("depth_km"),
            "mag_type": raw.get("mag_type"),
            "place": raw.get("place") or raw.get("region") or getattr(event, "location_name", ""),
            "event_id": getattr(event, "external_id", ""),
            "title": getattr(event, "title", "Earthquake event"),
        },
    }


def log_connector_proxy_observations(
    dataset: str,
    source: str,
    result: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Log every usable reading from a connector result to proxy_observations."""
    now = now or utcnow()
    if str(getattr(result, "status", "")) != "ok":
        return []
    observations: list[dict[str, Any]] = []
    for event in getattr(result, "events", []) or []:
        observation = _event_observation(dataset, event)
        if observation is not None:
            observations.append(observation)
    data = getattr(result, "data", {}) or {}
    if isinstance(data, dict) and data.get("kind") == "kp" and data.get("kp") is not None:
        observed_iso = str(data.get("observed_at") or to_iso(now))
        observations.append(
            {
                "observation_id": f"{dataset}:swpc_kp:{observed_iso}",
                "module": "rf_ionospheric",
                "domain": "rf",
                "source": "swpc_kp",
                "metric": "kp_global",
                "value": float(data["kp"]),
                "unit": "Kp",
                "lat": None,
                "lon": None,
                "observed_at": observed_iso,
                "role": "context",
                "synthetic": False,
                "raw": {
                    "station": data.get("station") or "planetary",
                    "threshold": data.get("threshold"),
                    "storm": data.get("storm"),
                    "title": "NOAA SWPC planetary K index",
                    "context_only": True,
                },
            }
        )
    if (
        isinstance(data, dict)
        and data.get("kind") not in {"radar", "nws_weather"}
        and isinstance(data.get("observations"), list)
    ):
        for observation in data["observations"]:
            if not isinstance(observation, dict):
                continue
            copy = dict(observation)
            copy["synthetic"] = False
            observations.append(copy)
    if observations:
        upsert_proxy_observations(dataset, observations, now)
    return observations


def run_part7_analysis(
    dataset: str,
    *,
    now: datetime | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Evaluate baselines and correlation for a dataset, then persist flags and alerts."""
    init_db()
    now = now or utcnow()
    observations = list_proxy_observations(
        dataset, since_days=ROLLING_BASELINE_DAYS + 1, now=now
    )
    events = list_events(dataset, since_hours=ALERT_LOOKBACK_HOURS, now=now, limit=500)
    ais_anomalies = list_ais_anomalies(dataset)
    ais_points = list_ais_points(dataset)
    result = analyze(
        dataset,
        observations,
        events,
        ais_anomalies,
        ais_points,
        now=now,
    )
    if persist:
        save_proxy_observation_analysis(dataset, result["observations"])
        replace_proxy_alerts(dataset, result["alerts"], now)
    result["now"] = now
    result["raw_observations"] = observations
    return result


def _source_summary() -> dict[str, int]:
    counts = {"wired": 0, "reused": 0, "stub": 0, "demo": 0}
    for source in PROXY_SOURCES:
        status = str(source.get("status") or "stub")
        counts[status] = counts.get(status, 0) + 1
    return counts


def get_part7(mode: str = "demo", *, now: datetime | None = None) -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    init_db()
    now = now or utcnow()
    if mode == "demo":
        base_seeded = seed_demo_if_needed(now=now)
        base_stamp = get_meta("demo_seeded_at")
        p7_stamp = get_meta("part7_demo_seeded_at")
        if base_seeded or not p7_stamp or p7_stamp != base_stamp:
            if not base_seeded:
                seed_demo_if_needed(force=True, now=now)
            seed_part7_demo_if_needed(now, force=True)
    analysis = run_part7_analysis(mode, now=now)
    observations = sorted(
        analysis["observations"],
        key=lambda obs: obs["observed_at"],
        reverse=True,
    )
    baselines = summarize_baselines(observations, now=now)
    alerts = analysis["promoted_alerts"]
    suppressed = analysis["suppressed_alerts"]
    source_counts = _source_summary()

    sensor_obs = [obs for obs in observations if obs.get("role") == "sensor"]
    context_obs = [obs for obs in observations if obs.get("role") == "context"]
    signal_obs = [obs for obs in observations if obs.get("role") == "signal"]
    flagged = [
        obs for obs in sensor_obs
        if obs.get("is_anomaly") and obs.get("domain") in PHYSICAL_DOMAINS
    ]
    ready_baselines = [row for row in baselines if row["ready"]]
    static_baselines = [row for row in baselines if not row["ready"]]
    domains_present = sorted(
        {str(obs.get("domain")) for obs in observations if obs.get("domain")}
    )
    aligned_domains = sorted({d for alert in alerts for d in alert.get("domains", [])})

    summary = {
        "version_tag": PART7_VERSION,
        "modules": len(MODULES),
        "physical_modules": 2,
        "source_total": len(PROXY_SOURCES),
        "wired_sources": source_counts["wired"],
        "reused_sources": source_counts["reused"],
        "stub_sources": source_counts["stub"],
        "demo_sources": source_counts["demo"],
        "free_only": all(int(source.get("cost_usd") or 0) == 0 for source in PROXY_SOURCES),
        "paid_api_count": 0,
        "raw_waveform_ingest": False,
        "restricted_telecom_subsea": False,
        "observations_total": len(observations),
        "sensor_observations": len(sensor_obs),
        "context_observations": len(context_obs),
        "signal_observations": len(signal_obs),
        "baseline_rows": len(baselines),
        "baseline_ready": len(ready_baselines),
        "baseline_static": len(static_baselines),
        "anomalies_flagged": len(flagged),
        "candidates": len(alerts) + len(suppressed),
        "promoted_alerts": len(alerts),
        "suppressed_alerts": len(suppressed),
        "domains_present": len(domains_present),
        "domains_aligned": len(aligned_domains),
        "rolling_baseline_days": ROLLING_BASELINE_DAYS,
        "min_baseline_days": MIN_BASELINE_DAYS,
        "sigma_threshold": SIGMA_THRESHOLD,
        "radius_km": CORRELATION_RADIUS_KM,
        "window_minutes": CORRELATION_WINDOW_MINUTES,
        "min_domains": MIN_INDEPENDENT_DOMAINS,
        "min_sources": MIN_CORROBORATING_SOURCES,
        "poll_interval_seconds": 1800,
        "alerts_last_24h": len(alerts) + len(suppressed),
        "synthetic": mode == "demo",
    }

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Part 7 demo rows are synthetic exercise data. They include one aligned multi-domain "
            "cluster and one single-source seismic anomaly; none is live reporting."
        )
        gaps.append(
            "Demo seeds 30 synthetic baseline days and synthetic local GNSS, pressure, thermal, "
            "flight and AIS signals. Live mode never mixes demo rows."
        )
        gaps.append(
            "Local GNSS ionospheric summaries (IGS/EPOS) remain a stub. OpenSky and adsb.fi "
            "flight connectors are live; demo covers the air and GNSS slots with synthetic readings."
        )
    else:
        if not observations:
            gaps.append(
                "No live proxy observations are logged yet. Run Collect live or the scheduler "
                "to poll the guarded free proxy feeds."
            )
        if not any(obs.get("metric") == "gnss_scintillation_index" for obs in observations):
            gaps.append(
                "No live local GNSS/ionospheric summary adapter is wired. SWPC Kp and Dst are "
                "global storm context only; local RF coverage needs a free IGS/EPOS summary feed."
            )
        if not any(obs.get("domain") == "air" for obs in observations) and not any(
            event.get("category") == "air" for event in list_events(mode, since_hours=ALERT_LOOKBACK_HOURS, now=now)
        ):
            gaps.append(
                "No live military, emergency-squawk, or flight-diversion signal is stored yet. "
                "OpenSky and adsb.fi are wired and report only flagged contacts; no contact "
                "has matched the current AOI or station zones."
            )
        if not list_ais_anomalies(mode):
            gaps.append(
                "No live Part 3 AIS anomalies are stored, so maritime AIS-gap correlation is empty."
            )
        if static_baselines:
            names = ", ".join(sorted({f"{row['metric']} ({row['source']})" for row in static_baselines}))
            gaps.append(
                f"Rolling baseline not ready for: {names}. Static thresholds are used until "
                f"{MIN_BASELINE_DAYS} distinct days of history accrue."
            )
        gaps.append(
            "Open-Meteo surface pressure is gridded model output, not a local barometer. "
            "No paid API, raw high-frequency waveform, restricted telecom or subsea data is used."
        )

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": "Synthetic demo proxy baseline" if mode == "demo" else "Live public proxy readings",
        "synthetic": mode == "demo",
        "standard": PART7_STANDARD,
        "version_tag": PART7_VERSION,
        "summary": summary,
        "thresholds": {
            "rolling_baseline_days": ROLLING_BASELINE_DAYS,
            "min_baseline_days": MIN_BASELINE_DAYS,
            "sigma": SIGMA_THRESHOLD,
            "sigma_rule": "abs(z) > 2.5 from the rolling 30-day prior baseline",
            "static_rule": "Use static thresholds until 14 distinct days of history accrue",
            "radius_km": CORRELATION_RADIUS_KM,
            "window_minutes": CORRELATION_WINDOW_MINUTES,
            "min_independent_domains": MIN_INDEPENDENT_DOMAINS,
            "min_corroborating_sources": MIN_CORROBORATING_SOURCES,
            "alert_lookback_hours": ALERT_LOOKBACK_HOURS,
            "static_thresholds": STATIC_THRESHOLDS,
        },
        "alert_output_fields": ALERT_OUTPUT_FIELDS,
        "domains": DOMAINS,
        "modules": MODULES,
        "guardrails": PART7_GUARDRAILS,
        "sources": PROXY_SOURCES,
        "baselines": baselines,
        "observations": observations[:MAX_OBSERVATION_ROWS_RETURNED],
        "alerts": alerts,
        "suppressed": suppressed,
        "flagged_observations": flagged[:40],
        "schema": PART7_SCHEMA,
        "gaps": gaps,
        "caveats": [
            "A proxy anomaly is a collection cue, not confirmation of an explosion, jamming, radar interference or attack.",
            "The system does not attribute intent or actors from physical proxies.",
            "A global Kp/Dst storm or a weather front is a mundane-cause check and suppresses the related reading.",
            "The AOI is tectonically active; shallow seismic events count as weak corroboration and need another domain.",
            "GDELT has no point geometry, so a GDELT match is time-window and AOI-scoped only.",
            "All live inputs are free public feeds; no paid API, raw waveform, restricted telecom or subsea data is ingested.",
            "Demo mode is wholly synthetic and must not be read as live reporting.",
        ],
    }
