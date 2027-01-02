"""Part 7: cross-domain physical proxy fusion on free public feeds.

Strictly $0 public proxy inputs. No paid APIs, no raw high-frequency waveforms,
and no restricted telecom or subsea data. Every live poll uses the Part 6
outbound guard at the 30-minute REST cadence.
"""

from __future__ import annotations

from .config import PIR

PART7_VERSION = "v0.7"
PART7_STANDARD = "Pt 7 / cross-domain physical proxy fusion"

ROLLING_BASELINE_DAYS = 30
MIN_BASELINE_DAYS = 14
SIGMA_THRESHOLD = 2.5
CORRELATION_RADIUS_KM = 50.0
CORRELATION_WINDOW_MINUTES = 60
ALERT_LOOKBACK_HOURS = 24
MIN_INDEPENDENT_DOMAINS = 2
MIN_CORROBORATING_SOURCES = 2
MAX_OBSERVATION_ROWS_RETURNED = 160

AOI_CENTER = {
    "lat": (float(PIR["bbox"]["south"]) + float(PIR["bbox"]["north"])) / 2.0,
    "lon": (float(PIR["bbox"]["west"]) + float(PIR["bbox"]["east"])) / 2.0,
}

# Two physical proxy modules and the cross-domain fusion lane.
MODULES: list[dict[str, object]] = [
    {
        "id": "rf_ionospheric",
        "number": 1,
        "name": "Ionospheric / RF Disturbance",
        "short": "GNSS scintillation proxy",
        "domains": ["rf"],
        "question": "Is there a localized RF or ionospheric anomaly without a global solar or geomagnetic storm?",
        "rule": (
            "Log local GNSS/ionospheric summary readings and global SWPC Kp/Dst context. "
            "Flag a local reading only when it exceeds the rolling 30-day baseline by more than "
            "2.5 sigma (or a static threshold before 14 days) and global Kp/Dst do not show a storm."
        ),
        "sources": ["swpc_kp", "swpc_dst", "igs_ionosphere", "demo_synthetic"],
        "output": "Potential ground RF/radar interference or jamming proxy, never attribution.",
    },
    {
        "id": "acoustic_blast",
        "number": 2,
        "name": "Acoustic / Blast Detection",
        "short": "Infrasound, seismic and barometric proxy",
        "domains": ["seismic", "pressure"],
        "question": "Is there a shallow non-tectonic tremor or a sudden pressure spike without a weather front?",
        "rule": (
            "Log USGS and EMSC seismic events and 15-minute Open-Meteo surface pressure for AOI "
            "stations. Flag shallow tremors and pressure spikes above the rolling 30-day baseline "
            "by more than 2.5 sigma (or a static threshold before 14 days); a weather front "
            "suppresses the pressure reading."
        ),
        "sources": ["usgs_quake", "emsc_quake", "open_meteo_pressure", "demo_synthetic"],
        "output": "Possible acoustic/blast proxy cue, never a confirmed explosion.",
    },
    {
        "id": "cross_domain",
        "number": 3,
        "name": "Cross-Domain Fusion & Correlation",
        "short": "50 km / 60 min alignment",
        "domains": ["air", "maritime", "thermal", "news"],
        "question": "Do at least two independent domains align within 50 km and 60 minutes?",
        "rule": (
            "Cross-reference flagged physical anomalies against live OpenSky/adsb.fi military or "
            "emergency-squawk flight contacts, Part 3 AIS gaps, NASA FIRMS thermal anomalies, "
            "and GDELT wire alerts. "
            "Single-source noise stays suppressed; promote only when 2 or more independent domains "
            "and 2 or more sources align."
        ),
        "sources": ["opensky", "adsb_fi", "part3_ais_gate", "firms_viirs", "gdelt_doc", "demo_synthetic"],
        "output": (
            "timestamp, lat/lon, proxy_sources, confidence_score, disconfirmation_check"
        ),
    },
]

DOMAINS: dict[str, dict[str, object]] = {
    "rf": {"label": "RF / ionospheric", "module": "rf_ionospheric", "physical": True},
    "seismic": {"label": "Seismic / acoustic", "module": "acoustic_blast", "physical": True},
    "pressure": {"label": "Barometric pressure", "module": "acoustic_blast", "physical": True},
    "air": {"label": "Flight diversions", "module": "cross_domain", "physical": False},
    "maritime": {"label": "Maritime AIS gaps", "module": "cross_domain", "physical": False},
    "thermal": {"label": "Thermal anomalies", "module": "cross_domain", "physical": False},
    "news": {"label": "GDELT alerts", "module": "cross_domain", "physical": False},
}
PHYSICAL_DOMAINS = ("rf", "seismic", "pressure")
CONTEXT_DOMAINS = ("air", "maritime", "thermal", "news")

# Metric metadata. Static thresholds are used until 14 distinct days of history accrue.
METRICS: dict[str, dict[str, object]] = {
    "gnss_scintillation_index": {
        "domain": "rf",
        "module": "rf_ionospheric",
        "label": "GNSS scintillation index",
        "unit": "index 0-1",
        "role": "sensor",
        "baseline_scope": "site",
        "static_threshold": ">= 0.65",
    },
    "kp_global": {
        "domain": "rf",
        "module": "rf_ionospheric",
        "label": "NOAA SWPC planetary K index",
        "unit": "Kp",
        "role": "context",
        "baseline_scope": "global",
        "static_threshold": ">= 5.0 (global storm)",
    },
    "dst_global": {
        "domain": "rf",
        "module": "rf_ionospheric",
        "label": "NOAA SWPC Kyoto Dst",
        "unit": "nT",
        "role": "context",
        "baseline_scope": "global",
        "static_threshold": "<= -50 nT (global storm)",
    },
    "earthquake_magnitude": {
        "domain": "seismic",
        "module": "acoustic_blast",
        "label": "Earthquake magnitude",
        "unit": "Mw",
        "role": "sensor",
        "baseline_scope": "aoi",
        "static_threshold": ">= 3.0 and depth <= 10 km",
    },
    "surface_pressure": {
        "domain": "pressure",
        "module": "acoustic_blast",
        "label": "Surface pressure",
        "unit": "hPa",
        "role": "sensor",
        "baseline_scope": "station",
        "static_threshold": "abs(delta) >= 3.0 hPa vs previous reading within 90 min",
    },
    "flight_diversion": {
        "domain": "air",
        "module": "cross_domain",
        "label": "Active flight diversions",
        "unit": "aircraft",
        "role": "signal",
        "baseline_scope": "aoi",
        "static_threshold": ">= 1 diversion",
    },
    "ais_gap": {
        "domain": "maritime",
        "module": "cross_domain",
        "label": "Maritime AIS gap",
        "unit": "gap",
        "role": "signal",
        "baseline_scope": "aoi",
        "static_threshold": ">= 1 AIS gap",
    },
    "thermal_anomaly": {
        "domain": "thermal",
        "module": "cross_domain",
        "label": "Thermal anomaly",
        "unit": "MW FRP",
        "role": "signal",
        "baseline_scope": "aoi",
        "static_threshold": ">= 10 MW FRP",
    },
    "gdelt_alert": {
        "domain": "news",
        "module": "cross_domain",
        "label": "GDELT wire alert",
        "unit": "alert",
        "role": "signal",
        "baseline_scope": "aoi",
        "static_threshold": ">= 1 alert",
    },
}

# Source register. Every live source is free or keyless. Stubs send no request.
PROXY_SOURCES: list[dict[str, object]] = [
    {
        "id": "swpc_kp",
        "name": "NOAA SWPC planetary K index",
        "module": "rf_ionospheric",
        "domain": "rf",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless JSON, 1-minute product; polled every 30 min through fetch_with_guard",
        "license": "NOAA open data",
        "waveform_free": True,
        "note": "Global geomagnetic context. Kp >= 5 or Dst <= -50 nT counts as a solar/geomagnetic storm and suppresses RF anomalies. Already wired by Part 1.",
    },
    {
        "id": "swpc_dst",
        "name": "NOAA SWPC Kyoto Dst",
        "module": "rf_ionospheric",
        "domain": "rf",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless JSON hourly Dst; polled every 30 min under the shared swpc_kp provider policy",
        "license": "NOAA open data",
        "waveform_free": True,
        "note": "Second global geomagnetic context input for the storm disconfirmation check.",
    },
    {
        "id": "usgs_quake",
        "name": "USGS ComCat earthquakes",
        "module": "acoustic_blast",
        "domain": "seismic",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless GeoJSON; polled every 30 min through fetch_with_guard",
        "license": "US government public data",
        "waveform_free": True,
        "note": "Event magnitudes and depths are logged to proxy_observations. No waveform data is requested.",
    },
    {
        "id": "emsc_quake",
        "name": "EMSC Seismic Portal",
        "module": "acoustic_blast",
        "domain": "seismic",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless FDSN event query JSON; polled every 30 min through fetch_with_guard",
        "license": "EMSC public seismic data; cite EMSC",
        "waveform_free": True,
        "note": "Second public seismic event API for cross-check. Event summaries only; no waveform or station data.",
    },
    {
        "id": "open_meteo_pressure",
        "name": "Open-Meteo surface pressure",
        "module": "acoustic_blast",
        "domain": "pressure",
        "status": "wired",
        "cost_usd": 0,
        "access": "Keyless 15-minute surface pressure, wind speed and precipitation for AOI stations; polled every 30 min through fetch_with_guard",
        "license": "Open-Meteo free non-commercial API; attribution required",
        "waveform_free": True,
        "note": "Keyless $0 surface pressure log used as the barometric proxy. NOAA NWS is US-only; OpenWeather's free tier needs a key, so it is not used here. Values are model output, not a local barometer.",
    },
    {
        "id": "igs_ionosphere",
        "name": "EPOS/IGS hourly ionospheric summary",
        "module": "rf_ionospheric",
        "domain": "rf",
        "status": "stub",
        "cost_usd": 0,
        "access": "Public hourly summary map slot; no stable keyless endpoint wired in v0.7",
        "license": "IGS/EPOS terms; verify before wiring",
        "waveform_free": True,
        "note": "Stub only; sends no request. The local GNSS scintillation metric is supported by the engine and demo data; live local RF coverage stays a documented gap until a free summary feed is wired.",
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
        "note": "Live flight connector. Only possible military or emergency-squawk contacts become unconfirmed air events; these are collection cues, not confirmed diversions.",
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
        "note": "Live flight connector. Flags the adsb.fi military/government database bit, military-style callsign prefixes, emergency states, and emergency squawks. Ignores aircraft on the ground unless they declare an emergency. Personal non-commercial use only.",
    },
    {
        "id": "part3_ais_gate",
        "name": "Part 3 AIS anti-spoofing gate",
        "module": "cross_domain",
        "domain": "maritime",
        "status": "reused",
        "cost_usd": 0,
        "access": "Reads existing Part 3 ais_anomalies and ais_track_points rows",
        "license": "Existing Part 3 terms and synthetic demo flags",
        "waveform_free": True,
        "note": "No new AIS poll. Live coverage is empty until a free AIS track exists; demo rows are synthetic.",
    },
    {
        "id": "firms_viirs",
        "name": "NASA FIRMS VIIRS thermal",
        "module": "cross_domain",
        "domain": "thermal",
        "status": "reused",
        "cost_usd": 0,
        "access": "Free NASA FIRMS MAP_KEY (optional); keyless NOAA-20 + NOAA-21 VIIRS and MODIS global 24h CSV fallback; already polled every 30 min through fetch_with_guard",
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
        "note": "Reuses Part 1 GDELT events. No point geometry, so a GDELT match is time-window and AOI-scoped only.",
    },
    {
        "id": "demo_synthetic",
        "name": "Synthetic demo proxy readings",
        "module": "all",
        "domain": "demo",
        "status": "demo",
        "cost_usd": 0,
        "access": "Synthetic rows generated only in Demo mode",
        "license": "Synthetic exercise data; not real reporting",
        "waveform_free": True,
        "note": "Demo fills the 30-day baseline and one aligned cross-domain cluster. Live never mixes demo rows.",
    },
]

STATIC_THRESHOLDS: dict[str, str] = {
    key: str(spec["static_threshold"]) for key, spec in METRICS.items()
}

PART7_GUARDRAILS: list[dict[str, object]] = [
    {
        "id": "free_only",
        "title": "Strictly $0 public proxy feeds",
        "rule": "No paid APIs, no raw high-frequency waveforms, and no restricted telecom or subsea data. Internal seismic/barometric values are event summaries and model pressure, not sensor waveforms.",
        "fields": ["cost_usd", "waveform_free"],
    },
    {
        "id": "guarded_cadence",
        "title": "30-minute cadence through fetch_with_guard",
        "rule": "Every live poll uses the Part 6 shared client at 1,800 seconds or greater, with TTL + ETag cache, token bucket, retries, circuit breaker, and fail-closed provider policy.",
        "fields": ["cadence", "provider"],
    },
    {
        "id": "proxy_observations",
        "title": "Rolling 30-day baseline log",
        "rule": "Every reading is logged to proxy_observations with dataset, source, metric, value, location, observed_at, role and raw JSON. Baselines use up to 30 days of prior readings.",
        "fields": ["dataset", "metric", "value", "observed_at", "role"],
    },
    {
        "id": "sigma_baseline",
        "title": "2.5 sigma trigger with a 14-day gate",
        "rule": "A metric triggers only when it deviates by more than 2.5 sigma from its rolling baseline. Until 14 distinct days of history accrue, a documented static threshold is used and the reading is marked static.",
        "fields": ["baseline_mode", "z_score", "baseline_days"],
    },
    {
        "id": "corroboration",
        "title": "Two independent domains or it stays noise",
        "rule": "Single-source anomalies are suppressed. Promote to a mobile dashboard alert only when 2 or more independent domains and 2 or more sources align within 50 km and 60 minutes.",
        "fields": ["domains", "proxy_sources", "confidence_score"],
    },
    {
        "id": "disconfirmation",
        "title": "Disconfirmation check on every candidate",
        "rule": "Check global solar/geomagnetic storms for RF, weather fronts for pressure spikes, tectonic background for shallow quakes, single-source noise, and baseline maturity. Promoted alerts carry the check result.",
        "fields": ["disconfirmation_check"],
    },
]

ALERT_OUTPUT_FIELDS = [
    "timestamp",
    "lat",
    "lon",
    "proxy_sources",
    "confidence_score",
    "disconfirmation_check",
]

PART7_SCHEMA = {
    "proxy_observations": [
        "dataset", "observation_id", "module", "domain", "source", "metric", "value",
        "unit", "lat", "lon", "observed_at", "ingested_at", "role", "is_anomaly",
        "anomaly_direction", "z_score", "baseline_mean", "baseline_std",
        "baseline_days", "baseline_mode", "static_threshold", "raw_json", "synthetic",
    ],
    "proxy_alerts": [
        "dataset", "alert_id", "timestamp", "lat", "lon", "proxy_sources_json",
        "domains_json", "confidence_score", "disconfirmation_check_json", "summary",
        "status", "anchor_observation_id", "z_score", "created_at", "synthetic",
    ],
}
