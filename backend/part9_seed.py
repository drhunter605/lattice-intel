"""Synthetic Part 9 demo context rows.

All rows are marked synthetic and live only in the `demo` dataset. The demo
contains a 30-day baseline, one promoted KVBX cluster (air-quality spike plus
Part 8 radar and overhead satellite), one KAMX cluster suppressed by lightning,
and one KESX cluster suppressed by an active TFR notice.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .config import DEMO_REFRESH_SECONDS
from .db import (
    delete_context_dataset,
    get_meta,
    init_db,
    set_meta,
    upsert_context_observations,
)
from .normalize import from_iso, to_iso, utcnow
from .part9_config import AOI_CENTER, LOCATION_BY_ID, MONITORED_LOCATIONS, SATELLITES


def _obs(
    observation_id: str,
    *,
    kind: str,
    source: str,
    domain: str,
    metric: str,
    value: float,
    unit: str,
    lat: float,
    lon: float,
    location_id: str,
    location_name: str,
    observed_at: datetime,
    title: str,
    summary: str,
    raw: dict[str, Any],
) -> dict[str, Any]:
    return {
        "observation_id": observation_id,
        "kind": kind,
        "source": source,
        "domain": domain,
        "metric": metric,
        "value": float(value),
        "unit": unit,
        "lat": float(lat),
        "lon": float(lon),
        "location_id": location_id,
        "location_name": location_name,
        "observed_at": to_iso(observed_at),
        "title": title,
        "summary": summary,
        "raw": {**raw, "synthetic": True},
        "synthetic": True,
    }


def build_demo_context_observations(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    aoi_lat = float(AOI_CENTER["lat"])
    aoi_lon = float(AOI_CENTER["lon"])

    # 30-day IODA baseline for Iran, UAE, and Oman plus quiet current readings.
    for code, name in (("IRN", "Iran"), ("ARE", "United Arab Emirates"), ("OMN", "Oman")):
        for day in range(1, 31):
            value = 0.98 if day % 3 == 0 else 1.0
            observations.append(
                _obs(
                    f"demo:ioda:{code}:baseline:{day}",
                    kind="outage",
                    source="ioda",
                    domain="outage",
                    metric="ioda_availability_index",
                    value=value,
                    unit="index 0-1",
                    lat=aoi_lat,
                    lon=aoi_lon,
                    location_id=code,
                    location_name=name,
                    observed_at=now - timedelta(days=day, hours=2),
                    title=f"Synthetic — IODA baseline {name}",
                    summary="Synthetic 30-day IODA availability baseline for Demo mode.",
                    raw={"country_code": code, "country_scope": True, "synthetic": True},
                )
            )
        observations.append(
            _obs(
                f"demo:ioda:{code}:current",
                kind="outage",
                source="ioda",
                domain="outage",
                metric="ioda_availability_index",
                value=1.0,
                unit="index 0-1",
                lat=aoi_lat,
                lon=aoi_lon,
                location_id=code,
                location_name=name,
                observed_at=now,
                title=f"Synthetic — IODA current {name}",
                summary="Synthetic quiet IODA reading for Demo mode.",
                raw={"country_code": code, "event_count": 0, "synthetic": True},
            )
        )

    # 30-day air-quality baselines and current rows at all monitored points.
    baselines = {
        "pm2_5": (16.0, 1.4, 15.0),
        "nitrogen_dioxide": (24.0, 2.6, 23.0),
        "sulphur_dioxide": (8.0, 0.9, 8.0),
    }
    current_values: dict[tuple[str, str], tuple[float, list[float], bool]] = {
        ("KVBX", "pm2_5"): (54.0, [46.0, 50.0, 54.0], True),
        ("KAMX", "pm2_5"): (49.0, [43.0, 46.0, 49.0], True),
        ("KESX", "nitrogen_dioxide"): (96.0, [88.0, 92.0, 96.0], True),
    }
    for location in MONITORED_LOCATIONS:
        loc_id = str(location["id"])
        loc_name = str(location["name"])
        lat = float(location["lat"])
        lon = float(location["lon"])
        for metric, (base, spread, default_current) in baselines.items():
            for day in range(1, 31):
                value = base + ((day % 5) - 2) * (spread / 2.0)
                observations.append(
                    _obs(
                        f"demo:air:{loc_id}:{metric}:baseline:{day}",
                        kind="air_quality",
                        source="open_meteo_air",
                        domain="air_quality",
                        metric=metric,
                        value=round(value, 2),
                        unit="ug/m3",
                        lat=lat,
                        lon=lon,
                        location_id=loc_id,
                        location_name=loc_name,
                        observed_at=now - timedelta(days=day, hours=1),
                        title=f"Synthetic — {metric} baseline {loc_id}",
                        summary="Synthetic 30-day air-quality baseline for Demo mode.",
                        raw={"location_id": loc_id, "metric": metric, "synthetic": True},
                    )
                )
            current, recent, persistent = current_values.get(
                (loc_id, metric), (default_current, [default_current] * 3, False)
            )
            observations.append(
                _obs(
                    f"demo:air:{loc_id}:{metric}:current",
                    kind="air_quality",
                    source="open_meteo_air",
                    domain="air_quality",
                    metric=metric,
                    value=current,
                    unit="ug/m3",
                    lat=lat,
                    lon=lon,
                    location_id=loc_id,
                    location_name=loc_name,
                    observed_at=now,
                    title=f"Synthetic — {metric} current {loc_id}",
                    summary=(
                        f"Synthetic air-quality current reading at {loc_name}. "
                        "Marked synthetic; not live data."
                    ),
                    raw={
                        "location_id": loc_id,
                        "metric": metric,
                        "recent_values": recent,
                        "persistent_high": persistent,
                        "synthetic": True,
                    },
                )
            )

    # Lightning proxy: active at KAMX only, zero elsewhere.
    for location in MONITORED_LOCATIONS:
        loc_id = str(location["id"])
        active = loc_id == "KAMX"
        value = 4.5 if active else 0.0
        observations.append(
            _obs(
                f"demo:lightning:{loc_id}:current",
                kind="lightning",
                source="lightning_potential",
                domain="lightning",
                metric="lightning_potential",
                value=value,
                unit="J/kg",
                lat=float(location["lat"]),
                lon=float(location["lon"]),
                location_id=loc_id,
                location_name=str(location["name"]),
                observed_at=now,
                title=f"Synthetic — lightning proxy {loc_id}",
                summary=(
                    "Synthetic active lightning proxy at KAMX."
                    if active
                    else "Synthetic zero lightning proxy."
                ),
                raw={"location_id": loc_id, "active": active, "model_proxy": True, "synthetic": True},
            )
        )

    # Active synthetic TFR notice at KESX (GPS testing) for scheduled/warned tag.
    kesx = LOCATION_BY_ID["KESX"]
    observations.append(
        _obs(
            "demo:faa_tfr:kesx",
            kind="notice",
            source="faa_tfr",
            domain="notice",
            metric="notice_active",
            value=1.0,
            unit="active",
            lat=float(kesx["lat"]),
            lon=float(kesx["lon"]),
            location_id="KESX",
            location_name=str(kesx["name"]),
            observed_at=now,
            title="Synthetic — Active TFR GPS testing KESX",
            summary=(
                "Synthetic FAA TFR notice for GPS testing near KESX. "
                "Tags this cluster scheduled/warned and suppresses it."
            ),
            raw={
                "notice_type": "GPS_TESTING",
                "scheduled_warned": True,
                "location_id": "KESX",
                "synthetic": True,
            },
        )
    )

    # Satellite pass coverage: Terra overhead at KVBX now; next passes elsewhere.
    for location in MONITORED_LOCATIONS:
        loc_id = str(location["id"])
        lat = float(location["lat"])
        lon = float(location["lon"])
        for satellite in SATELLITES:
            sat_id = str(satellite["id"])
            overhead = loc_id == "KVBX" and sat_id == "sentinel_5p"
            if loc_id == "KVBX" and sat_id == "terra":
                overhead = True
            start = now - timedelta(minutes=5) if overhead else now + timedelta(hours=2)
            end = now + timedelta(minutes=5) if overhead else now + timedelta(hours=2, minutes=8)
            next_pass = {
                "start": to_iso(start),
                "end": to_iso(end),
                "max_elevation_deg": 62.0 if overhead else 34.0,
            }
            observations.append(
                _obs(
                    f"demo:celestrak:{sat_id}:{loc_id}:current",
                    kind="satellite_pass",
                    source="celestrak",
                    domain="space",
                    metric="satellite_pass",
                    value=1.0 if overhead else 0.0,
                    unit="overhead",
                    lat=lat,
                    lon=lon,
                    location_id=loc_id,
                    location_name=str(location["name"]),
                    observed_at=now,
                    title=f"Synthetic — {satellite['name']} pass coverage {loc_id}",
                    summary=(
                        f"Synthetic pass coverage for {satellite['name']} at {location['name']}."
                    ),
                    raw={
                        "satellite_id": sat_id,
                        "object_name": satellite["name"],
                        "instrument": satellite["instrument"],
                        "location_id": loc_id,
                        "overhead_now": overhead,
                        "passes": [next_pass],
                        "next_pass": next_pass,
                        "synthetic": True,
                    },
                )
            )

    return observations


def seed_part9_demo_if_needed(now: datetime | None = None, *, force: bool = False) -> int:
    init_db()
    now = now or utcnow()
    if not force and get_meta("part9_demo_seeded_at"):
        return 0
    delete_context_dataset("demo")
    rows = build_demo_context_observations(now)
    upsert_context_observations("demo", rows, now)
    set_meta("part9_demo_seeded_at", to_iso(now))
    set_meta("part9_demo_refresh_seconds", str(DEMO_REFRESH_SECONDS))
    return len(rows)
