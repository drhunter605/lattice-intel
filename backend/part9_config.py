"""Part 9: digital heartbeats, leading indicators & environmental filters.

Strictly $0 public feeds. Every outbound poll uses the Part 6 outbound guard.
Orbital elements and notices use a 6-hour TTL cache to keep Always Free CPU and
bandwidth small.
"""

from __future__ import annotations

from .config import PIR

PART9_VERSION = "v0.9"
PART9_STANDARD = "Pt 9 / digital heartbeats, leading indicators & environmental filters"

POLL_INTERVAL_SECONDS = 1800
ORBIT_CACHE_SECONDS = 6 * 3600
NOTICE_CACHE_SECONDS = 6 * 3600
ALIGNMENT_RADIUS_KM = 50.0
ALIGNMENT_WINDOW_MINUTES = 60
LIGHTNING_RADIUS_KM = 50.0
LIGHTNING_WINDOW_MINUTES = 30
ALERT_LOOKBACK_HOURS = 24
MIN_INDEPENDENT_DOMAINS = 2
MIN_CORROBORATING_SOURCES = 2
ROLLING_BASELINE_DAYS = 30
MIN_BASELINE_DAYS = 14
SIGMA_THRESHOLD = 2.5
MAX_OBSERVATION_ROWS_RETURNED = 160

AOI_CENTER = {
    "lat": (float(PIR["bbox"]["south"]) + float(PIR["bbox"]["north"])) / 2.0,
    "lon": (float(PIR["bbox"]["west"]) + float(PIR["bbox"]["east"])) / 2.0,
}

# Monitored points: PIR AOI ports/refineries, the four Part 8 CONUS stations,
# and the live Ukraine/Russia area stations.
MONITORED_LOCATIONS: list[dict[str, object]] = [
    {
        "id": "AOI_HORMUZ",
        "name": "Strait of Hormuz corridor",
        "lat": AOI_CENTER["lat"],
        "lon": AOI_CENTER["lon"],
        "kind": "strait",
        "purpose": "Oil and LNG shipping chokepoint",
    },
    {
        "id": "BANDAR_ABBAS",
        "name": "Bandar Abbas port / refinery",
        "lat": 27.18,
        "lon": 56.28,
        "kind": "port_refinery",
        "purpose": "Iranian port and refinery complex",
    },
    {
        "id": "RAS_TANURA",
        "name": "Ras Tanura refinery / port",
        "lat": 26.64,
        "lon": 50.16,
        "kind": "port_refinery",
        "purpose": "Saudi oil terminal and refinery",
    },
    {
        "id": "KVBX",
        "name": "Vandenberg SFB / Western Range",
        "lat": 34.83855,
        "lon": -120.39792,
        "kind": "launch_range",
        "purpose": "Space launch range and Pacific test range",
    },
    {
        "id": "KAKQ",
        "name": "Hampton Roads / Norfolk",
        "lat": 36.98405,
        "lon": -77.00736,
        "kind": "port_airfield",
        "purpose": "Naval port and strategic airfield",
    },
    {
        "id": "KAMX",
        "name": "South Florida / Homestead",
        "lat": 25.61108,
        "lon": -80.41267,
        "kind": "port_airfield",
        "purpose": "Port, airfield and test range",
    },
    {
        "id": "KESX",
        "name": "Nellis AFB / Nevada range",
        "lat": 35.7013,
        "lon": -115.2352,
        "kind": "test_range",
        "purpose": "Test and training range",
    },
    {
        "id": "KYIV",
        "name": "Kyiv",
        "lat": 50.45,
        "lon": 30.52,
        "kind": "city",
        "purpose": "Ukraine capital and air-quality/lightning proxy station",
    },
    {
        "id": "ODESA",
        "name": "Odesa",
        "lat": 46.48,
        "lon": 30.72,
        "kind": "port_city",
        "purpose": "Black Sea port city and air-quality/lightning proxy station",
    },
    {
        "id": "KHARKIV",
        "name": "Kharkiv",
        "lat": 49.99,
        "lon": 36.23,
        "kind": "city",
        "purpose": "Eastern Ukraine city and air-quality/lightning proxy station",
    },
    {
        "id": "DNIPRO",
        "name": "Dnipro",
        "lat": 48.46,
        "lon": 35.04,
        "kind": "city",
        "purpose": "Central Ukraine city and air-quality/lightning proxy station",
    },
    {
        "id": "LVIV",
        "name": "Lviv",
        "lat": 49.84,
        "lon": 24.03,
        "kind": "city",
        "purpose": "Western Ukraine city and air-quality/lightning proxy station",
    },
    {
        "id": "SEVASTOPOL",
        "name": "Sevastopol",
        "lat": 44.62,
        "lon": 33.52,
        "kind": "port_city",
        "purpose": "Crimea Black Sea port and air-quality/lightning proxy station",
    },
    {
        "id": "ROSTOV",
        "name": "Rostov-on-Don",
        "lat": 47.24,
        "lon": 39.71,
        "kind": "city",
        "purpose": "Western Russia city and air-quality/lightning proxy station",
    },
    {
        "id": "MOSCOW",
        "name": "Moscow",
        "lat": 55.76,
        "lon": 37.62,
        "kind": "capital",
        "purpose": "Russia capital and air-quality/lightning proxy station",
    },
    {
        "id": "SAINT_PETERSBURG",
        "name": "Saint Petersburg",
        "lat": 59.94,
        "lon": 30.3,
        "kind": "city",
        "purpose": "Western Russia city and air-quality/lightning proxy station",
    },
]
LOCATION_BY_ID = {str(row["id"]): row for row in MONITORED_LOCATIONS}

# Fixed AirNow public ground monitors near the CONUS range/port stations.
# AQSIDs and coordinates come from AirNow's public site-location file.
AIRNOW_TARGETS: list[dict[str, object]] = [
    {
        "location_id": "KVBX",
        "aqsid": "060831009",
        "site_name": "Santa Maria",
        "lat": 34.8907,
        "lon": -120.4328,
        "parameters": ("PM2.5",),
    },
    {
        "location_id": "KVBX",
        "aqsid": "060794002",
        "site_name": "NRP",
        "lat": 35.0315,
        "lon": -120.5010,
        "parameters": ("NO2",),
    },
    {
        "location_id": "KAKQ",
        "aqsid": "510360002",
        "site_name": "Shirley Plantation",
        "lat": 37.3444,
        "lon": -77.2592,
        "parameters": ("PM2.5", "NO2", "SO2"),
    },
    {
        "location_id": "KESX",
        "aqsid": "320031019",
        "site_name": "Jean",
        "lat": 35.7857,
        "lon": -115.3571,
        "parameters": ("PM2.5",),
    },
    {
        "location_id": "KESX",
        "aqsid": "320031501",
        "site_name": "RT",
        "lat": 36.1397,
        "lon": -115.1757,
        "parameters": ("NO2",),
    },
]

# Public CelesTrak GP objects for imaging, thermal and trace-gas context.
SATELLITES: list[dict[str, object]] = [
    {
        "id": "sentinel_5p",
        "name": "SENTINEL-5P",
        "norad_id": 42969,
        "instrument": "TROPOMI NO2 / SO2 / CO",
        "purpose": "Trace-gas and air-quality context",
    },
    {
        "id": "noaa_20",
        "name": "NOAA 20 (JPSS-1)",
        "norad_id": 43013,
        "instrument": "VIIRS thermal / imaging",
        "purpose": "Thermal anomaly and fire detection",
    },
    {
        "id": "terra",
        "name": "TERRA",
        "norad_id": 25994,
        "instrument": "MODIS thermal / imaging",
        "purpose": "Thermal anomaly and fire detection",
    },
    {
        "id": "aqua",
        "name": "AQUA",
        "norad_id": 27424,
        "instrument": "MODIS thermal / imaging",
        "purpose": "Thermal anomaly and fire detection",
    },
    {
        "id": "landsat_9",
        "name": "LANDSAT 9",
        "norad_id": 49260,
        "instrument": "OLI-2 / TIRS-2 imaging",
        "purpose": "Optical and thermal imaging",
    },
]

STATIC_THRESHOLDS: dict[str, dict[str, object]] = {
    "ioda_availability_index": {
        "domain": "outage",
        "direction": "below",
        "static_threshold": 0.75,
        "unit": "index 0-1",
        "label": "IODA availability index",
        "note": "No event = 1.0. A country-level IODA outage event marks a lower proxy value.",
    },
    "pm2_5": {
        "domain": "air_quality",
        "direction": "high",
        "static_threshold": 35.0,
        "unit": "ug/m3",
        "label": "PM2.5",
        "note": "Persistent high values are a proxy for smoke, dust, release or shutdown conditions.",
    },
    "nitrogen_dioxide": {
        "domain": "air_quality",
        "direction": "high",
        "static_threshold": 80.0,
        "unit": "ug/m3",
        "label": "NO2",
        "note": "Persistent high values near ports and refineries are an industrial combustion proxy.",
    },
    "sulphur_dioxide": {
        "domain": "air_quality",
        "direction": "high",
        "static_threshold": 40.0,
        "unit": "ug/m3",
        "label": "SO2",
        "note": "Persistent high values are a proxy for sulfur release or fuel use.",
    },
    "lightning_potential": {
        "domain": "lightning",
        "direction": "high",
        "static_threshold": 1.0,
        "unit": "J/kg",
        "label": "Lightning potential",
        "note": "Model lightning potential proxy; any positive value marks active convective potential for the false-positive filter.",
    },
}

MODULES: list[dict[str, object]] = [
    {
        "id": "internet_outage",
        "number": 1,
        "name": "Internet Outage & Routing Telemetry",
        "short": "Digital / grid outage proxy",
        "domains": ["outage"],
        "question": "Is there a sudden regional outage or routing drop without a normal explanation?",
        "rule": (
            "Poll Georgia Tech IODA country-level outage summaries for Iran, the UAE, Oman, "
            "Ukraine, and Russia. "
            "Log an availability index to context_observations and flag readings more than "
            "2.5 sigma below the rolling 30-day baseline (static threshold before 14 days)."
        ),
        "sources": ["ioda", "ooni", "cloudflare_radar", "demo_synthetic"],
        "output": "Potential power-grid failure, kinetic strike, or state-level blackout proxy; never attribution.",
    },
    {
        "id": "notam_msi",
        "number": 2,
        "name": "NOTAMs & Maritime Warnings",
        "short": "Leading-indicator notices",
        "domains": ["notice"],
        "question": "Is there a scheduled TFR, GPS test, launch corridor, or naval live-fire warning?",
        "rule": (
            "Ingest public FAA TFR GeoServer WFS notices and NGA MSI broadcast warnings with a "
            "6-hour TTL cache, plus a keyless US NWS marine alert proxy for US coastal waters. "
            "Parse active warnings for TFR, GPS-testing, rocket-launch, and naval live-fire "
            "keywords. Matching air, maritime, or RF signal zones are tagged scheduled/warned "
            "and are not promoted while the notice is active."
        ),
        "sources": ["faa_tfr", "nga_msi", "nws_marine", "demo_synthetic"],
        "output": "Scheduled/warned tag and active-notice suppression.",
    },
    {
        "id": "lightning_filter",
        "number": 3,
        "name": "Lightning Filter",
        "short": "False-positive suppression",
        "domains": ["lightning"],
        "question": "Is active lightning inside 50 km / 30 minutes?",
        "rule": (
            "Poll the keyless Open-Meteo lightning-potential hourly product at monitored points "
            "as a free lightning proxy. Any positive reading inside 50 km / 30 minutes suppresses "
            "thermal, RF, radar, and outage alerts. The source is a model proxy, not a flash sensor."
        ),
        "sources": ["lightning_potential", "noaa_glm", "demo_synthetic"],
        "output": "Suppressed_by = lightning when active within 50 km / 30 minutes.",
    },
    {
        "id": "satellite_pass",
        "number": 4,
        "name": "Satellite Pass Coverage",
        "short": "Orbital coverage context",
        "domains": ["space"],
        "question": "Was an imaging or thermal satellite overhead the monitored point?",
        "rule": (
            "Fetch CelesTrak GP elements for five public imaging, thermal, and trace-gas satellites "
            "with a 6-hour TTL cache. Compute approximate pass windows over monitored coordinates "
            "and label each alert satellite_overhead, pass_scheduled, or no_satellite_overhead so "
            "no thermal detection is separated from no satellite coverage."
        ),
        "sources": ["celestrak", "demo_synthetic"],
        "output": "coverage_status context on every candidate.",
    },
    {
        "id": "air_quality",
        "number": 5,
        "name": "Trace Gas & Air Quality",
        "short": "Industrial / chemical proxy",
        "domains": ["air_quality"],
        "question": "Is there a persistent pollution spike or sudden drop near industry, ports, or refineries?",
        "rule": (
            "Poll the keyless Open-Meteo air-quality API for PM2.5, NO2, and SO2 at the PIR AOI "
            "ports and refineries, the four radar stations, and Ukraine/Russia stations. Flag persistent spikes or drops "
            "more than 2.5 sigma from the rolling 30-day baseline (static threshold before 14 days)."
        ),
        "sources": ["open_meteo_air", "openaq", "airnow", "sentinel5p_tropomi", "demo_synthetic"],
        "output": "Industrial shutdown, chemical release, or fuel/power surge proxy; never confirmation.",
    },
    {
        "id": "cross_domain",
        "number": 6,
        "name": "Cross-Domain Fusion & Output",
        "short": "50 km / 60 min, filters applied",
        "domains": ["air", "maritime", "thermal", "news", "seismic", "pressure", "radar"],
        "question": "Do two or more independent domains align outside a lightning or notice suppression?",
        "rule": (
            "Cross-reference Part 9 anomalies against OpenSky/adsb.fi, AIS, NASA FIRMS, seismic, "
            "radar, and GDELT within 50 km / 60 minutes. Suppress when lightning is active within "
            "50 km / 30 minutes or an active notice covers the point. Promote only when 2 or more "
            "independent domains and 2 or more sources align."
        ),
        "sources": [
            "opensky", "adsb_fi", "part3_ais_gate", "firms_viirs", "usgs_quake",
            "emsc_quake", "nexrad_level2", "gdelt_doc", "noaa_goes", "noaa_drap",
            "demo_synthetic",
        ],
        "output": (
            "timestamp, lat/lon, trigger_sources, suppressed_by, coverage_status, confidence_score"
        ),
    },
]

DOMAINS: dict[str, dict[str, object]] = {
    "outage": {"label": "Internet / grid outage", "module": "internet_outage", "trigger": True},
    "connectivity": {"label": "Internet accessibility (OONI)", "module": "internet_outage", "trigger": False},
    "air_quality": {"label": "Air quality / trace gas", "module": "air_quality", "trigger": True},
    "lightning": {"label": "Lightning proxy", "module": "lightning_filter", "trigger": False},
    "notice": {"label": "TFR / MSI notice", "module": "notam_msi", "trigger": False},
    "space": {"label": "Satellite coverage", "module": "satellite_pass", "trigger": False},
    "air": {"label": "Military / diverted flights", "module": "cross_domain", "trigger": False},
    "maritime": {"label": "Maritime AIS gaps", "module": "cross_domain", "trigger": False},
    "thermal": {"label": "Thermal hotspots", "module": "cross_domain", "trigger": False},
    "news": {"label": "GDELT alerts", "module": "cross_domain", "trigger": False},
    "seismic": {"label": "Seismic", "module": "cross_domain", "trigger": False},
    "pressure": {"label": "Barometric pressure", "module": "cross_domain", "trigger": False},
    "rf": {"label": "RF / ionospheric", "module": "cross_domain", "trigger": False},
    "radar": {"label": "Weather radar", "module": "cross_domain", "trigger": False},
}
TRIGGER_DOMAINS = ("outage", "air_quality")
FILTER_DOMAINS = ("lightning", "notice")
CONTEXT_DOMAINS = ("space", "air", "maritime", "thermal", "news", "seismic", "pressure", "rf", "radar", "connectivity")
SATISFIED_SOURCE_STATUS = {"wired", "reused"}

# Source register. Every live source is free or keyless. Stubs send no request.
PROXY_SOURCES: list[dict[str, object]] = [
    {
        "id": "ioda",
        "name": "Georgia Tech IODA outage summaries",
        "module": "internet_outage",
        "domain": "outage",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless IODA v2 outages API; polled every 30 min through fetch_with_guard; context observations logged to context_observations",
        "license": "Open research data; cite Georgia Tech IODA",
        "waveform_free": True,
        "note": "Country-level outage proxy for IRN, ARE, and OMN. No point geometry; AOI center is used only as a labelled proxy point.",
    },
    {
        "id": "cloudflare_radar",
        "name": "Cloudflare Radar",
        "module": "internet_outage",
        "domain": "outage",
        "status": "stub",
        "cost_usd": 0,
        "access": "Free API token required; no key supplied",
        "license": "Cloudflare API terms; verify",
        "waveform_free": True,
        "note": "Optional second outage feed. Not polled without a free token; IODA covers the live outage proxy.",
    },
    {
        "id": "ooni",
        "name": "OONI Explorer web-connectivity measurements",
        "module": "internet_outage",
        "domain": "connectivity",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless OONI aggregation API; three AOI country queries per 30 min through fetch_with_guard; context observations logged to context_observations",
        "license": "OONI public data (check OONI data policy); cite OONI",
        "waveform_free": True,
        "note": "Latest complete UTC day blocking ratio (anomaly + confirmed over total web_connectivity measurements) for IR, AE, and OM. Volunteer probes on a test list; accessibility signal only, never a national outage or attack attribution.",
    },
    {
        "id": "faa_tfr",
        "name": "FAA Temporary Flight Restrictions (WFS)",
        "module": "notam_msi",
        "domain": "notice",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless FAA TFR GeoServer WFS JSON; polled every 30 min through fetch_with_guard with a 6-hour TTL cache",
        "license": "US government public data",
        "waveform_free": True,
        "note": "Active TFR notices only. Parses TFR, GPS-testing, launch, security, and hazard keywords.",
    },
    {
        "id": "nga_msi",
        "name": "NGA Maritime Safety Information",
        "module": "notam_msi",
        "domain": "notice",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless NGA broadcast-warning API; polled every 30 min through fetch_with_guard with a 6-hour TTL cache",
        "license": "US government public data",
        "waveform_free": True,
        "note": "Connector is wired, but msi.nga.mil returned HTTP 503 during build. It records an error and retries at the guarded cadence. The keyless US NWS marine alert proxy covers part of this gap for US coastal waters only.",
    },
    {
        "id": "nws_marine",
        "name": "US NWS marine alerts (proxy)",
        "module": "notam_msi",
        "domain": "notice",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless api.weather.gov alerts/active by offshore point with custom User-Agent; polled every 30 min through fetch_with_guard under the shared nws_api policy; 1,800 s TTL",
        "license": "NOAA public data",
        "waveform_free": True,
        "note": "US coastal waters only. Polls three offshore proxy points near KVBX, KAKQ, and KAMX for active NWS marine alerts. No AOI/Hormuz coverage; no naval live-fire, missile, GPS, or global maritime warning data; zone-level alerts often have no polygon and use the proxy point; not an NGA MSI replacement.",
    },
    {
        "id": "lightning_potential",
        "name": "Open-Meteo lightning potential (proxy)",
        "module": "lightning_filter",
        "domain": "lightning",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless Open-Meteo hourly lightning_potential; polled every 30 min through fetch_with_guard",
        "license": "Free non-commercial API; attribution required",
        "waveform_free": True,
        "note": "Model lightning-potential proxy, not observed GLM flashes. Positive values inside 50 km / 30 min suppress alerts.",
    },
    {
        "id": "noaa_glm",
        "name": "NOAA GOES GLM flash summaries",
        "module": "lightning_filter",
        "domain": "lightning",
        "status": "stub",
        "cost_usd": 0,
        "access": "NOAA open S3 NetCDF-4 LCFA files; no summarized keyless JSON endpoint found",
        "license": "NOAA open data",
        "waveform_free": True,
        "note": "Raw GLM NetCDF files need a NetCDF reader and heavy per-poll bandwidth. Blitzortung is excluded because its terms prohibit automatic download.",
    },
    {
        "id": "celestrak",
        "name": "CelesTrak GP orbital elements",
        "module": "satellite_pass",
        "domain": "space",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless CelesTrak GP JSON; polled every 30 min through fetch_with_guard with a 6-hour TTL cache for five satellites",
        "license": "Public catalog; check per-series notes",
        "waveform_free": True,
        "note": "Approximate two-body pass windows over monitored points. Coverage context only, not a precise ephemeris.",
    },
    {
        "id": "open_meteo_air",
        "name": "Open-Meteo air quality",
        "module": "air_quality",
        "domain": "air_quality",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless Open-Meteo air-quality API; polled every 30 min through fetch_with_guard for seven monitored points",
        "license": "Free non-commercial API; attribution required",
        "waveform_free": True,
        "note": "Model and station-assimilated PM2.5, NO2, and SO2 values. Not a local regulatory sensor. Paired with keyless EPA AirNow ground monitors at KVBX, KAKQ, and KESX. OpenAQ still needs a free API key.",
    },
    {
        "id": "openaq",
        "name": "OpenAQ",
        "module": "air_quality",
        "domain": "air_quality",
        "status": "stub",
        "cost_usd": 0,
        "access": "Free API key required; no key supplied",
        "license": "OpenAQ terms; verify",
        "waveform_free": True,
        "note": "Optional ground-sensor air-quality slot. Not polled without a free key.",
    },
    {
        "id": "airnow",
        "name": "EPA AirNow hourly files",
        "module": "air_quality",
        "domain": "air_quality",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless public HourlyData .dat files at files.airnowtech.org; polled every 30 min through fetch_with_guard with a 2-hour publication lag",
        "license": "US EPA public data",
        "waveform_free": True,
        "note": "Ground monitors near KVBX (Santa Maria PM2.5, NRP NO2), KAKQ (Shirley Plantation PM2.5/NO2/SO2), and KESX (Jean PM2.5, RT NO2). No AirNow hourly rows for the AOI or KAMX; Open-Meteo covers those points.",
    },
    {
        "id": "sentinel5p_tropomi",
        "name": "Sentinel-5P TROPOMI NO2 / SO2 / CO",
        "module": "air_quality",
        "domain": "air_quality",
        "status": "stub",
        "cost_usd": 0,
        "access": "Copernicus Data Space account and product download; no key supplied",
        "license": "Copernicus open data with attribution",
        "waveform_free": True,
        "note": "Pass coverage is tracked through CelesTrak; no TROPOMI product download is polled.",
    },
    {
        "id": "noaa_goes",
        "name": "NOAA SWPC GOES primary X-ray flux",
        "module": "cross_domain",
        "domain": "rf",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless SWPC JSON (6-hour GOES X-ray window); polled every 30 min through fetch_with_guard; context observations logged to context_observations",
        "license": "NOAA open data",
        "waveform_free": True,
        "note": "Latest GOES primary X-ray flux in 0.05-0.4 nm and 0.1-0.8 nm bands as RF/ionospheric context. Space-weather context only; not jamming or attack attribution. Raw GOES GLM/ABI NetCDF granules stay stubs.",
    },
    {
        "id": "noaa_drap",
        "name": "NOAA SWPC D-RAP HF absorption prediction",
        "module": "cross_domain",
        "domain": "rf",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless SWPC D-RAP tabular text product; polled every 30 min through fetch_with_guard; context observations logged to context_observations",
        "license": "NOAA open data",
        "waveform_free": True,
        "note": "Highest HF frequency affected by 1 dB absorption in the grid cell near the Strait of Hormuz (MHz), with X-ray and proton messages. Derived model prediction from GOES X-ray and proton flux; RF context only, not jamming or an outage cause.",
    },
    {
        "id": "demo_synthetic",
        "name": "Synthetic demo context rows",
        "module": "all",
        "domain": "demo",
        "status": "demo",
        "cost_usd": 0,
        "access": "Synthetic rows generated only in Demo mode",
        "license": "Synthetic exercise data; not real reporting",
        "waveform_free": True,
        "note": "Demo fills one promoted cluster and two suppressed candidates (lightning and active notice). Live never mixes demo rows.",
    },
]

PART9_GUARDRAILS: list[dict[str, object]] = [
    {
        "id": "free_only",
        "title": "Strictly $0 public feeds",
        "rule": "No paid API key or restricted data is used. Keyed slots stay stubs until a free key is supplied. No raw waveform or restricted telecom data is ingested.",
        "fields": ["cost_usd", "waveform_free"],
    },
    {
        "id": "guarded_cadence",
        "title": "30-minute cadence through fetch_with_guard",
        "rule": "Every live poll uses the Part 6 shared client at 1,800 seconds or greater, with TTL + ETag cache, token bucket, retries, circuit breaker, and fail-closed provider policy. Orbital elements and notices use a 6-hour TTL cache.",
        "fields": ["cadence", "provider", "cache_ttl_seconds"],
    },
    {
        "id": "context_log",
        "title": "Context observations log",
        "rule": "Every outage, notice, lightning, satellite pass, and air-quality reading is logged to context_observations with dataset, source, domain, metric, value, location, observed_at, and raw JSON.",
        "fields": ["dataset", "source", "domain", "metric", "value", "observed_at"],
    },
    {
        "id": "sigma_baseline",
        "title": "2.5 sigma rolling baseline",
        "rule": "Outage and air-quality metrics flag only when they deviate by more than 2.5 sigma from the rolling 30-day baseline. Until 14 distinct days accrue, documented static thresholds are used and marked static.",
        "fields": ["baseline_mode", "z_score", "baseline_days"],
    },
    {
        "id": "false_positive_filters",
        "title": "Lightning and active-notice filters",
        "rule": "Suppress a candidate when lightning proxy activity is within 50 km / 30 minutes, or when an active TFR/MSI notice covers the point within 50 km / 60 minutes. Matching air, maritime, or RF anomalies are tagged scheduled/warned.",
        "fields": ["suppressed_by", "coverage_status"],
    },
    {
        "id": "corroboration",
        "title": "Two independent domains or it stays noise",
        "rule": "Single-source anomalies are suppressed. Promote to a mobile dashboard alert only when 2 or more independent domains and 2 or more sources align within 50 km / 60 minutes, with no lightning or active-notice suppression.",
        "fields": ["trigger_sources", "confidence_score"],
    },
]

ALERT_OUTPUT_FIELDS = [
    "timestamp",
    "lat",
    "lon",
    "trigger_sources",
    "suppressed_by",
    "coverage_status",
    "confidence_score",
]

PART9_SCHEMA = {
    "context_observations": [
        "dataset", "observation_id", "kind", "source", "domain", "metric", "value",
        "unit", "lat", "lon", "location_id", "location_name", "observed_at",
        "ingested_at", "title", "summary", "raw_json", "synthetic",
    ],
    "context_alerts": [
        "dataset", "alert_id", "timestamp", "lat", "lon", "trigger_sources_json",
        "domains_json", "suppressed_by_json", "coverage_status", "confidence_score",
        "notice_status", "disconfirmation_check_json", "summary", "status",
        "anchor_observation_id", "created_at", "synthetic",
    ],
}
