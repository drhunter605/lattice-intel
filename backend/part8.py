"""Part 8 payload and live observation logging for the radar proxy."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .db import (
    get_meta,
    init_db,
    list_events,
    list_radar_alerts,
    list_radar_observations,
    replace_radar_alerts,
    upsert_radar_observations,
)
from .normalize import to_iso, utcnow
from .part8_config import (
    ALERT_LOOKBACK_HOURS,
    ALERT_OUTPUT_FIELDS,
    ALIGNMENT_RADIUS_KM,
    ALIGNMENT_WINDOW_MINUTES,
    AOI_CENTER,
    CC_THRESHOLD,
    DOMAINS,
    MAX_OBSERVATION_ROWS_RETURNED,
    MIN_CORROBORATING_SOURCES,
    MIN_INDEPENDENT_DOMAINS,
    MIN_REFLECTIVITY_DBZ,
    MODULES,
    NEXRAD_BUCKET,
    NEXRAD_CHUNKS_BUCKET,
    NWS_ALERTS_ENDPOINT,
    NWS_MAX_AGE_MINUTES,
    PART8_GUARDRAILS,
    PART8_SCHEMA,
    PART8_STANDARD,
    PART8_VERSION,
    POLL_INTERVAL_SECONDS,
    PROXY_SOURCES,
    RADAR_STATIONS,
)
from .part8_engine import analyze
from .part8_seed import seed_part8_demo_if_needed
from .seed import seed_demo_if_needed


def log_connector_radar_observations(
    dataset: str,
    source: str,
    result: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Log usable radar scans and NWS weather context from connector results."""
    now = now or utcnow()
    if str(getattr(result, "status", "")) != "ok":
        return []
    data = getattr(result, "data", {}) or {}
    if not isinstance(data, dict) or data.get("kind") not in {"radar", "nws_weather"}:
        return []
    observations: list[dict[str, Any]] = []
    for observation in data.get("observations") or []:
        if not isinstance(observation, dict):
            continue
        copy = dict(observation)
        copy["synthetic"] = False
        observations.append(copy)
    if observations:
        upsert_radar_observations(dataset, observations, now)
    return observations


def run_part8_analysis(
    dataset: str,
    *,
    now: datetime | None = None,
    persist: bool = True,
) -> dict[str, Any]:
    """Evaluate radar rows and cross-domain signals, then persist alerts."""
    init_db()
    now = now or utcnow()
    observations = list_radar_observations(dataset, since_hours=48, now=now)
    events = list_events(dataset, since_hours=ALERT_LOOKBACK_HOURS, now=now, limit=500)
    result = analyze(dataset, observations, events, now=now)
    if persist:
        replace_radar_alerts(dataset, result["alerts"], now)
    result["now"] = now
    result["raw_observations"] = observations
    result["events"] = events
    return result


def _source_summary() -> dict[str, int]:
    counts = {"wired": 0, "reused": 0, "stub": 0, "demo": 0}
    for source in PROXY_SOURCES:
        status = str(source.get("status") or "stub")
        counts[status] = counts.get(status, 0) + 1
    return counts


def _station_rows(
    observations: list[dict[str, Any]],
    weather_rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for station in RADAR_STATIONS:
        station_id = str(station["id"])
        scans = [
            row
            for row in observations
            if row.get("station_id") == station_id and row.get("kind") == "radar"
        ]
        weather = [
            row
            for row in weather_rows
            if row.get("station_id") == station_id
        ]
        latest_scan = max(scans, key=lambda row: str(row.get("observed_at")), default=None)
        latest_weather = max(weather, key=lambda row: str(row.get("observed_at")), default=None)
        rows.append(
            {
                "id": station_id,
                "name": station["name"],
                "lat": station["lat"],
                "lon": station["lon"],
                "purpose": station["purpose"],
                "last_scan_at": latest_scan.get("observed_at") if latest_scan else None,
                "cc_value": latest_scan.get("cc_value") if latest_scan else None,
                "reflectivity_dbz": latest_scan.get("reflectivity_dbz") if latest_scan else None,
                "flagged_gates": int(latest_scan.get("flagged_gates") or 0) if latest_scan else 0,
                "weather_status": (
                    latest_weather.get("weather_status")
                    if latest_weather
                    else "unknown"
                ),
                "weather_at": latest_weather.get("observed_at") if latest_weather else None,
                "synthetic": bool(latest_scan.get("synthetic")) if latest_scan else False,
            }
        )
    return rows


def get_part8(mode: str = "demo", *, now: datetime | None = None) -> dict[str, Any]:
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
    analysis = run_part8_analysis(mode, now=now)
    events = analysis.get("events") or []
    observations = sorted(
        analysis["raw_observations"],
        key=lambda row: row.get("observed_at") or "",
        reverse=True,
    )
    radar_rows = analysis["observations"]
    weather_rows = analysis["weather_rows"]
    context_rows = analysis["context_rows"]
    alerts = analysis["promoted_alerts"]
    suppressed = analysis["suppressed_alerts"]
    flagged = [row for row in radar_rows if row.get("dual_pol_flag")]
    station_rows = _station_rows(analysis["raw_observations"], weather_rows)
    source_counts = _source_summary()
    domains_aligned = sorted({d for alert in alerts for d in alert.get("domains", [])})

    summary = {
        "version_tag": PART8_VERSION,
        "stations": len(RADAR_STATIONS),
        "modules": len(MODULES),
        "source_total": len(PROXY_SOURCES),
        "wired_sources": source_counts["wired"],
        "reused_sources": source_counts["reused"],
        "stub_sources": source_counts["stub"],
        "demo_sources": source_counts["demo"],
        "free_only": all(int(source.get("cost_usd") or 0) == 0 for source in PROXY_SOURCES),
        "paid_api_count": 0,
        "raw_waveform_ingest": False,
        "observations_total": len(observations),
        "radar_scans": len(radar_rows),
        "weather_context_rows": len(weather_rows),
        "context_signals": len(analysis.get("signals") or []),
        "flagged_scans": len(flagged),
        "candidates": len(alerts) + len(suppressed),
        "promoted_alerts": len(alerts),
        "suppressed_alerts": len(suppressed),
        "domains_present": len(domains_aligned),
        "domains_aligned": len(domains_aligned),
        "poll_interval_seconds": POLL_INTERVAL_SECONDS,
        "radius_km": ALIGNMENT_RADIUS_KM,
        "window_minutes": ALIGNMENT_WINDOW_MINUTES,
        "min_domains": MIN_INDEPENDENT_DOMAINS,
        "min_sources": MIN_CORROBORATING_SOURCES,
        "cc_threshold": CC_THRESHOLD,
        "min_reflectivity_dbz": MIN_REFLECTIVITY_DBZ,
        "weather_max_age_minutes": NWS_MAX_AGE_MINUTES,
        "alerts_last_24h": len(alerts) + len(suppressed),
        "synthetic": mode == "demo",
    }

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Part 8 demo rows are synthetic exercise data. They show one promoted KVBX "
            "cluster, one single-source KAKQ anomaly, one weather-suppressed KAMX "
            "anomaly, and one clear KESX scan; none is live reporting."
        )
        gaps.append(
            "NEXRAD covers CONUS only. The four target stations sit near US strategic "
            "airfields, ports, or test ranges; the Strait of Hormuz has no NEXRAD coverage."
        )
        gaps.append(
            "Demo GDELT context has no point geometry and the PIR GDELT query is Hormuz-scoped, "
            "so it does not align with CONUS stations. The KVBX cluster uses radar, thermal, "
            "and synthetic flight domains."
        )
        gaps.append(
            "Local GNSS remains out of scope for Part 8. OpenSky and adsb.fi flight connectors "
            "are live in live mode; demo covers the air domain with a synthetic flight row."
        )
    else:
        if not observations:
            gaps.append(
                "No live radar observations are logged yet. Run Collect live or the scheduler "
                "to poll NEXRAD Level II and the NWS Context API."
            )
        if not radar_rows:
            gaps.append(
                "No live NEXRAD scans are stored. Use Collect live to poll unsigned AWS Open Data "
                f"bucket {NEXRAD_BUCKET} at the 30-minute cadence."
            )
        if not weather_rows:
            gaps.append(
                f"No live NWS weather context is stored from {NWS_ALERTS_ENDPOINT}. "
                "Radar candidates fail closed until weather context exists."
            )
        if flagged and not any(row.get("weather_status") == "clear" for row in flagged):
            gaps.append(
                "Flagged radar scans have active or missing NWS weather context. "
                "Candidates are suppressed by the weather gate."
            )
        if not any(event.get("category") == "air" for event in events):
            gaps.append(
                "No live military or emergency-squawk flight contact is stored near a radar "
                "station or inside the PIR AOI yet. OpenSky and adsb.fi are wired and report "
                "only flagged contacts; thermal and news context reuse Part 1 events."
            )
        gaps.append(
            "NEXRAD covers CONUS only. The Strait of Hormuz has no NEXRAD coverage; the four "
            "target stations are CONUS range, port, and airfield sites."
        )
        gaps.append(
            f"Each scan parses the first 8 bzip2 blocks and up to 360 radials to keep Oracle Cloud "
            f"Always Free CPU and storage small. The real-time chunks bucket "
            f"({NEXRAD_CHUNKS_BUCKET}) is documented as a slot and is not polled."
        )
        gaps.append(
            "One radar station cannot triangulate a return. GDELT has no point geometry, so a "
            "GDELT match is AOI-scoped by time only."
        )

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": (
            "Synthetic demo radar proxy" if mode == "demo" else "Live public radar and NWS feeds"
        ),
        "synthetic": mode == "demo",
        "standard": PART8_STANDARD,
        "version_tag": PART8_VERSION,
        "summary": summary,
        "thresholds": {
            "poll_interval_seconds": POLL_INTERVAL_SECONDS,
            "cc_threshold": CC_THRESHOLD,
            "min_reflectivity_dbz": MIN_REFLECTIVITY_DBZ,
            "weather_max_age_minutes": NWS_MAX_AGE_MINUTES,
            "radius_km": ALIGNMENT_RADIUS_KM,
            "window_minutes": ALIGNMENT_WINDOW_MINUTES,
            "min_independent_domains": MIN_INDEPENDENT_DOMAINS,
            "min_corroborating_sources": MIN_CORROBORATING_SOURCES,
            "alert_lookback_hours": ALERT_LOOKBACK_HOURS,
            "dual_pol_rule": (
                f"Flag a gate when reflectivity >= {MIN_REFLECTIVITY_DBZ:.0f} dBZ and "
                f"CC < {CC_THRESHOLD:.2f}"
            ),
            "weather_rule": (
                "No active NWS precipitation or storm alert; missing or stale context "
                f"(>{NWS_MAX_AGE_MINUTES} min) fails closed"
            ),
        },
        "alert_output_fields": ALERT_OUTPUT_FIELDS,
        "domains": DOMAINS,
        "modules": MODULES,
        "guardrails": PART8_GUARDRAILS,
        "sources": PROXY_SOURCES,
        "stations": station_rows,
        "aoi_center": AOI_CENTER,
        "observations": observations[:MAX_OBSERVATION_ROWS_RETURNED],
        "alerts": alerts,
        "suppressed": suppressed,
        "flagged_observations": flagged[:40],
        "schema": PART8_SCHEMA,
        "gaps": gaps,
        "caveats": [
            "A low-CC radar return is a collection cue, not confirmation of chaff, smoke, fire, or an attack.",
            "The NWS weather gate matches active precipitation and storm alert names; clear context is not proof that no rain exists.",
            "A thermal anomaly is never classified as a strike or a fire confirmed by radar alone.",
            "GDELT has no point geometry, so a GDELT match is AOI-scoped by time only.",
            "NEXRAD covers CONUS only. The Strait of Hormuz has no NEXRAD coverage.",
            "All live inputs are free public feeds; no paid API key, raw waveform, or restricted data is used.",
            "Demo mode is wholly synthetic and must not be read as live reporting.",
        ],
    }
