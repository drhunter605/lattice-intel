"""Synthetic Part 8 demo radar and weather rows.

All rows are marked synthetic and live only in the `demo` dataset. The demo
contains one promoted KVBX cluster, one single-source KAKQ anomaly, one
weather-suppressed KAMX anomaly, and one clear KESX scan.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .config import DEMO_REFRESH_SECONDS
from .db import (
    delete_radar_dataset,
    get_meta,
    init_db,
    list_radar_observations,
    set_meta,
    upsert_radar_observations,
)
from .normalize import from_iso, to_iso, utcnow
from .part8_config import RADAR_STATION_BY_ID


def _radar_obs(
    observation_id: str,
    *,
    station_id: str,
    observed_at: datetime,
    cc_value: float | None,
    reflectivity_dbz: float | None,
    flagged_gates: int,
    lat: float,
    lon: float,
    cc_threshold: float = 0.80,
) -> dict[str, Any]:
    station = RADAR_STATION_BY_ID[station_id]
    return {
        "observation_id": observation_id,
        "kind": "radar",
        "station_id": station_id,
        "station_name": str(station["name"]),
        "lat": lat,
        "lon": lon,
        "station_lat": float(station["lat"]),
        "station_lon": float(station["lon"]),
        "observed_at": to_iso(observed_at),
        "cc_value": cc_value,
        "reflectivity_dbz": reflectivity_dbz,
        "flagged_gates": flagged_gates,
        "weather_status": "",
        "weather_events": [],
        "synthetic": True,
        "raw": {
            "title": f"Synthetic — NEXRAD Level II {station_id} ({station['name']})",
            "bucket": "unidata-nexrad-level2",
            "archive_key": f"demo/{station_id}/SYNTHETIC_V06",
            "synthetic": True,
            "cc_threshold": cc_threshold,
            "note": "Synthetic demo row. Not live radar data.",
        },
    }


def _weather_obs(
    observation_id: str,
    *,
    station_id: str,
    observed_at: datetime,
    weather_status: str,
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    station = RADAR_STATION_BY_ID[station_id]
    return {
        "observation_id": observation_id,
        "kind": "nws_weather",
        "station_id": station_id,
        "station_name": str(station["name"]),
        "lat": float(station["lat"]),
        "lon": float(station["lon"]),
        "station_lat": float(station["lat"]),
        "station_lon": float(station["lon"]),
        "observed_at": to_iso(observed_at),
        "weather_status": weather_status,
        "weather_events": events or [],
        "synthetic": True,
        "raw": {
            "title": f"Synthetic — NWS context for {station_id}",
            "weather_status": weather_status,
            "synthetic": True,
        },
    }


def _context_obs(
    observation_id: str,
    *,
    station_id: str,
    observed_at: datetime,
    domain: str,
    source: str,
    metric: str,
    value: float,
    title: str,
    lat: float | None = None,
    lon: float | None = None,
) -> dict[str, Any]:
    station = RADAR_STATION_BY_ID[station_id]
    return {
        "observation_id": observation_id,
        "kind": "demo_context",
        "station_id": station_id,
        "station_name": str(station["name"]),
        "lat": lat,
        "lon": lon,
        "station_lat": float(station["lat"]),
        "station_lon": float(station["lon"]),
        "observed_at": to_iso(observed_at),
        "cc_value": None,
        "reflectivity_dbz": None,
        "flagged_gates": 0,
        "weather_status": "",
        "weather_events": [],
        "synthetic": True,
        "raw": {
            "domain": domain,
            "source": source,
            "metric": metric,
            "value": value,
            "title": title,
            "synthetic": True,
        },
    }


def build_demo_radar_observations(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    rows: list[dict[str, Any]] = [
        # Promoted cluster at KVBX: low-CC radar return + clean NWS context + thermal + flight.
        _radar_obs(
            "demo:radar:KVBX:latest",
            station_id="KVBX",
            observed_at=now - timedelta(minutes=18),
            cc_value=0.42,
            reflectivity_dbz=48.0,
            flagged_gates=37,
            lat=34.86,
            lon=-120.42,
        ),
        _weather_obs(
            "demo:nws:KVBX:latest",
            station_id="KVBX",
            observed_at=now - timedelta(minutes=5),
            weather_status="clear",
        ),
        # Single-source radar anomaly at KAKQ: no second domain, stays suppressed.
        _radar_obs(
            "demo:radar:KAKQ:latest",
            station_id="KAKQ",
            observed_at=now - timedelta(minutes=32),
            cc_value=0.55,
            reflectivity_dbz=36.0,
            flagged_gates=12,
            lat=36.98,
            lon=-77.02,
        ),
        _weather_obs(
            "demo:nws:KAKQ:latest",
            station_id="KAKQ",
            observed_at=now - timedelta(minutes=6),
            weather_status="clear",
        ),
        # Weather-suppressed anomaly at KAMX: active Flood Warning.
        _radar_obs(
            "demo:radar:KAMX:latest",
            station_id="KAMX",
            observed_at=now - timedelta(minutes=25),
            cc_value=0.38,
            reflectivity_dbz=45.0,
            flagged_gates=24,
            lat=25.64,
            lon=-80.44,
        ),
        _weather_obs(
            "demo:nws:KAMX:latest",
            station_id="KAMX",
            observed_at=now - timedelta(minutes=5),
            weather_status="active",
            events=[
                {
                    "id": "demo-flood-warning",
                    "event": "Flood Warning",
                    "severity": "Severe",
                    "headline": "Synthetic — Flood Warning for the KAMX area",
                    "area": "Synthetic — South Florida",
                    "keywords": ["flood"],
                }
            ],
        ),
        # Clear scan at KESX: no low-CC gates.
        _radar_obs(
            "demo:radar:KESX:latest",
            station_id="KESX",
            observed_at=now - timedelta(minutes=22),
            cc_value=None,
            reflectivity_dbz=8.0,
            flagged_gates=0,
            lat=float(RADAR_STATION_BY_ID["KESX"]["lat"]),
            lon=float(RADAR_STATION_BY_ID["KESX"]["lon"]),
        ),
        _weather_obs(
            "demo:nws:KESX:latest",
            station_id="KESX",
            observed_at=now - timedelta(minutes=6),
            weather_status="clear",
        ),
    ]
    rows.extend(
        [
            _context_obs(
                "demo:ctx:KVBX:thermal",
                station_id="KVBX",
                observed_at=now - timedelta(minutes=20),
                domain="thermal",
                source="firms_viirs",
                metric="thermal_anomaly",
                value=15.2,
                title="Synthetic — thermal hotspot in the same 50 km cell",
                lat=34.87,
                lon=-120.43,
            ),
            _context_obs(
                "demo:ctx:KVBX:flight",
                station_id="KVBX",
                observed_at=now - timedelta(minutes=17),
                domain="air",
                source="synthetic_flight",
                metric="flight_diversion",
                value=2.0,
                title="Synthetic — 2 diverted military flights inside the 50 km cell",
                lat=34.85,
                lon=-120.40,
            ),
            _context_obs(
                "demo:ctx:KVBX:news",
                station_id="KVBX",
                observed_at=now - timedelta(minutes=16),
                domain="news",
                source="gdelt_doc",
                metric="gdelt_alert",
                value=1.0,
                title="Synthetic — GDELT wire alert, no point geometry (AOI-scoped only)",
                lat=None,
                lon=None,
            ),
        ]
    )
    return rows


def seed_part8_demo_if_needed(
    now: datetime | None = None,
    *,
    force: bool = False,
) -> bool:
    """Seed demo radar rows when missing or older than the demo refresh window."""
    init_db()
    now = now or utcnow()
    seeded_at = get_meta("part8_demo_seeded_at")
    existing = list_radar_observations("demo", since_hours=48, now=now, limit=1)
    if not force and seeded_at and existing:
        try:
            age = (now - from_iso(seeded_at)).total_seconds()
        except (TypeError, ValueError):
            age = DEMO_REFRESH_SECONDS + 1
        if age < DEMO_REFRESH_SECONDS:
            return False
    delete_radar_dataset("demo")
    upsert_radar_observations("demo", build_demo_radar_observations(now), now)
    set_meta("part8_demo_seeded_at", to_iso(now))
    return True
