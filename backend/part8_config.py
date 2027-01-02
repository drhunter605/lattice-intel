"""Part 8: weather radar particulate & chaff proxy on free public feeds.

Strictly $0 public radar and weather feeds. NEXRAD Level II is read from the
AWS Open Data archive bucket with unsigned HTTPS requests (the equivalent of
``--no-sign-request``). The NWS Context API supplies active precipitation and
storm alerts. Every poll uses the Part 6 outbound guard at the 30-minute REST
cadence.
"""

from __future__ import annotations

from .config import PIR

PART8_VERSION = "v0.8"
PART8_STANDARD = "Pt 8 / weather radar particulate & chaff proxy"

POLL_INTERVAL_SECONDS = 1800
ALIGNMENT_RADIUS_KM = 50.0
ALIGNMENT_WINDOW_MINUTES = 60
ALERT_LOOKBACK_HOURS = 24
MIN_INDEPENDENT_DOMAINS = 2
MIN_CORROBORATING_SOURCES = 2
CC_THRESHOLD = 0.80
MIN_REFLECTIVITY_DBZ = 20.0
MIN_FLAGGED_GATES = 1
NWS_MAX_AGE_MINUTES = 90
MAX_OBSERVATION_ROWS_RETURNED = 160

NEXRAD_BUCKET = "unidata-nexrad-level2"
NEXRAD_CHUNKS_BUCKET = "unidata-nexrad-level2-chunks"
NEXRAD_ARCHIVE_ENDPOINT = f"https://{NEXRAD_BUCKET}.s3.amazonaws.com/"
NEXRAD_CHUNKS_ENDPOINT = f"https://{NEXRAD_CHUNKS_BUCKET}.s3.amazonaws.com/"
NEXRAD_SOURCE_URL = "https://registry.opendata.aws/noaa-nexrad/"
NEXRAD_MAX_BLOCKS = 8
NEXRAD_MAX_RADIALS = 360

NWS_ALERTS_ENDPOINT = "https://api.weather.gov/alerts/active"
NWS_API_URL = "https://www.weather.gov/documentation/services-web-api"
NWS_USER_AGENT = (
    "LATTICE-OSINT/0.9 (public-data research prototype; contact: lattice@example.invalid)"
)
NWS_PRECIPITATION_KEYWORDS = (
    "flood",
    "flash flood",
    "rain",
    "thunderstorm",
    "tornado",
    "hurricane",
    "tropical",
    "storm",
    "blizzard",
    "snow",
    "sleet",
    "freezing",
    "hail",
    "ice",
    "wind",
    "winter",
)

# Target CONUS radar stations near strategic airfields, ports, or test ranges.
# NEXRAD does not cover the Strait of Hormuz; that gap is documented in the UI.
RADAR_STATIONS: list[dict[str, object]] = [
    {
        "id": "KVBX",
        "name": "Vandenberg SFB / Western Range",
        "lat": 34.83855,
        "lon": -120.39792,
        "purpose": "Space launch range and Pacific test range",
    },
    {
        "id": "KAKQ",
        "name": "Hampton Roads / Norfolk",
        "lat": 36.98405,
        "lon": -77.00736,
        "purpose": "Naval port and strategic airfield",
    },
    {
        "id": "KAMX",
        "name": "South Florida / Homestead",
        "lat": 25.61108,
        "lon": -80.41267,
        "purpose": "Port, airfield and test range",
    },
    {
        "id": "KESX",
        "name": "Nellis AFB / Nevada range",
        "lat": 35.7013,
        "lon": -115.2352,
        "purpose": "Test and training range",
    },
]
RADAR_STATION_BY_ID = {str(row["id"]): row for row in RADAR_STATIONS}

AOI_CENTER = {
    "lat": (float(PIR["bbox"]["south"]) + float(PIR["bbox"]["north"])) / 2.0,
    "lon": (float(PIR["bbox"]["west"]) + float(PIR["bbox"]["east"])) / 2.0,
}

MODULES: list[dict[str, object]] = [
    {
        "id": "dual_pol_filter",
        "number": 1,
        "name": "Dual-Polarization Filter",
        "short": "High reflectivity + low CC + no weather alert",
        "domains": ["radar"],
        "question": (
            "Is there a high-reflectivity return with low correlation coefficient "
            "and no active precipitation alert?"
        ),
        "rule": (
            "Parse NEXRAD Level II REF and RHO blocks from the AWS Open Data archive "
            "bucket. Flag a gate when reflectivity is at least 20 dBZ and the "
            "correlation coefficient (CC) is below 0.80. The station must also have "
            "fresh NWS context with no active precipitation or storm alert. Missing "
            "or stale weather context fails closed."
        ),
        "sources": ["nexrad_level2", "nws_alerts", "demo_synthetic"],
        "output": "Radar particulate or chaff candidate, never a confirmed event.",
    },
    {
        "id": "cross_domain",
        "number": 2,
        "name": "Cross-Domain Fusion",
        "short": "50 km / 60 min alignment",
        "domains": ["air", "thermal", "news"],
        "question": "Do at least two independent domains align within 50 km and 60 minutes?",
        "rule": (
            "Cross-reference each flagged radar return against live OpenSky/adsb.fi "
            "military or emergency-squawk flight contacts, NASA FIRMS thermal hotspots, "
            "and GDELT alerts within 50 km and 60 minutes. Promote only when 2 or more "
            "independent domains and 2 or more sources align."
        ),
        "sources": ["opensky", "adsb_fi", "firms_viirs", "gdelt_doc", "demo_synthetic"],
        "output": (
            "timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, "
            "corroborated_sources"
        ),
    },
]

DOMAINS: dict[str, dict[str, object]] = {
    "radar": {"label": "Weather radar", "module": "dual_pol_filter", "physical": True},
    "air": {"label": "Military / diverted flights", "module": "cross_domain", "physical": False},
    "thermal": {"label": "Thermal hotspots", "module": "cross_domain", "physical": False},
    "news": {"label": "GDELT alerts", "module": "cross_domain", "physical": False},
}
PHYSICAL_DOMAINS = ("radar",)
CONTEXT_DOMAINS = ("air", "thermal", "news")

SATISFIED_SOURCE_STATUS = {"wired", "reused"}

# Source register. Every live source is free or keyless. Stubs send no request.
PROXY_SOURCES: list[dict[str, object]] = [
    {
        "id": "nexrad_level2",
        "name": "NEXRAD Level II (AWS Open Data)",
        "module": "dual_pol_filter",
        "domain": "radar",
        "status": "wired",
        "cost_usd": 0,
        "access": (
            "Unsigned HTTPS S3 REST to unidata-nexrad-level2 (equivalent to "
            "--no-sign-request); polled every 30 min through fetch_with_guard"
        ),
        "license": "NOAA open data via AWS Open Data",
        "waveform_free": True,
        "note": (
            "Archive bucket is primary. The chunks bucket (unidata-nexrad-level2-chunks) "
            "is the real-time slot; the deprecated noaa-nexrad-level2 bucket is not used. "
            "Only the first 8 bzip2 blocks and up to 360 radials are parsed per scan."
        ),
    },
    {
        "id": "nws_alerts",
        "name": "NWS Context API",
        "module": "dual_pol_filter",
        "domain": "radar",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless api.weather.gov alerts/active by point with custom User-Agent; polled every 30 min through fetch_with_guard",
        "license": "NOAA public data",
        "waveform_free": True,
        "note": (
            "Active precipitation and storm alerts suppress radar candidates for the "
            "station. Missing or stale weather context fails closed."
        ),
    },
    {
        "id": "opensky",
        "name": "OpenSky Network flight states",
        "module": "cross_domain",
        "domain": "air",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless anonymous OpenSky states API; polled every 30 min through fetch_with_guard over the PIR AOI and four radar station boxes",
        "license": "Non-commercial; verify OpenSky terms",
        "waveform_free": True,
        "note": (
            "Live flight connector. Reports possible military or emergency-squawk "
            "contacts near radar stations; these are collection cues, not confirmed "
            "diversions."
        ),
    },
    {
        "id": "adsb_fi",
        "name": "adsb.fi aircraft states",
        "module": "cross_domain",
        "domain": "air",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless adsb.fi v2 API; polled every 30 min through fetch_with_guard around the PIR AOI (180 NM radius) and four radar stations (100 NM radius); personal non-commercial use",
        "license": "Personal, non-commercial; verify terms",
        "waveform_free": True,
        "note": (
            "Live flight connector. Flags the adsb.fi military/government database "
            "bit, military-style callsign prefixes, emergency states, and emergency "
            "squawks. Ignores aircraft on the ground unless they declare an emergency. "
            "Personal non-commercial use only."
        ),
    },
    {
        "id": "firms_viirs",
        "name": "NASA FIRMS VIIRS thermal",
        "module": "cross_domain",
        "domain": "thermal",
        "status": "reused",
        "cost_usd": 0,
        "access": "Free NASA FIRMS MAP_KEY; already polled every 30 min through fetch_with_guard",
        "license": "NASA open data",
        "waveform_free": True,
        "note": "Reuses Part 1 thermal events within 50 km / 60 min. A thermal hit is never a strike.",
    },
    {
        "id": "gdelt_doc",
        "name": "GDELT DOC 2.0",
        "module": "cross_domain",
        "domain": "news",
        "status": "reused",
        "cost_usd": 0,
        "access": "Keyless article API; already polled every 30 min through fetch_with_guard",
        "license": "Open; attribution required",
        "waveform_free": True,
        "note": (
            "Reuses Part 1 GDELT events. No point geometry, so a GDELT match is "
            "AOI-scoped by time only; CONUS radar stations sit outside the PIR AOI."
        ),
    },
    {
        "id": "demo_synthetic",
        "name": "Synthetic demo radar and context rows",
        "module": "all",
        "domain": "demo",
        "status": "demo",
        "cost_usd": 0,
        "access": "Synthetic rows generated only in Demo mode",
        "license": "Synthetic exercise data; not real reporting",
        "waveform_free": True,
        "note": (
            "Demo fills one promoted KVBX cluster, one single-source KAKQ anomaly, "
            "one weather-suppressed KAMX anomaly, and one clear KESX scan. Live "
            "never mixes demo rows."
        ),
    },
]

PART8_GUARDRAILS: list[dict[str, object]] = [
    {
        "id": "free_only",
        "title": "Strictly $0 public radar and weather feeds",
        "rule": "No paid API key is used. NEXRAD Level II comes from AWS Open Data with unsigned S3 requests. NWS alerts use the public api.weather.gov with a custom User-Agent. No raw waveform or restricted data is ingested.",
        "fields": ["cost_usd", "waveform_free"],
    },
    {
        "id": "guarded_cadence",
        "title": "30-minute cadence through fetch_with_guard",
        "rule": "Every live poll uses the Part 6 shared client at 1,800 seconds or greater, with TTL + ETag cache, token bucket, retries, circuit breaker, and fail-closed provider policy.",
        "fields": ["cadence", "provider"],
    },
    {
        "id": "dual_pol",
        "title": "Dual-polarization filter",
        "rule": "Flag a radar return only when reflectivity is at least 20 dBZ and the correlation coefficient (CC) is below 0.80. Rain and spherical hydrometeors normally have high CC; chaff, smoke and irregular debris do not.",
        "fields": ["cc_value", "reflectivity_dbz"],
    },
    {
        "id": "weather_gate",
        "title": "NWS weather gate fails closed",
        "rule": "An active precipitation or storm alert suppresses the radar candidate for that station. Missing or stale weather context (more than 90 minutes old) also suppresses it.",
        "fields": ["weather_status", "weather_events"],
    },
    {
        "id": "corroboration",
        "title": "Two independent domains or it stays noise",
        "rule": "Single-source radar anomalies are suppressed. Promote to a mobile dashboard alert only when 2 or more independent domains and 2 or more sources align within 50 km and 60 minutes.",
        "fields": ["domains", "corroborated_sources", "confidence_score"],
    },
    {
        "id": "disconfirmation",
        "title": "Disconfirmation check on every candidate",
        "rule": "Every candidate carries checks for dual-polarization thresholds, active or missing weather context, single-source noise, and free public inputs.",
        "fields": ["disconfirmation_check"],
    },
]

ALERT_OUTPUT_FIELDS = [
    "timestamp",
    "station_id",
    "lat",
    "lon",
    "cc_value",
    "reflectivity_dbz",
    "corroborated_sources",
]

PART8_SCHEMA = {
    "radar_observations": [
        "dataset", "observation_id", "kind", "station_id", "station_name", "lat", "lon",
        "station_lat", "station_lon", "observed_at", "ingested_at", "cc_value",
        "reflectivity_dbz", "flagged_gates", "weather_status", "weather_events_json",
        "raw_json", "synthetic",
    ],
    "radar_alerts": [
        "dataset", "alert_id", "timestamp", "station_id", "lat", "lon", "cc_value",
        "reflectivity_dbz", "corroborated_sources_json", "domains_json",
        "confidence_score", "disconfirmation_check_json", "summary", "status",
        "anchor_observation_id", "created_at", "synthetic",
    ],
}
