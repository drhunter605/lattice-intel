"""Fresh, clearly labelled synthetic dataset for demo and interface evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from .config import DEMO_REFRESH_SECONDS
from .db import (
    add_ingest_run,
    delete_dataset,
    get_event_rows,
    get_meta,
    has_part3,
    has_tradecraft,
    init_db,
    insert_alerts,
    list_events,
    set_meta,
    upsert_events,
)
from .models import NormalizedEvent
from .normalize import from_iso, to_iso, utcnow
from .scoring import build_alerts_from_events
from .tradecraft_seed import seed_demo_tradecraft


def build_demo_events(now: datetime) -> list[NormalizedEvent]:
    """Build synthetic events at fixed offsets from ``now``. Never real reporting."""

    def ago(minutes: int) -> datetime:
        return now - timedelta(minutes=minutes)

    return [
        NormalizedEvent(
            source="firms_viirs",
            external_id="demo:firms:main-cluster",
            category="thermal",
            title="VIIRS thermal cluster — 7 hotspots / 18 km²",
            summary=(
                "Synthetic VIIRS 375 m signal: 7 hotspots grouped within 18 km. Max FRP "
                "14.8 MW. Plausible causes include fire, flare, or industrial heat. A "
                "thermal hit is never treated as a strike indication."
            ),
            lat=26.57,
            lon=56.38,
            observed_at=ago(160),
            url="https://firms.modaps.eosdis.nasa.gov/map/",
            location_name="Strait of Hormuz",
            location_precision="point",
            raw={"demo": True, "hotspots": 7, "max_frp_mw": 14.8, "footprint_km2": 18},
        ),
        NormalizedEvent(
            source="usgs_quake",
            external_id="demo:usgs:main-event",
            category="seismic",
            title="M 3.1 earthquake — 18 km depth",
            summary=(
                "Synthetic shallow event in the Zagros–Makran fold belt. Regional "
                "seismicity is common, so this is weak corroboration only."
            ),
            lat=26.66,
            lon=56.31,
            observed_at=ago(195),
            url="https://earthquake.usgs.gov/earthquakes/map/",
            location_name="Strait of Hormuz",
            location_precision="point",
            raw={"demo": True, "magnitude": 3.1, "depth_km": 18},
        ),
        NormalizedEvent(
            source="gdelt_doc",
            external_id="demo:gdelt:velocity",
            category="news",
            title="Wire velocity +186% vs 7-day baseline",
            summary=(
                "Synthetic GDELT proxy signal: 14 tracked outlets published corridor-related "
                "items in the last 6 hours. Narrative speed is a cue, not verification."
            ),
            observed_at=ago(110),
            url="https://www.gdeltproject.org/",
            location_name="AOI-scoped wire signal",
            location_precision="aoi",
            raw={"demo": True, "velocity_pct": 186, "tracked_outlets": 14},
        ),
        NormalizedEvent(
            source="gdelt_doc",
            external_id="demo:gdelt:insurance",
            category="news",
            title="Maritime insurers report Gulf war-risk premium rise",
            summary=(
                "Synthetic wire item for demo. It illustrates how GDELT articles become "
                "evidence, without asserting that the reported event is true."
            ),
            observed_at=ago(80),
            url="https://www.gdeltproject.org/",
            location_name="AOI-scoped wire signal",
            location_precision="aoi",
            raw={"demo": True, "domain": "demo-wire.example"},
        ),
        NormalizedEvent(
            source="ioda",
            external_id="demo:ioda:bgp-dip",
            category="outage",
            title="BGP visibility dip — 3 regional networks",
            summary=(
                "Synthetic IODA-style signal: 3 networks show reduced BGP visibility for "
                "42 minutes. Could be maintenance or measurement noise. Country scope has "
                "no point geometry."
            ),
            observed_at=ago(125),
            url="https://ioda.inetintel.cc.gatech.edu/",
            location_name="AOI-scoped outage signal",
            location_precision="aoi",
            raw={"demo": True, "networks": 3, "duration_minutes": 42},
        ),
        NormalizedEvent(
            source="firms_viirs",
            external_id="demo:firms:west-cluster",
            category="thermal",
            title="VIIRS thermal cluster — 3 hotspots",
            summary=(
                "Synthetic VIIRS signal west of the main grouping. No independent feed "
                "meets the convergence rule. Possible fire, flare, or industrial heat."
            ),
            lat=27.02,
            lon=55.73,
            observed_at=ago(320),
            url="https://firms.modaps.eosdis.nasa.gov/map/",
            location_name="North of Bandar Abbas",
            location_precision="point",
            raw={"demo": True, "hotspots": 3, "max_frp_mw": 6.2},
        ),
        NormalizedEvent(
            source="usgs_quake",
            external_id="demo:usgs:east-event",
            category="seismic",
            title="M 2.8 earthquake — 12 km depth",
            summary=(
                "Synthetic shallow event in the eastern corridor. Outside the 50 km grouping. "
                "Regional seismicity is common; this is a weak single-feed signal."
            ),
            lat=25.62,
            lon=57.36,
            observed_at=ago(250),
            url="https://earthquake.usgs.gov/earthquakes/map/",
            location_name="Eastern corridor",
            location_precision="point",
            raw={"demo": True, "magnitude": 2.8, "depth_km": 12},
        ),
    ]


def seed_demo_if_needed(force: bool = False, now: datetime | None = None) -> bool:
    """Seed demo rows when empty or older than six hours. Returns True if seeded."""
    init_db()
    now = now or utcnow()
    seeded_at = get_meta("demo_seeded_at")
    existing = list_events("demo", since_hours=48, now=now)
    if not force and seeded_at and existing and has_tradecraft("demo") and has_part3("demo"):
        age = (now - from_iso(seeded_at)).total_seconds()
        if age < DEMO_REFRESH_SECONDS:
            return False

    delete_dataset("demo")
    events = build_demo_events(now)
    upsert_events("demo", events, now)
    alerts = build_alerts_from_events(get_event_rows("demo"), now)
    insert_alerts("demo", alerts)
    seed_demo_tradecraft(now)

    counts: dict[str, int] = {}
    for event in events:
        counts[event.source] = counts.get(event.source, 0) + 1
    for source, count in counts.items():
        add_ingest_run(
            dataset="demo",
            source=source,
            started_at=now,
            finished_at=now,
            status="ok",
            fetched=count,
            stored=count,
            message="Synthetic demo dataset — not a live feed.",
        )
    set_meta("demo_seeded_at", to_iso(now))
    return True
