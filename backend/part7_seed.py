"""Synthetic Part 7 demo observations.

All rows are marked synthetic and live only in the `demo` dataset. The demo
includes a 30-day baseline, one multi-domain aligned cluster, and one
single-source seismic anomaly that stays suppressed.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .config import DEMO_REFRESH_SECONDS
from .db import (
    delete_proxy_dataset,
    get_meta,
    init_db,
    list_proxy_observations,
    set_meta,
    upsert_proxy_observations,
)
from .normalize import from_iso, to_iso, utcnow

UTC = timezone.utc


def _obs(
    observation_id: str,
    *,
    module: str,
    domain: str,
    source: str,
    metric: str,
    value: float,
    unit: str,
    lat: float | None,
    lon: float | None,
    observed_at: datetime,
    role: str = "sensor",
    raw: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "observation_id": observation_id,
        "module": module,
        "domain": domain,
        "source": source,
        "metric": metric,
        "value": float(value),
        "unit": unit,
        "lat": lat,
        "lon": lon,
        "observed_at": to_iso(observed_at),
        "role": role,
        "raw": raw or {},
        "synthetic": True,
    }


def build_demo_proxy_observations(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    for day in range(1, 31):
        # Two baseline readings per day for each physical proxy metric.
        for slot, minutes in ((0, 15), (1, 45)):
            stamp = now - timedelta(days=day, minutes=minutes)
            rf_value = 0.22 + ((day % 5) - 2) * 0.035 + (0.025 if slot == 0 else -0.025)
            pressure_value = 1010.2 + ((day % 4) - 1.5) * 0.8 + (0.3 if slot == 0 else -0.3)
            seismic_value = 2.0 + ((day % 3) - 1) * 0.25 + (0.1 if slot == 0 else -0.1)
            observations.append(
                _obs(
                    f"demo:rf:baseline:{day}:{slot}",
                    module="rf_ionospheric",
                    domain="rf",
                    source="synthetic_gnss",
                    metric="gnss_scintillation_index",
                    value=rf_value,
                    unit="index 0-1",
                    lat=26.60,
                    lon=56.40,
                    observed_at=stamp,
                    raw={"title": "Synthetic — GNSS summary baseline", "synthetic": True},
                )
            )
            observations.append(
                _obs(
                    f"demo:pressure:baseline:{day}:{slot}",
                    module="acoustic_blast",
                    domain="pressure",
                    source="synthetic_pressure",
                    metric="surface_pressure",
                    value=pressure_value,
                    unit="hPa",
                    lat=26.60,
                    lon=56.40,
                    observed_at=stamp,
                    raw={
                        "title": "Synthetic — 15-minute pressure log baseline",
                        "station": "demo_qeshm_strait",
                        "station_name": "Synthetic — Qeshm Strait station",
                        "wind_speed_10m_kmh": 5.0,
                        "precipitation_mm": 0.0,
                        "synthetic": True,
                    },
                )
            )
            observations.append(
                _obs(
                    f"demo:seismic:baseline:{day}:{slot}",
                    module="acoustic_blast",
                    domain="seismic",
                    source="synthetic_seismic",
                    metric="earthquake_magnitude",
                    value=seismic_value,
                    unit="Mw",
                    lat=24.60,
                    lon=55.20,
                    observed_at=stamp,
                    raw={
                        "title": "Synthetic — background shallow tremor",
                        "depth_km": 14.0,
                        "synthetic": True,
                    },
                )
            )

    # Global geomagnetic context used by the disconfirmation check (quiet).
    observations.extend(
        [
            _obs(
                "demo:swpc:kp:latest",
                module="rf_ionospheric",
                domain="rf",
                source="swpc_kp",
                metric="kp_global",
                value=2.0,
                unit="Kp",
                lat=None,
                lon=None,
                observed_at=now - timedelta(minutes=5),
                role="context",
                raw={"station": "planetary", "title": "Synthetic — quiet SWPC Kp", "synthetic": True},
            ),
            _obs(
                "demo:swpc:dst:latest",
                module="rf_ionospheric",
                domain="rf",
                source="swpc_dst",
                metric="dst_global",
                value=-8.0,
                unit="nT",
                lat=None,
                lon=None,
                observed_at=now - timedelta(minutes=5),
                role="context",
                raw={"station": "Kyoto Dst", "title": "Synthetic — quiet Kyoto Dst", "synthetic": True},
            ),
        ]
    )

    # One aligned cluster near the demo FIRMS point: RF + pressure + air + AIS + thermal + GDELT.
    observations.extend(
        [
            _obs(
                "demo:rf:anomaly:latest",
                module="rf_ionospheric",
                domain="rf",
                source="synthetic_gnss",
                metric="gnss_scintillation_index",
                value=0.82,
                unit="index 0-1",
                lat=26.60,
                lon=56.40,
                observed_at=now - timedelta(minutes=27),
                raw={
                    "title": "Synthetic — localized GNSS scintillation anomaly",
                    "site": "Synthetic — Qeshm Strait GNSS summary",
                    "synthetic": True,
                },
            ),
            _obs(
                "demo:pressure:anomaly:latest",
                module="acoustic_blast",
                domain="pressure",
                source="synthetic_pressure",
                metric="surface_pressure",
                value=1016.4,
                unit="hPa",
                lat=26.60,
                lon=56.40,
                observed_at=now - timedelta(minutes=25),
                raw={
                    "title": "Synthetic — sudden pressure spike, calm weather",
                    "station": "demo_qeshm_strait",
                    "station_name": "Synthetic — Qeshm Strait station",
                    "wind_speed_10m_kmh": 6.0,
                    "precipitation_mm": 0.0,
                    "pressure_change_hpa": 5.4,
                    "synthetic": True,
                },
            ),
            _obs(
                "demo:thermal:anomaly:latest",
                module="cross_domain",
                domain="thermal",
                source="synthetic_thermal",
                metric="thermal_anomaly",
                value=14.8,
                unit="MW FRP",
                lat=26.57,
                lon=56.38,
                observed_at=now - timedelta(minutes=23),
                role="signal",
                raw={"title": "Synthetic — thermal cluster in the same 50 km cell", "synthetic": True},
            ),
            _obs(
                "demo:air:diversion:latest",
                module="cross_domain",
                domain="air",
                source="synthetic_flight",
                metric="flight_diversion",
                value=2.0,
                unit="aircraft",
                lat=26.62,
                lon=56.41,
                observed_at=now - timedelta(minutes=24),
                role="signal",
                raw={"title": "Synthetic — 2 active flight diversions", "synthetic": True},
            ),
            _obs(
                "demo:ais:gap:latest",
                module="cross_domain",
                domain="maritime",
                source="synthetic_ais",
                metric="ais_gap",
                value=1.0,
                unit="gap",
                lat=26.59,
                lon=56.42,
                observed_at=now - timedelta(minutes=26),
                role="signal",
                raw={"title": "Synthetic — AIS gap inside the 50 km cell", "synthetic": True},
            ),
            # Single-source noise: far from the cluster and more than 60 min from demo wire items.
            _obs(
                "demo:seismic:anomaly:single-source",
                module="acoustic_blast",
                domain="seismic",
                source="synthetic_seismic",
                metric="earthquake_magnitude",
                value=3.6,
                unit="Mw",
                lat=24.60,
                lon=55.20,
                observed_at=now - timedelta(minutes=190),
                raw={
                    "title": "Synthetic — shallow single-source tremor",
                    "depth_km": 4.0,
                    "synthetic": True,
                },
            ),
        ]
    )
    return observations


def seed_part7_demo_if_needed(
    now: datetime | None = None,
    *,
    force: bool = False,
) -> bool:
    """Seed demo proxy readings when missing or older than the demo refresh window."""
    init_db()
    now = now or utcnow()
    seeded_at = get_meta("part7_demo_seeded_at")
    existing = list_proxy_observations("demo", since_days=31, now=now, limit=1)
    if not force and seeded_at and existing:
        try:
            age = (now - from_iso(seeded_at)).total_seconds()
        except (TypeError, ValueError):
            age = DEMO_REFRESH_SECONDS + 1
        if age < DEMO_REFRESH_SECONDS:
            return False
    delete_proxy_dataset("demo")
    upsert_proxy_observations("demo", build_demo_proxy_observations(now), now)
    set_meta("part7_demo_seeded_at", to_iso(now))
    return True
