"""Ingestion job and overview assembly. The API and UI never call feeds directly."""

from __future__ import annotations

import html
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable

from .config import (
    CATEGORY_META,
    LIVE_CONTEXT_SOURCES,
    PIR,
    SCORE_WEIGHTS,
    SOURCE_CATALOG,
    TECTONIC_SEISMIC_WEIGHT,
    source_name,
)
from .connectors import (
    fetch_adsb_lol_flights,
    fetch_adsbfi_flights,
    fetch_airnow,
    fetch_baro_pressure,
    fetch_celestrak_passes,
    fetch_emsc,
    fetch_faa_nas,
    fetch_faa_tfr,
    fetch_firms,
    fetch_gdacs_rss,
    fetch_gdelt,
    fetch_google_news,
    fetch_ioda,
    fetch_nasa_eonet,
    fetch_nexrad_level2,
    fetch_nga_msi,
    fetch_noaa_coops,
    fetch_noaa_drap,
    fetch_noaa_goes,
    fetch_noaa_ndbc,
    fetch_norfolk_fire_calls,
    fetch_nws_alerts,
    fetch_nws_marine,
    fetch_ofac_sdn,
    fetch_open_meteo_air,
    fetch_open_meteo_lightning,
    fetch_ooni,
    fetch_opensky_flights,
    fetch_portwatch,
    fetch_reliefweb,
    fetch_swpc_dst,
    fetch_swpc_kp,
    fetch_usgs,
)
from .connectors.base import ConnectorResult
from .http_guard import HttpClient, USER_AGENT
from .db import (
    add_ingest_run,
    count_watchlist,
    delete_alert_rows,
    delete_source_events,
    get_event_rows,
    get_events_by_ids,
    init_db,
    insert_alerts,
    latest_runs,
    list_dynamic_regions,
    list_events,
    list_watchlist,
    load_alerts,
    prune_events,
    replace_dynamic_regions,
    replace_watchlist,
    run_health_by_source,
    set_environment_state,
    upsert_events,
)
from .dynamic_regions import build_dynamic_alerts, build_dynamic_regions
from .normalize import format_duration, from_iso, to_iso, utcnow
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
from .unified import unify_part_alerts

CONNECTORS: list[tuple[str, Callable[[HttpClient, datetime], ConnectorResult]]] = [
    ("firms_viirs", fetch_firms),
    ("usgs_quake", fetch_usgs),
    ("emsc_quake", fetch_emsc),
    ("gdacs_rss", fetch_gdacs_rss),
    ("nasa_eonet", fetch_nasa_eonet),
    ("gdelt_doc", fetch_gdelt),
    ("google_news_rss", fetch_google_news),
    ("ioda", fetch_ioda),
    ("ooni", fetch_ooni),
    ("swpc_kp", fetch_swpc_kp),
    ("swpc_dst", fetch_swpc_dst),
    ("noaa_goes", fetch_noaa_goes),
    ("noaa_drap", fetch_noaa_drap),
    ("baro_pressure", fetch_baro_pressure),
    ("opensky", fetch_opensky_flights),
    ("adsb_fi", fetch_adsbfi_flights),
    ("adsb_lol_live", fetch_adsb_lol_flights),
    ("nexrad_level2", fetch_nexrad_level2),
    ("nws_alerts", fetch_nws_alerts),
    ("faa_tfr", fetch_faa_tfr),
    ("nga_msi", fetch_nga_msi),
    ("nws_marine", fetch_nws_marine),
    ("open_meteo_air", fetch_open_meteo_air),
    ("airnow", fetch_airnow),
    ("open_meteo_lightning", fetch_open_meteo_lightning),
    ("celestrak", fetch_celestrak_passes),
    ("ofac_sdn", fetch_ofac_sdn),
    ("portwatch", fetch_portwatch),
    ("reliefweb", fetch_reliefweb),
    ("noaa_ndbc", fetch_noaa_ndbc),
    ("noaa_coops", fetch_noaa_coops),
    ("faa_nas", fetch_faa_nas),
    ("norfolk_cad", fetch_norfolk_fire_calls),
]

LIVE_CONTEXT_LOOKBACK_HOURS = 168
INGEST_SUCCESS_STATUSES = {"ok", "empty"}
SOURCE_STALE_AFTER_SECONDS = 2 * 3600
_HTML_COMMENT_RE = re.compile(r"<!--.*?(?:-->|$)", re.DOTALL)
_HTML_BLOCK_RE = re.compile(
    r"<(script|style)\b[^>]*>.*?(?:</\1\s*>|$)", re.IGNORECASE | re.DOTALL
)
_HTML_TAG_RE = re.compile(r"<[!/?a-zA-Z][^>]*(?:>|$)")

def _rebuild_alerts(
    dataset: str,
    now: datetime,
    dynamic_regions: list[dict[str, Any]] | None = None,
    extra_alerts: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    rows = get_event_rows(dataset)
    if dataset == "live":
        local_rows = [
            row
            for row in rows
            if (row["scope"] if "scope" in row.keys() else "local") != "global"
        ]
        alerts = build_alerts_from_events(local_rows, now)
        alerts.extend(build_dynamic_alerts(dynamic_regions or [], now))
        alerts.extend(extra_alerts or [])
        alerts.sort(
            key=lambda alert: (
                1 if alert["tier"] == "multi-source" else 0,
                alert["score"],
                alert["window_end"],
            ),
            reverse=True,
        )
    else:
        alerts = build_alerts_from_events(rows, now)
    delete_alert_rows(dataset)
    insert_alerts(dataset, alerts)
    return alerts


def _fetch_workers(connector_count: int) -> int:
    try:
        configured = int(os.getenv("LATTICE_FETCH_WORKERS", "6"))
    except ValueError:
        configured = 6
    return max(1, min(configured, max(1, connector_count)))


def _fetch_connector(
    source: str,
    fetch: Callable[[HttpClient, datetime], ConnectorResult],
    client: HttpClient,
    now: datetime,
) -> tuple[str, datetime, datetime, ConnectorResult]:
    started = utcnow()
    try:
        result = fetch(client, now)
    except Exception as exc:  # one broken feed must not stop the job
        result = ConnectorResult(
            status="error",
            message=f"{type(exc).__name__}: {str(exc)[:240]}",
        )
    finished = utcnow()
    return source, started, finished, result


def _notify_progress(
    progress: Callable[[int, int, str], None] | None,
    done: int,
    total: int,
    source: str,
) -> None:
    if progress is None:
        return
    try:
        progress(done, total, source)
    except Exception:
        pass


def run_live_ingest(
    progress: Callable[[int, int, str], None] | None = None,
) -> dict[str, Any]:
    """Poll all wired connectors, store normalized events, rebuild live alerts."""
    init_db()
    now = utcnow()
    results: list[dict[str, Any]] = []
    proxy_logged = 0
    radar_logged = 0
    context_logged = 0
    with HttpClient() as client:
        connectors = list(CONNECTORS)
        total = len(connectors)
        workers = _fetch_workers(total)
        _notify_progress(progress, 0, total, "")
        completed = 0
        if workers > 1:
            indexed: list[tuple[str, datetime, datetime, ConnectorResult] | None] = [
                None
            ] * total
            with ThreadPoolExecutor(
                max_workers=workers, thread_name_prefix="lattice-fetch"
            ) as pool:
                future_map = {
                    pool.submit(_fetch_connector, source, fetch, client, now): index
                    for index, (source, fetch) in enumerate(connectors)
                }
                for future in as_completed(future_map):
                    index = future_map[future]
                    indexed[index] = future.result()
                    completed += 1
                    _notify_progress(progress, completed, total, connectors[index][0])
            fetched = [item for item in indexed if item is not None]
        else:
            fetched = []
            for source, fetch in connectors:
                fetched.append(_fetch_connector(source, fetch, client, now))
                completed += 1
                _notify_progress(progress, completed, total, source)
        for source, started, finished, result in fetched:
            stored = 0
            if (
                result.status == "ok"
                and isinstance(result.data, dict)
                and result.data.get("kind") == "watchlist"
            ):
                if not result.data.get("cached"):
                    stored = replace_watchlist(
                        "live",
                        str(result.data.get("list_id") or source),
                        list(result.data.get("entries") or []),
                        now,
                    )
            else:
                snapshot = bool(
                    isinstance(result.data, dict) and result.data.get("snapshot")
                )
                if snapshot and result.status in {"ok", "empty"}:
                    delete_source_events("live", source)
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
            ops_data = result.data
            if isinstance(result.data, dict) and result.data.get("kind") == "watchlist":
                ops_data = {
                    key: value
                    for key, value in result.data.items()
                    if key != "entries"
                }
                ops_data["entry_count"] = stored
            record_connector_ops(
                "live",
                source,
                status=result.status,
                message=result.message,
                data=ops_data,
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
    dynamic_regions = build_dynamic_regions(get_event_rows("live"), now)
    replace_dynamic_regions("live", dynamic_regions, now)
    part7_promoted: list[dict[str, Any]] = []
    part8_promoted: list[dict[str, Any]] = []
    part9_promoted: list[dict[str, Any]] = []
    try:
        part7_result = run_part7_analysis("live", now=now)
        part7_promoted = list(part7_result["promoted_alerts"])
        proxy_alerts = len(part7_promoted)
        proxy_suppressed = len(part7_result["suppressed_alerts"])
    except Exception:
        proxy_alerts = 0
        proxy_suppressed = 0
    try:
        part8_result = run_part8_analysis("live", now=now)
        part8_promoted = list(part8_result["promoted_alerts"])
        radar_alerts = len(part8_promoted)
        radar_suppressed = len(part8_result["suppressed_alerts"])
    except Exception:
        radar_alerts = 0
        radar_suppressed = 0
    try:
        part9_result = run_part9_analysis("live", now=now)
        part9_promoted = list(part9_result["promoted_alerts"])
        context_alerts = len(part9_promoted)
        context_suppressed = len(part9_result["suppressed_alerts"])
    except Exception:
        context_alerts = 0
        context_suppressed = 0
    unified_alerts = unify_part_alerts(
        part7_promoted,
        part8_promoted,
        part9_promoted,
        now=now,
        dynamic_regions=dynamic_regions,
    )
    alerts = _rebuild_alerts("live", now, dynamic_regions, unified_alerts)
    multi = sum(1 for alert in alerts if alert["tier"] == "multi-source")
    return {
        "finished_at": to_iso(utcnow()),
        "connectors": results,
        "events_24h": len(list_events("live", since_hours=PIR["lookback_hours"], now=now)),
        "dynamic_regions": len(dynamic_regions),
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


def _clean_failure_reason(message: Any) -> str:
    """Keep the readable cause of a failure and drop HTML error bodies."""
    text = _HTML_COMMENT_RE.sub(" ", str(message or ""))
    text = _HTML_BLOCK_RE.sub(" ", text)
    text = _HTML_TAG_RE.sub(" ", text)
    text = " ".join(html.unescape(text).split()).rstrip(" :;,-")
    if len(text) > 300:
        text = text[:299].rstrip() + "…"
    return text


def _format_gap_time(value: Any) -> str:
    if not value:
        return "unknown"
    try:
        return from_iso(str(value)).strftime("%d %b %H:%M UTC")
    except (TypeError, ValueError):
        return str(value)


def _stale_gap_detail(health: dict[str, Any]) -> str:
    age = int(health.get("data_age_seconds") or 0)
    return (
        f"no successful poll for {format_duration(age)} "
        f"(last success {_format_gap_time(health.get('last_success_at'))})."
    )


def _source_health(run_stats: dict[str, Any], now: datetime) -> dict[str, Any]:
    """Build one source's health from its latest success and failure runs."""
    last_success = run_stats.get("last_success") or {}
    last_failure = run_stats.get("last_failure") or {}
    last_success_at = last_success.get("finished_at") or None
    data_age_seconds: int | None = None
    stale = False
    stale_reason = ""
    if last_success_at:
        try:
            age = max(0, int((now - from_iso(str(last_success_at))).total_seconds()))
        except (TypeError, ValueError):
            age = None
        if age is not None:
            data_age_seconds = age
            if age > SOURCE_STALE_AFTER_SECONDS:
                stale = True
                stale_reason = f"No successful poll for {format_duration(age)}."
    last_success_id = int(last_success.get("id") or 0)
    last_failure_id = int(last_failure.get("id") or 0)
    if last_success_id and last_failure_id:
        failure_is_current = last_failure_id > last_success_id
    else:
        failure_is_current = bool(last_failure) and (
            not last_success
            or str(last_failure.get("finished_at") or "")
            >= str(last_success.get("finished_at") or "")
        )
    failure_reason = (
        _clean_failure_reason(last_failure.get("message"))
        if failure_is_current
        else ""
    )
    if failure_is_current and not failure_reason:
        failure_reason = "No failure reason recorded."
    return {
        "last_success_at": last_success_at,
        "last_success_status": last_success.get("status"),
        "data_age_seconds": data_age_seconds,
        "last_failure_at": last_failure.get("finished_at") or None,
        "last_failure_status": last_failure.get("status"),
        "failure_reason": failure_reason,
        "stale": stale,
        "stale_after_seconds": SOURCE_STALE_AFTER_SECONDS,
        "stale_reason": stale_reason,
    }


def _build_data_gaps(
    mode: str,
    runs: list[dict[str, Any]],
    source_health: dict[str, dict[str, Any]] | None = None,
) -> list[str]:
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
    health_by_source = source_health or {}
    for source, _ in CONNECTORS:
        run = run_by_source.get(source)
        health = health_by_source.get(source) or {}
        if run is None:
            gaps.append(f"{source_name(source)} — no ingest run recorded.")
        elif run["status"] not in INGEST_SUCCESS_STATUSES:
            reason = (
                health.get("failure_reason")
                or _clean_failure_reason(run.get("message"))
                or "No failure reason recorded."
            )
            line = f"{source_name(source)} — {reason}"
            if health.get("stale"):
                if line[-1] not in ".!?":
                    line += "."
                line += f" Stale: {_stale_gap_detail(health)}"
            gaps.append(line)
        elif health.get("stale"):
            gaps.append(f"{source_name(source)} — stale: {_stale_gap_detail(health)}")
    if not any(run["status"] == "ok" for run in runs):
        gaps.append(
            "No wired feed returned usable events in the latest run. Empty feeds are "
            "unknowns, not negative findings."
        )
    return gaps


def _with_region_id(
    alert: dict[str, Any],
    dynamic_regions: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Attach a region id, keeping active automatic-region ids."""
    dynamic_ids = {region["id"] for region in (dynamic_regions or [])}
    stored = alert.get("region_id")
    if stored in dynamic_ids:
        return alert
    lat, lon = alert.get("lat"), alert.get("lon")
    if lat is not None and lon is not None:
        alert["region_id"] = region_id_for_point(lat, lon) or GLOBAL_WATCH_REGION_ID
    else:
        alert["region_id"] = stored if stored in REGION_BY_ID else PRIMARY_REGION_ID
    return alert


def get_live_dynamic_regions() -> list[dict[str, Any]]:
    """Return active automatic regions for the live dataset."""
    init_db()
    return list_dynamic_regions("live", utcnow())


def get_overview(mode: str = "demo") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    init_db()
    if mode == "demo":
        seed_demo_if_needed()
    now = utcnow()
    dynamic_regions = list_dynamic_regions("live", now) if mode == "live" else []
    if mode == "live":
        local_events = list_events(
            mode, since_hours=PIR["lookback_hours"], now=now, limit=500, scope="local"
        )
        dynamic_event_ids = sorted(
            {
                event_id
                for region in dynamic_regions
                for event_id in region.get("event_ids") or []
            }
        )
        dynamic_events = get_events_by_ids(mode, dynamic_event_ids, now=now)
        context_events = list_events(
            mode,
            since_hours=LIVE_CONTEXT_LOOKBACK_HOURS,
            now=now,
            limit=400,
            scope="global",
            sources=list(LIVE_CONTEXT_SOURCES),
        )
        known_ids = {event["id"] for event in local_events + dynamic_events}
        context_events = [
            event
            for event in context_events
            if event["id"] not in known_ids and _inside_context_window(event)
        ]
        events = sorted(
            local_events + dynamic_events + context_events,
            key=lambda item: item["observed_at"],
            reverse=True,
        )[:500]
    else:
        events = list_events(mode, since_hours=PIR["lookback_hours"], now=now, limit=500)
    alerts = [
        _with_region_id(alert, dynamic_regions)
        for alert in load_alerts(mode, now)
    ]
    # Keep the view inside the PIR lookback even if an old alert row survived.
    alerts = [
        alert
        for alert in alerts
        if (now.timestamp() - _iso_ts(alert["window_end"])) <= PIR["lookback_hours"] * 3600 + 60
    ]
    if mode == "live":
        allowed_region_ids = (set(REGION_BY_ID) - {GLOBAL_WATCH_REGION_ID}) | {
            region["id"] for region in dynamic_regions
        }
        alerts = [
            alert
            for alert in alerts
            if alert.get("region_id") in allowed_region_ids
            or str((alert.get("score_breakdown") or {}).get("program") or "")
            in {"part7", "part8", "part9"}
        ]
    multi = [alert for alert in alerts if alert["tier"] == "multi-source"]
    signals = [alert for alert in alerts if alert["tier"] != "multi-source"]
    runs = latest_runs(mode)
    run_stats = run_health_by_source(mode)
    source_health = {
        source: _source_health(run_stats.get(source) or {}, now)
        for source, _ in CONNECTORS
    }
    gaps = _build_data_gaps(mode, runs, source_health)

    counts_by_category: dict[str, int] = {}
    for event in events:
        counts_by_category[event["category"]] = counts_by_category.get(event["category"], 0) + 1
    nonspatial = sum(1 for event in events if event["location_precision"] != "point")
    sources_in_view = len({event["source"] for event in events})
    latest_observation = max((event["observed_at"] for event in events), default=None)

    watchlist_count = count_watchlist(mode) if mode == "live" else 0
    watchlist_sample = list_watchlist(mode, limit=8) if mode == "live" else []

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
        copy["health"] = source_health.get(item["id"]) or _source_health(
            run_stats.get(item["id"]) or {}, now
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
            "raw_events_24h": sum(
                1 for event in events if int(event.get("freshness_seconds") or 0) <= 24 * 3600
            ),
            "sources_in_view": sources_in_view,
            "latest_observation": latest_observation,
            "data_gaps": len(gaps),
            "nonspatial_events": nonspatial,
            "dynamic_regions": len(dynamic_regions),
            "watchlist_entries": watchlist_count,
        },
        "alerts": multi,
        "signals": signals,
        "events": events,
        "dynamic_regions": dynamic_regions,
        "watchlist": {
            "count": watchlist_count,
            "sample": watchlist_sample,
            "source": "ofac_sdn",
            "note": "Sanctions watchlist for name screening only; a name match is not identity proof.",
        },
        "category_counts": counts_by_category,
        "runs": runs,
        "sources": sources,
        "data_gaps": gaps,
        "caveats": [
            "A thermal anomaly is never classified as a strike.",
            "Seismic signals are weak corroboration in this tectonic AOI.",
            "Multiple items from one feed count once for tiering.",
            "AOI-scoped feeds corroborate in time only; they have no point geometry.",
            "Automatic regions come from global FIRMS and USGS/EMSC clusters only; nearby natural-hazard, humanitarian, maritime, and airport context labels do not add to the score.",
            "PortWatch counts, ReliefWeb reports, NOAA NDBC/CO-OPS readings, and FAA NAS status are context only; ReliefWeb reports are country-level with no point geometry, and airport and chokepoint coordinates are static reference, not exact report or telemetry locations.",
            "Part 7/8/9 promoted cues are merged into this stream; their detailed pages keep the domain-specific evidence.",
            "Automatic-region area exposure uses static reference points and static city population estimates. Nearby ports, airports, power plants, and hospitals show proximity only, not operating status, damage, or a current census count.",
        ],
    }


def _inside_context_window(event: dict[str, Any]) -> bool:
    """Honor each context feed's own lookback window in the live view."""
    raw = event.get("raw") if isinstance(event.get("raw"), dict) else {}
    try:
        hours = float(raw.get("context_lookback_hours") or LIVE_CONTEXT_LOOKBACK_HOURS)
    except (TypeError, ValueError):
        hours = float(LIVE_CONTEXT_LOOKBACK_HOURS)
    hours = min(336.0, max(1.0, hours))
    return int(event.get("freshness_seconds") or 0) <= hours * 3600


def _iso_ts(value: str) -> float:
    from .normalize import from_iso

    return from_iso(value).timestamp()
