"""Ingestion job and overview assembly. The API and UI never call feeds directly."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Callable

from .config import (
    CATEGORY_META,
    PIR,
    SCORE_WEIGHTS,
    SOURCE_CATALOG,
    TECTONIC_SEISMIC_WEIGHT,
    source_name,
)
from .connectors import (
    fetch_adsbfi_flights,
    fetch_airnow,
    fetch_baro_pressure,
    fetch_celestrak_passes,
    fetch_emsc,
    fetch_faa_tfr,
    fetch_firms,
    fetch_gdelt,
    fetch_ioda,
    fetch_nexrad_level2,
    fetch_nga_msi,
    fetch_nws_alerts,
    fetch_nws_marine,
    fetch_open_meteo_air,
    fetch_open_meteo_lightning,
    fetch_opensky_flights,
    fetch_swpc_dst,
    fetch_swpc_kp,
    fetch_usgs,
)
from .connectors.base import ConnectorResult
from .http_guard import HttpClient, USER_AGENT
from .db import (
    add_ingest_run,
    delete_alert_rows,
    get_event_rows,
    init_db,
    insert_alerts,
    latest_runs,
    list_events,
    load_alerts,
    prune_events,
    set_environment_state,
    upsert_events,
)
from .normalize import from_iso, to_iso, utcnow
from .ops import record_connector_ops
from .part7 import log_connector_proxy_observations, run_part7_analysis
from .regions import (
    GLOBAL_WATCH_REGION_ID,
    PRIMARY_REGION_ID,
    REGION_BY_ID,
    region_id_for_point,
)
from .part8 import log_connector_radar_observations, run_part8_analysis
from .part9 import log_connector_context_observations, run_part9_analysis
from .scoring import build_alerts_from_events
from .seed import seed_demo_if_needed

CONNECTORS: list[tuple[str, Callable[[HttpClient, datetime], ConnectorResult]]] = [
    ("firms_viirs", fetch_firms),
    ("usgs_quake", fetch_usgs),
    ("emsc_quake", fetch_emsc),
    ("gdelt_doc", fetch_gdelt),
    ("ioda", fetch_ioda),
    ("swpc_kp", fetch_swpc_kp),
    ("swpc_dst", fetch_swpc_dst),
    ("baro_pressure", fetch_baro_pressure),
    ("opensky", fetch_opensky_flights),
    ("adsb_fi", fetch_adsbfi_flights),
    ("nexrad_level2", fetch_nexrad_level2),
    ("nws_alerts", fetch_nws_alerts),
    ("faa_tfr", fetch_faa_tfr),
    ("nga_msi", fetch_nga_msi),
    ("nws_marine", fetch_nws_marine),
    ("open_meteo_air", fetch_open_meteo_air),
    ("airnow", fetch_airnow),
    ("open_meteo_lightning", fetch_open_meteo_lightning),
    ("celestrak", fetch_celestrak_passes),
]

def _rebuild_alerts(dataset: str, now: datetime) -> list[dict[str, Any]]:
    alerts = build_alerts_from_events(get_event_rows(dataset), now)
    delete_alert_rows(dataset)
    insert_alerts(dataset, alerts)
    return alerts


def run_live_ingest() -> dict[str, Any]:
    """Poll all wired connectors, store normalized events, rebuild live alerts."""
    init_db()
    now = utcnow()
    results: list[dict[str, Any]] = []
    proxy_logged = 0
    radar_logged = 0
    context_logged = 0
    with HttpClient() as client:
        for source, fetch in CONNECTORS:
            started = utcnow()
            try:
                result = fetch(client, now)
            except Exception as exc:  # one broken feed must not stop the job
                result = ConnectorResult(
                    status="error",
                    message=f"{type(exc).__name__}: {str(exc)[:240]}",
                )
            finished = utcnow()
            stored = 0
            if result.status == "ok" and result.events:
                stored = upsert_events("live", result.events, now)
            if result.status == "ok":
                try:
                    logged = log_connector_proxy_observations("live", source, result, now)
                    proxy_logged += len(logged)
                except Exception:
                    # Proxy logging must not stop the PIR event loop.
                    pass
                try:
                    radar_rows = log_connector_radar_observations("live", source, result, now)
                    radar_logged += len(radar_rows)
                except Exception:
                    # Radar logging must not stop the PIR event loop.
                    pass
            if result.status in {"ok", "empty"}:
                try:
                    context_rows = log_connector_context_observations("live", result, now)
                    context_logged += len(context_rows)
                except Exception:
                    # Context logging must not stop the PIR event loop.
                    pass
            raw_observed_at: datetime | None = None
            if source == "swpc_kp" and result.status == "ok" and result.data:
                kp_observed = now
                if result.data.get("observed_at"):
                    try:
                        kp_observed = from_iso(result.data["observed_at"])
                    except (TypeError, ValueError):
                        kp_observed = now
                raw_observed_at = kp_observed
                set_environment_state(
                    "live",
                    "kp",
                    kp_observed,
                    result.data,
                    source=source,
                    message=result.message,
                    fetched_at=finished,
                )
            elif result.events:
                try:
                    raw_observed_at = max(from_iso(event.observed_at) for event in result.events)
                except (TypeError, ValueError):
                    raw_observed_at = None
            add_ingest_run(
                dataset="live",
                source=source,
                started_at=started,
                finished_at=finished,
                status=result.status,
                fetched=result.fetched,
                stored=stored,
                message=result.message,
                fetched_at=finished,
                raw_observed_at=raw_observed_at,
            )
            record_connector_ops(
                "live",
                source,
                status=result.status,
                message=result.message,
                data=result.data,
                raw_timestamp=to_iso(raw_observed_at) if raw_observed_at else None,
                fetched_at=finished,
            )
            results.append(
                {
                    "source": source,
                    "source_name": source_name(source),
                    "status": result.status,
                    "fetched": result.fetched,
                    "stored": stored,
                    "message": result.message,
                }
            )

    prune_events("live", older_than_days=7, now=now)
    alerts = _rebuild_alerts("live", now)
    multi = sum(1 for alert in alerts if alert["tier"] == "multi-source")
    try:
        part7_result = run_part7_analysis("live", now=now)
        proxy_alerts = len(part7_result["promoted_alerts"])
        proxy_suppressed = len(part7_result["suppressed_alerts"])
    except Exception:
        proxy_alerts = 0
        proxy_suppressed = 0
    try:
        part8_result = run_part8_analysis("live", now=now)
        radar_alerts = len(part8_result["promoted_alerts"])
        radar_suppressed = len(part8_result["suppressed_alerts"])
    except Exception:
        radar_alerts = 0
        radar_suppressed = 0
    try:
        part9_result = run_part9_analysis("live", now=now)
        context_alerts = len(part9_result["promoted_alerts"])
        context_suppressed = len(part9_result["suppressed_alerts"])
    except Exception:
        context_alerts = 0
        context_suppressed = 0
    return {
        "finished_at": to_iso(utcnow()),
        "connectors": results,
        "events_24h": len(list_events("live", since_hours=PIR["lookback_hours"], now=now)),
        "alerts": len(alerts),
        "multi_source_alerts": multi,
        "proxy_observations_logged": proxy_logged,
        "proxy_alerts": proxy_alerts,
        "proxy_suppressed": proxy_suppressed,
        "radar_observations_logged": radar_logged,
        "radar_alerts": radar_alerts,
        "radar_suppressed": radar_suppressed,
        "context_observations_logged": context_logged,
        "context_alerts": context_alerts,
        "context_suppressed": context_suppressed,
    }


def _build_data_gaps(mode: str, runs: list[dict[str, Any]]) -> list[str]:
    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Synthetic demo dataset — all signals are illustrative and must not be read "
            "as live reporting."
        )
        gaps.append(
            "Cloudflare Radar, adsb.lol, Copernicus imagery, OpenAQ, NOAA GLM flash counts, "
            "and Sentinel-5P TROPOMI product downloads are reference-only or stubs in v0.9. "
            "Part 9 polls FAA TFR, NGA MSI, keyless US NWS marine alerts, Open-Meteo air "
            "quality, EPA AirNow public hourly files, Open-Meteo lightning potential, and "
            "CelesTrak GP through the Part 6 guard at a 30-minute baseline with 6-hour "
            "caches for notices and orbital elements."
        )
        return gaps

    if not runs:
        gaps.append(
            "No live collection has run yet. Use “Collect live” or start the scheduler "
            "to poll the wired feeds."
        )
    run_by_source = {run["source"]: run for run in runs}
    for source, _ in CONNECTORS:
        run = run_by_source.get(source)
        if run is None:
            gaps.append(f"{source_name(source)} — no ingest run recorded.")
        elif run["status"] in {"skipped", "error"}:
            gaps.append(f"{source_name(source)} — {run['message']}")
    if not any(run["status"] == "ok" for run in runs):
        gaps.append(
            "No wired feed returned usable events in the latest run. Empty feeds are "
            "unknowns, not negative findings."
        )
    return gaps


def _with_region_id(alert: dict[str, Any]) -> dict[str, Any]:
    """Attach a region id, including for old stored alerts without one."""
    lat, lon = alert.get("lat"), alert.get("lon")
    if lat is not None and lon is not None:
        alert["region_id"] = region_id_for_point(lat, lon) or GLOBAL_WATCH_REGION_ID
    else:
        stored = alert.get("region_id")
        alert["region_id"] = stored if stored in REGION_BY_ID else PRIMARY_REGION_ID
    return alert


def get_overview(mode: str = "demo") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    init_db()
    if mode == "demo":
        seed_demo_if_needed()
    now = utcnow()
    events = list_events(mode, since_hours=PIR["lookback_hours"], now=now, limit=500)
    alerts = [_with_region_id(alert) for alert in load_alerts(mode, now)]
    # Keep the view inside the PIR lookback even if an old alert row survived.
    alerts = [
        alert
        for alert in alerts
        if (now.timestamp() - _iso_ts(alert["window_end"])) <= PIR["lookback_hours"] * 3600 + 60
    ]
    multi = [alert for alert in alerts if alert["tier"] == "multi-source"]
    signals = [alert for alert in alerts if alert["tier"] != "multi-source"]
    runs = latest_runs(mode)
    gaps = _build_data_gaps(mode, runs)

    counts_by_category: dict[str, int] = {}
    for event in events:
        counts_by_category[event["category"]] = counts_by_category.get(event["category"], 0) + 1
    nonspatial = sum(1 for event in events if event["location_precision"] != "point")
    sources_in_view = len({event["source"] for event in events})
    latest_observation = max((event["observed_at"] for event in events), default=None)

    run_by_source = {run["source"]: run for run in runs}
    sources = []
    for item in SOURCE_CATALOG:
        copy = dict(item)
        run = run_by_source.get(item["id"])
        copy["latest_run"] = (
            {
                "status": run["status"],
                "message": run["message"],
                "stored": run["stored"],
                "finished_at": run["finished_at"],
            }
            if run
            else None
        )
        sources.append(copy)

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": "Synthetic demo" if mode == "demo" else "Live public feeds",
        "pir": PIR,
        "category_meta": CATEGORY_META,
        "scoring": {
            "category_weights": SCORE_WEIGHTS,
            "tectonic_seismic_weight": TECTONIC_SEISMIC_WEIGHT,
            "convergence_bonus": 14,
            "tight_25km_bonus": 6,
            "tight_50km_bonus": 3,
            "recency_bonuses": {"1h": 8, "3h": 5, "6h": 2},
            "tiers": {
                "unconfirmed": "Single raw feed spike, or only one corroborating source type.",
                "multi-source": "Two or more independent source types inside the radius and time window.",
            },
        },
        "metrics": {
            "multi_source_alerts": len(multi),
            "unconfirmed_signals": len(signals),
            "raw_events_24h": len(events),
            "sources_in_view": sources_in_view,
            "latest_observation": latest_observation,
            "data_gaps": len(gaps),
            "nonspatial_events": nonspatial,
        },
        "alerts": multi,
        "signals": signals,
        "events": events,
        "category_counts": counts_by_category,
        "runs": runs,
        "sources": sources,
        "data_gaps": gaps,
        "caveats": [
            "A thermal anomaly is never classified as a strike.",
            "Seismic signals are weak corroboration in this tectonic AOI.",
            "Multiple items from one feed count once for tiering.",
            "AOI-scoped feeds corroborate in time only; they have no point geometry.",
        ],
    }


def _iso_ts(value: str) -> float:
    from .normalize import from_iso

    return from_iso(value).timestamp()
