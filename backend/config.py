"""Runtime configuration and the single PIR definition for the prototype."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

FRONTEND_DIR = ROOT_DIR / "frontend"


def _db_path() -> Path:
    raw = os.getenv("LATTICE_DB_PATH", "data/lattice.db").strip()
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT_DIR / path
    return path


DB_PATH = _db_path()
DEMO_REFRESH_SECONDS = 6 * 3600

# ---------------------------------------------------------------------------
# PIR-01. Change this block (and the connectors' AOI usage) to retarget the app.
# ---------------------------------------------------------------------------
PIR = {
    "id": "PIR-01",
    "name": "Hormuz maritime disruption",
    "question": (
        "Is a disruptive maritime security event developing in the Strait of "
        "Hormuz corridor within the last 24 hours?"
    ),
    "intent": (
        "Fuse public thermal, seismic, outage, and wire-velocity signals into "
        "one corroborated cue for analyst review. This is a collection-cue "
        "prototype, not an attribution or targeting system."
    ),
    "aoi_name": "Strait of Hormuz corridor",
    "bbox": {"west": 54.0, "south": 24.0, "east": 59.0, "north": 28.0},
    # Static reference geometry. This is not telemetry.
    "polygon": [
        [25.15, 54.25],
        [26.90, 54.20],
        [27.85, 55.30],
        [27.65, 56.80],
        [26.95, 58.10],
        [26.10, 58.95],
        [24.90, 58.40],
        [24.00, 56.90],
        [24.25, 55.50],
        [25.15, 54.25],
    ],
    "lookback_hours": 24,
    "window_hours": 6,
    "radius_km": 50,
    "tectonic_zone": True,
    "seismic_caveat": (
        "the AOI sits in the Zagros–Makran fold belt, where shallow earthquakes "
        "are common and count only as weak corroboration."
    ),
    # Static gazetteer used only to describe a cluster's position.
    "places": [
        {"name": "Bandar Abbas", "lat": 27.183, "lon": 56.267},
        {"name": "Qeshm", "lat": 26.850, "lon": 55.950},
        {"name": "Khasab", "lat": 26.180, "lon": 56.250},
        {"name": "Fujairah", "lat": 25.120, "lon": 56.340},
        {"name": "Ras Al Khaimah", "lat": 25.790, "lon": 55.940},
        {"name": "Jask", "lat": 25.640, "lon": 57.770},
    ],
}

# Weighted ingredients for the transparent 0-100 corroboration score.
SCORE_WEIGHTS = {
    "thermal": 24,
    "seismic": 22,
    "outage": 20,
    "news": 16,
    "maritime": 18,
    "air": 14,
    "other": 10,
}
TECTONIC_SEISMIC_WEIGHT = 8
CONVERGENCE_BONUS = 14
TIGHT_25KM_BONUS = 6
TIGHT_50KM_BONUS = 3
RECENT_1H_BONUS = 8
RECENT_3H_BONUS = 5
RECENT_6H_BONUS = 2

CATEGORY_META = {
    "thermal": {"label": "Thermal", "short": "Thermal", "color": "#ff6b45"},
    "seismic": {"label": "Seismic", "short": "Seismic", "color": "#f3c969"},
    "news": {"label": "Wire / news", "short": "GDELT", "color": "#62d4f2"},
    "outage": {"label": "Outage", "short": "IODA", "color": "#b59cff"},
    "maritime": {"label": "Maritime", "short": "Maritime", "color": "#6fe3b6"},
    "air": {"label": "Air", "short": "Air", "color": "#8fd1ff"},
    "other": {"label": "Other", "short": "Other", "color": "#a7b4b0"},
}

# Source catalog used by the UI, evidence labels, and the methodology screen.
SOURCE_CATALOG = [
    {
        "id": "firms_viirs",
        "name": "NASA FIRMS",
        "feed": "VIIRS S-NPP 375 m NRT",
        "category": "thermal",
        "role": "Thermal anomaly proxy",
        "status": "wired",
        "auth": "FIRMS_MAP_KEY (free)",
        "cadence": "15 min",
        "license": "NASA open data",
        "url": "https://firms.modaps.eosdis.nasa.gov/",
        "note": (
            "Hotspots are clustered within 20 km and 2 h. A thermal hit is "
            "never classified as a strike; it can be fire, flare, or industry."
        ),
    },
    {
        "id": "usgs_quake",
        "name": "USGS Earthquake Catalog",
        "feed": "ComCat GeoJSON",
        "category": "seismic",
        "role": "Shallow seismic proxy",
        "status": "wired",
        "auth": "None",
        "cadence": "Near real-time",
        "license": "Public domain (USGS)",
        "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php",
        "note": (
            "In this AOI, seismicity is tectonically common. Earthquakes are "
            "weighted down and cannot create a multi-source tier alone."
        ),
    },
    {
        "id": "gdelt_doc",
        "name": "GDELT DOC 2.0",
        "feed": "Article list API",
        "category": "news",
        "role": "Open-source narrative velocity",
        "status": "wired",
        "auth": "None (1 request / 5 s courtesy limit)",
        "cadence": "15 min",
        "license": "Open; attribution required",
        "url": "https://api.gdeltproject.org/api/v2/doc/doc",
        "note": (
            "Many articles from one wire feed count as one source for tiering. "
            "Open articles do not prove that an event occurred."
        ),
    },
    {
        "id": "ioda",
        "name": "Georgia Tech IODA",
        "feed": "Outage events API v2",
        "category": "outage",
        "role": "Internet disruption proxy",
        "status": "wired",
        "auth": "None",
        "cadence": "Minutes",
        "license": "Open research data",
        "url": "https://ioda.inetintel.cc.gatech.edu/",
        "note": (
            "Country-level outage events have no point geometry. They are "
            "AOI-scoped corroboration and are not plotted as point sensors."
        ),
    },
    {
        "id": "cloudflare_radar",
        "name": "Cloudflare Radar",
        "feed": "Traffic anomalies / DNS",
        "category": "outage",
        "role": "Regional traffic-drop proxy",
        "status": "reference",
        "auth": "CLOUDFLARE_RADAR_TOKEN",
        "cadence": "Near real-time",
        "license": "Cloudflare API terms",
        "url": "https://radar.cloudflare.com/",
        "note": (
            "Optional second outage feed. Not wired in v0.1; IODA covers the "
            "outage category for now. Add a token-backed connector next."
        ),
    },
    {
        "id": "adsb_lol",
        "name": "adsb.lol",
        "feed": "Community ADS-B point API",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "reference",
        "auth": "None (keyless tier limits apply)",
        "cadence": "Seconds; 500 API req/day",
        "license": "ODbL 1.0 archives",
        "url": "https://adsb.lol/",
        "note": (
            "Reference architecture for tanker/AWACS pattern tracking. Not "
            "wired into PIR-01, which is scoped to maritime disruption cues."
        ),
    },
    {
        "id": "celestrak",
        "name": "CelesTrak",
        "feed": "Public TLE catalog",
        "category": "collection",
        "role": "Overhead collection planning",
        "status": "reference",
        "auth": "None",
        "cadence": "Daily / as needed",
        "license": "Public catalog; check per-series notes",
        "url": "https://celestrak.org/",
        "note": (
            "Public and commercial satellites only. Planned pass-prediction "
            "job over the AOI; not in the v0.1 ingestion loop."
        ),
    },
    {
        "id": "copernicus",
        "name": "Copernicus Data Space",
        "feed": "Sentinel-1 SAR / Sentinel-2 optical",
        "category": "overhead",
        "role": "Overhead imagery proxy",
        "status": "reference",
        "auth": "Free Copernicus account",
        "cadence": "Sentinel-1: 6–12 day repeat",
        "license": "Copernicus open data",
        "url": "https://dataspace.copernicus.eu/",
        "note": (
            "Manual or queued imagery check after a cue. Replaces Sentinel Hub "
            "EO Browser, retired 2026-03-20."
        ),
    },
    {
        "id": "acled_ucdp",
        "name": "ACLED / UCDP",
        "feed": "Human-verified conflict events",
        "category": "context",
        "role": "Baseline and validation",
        "status": "reference",
        "auth": "ACLED account / UCDP token",
        "cadence": "Weekly / monthly",
        "license": "ACLED free tier: non-commercial research only",
        "url": "https://acleddata.com/",
        "note": (
            "Slower cadence, so it is not a live trigger. Respect ACLED's "
            "non-commercial research license when integrating it."
        ),
    },
]

SOURCE_BY_ID = {item["id"]: item for item in SOURCE_CATALOG}


def source_name(source_id: str) -> str:
    source = SOURCE_BY_ID.get(source_id)
    return source["name"] if source else source_id.replace("_", " ").title()


# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
FIRMS_MAP_KEY = os.getenv("FIRMS_MAP_KEY", "").strip()
GDELT_QUERY = os.getenv(
    "GDELT_QUERY",
    '("Strait of Hormuz" OR "Bandar Abbas" OR "Gulf of Oman") '
    "(tanker OR vessel OR shipping OR drone OR missile OR seizure OR blockade OR insurer)",
).strip()
INGEST_INTERVAL_SECONDS = int(os.getenv("INGEST_INTERVAL_SECONDS", "300"))
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "25"))
