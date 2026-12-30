"""Part 9 payload, live context logging, and analysis entry point."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .db import (
    get_meta,
    init_db,
    list_ais_anomalies,
    list_ais_points,
    list_context_alerts,
    list_context_observations,
    list_events,
    replace_context_alerts,
    upsert_context_observations,
)
from .normalize import to_iso, utcnow
from .part8 import run_part8_analysis
from .part8_seed import seed_part8_demo_if_needed
from .part9_config import (
    ALERT_LOOKBACK_HOURS,
    ALERT_OUTPUT_FIELDS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    AOI_CENTER,
    DOMAINS,
    LIGHTNING_RADIUS_KM,
    LIGHTNING_WINDOW_MINUTES,
    MAX_OBSERVATION_ROWS_RETURNED,
    MIN_BASELINE_DAYS,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    MODULES,
    MONITORED_LOCATIONS,
    NOTICE_CACHE_SECONDS,
    ORBIT_CACHE_SECONDS,
    PART9_GUARDRAILS,
    PART9_SCHEMA,
    PART9_STANDARD,
    PART9_VERSION,
    POLL_INTERVAL_SECONDS,
    PROXY_SOURCES,
    ROLLING_BASELINE_DAYS,
    SATELLITES,
    SIGMA_THRESHOLD,
    STATIC_THRESHOLDS,
)
from .part9_engine import evaluate_context, physical_signals
from .part9_seed import seed_part9_demo_if_needed
from .seed import seed_demo_if_needed


def log_connector_context_observations(
    dataset: str,
    result: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Log usable context observations from connector results.

    Empty IODA responses still carry availability-index rows, so this accepts
    both ok and empty statuses when the payload has context observations.
    """
    now = now or utcnow()
    if str(getattr(result, "status", "")) not in {"ok", "empty"}:
        return []
    data = getattr(result, "data", {}) or {}
    if not isinstance(data, dict) or data.get("kind") != "context":
        return []
    observations: list[dict[str, Any]] = []
    for observation in data.get("observations") or []:
        if not isinstance(observation, dict):
            continue
        copy = dict(observation)
        copy["synthetic"] = False
        observations.append(copy)
    if observations:
        upsert_context_observations(dataset, observations, now)
    return observations


def run_part9_analysis(
    dataset: str,
    *,
    now: datetime | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Evaluate Part 9 context observations, apply filters, and persist alerts."""
    init_db()
    now = now or utcnow()
    observations = list_context_observations(dataset, since_hours=ALERT_LOOKBACK_HOURS, now=now)
    history = list_context_observations(
        dataset,
        since_hours=ROLLING_BASELINE_DAYS * 24 + 24,
        now=now,
    )
    events = list_events(dataset, since_hours=ALERT_LOOKBACK_HOURS, now=now, limit=500)
    ais_anomalies = list_ais_anomalies(dataset)
    ais_points = list_ais_points(dataset)
    # Use Part 8 enriched radar rows so weather-suppressed returns are excluded.
    p8 = run_part8_analysis(dataset, now=now)
    radar_observations = p8.get("observations") or []
    signals = physical_signals(
        events,
        ais_anomalies,
        ais_points,
        radar_observations,
        now=now,
    )
    result = evaluate_context(
        observations,
        signals=signals,
        history=history,
        now=now,
        dataset=dataset,
    )
    if persist:
        replace_context_alerts(dataset, result["alerts"], now)
    result["now"] = now
    result["raw_observations"] = observations
    result["history_count"] = len(history)
    result["signals"] = signals
    result["events"] = events
    return result


def _source_summary() -> dict[str, int]:
    counts = {"wired": 0, "reused": 0, "stub": 0, "demo": 0}
    for source in PROXY_SOURCES:
        status = str(source.get("status") or "stub")
        counts[status] = counts.get(status, 0) + 1
    return counts


def _latest_for(observations: list[dict[str, Any]], **criteria: Any) -> dict[str, Any] | None:
    latest: dict[str, Any] | None = None
    for row in observations:
        if any(row.get(key) != value for key, value in criteria.items()):
            continue
        if latest is None or str(row.get("observed_at") or "") > str(latest.get("observed_at") or ""):
            latest = row
    return latest


def _location_rows(
    observations: list[dict[str, Any]],
    alerts: list[dict[str, Any]],
    suppressed: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for location in MONITORED_LOCATIONS:
        loc_id = str(location["id"])
        loc_obs = [row for row in observations if str(row.get("location_id") or "") == loc_id]
        air: dict[str, float | None] = {}
        for metric in ("pm2_5", "nitrogen_dioxide", "sulphur_dioxide"):
            latest = _latest_for(loc_obs, domain="air_quality", metric=metric)
            air[metric] = latest.get("value") if latest else None
        lightning = _latest_for(loc_obs, domain="lightning")
        lightning_active = bool(
            lightning
            and (
                (lightning.get("raw") or {}).get("active")
                or (lightning.get("value") is not None and float(lightning["value"]) > 0)
            )
        )
        space_rows = [row for row in loc_obs if row.get("domain") == "space"]
        overhead = bool(
            any(bool((row.get("raw") or {}).get("overhead_now")) for row in space_rows)
        )
        coverage = "unknown"
        if space_rows:
            coverage = "satellite_overhead" if overhead else "pass_scheduled"
            if not overhead and not any((row.get("raw") or {}).get("next_pass") for row in space_rows):
                coverage = "no_satellite_overhead"
        notice_rows = [row for row in loc_obs if row.get("domain") == "notice"]
        loc_alerts = [
            alert
            for alert in alerts + suppressed
            if str(alert.get("location_id") or "") == loc_id
        ]
        rows.append(
            {
                "id": loc_id,
                "name": location["name"],
                "lat": location["lat"],
                "lon": location["lon"],
                "kind": location["kind"],
                "purpose": location["purpose"],
                "air_quality": air,
                "lightning_active": lightning_active,
                "lightning_value": lightning.get("value") if lightning else None,
                "coverage_status": coverage,
                "active_notices": len(notice_rows),
                "latest_alert_status": (
                    "promoted"
                    if any(alert.get("status") == "promoted" for alert in loc_alerts)
                    else ("suppressed" if loc_alerts else "clear")
                ),
                "synthetic": any(bool(row.get("synthetic")) for row in loc_obs),
            }
        )
    return rows


def get_part9(mode: str = "demo", *, now: datetime | None = None) -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    init_db()
    now = now or utcnow()
    if mode == "demo":
        base_seeded = seed_demo_if_needed(now=now)
        base_stamp = get_meta("demo_seeded_at")
        p8_stamp = get_meta("part8_demo_seeded_at")
        if base_seeded or not p8_stamp or p8_stamp != base_stamp:
            if not base_seeded:
                seed_demo_if_needed(force=True, now=now)
            seed_part8_demo_if_needed(now, force=True)
        p9_stamp = get_meta("part9_demo_seeded_at")
        if base_seeded or not p9_stamp or p9_stamp != base_stamp:
            if not base_seeded and not get_meta("demo_seeded_at"):
                seed_demo_if_needed(force=True, now=now)
            seed_part9_demo_if_needed(now, force=True)
    analysis = run_part9_analysis(mode, now=now)
    observations = list_context_observations(
        mode,
        since_hours=ALERT_LOOKBACK_HOURS,
        now=now,
        limit=MAX_OBSERVATION_ROWS_RETURNED,
    )
    all_recent = list_context_observations(mode, since_hours=ALERT_LOOKBACK_HOURS, now=now)
    alerts = analysis["promoted_alerts"]
    suppressed = analysis["suppressed_alerts"]
    evaluated = analysis.get("evaluated") or []
    baselines = [
        {key: value for key, value in row.items() if key not in {"raw", "observed_dt"}}
        for row in evaluated
    ]
    source_counts = _source_summary()
    lightning_suppressed = [
        alert for alert in suppressed if "lightning" in (alert.get("suppressed_by") or [])
    ]
    notice_suppressed = [
        alert for alert in suppressed if "active_notice" in (alert.get("suppressed_by") or [])
    ]
    scheduled_warned = [
        alert for alert in alerts + suppressed if alert.get("notice_status") == "scheduled_warned"
    ]
    coverage_counts: dict[str, int] = {}
    for alert in alerts + suppressed:
        status = str(alert.get("coverage_status") or "unknown")
        coverage_counts[status] = coverage_counts.get(status, 0) + 1
    domain_counts: dict[str, int] = {}
    for row in all_recent:
        domain = str(row.get("domain") or "unknown")
        domain_counts[domain] = domain_counts.get(domain, 0) + 1

    summary = {
        "version_tag": PART9_VERSION,
        "modules": len(MODULES),
        "locations": len(MONITORED_LOCATIONS),
        "satellites": len(SATELLITES),
        "source_total": len(PROXY_SOURCES),
        "wired_sources": source_counts["wired"],
        "reused_sources": source_counts["reused"],
        "stub_sources": source_counts["stub"],
        "demo_sources": source_counts["demo"],
        "free_only": all(int(source.get("cost_usd") or 0) == 0 for source in PROXY_SOURCES),
        "paid_api_count": 0,
        "raw_waveform_ingest": False,
        "observations_total": len(all_recent),
        "history_rows": int(analysis.get("history_count") or 0),
        "trigger_metrics_evaluated": len(evaluated),
        "flagged_triggers": len(analysis.get("flagged") or []),
        "candidates": len(alerts) + len(suppressed),
        "promoted_alerts": len(alerts),
        "suppressed_alerts": len(suppressed),
        "lightning_suppressed": len(lightning_suppressed),
        "notice_suppressed": len(notice_suppressed),
        "scheduled_warned": len(scheduled_warned),
        "active_lightning_points": len(analysis.get("lightning_active") or []),
        "active_notice_count": len(analysis.get("active_notices") or []),
        "coverage_overhead_alerts": coverage_counts.get("satellite_overhead", 0),
        "coverage_pass_scheduled_alerts": coverage_counts.get("pass_scheduled", 0),
        "coverage_no_overhead_alerts": coverage_counts.get("no_satellite_overhead", 0),
        "coverage_unknown_alerts": coverage_counts.get("unknown", 0),
        "rolling_baselines_ready": sum(
            1 for row in evaluated if row.get("baseline_mode") == "rolling"
        ),
        "static_baselines": sum(
            1 for row in evaluated if row.get("baseline_mode") == "static"
        ),
        "domains_aligned": sorted({d for alert in alerts for d in alert.get("domains", [])}),
        "signal_count": len(analysis.get("signals") or []),
        "snapshot_at": to_iso(now),
    }

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Demo mode is wholly synthetic. All readings are generated to exercise the "
            "filters and must not be read as live reporting."
        )
        gaps.append(
            "Demo baseline rows cover 30 synthetic days; live baselines need 14 distinct "
            "days before the 2.5 sigma rule replaces static thresholds."
        )
        gaps.append(
            "Demo mirrors the live gaps: NGA MSI is under maintenance (HTTP 503), lightning "
            "uses the Open-Meteo model proxy rather than NOAA GLM flashes, and OpenAQ, "
            "Cloudflare Radar, and Sentinel-5P TROPOMI stay stubs without free keys. AirNow "
            "is wired through keyless public hourly files for three CONUS stations, and a "
            "keyless US NWS marine alert proxy covers US coastal waters only."
        )
    else:
        gaps.append(
            "Rolling baselines need 14 distinct days of live readings. Until then, outage "
            "and air-quality checks use the documented static thresholds."
        )
        gaps.append(
            "NGA MSI connector is wired, but msi.nga.mil is under maintenance and returned "
            "HTTP 503. FAA TFR WFS is the live geolocated notice feed. A keyless US NWS "
            "marine alert proxy adds active US coastal marine warnings at three offshore "
            "proxy points (KVBX, KAKQ, KAMX), but it does not cover the AOI or global "
            "maritime warnings and is not an NGA MSI replacement."
        )
        gaps.append(
            "Lightning uses the keyless Open-Meteo lightning-potential model proxy, not "
            "NOAA GLM flash counts. NOAA GLM raw LCFA files are available on public S3, but "
            "they are 20-second HDF5 granules and need a NetCDF/HDF5 reader plus about 90 "
            "files per 30 minutes per satellite, so they are not polled. Blitzortung is "
            "excluded because its terms prohibit automatic download."
        )
        gaps.append(
            "CelesTrak pass windows use an approximate two-body model, not a precision SGP4 "
            "ephemeris. They separate overhead coverage from no coverage; they are not tasking."
        )
        gaps.append(
            "OpenAQ, Cloudflare Radar, and Sentinel-5P TROPOMI need free keys or product "
            "downloads and stay stubs. Live air quality uses keyless Open-Meteo data plus "
            "keyless EPA AirNow ground monitors near KVBX, KAKQ, and KESX. AirNow has no "
            "hourly rows for the AOI or KAMX."
        )
        gaps.append(
            "IODA outage summaries are country-scoped with no point geometry; the AOI center "
            "is used as a labelled proxy point. GDELT matches are AOI-scoped by time only."
        )
        gaps.append(
            "The Strait of Hormuz has no NEXRAD coverage, and AIS depends on the configured "
            "Part 3 feed. Absence of a signal is not proof that no event occurred."
        )
    gaps.append(
        "No single free feed confirms a strike, chemical release, or blackout. Every promoted "
        "alert is a lead for analyst review, not an attribution or confirmation."
    )

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": (
            "Synthetic demo context proxy"
            if mode == "demo"
            else "Live public context, notice, orbital, and air-quality feeds"
        ),
        "synthetic": mode == "demo",
        "standard": PART9_STANDARD,
        "version_tag": PART9_VERSION,
        "summary": summary,
        "thresholds": {
            "poll_interval_seconds": POLL_INTERVAL_SECONDS,
            "orbit_cache_seconds": ORBIT_CACHE_SECONDS,
            "notice_cache_seconds": NOTICE_CACHE_SECONDS,
            "sigma_threshold": SIGMA_THRESHOLD,
            "rolling_baseline_days": ROLLING_BASELINE_DAYS,
            "min_baseline_days": MIN_BASELINE_DAYS,
            "alignment_radius_km": ALIGNMENT_RADIUS_KM,
            "alignment_window_minutes": ALIGNMENT_WINDOW_MINUTES,
            "lightning_radius_km": LIGHTNING_RADIUS_KM,
            "lightning_window_minutes": LIGHTNING_WINDOW_MINUTES,
            "min_independent_domains": MIN_INDEPENDENT_DOMAINS,
            "min_corroborating_sources": MIN_CORROBORATING_SOURCES,
            "alert_lookback_hours": ALERT_LOOKBACK_HOURS,
            "static_thresholds": STATIC_THRESHOLDS,
        },
        "alert_output_fields": ALERT_OUTPUT_FIELDS,
        "domains": DOMAINS,
        "modules": MODULES,
        "guardrails": PART9_GUARDRAILS,
        "sources": PROXY_SOURCES,
        "aoi_center": AOI_CENTER,
        "monitored_locations": MONITORED_LOCATIONS,
        "locations": _location_rows(all_recent, alerts, suppressed),
        "satellites": SATELLITES,
        "source_counts": source_counts,
        "domain_counts": domain_counts,
        "observations": observations,
        "baselines": baselines,
        "lightning_active": analysis.get("lightning_active") or [],
        "active_notices": analysis.get("active_notices") or [],
        "alerts": alerts,
        "suppressed": suppressed,
        "schema": PART9_SCHEMA,
        "gaps": gaps,
        "caveats": [
            "A 2.5 sigma deviation or static threshold is a lead, not confirmation of an outage, release, or attack.",
            "An active TFR or MSI notice tags a matching anomaly scheduled/warned; it does not prove the notice is the cause.",
            "Lightning suppression uses a model lightning-potential proxy, not observed NOAA GLM flashes.",
            "US NWS marine alerts cover only US coastal waters at three offshore proxy points and are weather warnings, not NGA MSI naval, GPS, missile, or global maritime notices.",
            "Satellite pass coverage is approximate and only says whether an imaging/thermal satellite was overhead.",
            "Air-quality readings combine Open-Meteo model values with EPA AirNow ground monitors at three CONUS stations; neither is a complete local sensor network.",
            "IODA outage summaries are country-scoped; the AOI center is a labelled proxy point.",
            "Demo mode is wholly synthetic and must not be read as live reporting.",
            "All live inputs are free public feeds; no paid API key, raw waveform, or restricted data is used.",
        ],
    }
