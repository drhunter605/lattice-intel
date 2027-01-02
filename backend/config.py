"""Runtime configuration and the single PIR definition for the prototype."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from .regions import (
    DEFAULT_CATEGORY_WEIGHTS,
    DEFAULT_TECTONIC_SEISMIC_WEIGHT,
    PRIMARY_REGION_ID,
    get_region,
    region_as_legacy_pir,
)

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
# Region packs. PIR-01 stays the default Hormuz compatibility alias.
# ---------------------------------------------------------------------------
PIR = region_as_legacy_pir(get_region(PRIMARY_REGION_ID))

# Weighted ingredients for the transparent 0-100 corroboration score.
SCORE_WEIGHTS = dict(DEFAULT_CATEGORY_WEIGHTS)
TECTONIC_SEISMIC_WEIGHT = DEFAULT_TECTONIC_SEISMIC_WEIGHT
CONVERGENCE_BONUS = 14
TIGHT_25KM_BONUS = 6
TIGHT_50KM_BONUS = 3
RECENT_1H_BONUS = 8
RECENT_3H_BONUS = 5
RECENT_6H_BONUS = 2

# ---------------------------------------------------------------------------
# Part 2: multi-INT tradecraft constants
# ---------------------------------------------------------------------------
KP_STORM_THRESHOLD = 5.0
KP_STALE_SECONDS = 3600
ACH_REQUIRED_GROUPS = 2

ADMIRALTY_SOURCE = {
    "A": "Completely reliable",
    "B": "Usually reliable",
    "C": "Fairly reliable",
    "D": "Not usually reliable",
    "E": "Unreliable",
    "F": "Cannot be judged",
}
ADMIRALTY_CRED = {
    1: "Confirmed by other sources",
    2: "Probably true",
    3: "Possibly true",
    4: "Doubtful",
    5: "Improbable",
    6: "Cannot be judged",
}
ENTITY_TYPES = ["Person", "Company", "Vessel", "Satellite", "Facility", "Wallet", "Domain"]
LINK_RELATIONS = ["OWNS", "OPERATES", "TRANSFERRED_TO", "SANCTIONED_BY", "CONJUNCTION_WITH", "RESOLVES_TO"]
ACH_STATES = ["consistent", "inconsistent", "n/a"]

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
        "feed": "VIIRS 375 m NRT area CSV, or keyless NOAA-20 + NOAA-21 VIIRS and MODIS global 24h CSVs",
        "category": "thermal",
        "role": "Thermal anomaly proxy",
        "status": "wired",
        "auth": "FIRMS_MAP_KEY (free, optional); keyless global 24h CSV fallback (NOAA-20, NOAA-21, MODIS)",
        "cadence": "Poll 30 min; keyless fallback uses a 6-hour client cache (~6.5 MB per VIIRS file, ~0.6 MB MODIS)",
        "license": "NASA open data",
        "url": "https://firms.modaps.eosdis.nasa.gov/",
        "note": (
            "Hotspots from NOAA-20 VIIRS, NOAA-21 VIIRS, and MODIS are merged and "
            "clustered within 20 km and 2 h. Low-confidence detections under 5 MW are "
            "dropped from the global view. Global clusters are kept at 2+ hotspots or "
            "FRP >= 8 MW (low-confidence-only clusters need 15+ MW), ranked by size, "
            "and capped at 200. Automatic regions use clusters of 8+ hotspots or "
            "FRP >= 30 MW. A thermal hit is never classified as a strike; it can be "
            "fire, flare, or industry."
        ),
    },
    {
        "id": "usgs_quake",
        "name": "USGS Earthquake Catalog",
        "feed": "ComCat GeoJSON (global M2.5+ query)",
        "category": "seismic",
        "role": "Global seismic event summary",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "Public domain (USGS)",
        "url": "https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php",
        "note": (
            "Global M2.5+ events feed automatic regions. In static tectonic AOIs, "
            "seismicity is common and stays weak corroboration. Earthquakes have "
            "natural and industrial causes."
        ),
    },
    {
        "id": "emsc_quake",
        "name": "EMSC Seismic Portal",
        "feed": "FDSN event query (global GeoJSON)",
        "category": "seismic",
        "role": "Global seismic event summary cross-check",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "EMSC public seismic data; cite EMSC",
        "url": "https://www.seismicportal.eu/",
        "note": (
            "Global M2.5+ event summaries feed automatic regions. Magnitude, "
            "depth and location only; no waveform or station data is requested."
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
        "cadence": "Poll 30 min",
        "license": "Open; attribution required",
        "url": "https://api.gdeltproject.org/api/v2/doc/doc",
        "note": (
            "Many articles from one wire feed count as one source for tiering. "
            "Open articles do not prove that an event occurred. GDELT rate-limits "
            "cloud egress; the Ukraine/Russia area uses keyless Google News RSS."
        ),
    },
    {
        "id": "google_news_rss",
        "name": "Google News RSS (Ukraine/Russia war)",
        "feed": "Google News RSS search results for the Ukraine/Russia war query",
        "category": "news",
        "role": "War news and narrative coverage for the Ukraine/Russia area",
        "status": "wired",
        "auth": "None (public RSS)",
        "cadence": "Poll 30 min",
        "license": "Public RSS feeds; links to publishers",
        "url": "https://news.google.com/",
        "note": (
            "Aggregated war headlines for the live Ukraine/Russia area. Headlines are "
            "leads, not confirmation; items from this one feed count once for tiering. "
            "No point geometry, so the feed is region-scoped to the black_sea pack."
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
        "cadence": "Poll 30 min",
        "license": "Open research data",
        "url": "https://ioda.inetintel.cc.gatech.edu/",
        "note": (
            "Country-level outage events have no point geometry. They are wired for "
            "Iran, UAE, Oman, Ukraine, and Russia: Iran/UAE/Oman stay AOI-scoped, and "
            "UKR/RUS are region-scoped to the black_sea (Ukraine/Russia) area. They are "
            "not plotted as point sensors."
        ),
    },
    {
        "id": "swpc_kp",
        "name": "NOAA SWPC Kp",
        "feed": "Planetary K-index (1-min JSON)",
        "category": "space",
        "role": "Space weather / GNSS filter",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NOAA open data",
        "url": "https://www.swpc.noaa.gov/products/planetary-k-index",
        "note": (
            "Global geomagnetic index. Kp >= 5 suppresses GNSS and RIPE-style "
            "outage cues before they are flagged as jamming; it is a filter, not a cue."
        ),
    },
    {
        "id": "nexrad_level2",
        "name": "NEXRAD Level II (AWS Open Data)",
        "feed": "Archive bucket unidata-nexrad-level2",
        "category": "other",
        "role": "Dual-pol radar particulate proxy",
        "status": "wired",
        "auth": "None (unsigned S3 request, --no-sign-request equivalent)",
        "cadence": "Poll 30 min",
        "license": "NOAA open data via AWS Open Data",
        "url": "https://registry.opendata.aws/noaa-nexrad/",
        "note": (
            "Part 8 radar proxy. Only REF and RHO summaries from the first bzip2 "
            "blocks are parsed. The deprecated noaa-nexrad-level2 bucket is not used."
        ),
    },
    {
        "id": "nws_alerts",
        "name": "NWS Context API",
        "feed": "Active alerts by point (api.weather.gov)",
        "category": "other",
        "role": "Precipitation and storm weather filter",
        "status": "wired",
        "auth": "None; custom User-Agent required",
        "cadence": "Poll 30 min",
        "license": "NOAA public data",
        "url": "https://www.weather.gov/documentation/services-web-api",
        "note": (
            "Part 8 weather gate. Active precipitation or storm alerts suppress radar "
            "candidates; missing or stale context also suppresses them."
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
            "Optional second outage feed. Not wired in v0.2; IODA covers the "
            "outage category for now. Add a token-backed connector next."
        ),
    },
    {
        "id": "adsb_lol",
        "name": "adsb.lol",
        "feed": "Community ADS-B point API + daily GitHub archives",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "reference",
        "auth": "Keyless 500/day, 1,000/day with free key, 7,200/day with feeder",
        "cadence": "Seconds; daily archives; 2026 quota tiers apply",
        "license": "ODbL 1.0 + daily GitHub archives",
        "url": "https://adsb.lol/",
        "note": (
            "2026 override replaces ADS-B Exchange. Reference row for the daily "
            "GitHub archives and quotas; the live point API is wired separately "
            "as adsb_lol_live for seven fixed zones (Hormuz AOI, four radar "
            "stations, Ukraine, and Black Sea). Part 4 remains reference."
        ),
    },
    {
        "id": "opensky",
        "name": "OpenSky Network",
        "feed": "Community ADS-B / Mode S states",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "wired",
        "auth": "Anonymous, free registered account, or feeder; non-commercial",
        "cadence": "30 min via fetch_with_guard; 400 anon / 4,000 registered / 8,000 feeder credits/day",
        "license": "Non-commercial; verify OpenSky terms",
        "url": "https://opensky-network.org/",
        "note": (
            "2026 ADS-B override. Live Part 7/8 flight connector over the PIR AOI, "
            "radar station boxes, and one Ukraine/Black Sea box; only possible "
            "military/government or emergency-squawk contacts in the air become events. "
            "Aircraft on the ground are ignored unless they declare an emergency. "
            "Part 4 platform slot remains reference."
        ),
    },
    {
        "id": "adsb_fi",
        "name": "adsb.fi",
        "feed": "Community ADS-B API",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "wired",
        "auth": "Keyless; 1 request/sec; personal non-commercial use",
        "cadence": "30 min via fetch_with_guard; 1 request/sec limit",
        "license": "Personal, non-commercial; verify terms",
        "url": "https://adsb.fi/",
        "note": (
            "2026 ADS-B override. Live Part 7/8 flight connector around the PIR AOI "
            "(180 NM radius), radar stations (100 NM radius), and Ukraine/Black Sea "
            "zones (Odesa 250 NM and Black Sea 180 NM); only contacts in the air with "
            "the military/government database flag, military-style callsigns, or "
            "emergency squawks/states become events. Personal non-commercial use "
            "only. Part 4 platform slot remains reference."
        ),
    },
    {
        "id": "avioadsb",
        "name": "AvioADSB",
        "feed": "ADS-B plus ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "reference",
        "auth": "Anonymous 100/day; contributor 10,000/month",
        "cadence": "100/day anonymous; 10k/month contributor",
        "license": "AvioADSB terms; verify",
        "url": "https://avioadsb.com/",
        "note": (
            "2026 ADS-B override. Adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks. "
            "Part 4 stub slot; no datalink text is collected."
        ),
    },
    {
        "id": "baro_pressure",
        "name": "Open-Meteo surface pressure (Part 7)",
        "feed": "15-minute model surface pressure at Hormuz and Ukraine/Russia stations",
        "category": "other",
        "role": "Barometric pressure proxy for acoustic/blast fusion",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "Free non-commercial API; attribution required",
        "url": "https://open-meteo.com/en/docs",
        "note": (
            "Gridded model output, not a local barometer. Logged to proxy_observations "
            "for Part 7 rolling-baseline pressure checks at Hormuz stations and Kyiv, "
            "Odesa, Kharkiv, Dnipro, Lviv, Sevastopol, Rostov-on-Don, Moscow, and "
            "Saint Petersburg; a weather front suppresses the cue."
        ),
    },
    {
        "id": "swpc_dst",
        "name": "NOAA SWPC / Kyoto Dst",
        "feed": "Kyoto Dst geomagnetic index",
        "category": "space",
        "role": "Space-weather filter",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min under the shared swpc_kp policy",
        "license": "NOAA open data / WDC Kyoto",
        "url": "https://www.swpc.noaa.gov/products/planetary-k-index",
        "note": (
            "Global storm context only. A storm suppresses RF/GNSS/outage candidates; "
            "Dst is not an event cue."
        ),
    },
    {
        "id": "gdacs_rss",
        "name": "GDACS RSS",
        "feed": "Global disaster alert RSS (24 h)",
        "category": "other",
        "role": "Natural-hazard context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "Public domain (GDACS / European Commission)",
        "url": "https://www.gdacs.org/",
        "note": (
            "Stores global natural-hazard points as context only. They label nearby "
            "automatic regions and are never classified as strikes or conflict events."
        ),
    },
    {
        "id": "nasa_eonet",
        "name": "NASA EONET v3",
        "feed": "Natural events API (open events, 7-day query)",
        "category": "other",
        "role": "Natural-hazard context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NASA open data",
        "url": "https://eonet.gsfc.nasa.gov/",
        "note": (
            "Stores recent point-geometry natural events as context only; context labels "
            "do not turn thermal or seismic clusters into strike attributions."
        ),
    },
    {
        "id": "adsb_lol_live",
        "name": "adsb.lol (live point API)",
        "feed": "Community ADS-B point API (100 nm zones)",
        "category": "air",
        "role": "Air order-of-battle proxy",
        "status": "wired",
        "auth": "Keyless; 500 requests/day, 1,000/day with free key",
        "cadence": "Poll 30 min via fetch_with_guard; 7 fixed zones",
        "license": "ODbL 1.0; attribution to adsb.lol required",
        "url": "https://adsb.lol/",
        "note": (
            "Third live ADS-B feed alongside OpenSky and adsb.fi, reusing the same "
            "military/emergency filter. The daily archive row remains reference only."
        ),
    },
    {
        "id": "ofac_sdn",
        "name": "OFAC SDN List",
        "feed": "SDN CSV bulk export",
        "category": "context",
        "role": "Sanctions watchlist for name screening",
        "status": "wired",
        "auth": "None",
        "cadence": "Daily bulk sync through the Part 6 guard",
        "license": "US government public domain",
        "url": "https://sanctionslistservice.ofac.treas.gov/",
        "note": (
            "Loaded into the live watchlist for name screening. A name match is a "
            "screening lead, not identity proof or a finding; no automatic attribution."
        ),
    },
    {
        "id": "portwatch",
        "name": "IMF PortWatch",
        "feed": "Daily chokepoints ArcGIS count + embedded static coordinates",
        "category": "maritime",
        "role": "Maritime context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; 6 h guard cache for daily counts",
        "license": "IMF PortWatch public data (cite IMF)",
        "url": "https://portwatch.imf.org/",
        "note": (
            "Stores the latest daily chokepoint transit counts (date-only UTC) as global "
            "maritime context points with a 7-day context window. Chokepoint coordinates "
            "are a static reference from the public PortWatch table. Context only; a transit "
            "count is never an incident or strike attribution."
        ),
    },
    {
        "id": "reliefweb",
        "name": "ReliefWeb",
        "feed": "Humanitarian reports API v2",
        "category": "news",
        "role": "Humanitarian news context (country-level)",
        "status": "wired",
        "auth": "RELIEFWEB_APPNAME (free, pre-approved appname required)",
        "cadence": "Poll 30 min when configured; skipped with a gap when unset",
        "license": "ReliefWeb terms (UN OCHA); cite ReliefWeb",
        "url": "https://reliefweb.int/updates",
        "note": (
            "API v2 requires an approved appname. Reports have country tags, not site "
            "coordinates, so they stay country-level AOI context with no point geometry. "
            "Context only."
        ),
    },
    {
        "id": "noaa_ndbc",
        "name": "NOAA NDBC",
        "feed": "Latest marine observations (selected stations)",
        "category": "maritime",
        "role": "Marine context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NOAA public data",
        "url": "https://www.ndbc.noaa.gov/",
        "note": (
            "Fixed station subset near monitored coastlines and automatic-region seas. "
            "Buoy readings are context only, not hazards or strike attribution."
        ),
    },
    {
        "id": "noaa_coops",
        "name": "NOAA CO-OPS Tides and Currents",
        "feed": "Latest water level (three fixed tide gauges)",
        "category": "maritime",
        "role": "Marine context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NOAA public data",
        "url": "https://tidesandcurrents.noaa.gov/",
        "note": (
            "Water level in meters at MLLW for three fixed tide gauges. Context only; "
            "a tide reading is not flooding or strike attribution."
        ),
    },
    {
        "id": "faa_nas",
        "name": "FAA NAS Airport Status",
        "feed": "Airport status information XML",
        "category": "air",
        "role": "Air context for automatic regions",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "US government public data",
        "url": "https://nasstatus.faa.gov/",
        "note": (
            "Active ground delays, airport closure/restriction notices, and arrival/departure "
            "delays at mapped airports; expired notices are dropped. Airport coordinates are a "
            "static reference; context only."
        ),
    },
    {
        "id": "faa_tfr",
        "name": "FAA Temporary Flight Restrictions",
        "feed": "TFR GeoServer WFS (active TFR polygons)",
        "category": "notice",
        "role": "Leading-indicator airspace notice",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; notice cache 6 h",
        "license": "US government public data",
        "url": "https://tfr.faa.gov/tfr3/?page=list",
        "note": (
            "Part 9 notice feed. Parses TFR, GPS-testing, rocket-launch, naval "
            "live-fire, security, and hazard keywords. Tags matching anomalies "
            "scheduled/warned and suppresses them while the notice is active."
        ),
    },
    {
        "id": "nga_msi",
        "name": "NGA Maritime Safety Information",
        "feed": "Broadcast warnings API",
        "category": "notice",
        "role": "Leading-indicator maritime warning",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; notice cache 6 h",
        "license": "US government public data",
        "url": "https://msi.nga.mil/",
        "note": (
            "Part 9 connector is wired, but msi.nga.mil returned HTTP 503 during "
            "build. Errors are logged and retried at the guarded cadence. A keyless "
            "US NWS marine alert proxy covers US coastal waters only."
        ),
    },
    {
        "id": "nws_marine",
        "name": "US NWS marine alerts",
        "feed": "Active alerts by offshore point (api.weather.gov)",
        "category": "notice",
        "role": "US coastal marine warning proxy for the NGA MSI gap",
        "status": "wired",
        "auth": "None; custom User-Agent required",
        "cadence": "Poll 30 min through the shared nws_api guard policy; 1,800 s TTL",
        "license": "NOAA public data",
        "url": "https://www.weather.gov/documentation/services-web-api",
        "note": (
            "Part 9 keyless proxy for part of the missing NGA MSI notice gap. Polls "
            "three offshore proxy points near KVBX, KAKQ, and KAMX for active NWS "
            "marine alerts. US coastal waters only; no AOI coverage; no naval "
            "live-fire, missile, GPS, or global maritime warning data. Zone-level "
            "alerts often have no polygon and use the proxy point."
        ),
    },
    {
        "id": "open_meteo_air",
        "name": "Open-Meteo Air Quality",
        "feed": "Air-quality API (PM2.5, NO2, SO2, PM10, CO)",
        "category": "air_quality",
        "role": "Industrial / chemical trace-gas proxy",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "Free non-commercial API; attribution required",
        "url": "https://open-meteo.com/en/docs/air-quality-api",
        "note": (
            "Part 9 air-quality proxy at the PIR AOI ports, four radar stations, and "
            "Ukraine/Russia points (Kyiv, Odesa, Kharkiv, Dnipro, Lviv, Sevastopol, "
            "Rostov-on-Don, Moscow, Saint Petersburg). Model/station-assimilated "
            "values, not a local sensor."
        ),
    },
    {
        "id": "airnow",
        "name": "EPA AirNow hourly files",
        "feed": "HourlyData .dat on files.airnowtech.org",
        "category": "air_quality",
        "role": "Ground-sensor air-quality proxy",
        "status": "wired",
        "auth": "None (public hourly files)",
        "cadence": "Poll 30 min; latest complete UTC hour, 2-hour lag",
        "license": "US EPA public data",
        "url": "https://www.airnow.gov/",
        "note": (
            "Part 9 ground-sensor feed near KVBX, KAKQ, and KESX. Uses the "
            "keyless hourly file path instead of the keyed AirNow API. No "
            "AirNow hourly rows for the AOI or KAMX."
        ),
    },
    {
        "id": "open_meteo_lightning",
        "name": "Open-Meteo Lightning Potential",
        "feed": "Hourly lightning_potential field",
        "category": "lightning",
        "role": "Lightning false-positive filter proxy",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "Free non-commercial API; attribution required",
        "url": "https://open-meteo.com/en/docs",
        "note": (
            "Part 9 lightning-activity proxy at the same monitored points, including "
            "Ukraine/Russia stations. Positive values within 50 km / 30 min suppress "
            "thermal, RF, radar, and outage alerts. Model output, not NOAA GLM flash counts."
        ),
    },
    {
        "id": "celestrak",
        "name": "CelesTrak",
        "feed": "Public GP orbital elements",
        "category": "collection",
        "role": "Satellite pass coverage context",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; GP cache 6 h",
        "license": "Public catalog; check per-series notes",
        "url": "https://celestrak.org/",
        "note": (
            "Part 9 pass-coverage feed for five public imaging, thermal, and "
            "trace-gas satellites. Approximate pass windows separate overhead "
            "coverage from no coverage; not a precision ephemeris."
        ),
    },
    {
        "id": "noaa_goes",
        "name": "NOAA GOES X-ray flux",
        "feed": "SWPC GOES primary X-ray flux JSON (6 h window)",
        "category": "space",
        "role": "Solar X-ray / RF-ionospheric context",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NOAA open data",
        "url": "https://www.swpc.noaa.gov/products/goes-x-ray-flux",
        "note": (
            "Part 9 RF/ionospheric context: latest GOES primary X-ray flux in the "
            "0.05-0.4 nm and 0.1-0.8 nm bands logged to context_observations. "
            "X-ray flares can disturb HF radio; a flux reading is not jamming, an "
            "outage cause, or an attack. Raw GOES GLM/ABI NetCDF granules stay stubs."
        ),
    },
    {
        "id": "norfolk_cad",
        "name": "City of Norfolk Fire-Rescue calls",
        "feed": "Socrata dataset u9wr-q74w (daily calls by station)",
        "category": "other",
        "role": "US municipal dispatch context (KAKQ area)",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; latest daily row",
        "license": "City of Norfolk Open Data (public); verify terms",
        "url": "https://data.norfolk.gov/d/u9wr-q74w",
        "note": (
            "Daily aggregate Fire-Rescue calls by station for Norfolk, VA, placed at "
            "the KAKQ monitored point (labelled proxy point, not an incident location). "
            "Context only; never adds to alert scores."
        ),
    },
    {
        "id": "noaa_drap",
        "name": "NOAA SWPC D-RAP HF absorption",
        "feed": "Global D-Region Absorption Prediction (tabular text product)",
        "category": "space",
        "role": "Modeled HF radio absorption context",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min",
        "license": "NOAA open data",
        "url": "https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap",
        "note": (
            "Part 9 RF/ionospheric context: highest HF frequency affected by 1 dB "
            "absorption in the grid cell near the Strait of Hormuz (MHz), logged to "
            "context_observations with X-ray and proton messages. A model prediction "
            "from GOES X-ray and proton flux; not jamming or an outage cause."
        ),
    },
    {
        "id": "ooni",
        "name": "OONI Explorer web-connectivity measurements",
        "feed": "OONI aggregation API (web_connectivity daily counts)",
        "category": "outage",
        "role": "Internet accessibility / censorship context",
        "status": "wired",
        "auth": "None",
        "cadence": "Poll 30 min; latest complete UTC day",
        "license": "OONI public data (check OONI data policy); cite OONI",
        "url": "https://explorer.ooni.org/",
        "note": (
            "Part 9 connectivity context for Iran, the UAE, and Oman: blocking ratio "
            "(anomaly + confirmed over total web_connectivity measurements) for the latest "
            "complete UTC day. Volunteer probes on a test list; high values can be "
            "censorship, filtering, or network failure. Not a national outage; adds no "
            "alert score."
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

# How each source's data is produced, so a model output or a report derived from
# AIS is never counted as a second independent observation.
SOURCE_ROLE_OPTIONS = (
    "direct_observation",
    "derived_measurement",
    "model_prediction",
    "official_report",
    "context_only",
)
SOURCE_ROLES = {
    "firms_viirs": "direct_observation",
    "usgs_quake": "direct_observation",
    "emsc_quake": "direct_observation",
    "gdelt_doc": "context_only",
    "google_news_rss": "context_only",
    "ioda": "derived_measurement",
    "swpc_kp": "direct_observation",
    "nexrad_level2": "direct_observation",
    "nws_alerts": "official_report",
    "cloudflare_radar": "derived_measurement",
    "adsb_lol": "direct_observation",
    "opensky": "direct_observation",
    "adsb_fi": "direct_observation",
    "avioadsb": "direct_observation",
    "baro_pressure": "model_prediction",
    "swpc_dst": "derived_measurement",
    "gdacs_rss": "official_report",
    "nasa_eonet": "official_report",
    "adsb_lol_live": "direct_observation",
    "ofac_sdn": "official_report",
    "portwatch": "derived_measurement",
    "reliefweb": "official_report",
    "noaa_ndbc": "direct_observation",
    "noaa_coops": "direct_observation",
    "faa_nas": "official_report",
    "faa_tfr": "official_report",
    "nga_msi": "official_report",
    "nws_marine": "official_report",
    "open_meteo_air": "model_prediction",
    "airnow": "direct_observation",
    "open_meteo_lightning": "model_prediction",
    "celestrak": "derived_measurement",
    "noaa_goes": "direct_observation",
    "norfolk_cad": "official_report",
    "noaa_drap": "model_prediction",
    "ooni": "direct_observation",
    "copernicus": "direct_observation",
    "acled_ucdp": "official_report",
}
for _item in SOURCE_CATALOG:
    _item["source_role"] = SOURCE_ROLES.get(_item["id"], "context_only")

SOURCE_BY_ID = {item["id"]: item for item in SOURCE_CATALOG}

# Global context feeds shown in the live view and brief. These rows never add
# to Part 1 alert scores. Global FIRMS clusters are included so fires outside
# the static packs show on the map and in the brief; automatic regions still
# come from the Part 1 dynamic-region rules.
LIVE_CONTEXT_SOURCES = (
    "firms_viirs", "portwatch", "reliefweb", "noaa_ndbc", "noaa_coops",
    "faa_nas", "norfolk_cad",
)

# Part 2 multi-INT register. Wired here means it runs in the live loop; every
# other row is an integration target and is never presented as live coverage.
MULTI_INT_SOURCES = [
    {"id": "swpc_kp", "module": "Space", "name": "NOAA SWPC Kp", "status": "wired", "access": "Keyless JSON, 1-min", "license": "NOAA open data", "note": "Global Kp. Values >= 5 suppress GNSS/RIPE outage cues instead of confirming jamming."},
    {"id": "celestrak", "module": "Space", "name": "CelesTrak GP / TLE / SATCAT", "status": "wired", "access": "Keyless GP JSON for five satellites with a 6-hour cache", "license": "Public catalog; check series notes", "note": "Part 9 pass-coverage context for five imaging, thermal, and trace-gas satellites."},
    {"id": "satnogs_ncei", "module": "Space", "name": "SatNOGS DB + NCEI archive", "status": "reference", "access": "SatNOGS API token; NCEI archive", "license": "Open / check per dataset", "note": "RF observations and space-weather history are not polled in v0.2."},
    {"id": "gfw", "module": "Maritime", "name": "Global Fishing Watch", "status": "reference", "access": "Free non-commercial API key; cite GFW", "license": "Non-commercial, attribution", "note": "Identity, encounters, loitering, port visits, SAR detections, and offshore infrastructure. Drives the shadow-fleet trigger when keyed."},
    {"id": "equasis", "module": "Maritime", "name": "Equasis registry", "status": "reference", "access": "Free account; manual or export", "license": "Equasis terms; cite", "note": "Vessel and inspection records. Used to resolve IMO to registered owner in the synthetic demo case."},
    {"id": "ais_opensource", "module": "Maritime", "name": "Open Waters / AISHub / Digitraffic / Kystverket", "status": "reference", "access": "WebSocket or receiver exchange; regional feeds", "license": "Per provider; AISHub is give-to-get", "note": "aisstream.io is excluded: shutdown 2026-12-31 UTC and no new keys. No AIS socket is open in v0.2."},
    {"id": "gebco_telegeography", "module": "Maritime", "name": "GEBCO_2026 + TeleGeography Cable Map", "status": "reference", "access": "GEBCO bulk NetCDF (~7 GB); TeleGeography keyless API v3", "license": "GEBCO open; TeleGeography terms, cite", "note": "Submarine cable geometry and undersea terrain are reference data, not live telemetry."},
    {"id": "rynda_vesselfinder", "module": "Maritime", "name": "Rynda / VesselFinder fallbacks", "status": "reference", "access": "Free tier / commercial API", "license": "Per provider", "note": "Fallback identity and sanctions/PSC checks. Not wired in v0.2."},
    {"id": "copernicus_dem", "module": "Ground", "name": "Copernicus DEM GLO-30 / GLO-90", "status": "reference", "access": "Free Copernicus account", "license": "Copernicus open data", "note": "Terrain for viewshed and route scoring. Bulk rasters are not downloaded by the app."},
    {"id": "worldcover", "module": "Ground", "name": "ESA WorldCover v200 (2021)", "status": "reference", "access": "S3 --no-sign-request, 10 m", "license": "CC BY 4.0", "note": "11 land-cover classes; planned trafficability input with OSM Overpass and slope."},
    {"id": "osm_overpass", "module": "Ground", "name": "OSM Overpass API", "status": "reference", "access": "Keyless", "license": "ODbL, attribution", "note": "Roads, bridges, rail, industrial and nuclear features. Ground route trigger is defined but its inputs are not wired."},
    {"id": "umbra_vantor", "module": "Ground", "name": "Umbra Open Data + Vantor Open Data", "status": "reference", "access": "AWS open buckets; sample scenes", "license": "Umbra CC BY 4.0; Vantor CC BY-NC 4.0", "note": "Umbra SAR to 25 cm; Vantor optical disaster imagery. Analyst-pulled after a cue; Vantor is non-commercial."},
    {"id": "ripe_atlas", "module": "SIGINT / Cyber", "name": "RIPE Atlas", "status": "reference", "access": "Keyless read; avoid v1", "license": "RIPE Atlas terms", "note": "Planned ping/traceroute/DNS/TLS/NTP probes. Keyed measurement creation and v1 API are not used."},
    {"id": "abusech", "module": "SIGINT / Cyber", "name": "abuse.ch URLhaus + ThreatFox", "status": "reference", "access": "Free Auth-Key", "license": "abuse.ch terms", "note": "URLhaus v2 CSV/JSON every 5 min; poll no faster. ThreatFox API. No connector in v0.2."},
    {"id": "kiwisdr", "module": "SIGINT / Cyber", "name": "KiwiSDR", "status": "reference", "access": "Manual / permitted use only", "license": "Not open source; no scraping", "note": "HF receivers 0-30 MHz. LATTICE does not scrape or automate KiwiSDR."},
    {"id": "earthscope", "module": "MASINT", "name": "EarthScope Consortium API", "status": "reference", "access": "Free IdM + bearer token", "license": "EarthScope terms, cite", "note": "Beta OpenAPI seismic supplement to USGS. Not wired in v0.2."},
    {"id": "safecast_openaq", "module": "MASINT", "name": "Safecast + OpenAQ", "status": "reference", "access": "Safecast CSV/API; OpenAQ API (2026 provenance rules)", "license": "Safecast CC0; OpenAQ per source", "note": "Radiation and air-quality spikes for the MASINT ACH queue. Not wired in v0.2."},
    {"id": "wyvern_constellr", "module": "MASINT", "name": "Wyvern + Constellr sample data", "status": "reference", "access": "Sample scenes", "license": "Wyvern CC BY 4.0; Constellr sample terms", "note": "Hyperspectral (5.3 m, 110+ bands) and sample thermal LST. Analyst-pulled, not live."},
    {"id": "opensanctions_ofac", "module": "FININT", "name": "OpenSanctions + OFAC SDN static lists", "status": "reference", "access": "OpenSanctions bulk/MCP; OFAC SLS keyless SDN CSV/XML", "license": "OpenSanctions terms; OFAC public domain", "note": "OpenSanctions stays reference. OFAC SDN bulk CSV is wired separately as ofac_sdn in the live watchlist for name screening. Demo uses a synthetic match, not a real designation."},
    {"id": "gleif", "module": "FININT", "name": "GLEIF LEI", "status": "reference", "access": "Keyless, CORS, parent trees", "license": "CC0", "note": "Ownership and parent resolution. Planned step from IMO/owner to corporate hierarchy."},
    {"id": "us_records", "module": "FININT", "name": "SEC EDGAR / USAspending / Federal Register / Grants.gov / FiscalData / api.data.gov", "status": "reference", "access": "Keyless JSON/XBRL; free api.data.gov key for SAM.gov, Census, FRED, BLS, Congress.gov", "license": "US government public data", "note": "Ownership, filings, awards and sanctions context. Not included in v0.2."},
    {"id": "icij", "module": "FININT", "name": "ICIJ Offshore Leaks", "status": "reference", "access": "Bulk database", "license": "ODbL / CC BY-SA, cite ICIJ", "note": "810k+ offshore entities for fuzzy ownership matching. Bulk data is not bundled."},
    {"id": "gnss_h3_method", "module": "Space", "name": "GNSS jamming (gpsjam H3 method)", "status": "reference", "access": "No ADS-B connector in v0.2", "license": "Method reference only", "note": "Kp filter is implemented and tested so GNSS/RIPE cues can be suppressed during storms."},
]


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
INGEST_INTERVAL_SECONDS = max(1800, int(os.getenv("INGEST_INTERVAL_SECONDS", "1800")))
REQUEST_TIMEOUT_SECONDS = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "25"))
