"""Region packs: static shapes, feed bindings, alert policy, and tier policy.

Stage 1 of the multi-region plan. This module only defines and validates
region data. It makes no network calls and does not change connectors, the
guard, scoring, or the UI.

The five hot-zone packs plus the US calibration pack and global watch view are
static reference definitions. Geometry is not telemetry. Existing code keeps
the Hormuz pack through the legacy PIR-01 compatibility alias in config.py.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

PRIMARY_REGION_ID = "hormuz"
GLOBAL_WATCH_REGION_ID = "global_watch"

DEFAULT_LOOKBACK_HOURS = 24
DEFAULT_WINDOW_HOURS = 6
DEFAULT_RADIUS_KM = 50.0

DEFAULT_CATEGORY_WEIGHTS: dict[str, int] = {
    "thermal": 24,
    "seismic": 22,
    "outage": 20,
    "news": 16,
    "maritime": 18,
    "air": 14,
    "other": 10,
}
DEFAULT_TECTONIC_SEISMIC_WEIGHT = 8

REGION_KINDS = frozenset({"hot_zone", "calibration", "global_watch"})

KNOWN_FEEDS = frozenset(
    {
        "firms_viirs",
        "usgs_quake",
        "emsc_quake",
        "gdelt_doc",
        "google_news_rss",
        "ioda",
        "swpc_kp",
        "swpc_dst",
        "baro_pressure",
        "opensky",
        "adsb_fi",
        "nexrad_level2",
        "nws_alerts",
        "faa_tfr",
        "nga_msi",
        "nws_marine",
        "open_meteo_air",
        "airnow",
        "open_meteo_lightning",
        "celestrak",
    }
)

US_ONLY_FEEDS = frozenset(
    {"nexrad_level2", "nws_alerts", "nws_marine", "faa_tfr", "airnow"}
)

DEFAULT_ALERT_POLICY: dict[str, Any] = {
    "alignment_radius_km": 50.0,
    "alignment_window_minutes": 60,
    "min_baseline_days": 14,
    "rolling_baseline_days": 30,
    "sigma_threshold": 2.5,
    "min_independent_domains": 2,
    "min_corroborating_sources": 2,
    "lightning_radius_km": 50.0,
    "lightning_window_minutes": 30,
    "notice_window_minutes": 60,
}

DEFAULT_TIER_POLICY: dict[str, Any] = {
    "auto_tiered": True,
    "watchlist_tier": 0,
    "max_tier": 2,
    "min_dwell_days": 7,
    "quiet_timer_days": {"2_to_1": 7, "1_to_0": 5},
    "upgrade": {
        "0_to_1": {"score": 60.0, "days": 2},
        "1_to_2": {
            "score": 70.0,
            "days": 3,
            "requires_analyst": True,
            "baseline_days": 14,
        },
        "fast_upgrade": {"score": 80.0, "min_domains": 2},
    },
    "downgrade": {
        "2_to_1": {"score": 40.0, "days": 7},
        "1_to_0": {"score": 35.0, "days": 5},
    },
    "coverage_hold": True,
    "tier2_requires_analyst": True,
}


def _tier_policy(*, auto_tiered: bool = True) -> dict[str, Any]:
    policy = deepcopy(DEFAULT_TIER_POLICY)
    policy["auto_tiered"] = auto_tiered
    return policy


def _hot_zone_feeds() -> list[str]:
    return [
        "firms_viirs",
        "usgs_quake",
        "emsc_quake",
        "gdelt_doc",
        "ioda",
        "swpc_kp",
        "swpc_dst",
        "baro_pressure",
        "open_meteo_air",
        "open_meteo_lightning",
        "adsb_fi",
        "celestrak",
        "nga_msi",
    ]


def _us_calibration_feeds() -> list[str]:
    return [
        "nexrad_level2",
        "nws_alerts",
        "nws_marine",
        "faa_tfr",
        "airnow",
        "open_meteo_air",
        "open_meteo_lightning",
        "opensky",
        "adsb_fi",
        "swpc_kp",
        "swpc_dst",
        "celestrak",
    ]


def _global_watch_feeds() -> list[str]:
    return [
        "firms_viirs",
        "usgs_quake",
        "emsc_quake",
        "gdelt_doc",
        "ioda",
        "swpc_kp",
        "swpc_dst",
        "baro_pressure",
        "open_meteo_air",
        "open_meteo_lightning",
        "opensky",
        "adsb_fi",
        "celestrak",
        "nga_msi",
    ]


REGIONS: list[dict[str, Any]] = [
    {
        "id": "hormuz",
        "pir_id": "PIR-01",
        "name": "Hormuz maritime disruption",
        "kind": "hot_zone",
        "enabled": True,
        "priority": 10,
        "initial_tier": 2,
        "cost_usd": 0,
        "waveform_free": True,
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
        "center": {"lat": 26.0, "lon": 56.5},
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
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": True,
        "seismic_weight": 8,
        "weak_categories": ["seismic"],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": (
            "the AOI sits in the Zagros–Makran fold belt, where shallow earthquakes "
            "are common and count only as weak corroboration."
        ),
        "places": [
            {"name": "Bandar Abbas", "lat": 27.183, "lon": 56.267},
            {"name": "Qeshm", "lat": 26.850, "lon": 55.950},
            {"name": "Khasab", "lat": 26.180, "lon": 56.250},
            {"name": "Fujairah", "lat": 25.120, "lon": 56.340},
            {"name": "Ras Al Khaimah", "lat": 25.790, "lon": 55.940},
            {"name": "Jask", "lat": 25.640, "lon": 57.770},
        ],
        "monitored_points": [
            {"name": "Strait of Hormuz center", "lat": 26.0, "lon": 56.5},
            {"name": "Bandar Abbas", "lat": 27.183, "lon": 56.267},
            {"name": "Ras Tanura", "lat": 26.64, "lon": 50.16},
        ],
        "gdelt_terms": [
            "Strait of Hormuz",
            "Bandar Abbas",
            "Gulf of Oman",
            "tanker",
            "vessel",
            "shipping",
            "drone",
            "missile",
            "seizure",
            "blockade",
            "insurer",
        ],
        "ioda_countries": ["IRN", "ARE", "OMN"],
        "feed_bindings": _hot_zone_feeds() + ["opensky"],
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(),
        "local_gaps": [
            "No NEXRAD or NWS coverage in the AOI.",
            "NGA MSI returns HTTP 503; no global maritime-warning feed is live.",
            "No free live ship tracking or global radar coverage.",
        ],
    },
    {
        "id": "red_sea_bab_el_mandeb",
        "pir_id": None,
        "name": "Red Sea / Bab el-Mandeb maritime disruption",
        "kind": "hot_zone",
        "enabled": True,
        "priority": 20,
        "initial_tier": 0,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            "Is a disruptive maritime security event developing in the Red Sea or "
            "Bab el-Mandeb corridor within the last 24 hours?"
        ),
        "intent": (
            "Score public signals into a lead for analyst review. This is a "
            "collection cue, not an attribution or targeting system."
        ),
        "aoi_name": "Red Sea / Bab el-Mandeb corridor",
        "bbox": {"west": 31.5, "south": 11.0, "east": 45.5, "north": 31.5},
        "center": {"lat": 21.25, "lon": 38.5},
        "polygon": [
            [31.3, 32.3],
            [30.0, 32.5],
            [27.5, 34.5],
            [24.0, 36.5],
            [20.0, 38.5],
            [16.0, 41.5],
            [12.5, 43.5],
            [11.8, 44.5],
            [12.5, 45.5],
            [15.0, 45.0],
            [18.0, 42.5],
            [22.0, 39.0],
            [26.0, 36.0],
            [29.0, 34.0],
            [31.3, 32.3],
        ],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": True,
        "seismic_weight": 8,
        "weak_categories": ["seismic"],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": (
            "Red Sea and Afar rifting make shallow earthquakes common; they "
            "count only as weak corroboration."
        ),
        "places": [
            {"name": "Suez", "lat": 29.95, "lon": 32.55},
            {"name": "Hurghada", "lat": 27.25, "lon": 33.85},
            {"name": "Port Sudan", "lat": 19.62, "lon": 37.22},
            {"name": "Jeddah", "lat": 21.5, "lon": 39.17},
            {"name": "Yanbu", "lat": 24.08, "lon": 38.06},
            {"name": "Djibouti", "lat": 11.6, "lon": 43.15},
            {"name": "Aden", "lat": 12.8, "lon": 45.0},
            {"name": "Hodeidah", "lat": 14.8, "lon": 42.95},
            {"name": "Bab el-Mandeb", "lat": 12.6, "lon": 43.4},
        ],
        "monitored_points": [
            {"name": "Suez", "lat": 29.95, "lon": 32.55},
            {"name": "Jeddah", "lat": 21.5, "lon": 39.17},
            {"name": "Bab el-Mandeb", "lat": 12.6, "lon": 43.4},
            {"name": "Aden", "lat": 12.8, "lon": 45.0},
        ],
        "gdelt_terms": [
            "Red Sea",
            "Bab el-Mandeb",
            "Suez",
            "Houthi",
            "shipping",
            "tanker",
            "naval",
            "seizure",
        ],
        "ioda_countries": ["YEM", "SAU", "EGY"],
        "feed_bindings": _hot_zone_feeds(),
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(),
        "local_gaps": [
            "No free keyless local radar, NWS, FAA, or AirNow feed.",
            "Relies on shared global watch feeds only.",
            "NGA MSI returns HTTP 503.",
        ],
    },
    {
        "id": "black_sea",
        "pir_id": None,
        "name": "Ukraine and Russia war zone",
        "kind": "hot_zone",
        "enabled": True,
        "priority": 25,
        "initial_tier": 0,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            "Is a disruptive military or maritime event developing in Ukraine, "
            "western Russia, or the Black Sea within the last 24 hours?"
        ),
        "intent": (
            "Score public signals into a lead for analyst review. This is a "
            "collection cue, not an attribution or targeting system."
        ),
        "aoi_name": "Ukraine, western Russia and Black Sea",
        "bbox": {"west": 22.0, "south": 41.0, "east": 42.5, "north": 60.5},
        "center": {"lat": 49.0, "lon": 34.5},
        "polygon": [
            [41.0, 27.0],
            [41.0, 42.5],
            [46.0, 42.5],
            [48.0, 41.0],
            [52.0, 42.5],
            [58.0, 42.5],
            [60.5, 40.0],
            [60.5, 28.0],
            [57.0, 22.0],
            [50.0, 22.0],
            [48.5, 23.0],
            [46.5, 29.0],
            [44.0, 27.5],
            [42.0, 27.0],
            [41.0, 27.0],
        ],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": False,
        "seismic_weight": 12,
        "weak_categories": ["seismic"],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": (
            "Seismicity is moderate near the Caucasus and Crimea; shallow "
            "earthquakes count only as weak corroboration."
        ),
        "places": [
            {"name": "Kyiv", "lat": 50.45, "lon": 30.52},
            {"name": "Odesa", "lat": 46.48, "lon": 30.72},
            {"name": "Kharkiv", "lat": 49.99, "lon": 36.23},
            {"name": "Dnipro", "lat": 48.46, "lon": 35.04},
            {"name": "Lviv", "lat": 49.84, "lon": 24.03},
            {"name": "Donetsk", "lat": 48.0, "lon": 37.8},
            {"name": "Sevastopol", "lat": 44.62, "lon": 33.52},
            {"name": "Novorossiysk", "lat": 44.72, "lon": 37.77},
            {"name": "Rostov-on-Don", "lat": 47.24, "lon": 39.71},
            {"name": "Moscow", "lat": 55.76, "lon": 37.62},
            {"name": "Saint Petersburg", "lat": 59.94, "lon": 30.3},
            {"name": "Istanbul/Bosphorus", "lat": 41.1, "lon": 29.05},
        ],
        "monitored_points": [
            {"name": "Kyiv", "lat": 50.45, "lon": 30.52},
            {"name": "Odesa", "lat": 46.48, "lon": 30.72},
            {"name": "Kharkiv", "lat": 49.99, "lon": 36.23},
            {"name": "Dnipro", "lat": 48.46, "lon": 35.04},
            {"name": "Lviv", "lat": 49.84, "lon": 24.03},
            {"name": "Sevastopol", "lat": 44.62, "lon": 33.52},
            {"name": "Rostov-on-Don", "lat": 47.24, "lon": 39.71},
            {"name": "Moscow", "lat": 55.76, "lon": 37.62},
            {"name": "Saint Petersburg", "lat": 59.94, "lon": 30.3},
        ],
        "gdelt_terms": [
            "Ukraine",
            "Russia",
            "Kyiv",
            "Kharkiv",
            "Odesa",
            "Black Sea",
            "drone",
            "missile",
            "strike",
            "air defense",
        ],
        "ioda_countries": ["UKR", "RUS"],
        "feed_bindings": _hot_zone_feeds() + ["google_news_rss", "opensky"],
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(),
        "local_gaps": [
            "No free keyless local radar, NWS, FAA, or AirNow feed.",
            "GDELT rate-limits cloud egress, so war news uses keyless Google News RSS.",
            "NGA MSI returns HTTP 503.",
        ],
    },
    {
        "id": "taiwan_strait",
        "pir_id": None,
        "name": "Taiwan Strait maritime disruption",
        "kind": "hot_zone",
        "enabled": True,
        "priority": 40,
        "initial_tier": 0,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            "Is a disruptive event or blockade developing in the Taiwan Strait "
            "within the last 24 hours?"
        ),
        "intent": (
            "Score public signals into a lead for analyst review. This is a "
            "collection cue, not an attribution or targeting system."
        ),
        "aoi_name": "Taiwan Strait corridor",
        "bbox": {"west": 117.0, "south": 21.0, "east": 123.5, "north": 27.5},
        "center": {"lat": 24.25, "lon": 120.25},
        "polygon": [
            [27.5, 120.5],
            [27.5, 122.5],
            [26.0, 123.5],
            [22.0, 121.5],
            [21.0, 120.0],
            [21.5, 118.0],
            [24.0, 117.0],
            [26.0, 118.5],
            [27.5, 120.5],
        ],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": True,
        "seismic_weight": 8,
        "weak_categories": ["seismic"],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": (
            "Taiwan sits on an active plate boundary, where shallow earthquakes "
            "are common and count only as weak corroboration."
        ),
        "places": [
            {"name": "Kaohsiung", "lat": 22.62, "lon": 120.28},
            {"name": "Taichung", "lat": 24.15, "lon": 120.67},
            {"name": "Keelung/Taipei", "lat": 25.13, "lon": 121.74},
            {"name": "Penghu", "lat": 23.57, "lon": 119.58},
            {"name": "Kinmen", "lat": 24.43, "lon": 118.32},
            {"name": "Xiamen", "lat": 24.48, "lon": 118.08},
            {"name": "Fuzhou", "lat": 26.07, "lon": 119.30},
        ],
        "monitored_points": [
            {"name": "Kaohsiung", "lat": 22.62, "lon": 120.28},
            {"name": "Taichung", "lat": 24.15, "lon": 120.67},
            {"name": "Keelung/Taipei", "lat": 25.13, "lon": 121.74},
            {"name": "Kinmen", "lat": 24.43, "lon": 118.32},
        ],
        "gdelt_terms": [
            "Taiwan Strait",
            "Taiwan",
            "PLA",
            "Kinmen",
            "blockade",
            "exercise",
            "shipping",
        ],
        "ioda_countries": ["TWN", "CHN"],
        "feed_bindings": _hot_zone_feeds(),
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(),
        "local_gaps": [
            "No free keyless local radar, NWS, FAA, or AirNow feed.",
            "Relies on shared global watch feeds only.",
            "NGA MSI returns HTTP 503.",
        ],
    },
    {
        "id": "korean_peninsula",
        "pir_id": None,
        "name": "Korean Peninsula coastal tension",
        "kind": "hot_zone",
        "enabled": True,
        "priority": 50,
        "initial_tier": 0,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            "Is a disruptive coastal or maritime security event developing around "
            "the Korean Peninsula within the last 24 hours?"
        ),
        "intent": (
            "Score public signals into a lead for analyst review. This is a "
            "collection cue, not an attribution or targeting system."
        ),
        "aoi_name": "Korean Peninsula coastal corridor",
        "bbox": {"west": 123.5, "south": 33.0, "east": 132.0, "north": 43.0},
        "center": {"lat": 38.0, "lon": 127.75},
        "polygon": [
            [43.0, 129.0],
            [42.0, 132.0],
            [38.0, 131.5],
            [34.0, 129.5],
            [33.0, 126.5],
            [34.5, 124.0],
            [38.0, 123.5],
            [41.0, 124.5],
            [43.0, 129.0],
        ],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": False,
        "seismic_weight": 12,
        "weak_categories": ["seismic"],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": (
            "Seismicity is lower than Hormuz or Taiwan but can occur; shallow "
            "earthquakes count only as weak corroboration."
        ),
        "places": [
            {"name": "Busan", "lat": 35.18, "lon": 129.08},
            {"name": "Incheon", "lat": 37.45, "lon": 126.59},
            {"name": "Nampo", "lat": 38.73, "lon": 125.41},
            {"name": "Wonsan", "lat": 39.15, "lon": 127.44},
            {"name": "Jeju", "lat": 33.51, "lon": 126.53},
            {"name": "Seoul", "lat": 37.57, "lon": 126.98},
        ],
        "monitored_points": [
            {"name": "Busan", "lat": 35.18, "lon": 129.08},
            {"name": "Incheon", "lat": 37.45, "lon": 126.59},
            {"name": "Nampo", "lat": 38.73, "lon": 125.41},
            {"name": "Wonsan", "lat": 39.15, "lon": 127.44},
            {"name": "Jeju", "lat": 33.51, "lon": 126.53},
        ],
        "gdelt_terms": [
            "Korean Peninsula",
            "North Korea",
            "Yellow Sea",
            "East Sea",
            "DMZ",
            "missile",
            "naval",
            "shipping",
        ],
        "ioda_countries": ["PRK", "KOR"],
        "feed_bindings": _hot_zone_feeds(),
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(),
        "local_gaps": [
            "No free keyless local radar, NWS, FAA, or AirNow feed.",
            "Relies on shared global watch feeds only.",
            "NGA MSI returns HTTP 503.",
        ],
    },
    {
        "id": "us_calibration",
        "pir_id": None,
        "name": "US calibration stations",
        "kind": "calibration",
        "enabled": True,
        "priority": 5,
        "initial_tier": 2,
        "cost_usd": 0,
        "waveform_free": True,
        "question": (
            "Are radar, weather, air, flight, and notice signals consistent near "
            "the four US calibration stations?"
        ),
        "intent": (
            "Keep the existing CONUS radar and weather calibration sites active "
            "for Part 7/8/9 checks. Not auto-tiered."
        ),
        "aoi_name": "CONUS calibration stations",
        "bbox": {"west": -123.0, "south": 24.0, "east": -75.0, "north": 42.0},
        "center": {"lat": 33.0, "lon": -99.0},
        "polygon": [
            [24.0, -123.0],
            [42.0, -123.0],
            [42.0, -75.0],
            [24.0, -75.0],
            [24.0, -123.0],
        ],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": False,
        "seismic_weight": 22,
        "weak_categories": [],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": "US calibration pack keeps the current Part 7/8/9 rules.",
        "places": [
            {
                "name": "Vandenberg SFB / Western Range",
                "lat": 34.83855,
                "lon": -120.39792,
            },
            {
                "name": "Hampton Roads / Norfolk",
                "lat": 36.98405,
                "lon": -77.00736,
            },
            {
                "name": "South Florida / Homestead",
                "lat": 25.61108,
                "lon": -80.41267,
            },
            {
                "name": "Nellis AFB / Nevada range",
                "lat": 35.7013,
                "lon": -115.2352,
            },
        ],
        "monitored_points": [
            {
                "name": "KVBX Vandenberg SFB / Western Range",
                "lat": 34.83855,
                "lon": -120.39792,
            },
            {
                "name": "KAKQ Hampton Roads / Norfolk",
                "lat": 36.98405,
                "lon": -77.00736,
            },
            {
                "name": "KAMX South Florida / Homestead",
                "lat": 25.61108,
                "lon": -80.41267,
            },
            {
                "name": "KESX Nellis AFB / Nevada range",
                "lat": 35.7013,
                "lon": -115.2352,
            },
        ],
        "gdelt_terms": [],
        "ioda_countries": [],
        "feed_bindings": _us_calibration_feeds(),
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(auto_tiered=False),
        "local_gaps": [
            "US-only radar, NWS, FAA, and AirNow feeds; no coverage outside CONUS.",
        ],
    },
    {
        "id": "global_watch",
        "pir_id": None,
        "name": "Global watch",
        "kind": "global_watch",
        "enabled": True,
        "priority": 0,
        "initial_tier": None,
        "cost_usd": 0,
        "waveform_free": True,
        "question": "Which global watch signals fall outside the enabled hot-zone packs?",
        "intent": (
            "Share one fetch per global source across packs and show unmatched "
            "global context without automatic promotion."
        ),
        "aoi_name": "Global watch",
        "bbox": None,
        "center": None,
        "polygon": [],
        "lookback_hours": DEFAULT_LOOKBACK_HOURS,
        "window_hours": DEFAULT_WINDOW_HOURS,
        "radius_km": DEFAULT_RADIUS_KM,
        "tectonic_zone": False,
        "seismic_weight": 22,
        "weak_categories": [],
        "category_weights": deepcopy(DEFAULT_CATEGORY_WEIGHTS),
        "seismic_caveat": "Global watch is a shared view, not a geographic pack.",
        "places": [],
        "monitored_points": [],
        "gdelt_terms": [],
        "ioda_countries": [],
        "feed_bindings": _global_watch_feeds(),
        "alert_policy": deepcopy(DEFAULT_ALERT_POLICY),
        "tier_policy": _tier_policy(auto_tiered=False),
        "local_gaps": [
            "Global watch does not promote alerts outside enabled packs.",
        ],
    },
]

REGION_BY_ID: dict[str, dict[str, Any]] = {str(region["id"]): region for region in REGIONS}


def get_region(region_id: str) -> dict[str, Any]:
    """Return a deep copy of one region pack."""
    if region_id not in REGION_BY_ID:
        raise KeyError(f"Unknown region: {region_id!r}")
    return deepcopy(REGION_BY_ID[region_id])


def region_as_legacy_pir(region: dict[str, Any]) -> dict[str, Any]:
    """Return a region copy with the legacy PIR-01 id field."""
    pir = deepcopy(region)
    pir["id"] = str(region.get("pir_id") or region["id"])
    return pir


def point_in_bbox(lat: float, lon: float, bbox: dict[str, Any]) -> bool:
    return (
        float(bbox["south"]) <= float(lat) <= float(bbox["north"])
        and float(bbox["west"]) <= float(lon) <= float(bbox["east"])
    )


def point_in_polygon(lat: float, lon: float, polygon: list[Any]) -> bool:
    """Ray-casting point-in-polygon test for [lat, lon] vertices."""
    if len(polygon) < 3:
        return False
    inside = False
    j = len(polygon) - 1
    for i in range(len(polygon)):
        yi, xi = float(polygon[i][0]), float(polygon[i][1])
        yj, xj = float(polygon[j][0]), float(polygon[j][1])
        crosses = ((yi > lat) != (yj > lat)) and (
            lon < (xj - xi) * (lat - yi) / ((yj - yi) or 1e-12) + xi
        )
        if crosses:
            inside = not inside
        j = i
    return inside


def region_id_for_point(lat: float | None, lon: float | None) -> str | None:
    """Match a point to a non-global region pack by polygon, then bbox."""
    if lat is None or lon is None:
        return None
    try:
        y, x = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (-90.0 <= y <= 90.0 and -180.0 <= x <= 180.0):
        return None
    geometric = [
        region
        for region in REGIONS
        if region.get("enabled", True)
        and region.get("kind") != "global_watch"
        and region.get("polygon")
    ]
    for region in geometric:
        if point_in_polygon(y, x, region["polygon"]):
            return str(region["id"])
    for region in geometric:
        bbox = region.get("bbox")
        if isinstance(bbox, dict) and point_in_bbox(y, x, bbox):
            return str(region["id"])
    return None


def bbox_contains_polygon(bbox: dict[str, Any], polygon: list[Any]) -> bool:
    return all(
        point_in_bbox(float(point[0]), float(point[1]), bbox)
        for point in polygon
    )


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _valid_lat_lon(lat: Any, lon: Any) -> bool:
    return (
        _is_number(lat)
        and _is_number(lon)
        and -90.0 <= float(lat) <= 90.0
        and -180.0 <= float(lon) <= 180.0
    )


def validate_region_errors(region: dict[str, Any]) -> list[str]:
    """Return a list of validation errors. An empty list means valid."""
    errors: list[str] = []
    if not isinstance(region, dict):
        return ["region must be a dict"]

    region_id = region.get("id")
    if not isinstance(region_id, str) or not region_id.strip():
        errors.append("id must be a non-empty string")
    kind = region.get("kind")
    if kind not in REGION_KINDS:
        errors.append(f"kind must be one of {sorted(REGION_KINDS)}")
    if not isinstance(region.get("enabled"), bool):
        errors.append("enabled must be a bool")
    if region.get("cost_usd") != 0:
        errors.append("cost_usd must be 0")
    if region.get("waveform_free") is not True:
        errors.append("waveform_free must be true")
    for field in ("name", "question", "intent", "aoi_name"):
        value = region.get(field)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{field} must be a non-empty string")
    if not isinstance(region.get("seismic_caveat"), str):
        errors.append("seismic_caveat must be a string")
    if not isinstance(region.get("local_gaps"), list) or not all(
        isinstance(item, str) for item in region.get("local_gaps") or []
    ):
        errors.append("local_gaps must be a list of strings")

    for field in ("lookback_hours", "window_hours", "radius_km"):
        value = region.get(field)
        if not _is_number(value) or float(value) <= 0:
            errors.append(f"{field} must be a positive number")

    weights = region.get("category_weights")
    if not isinstance(weights, dict):
        errors.append("category_weights must be a dict")
    else:
        if set(weights) != set(DEFAULT_CATEGORY_WEIGHTS):
            errors.append("category_weights keys do not match default categories")
        for category, weight in weights.items():
            if not _is_number(weight) or float(weight) < 0:
                errors.append(f"category_weights[{category}] must be a non-negative number")
    seismic_weight = region.get("seismic_weight")
    if not _is_number(seismic_weight) or not 0 <= float(seismic_weight) <= 100:
        errors.append("seismic_weight must be between 0 and 100")
    weak = region.get("weak_categories")
    if not isinstance(weak, list) or any(
        category not in DEFAULT_CATEGORY_WEIGHTS for category in weak or []
    ):
        errors.append("weak_categories must contain known category names")

    feed_bindings = region.get("feed_bindings")
    if not isinstance(feed_bindings, list) or not feed_bindings:
        errors.append("feed_bindings must be a non-empty list")
    else:
        if len(set(feed_bindings)) != len(feed_bindings):
            errors.append("feed_bindings must not contain duplicates")
        unknown = sorted(set(feed_bindings) - KNOWN_FEEDS)
        if unknown:
            errors.append(f"unknown feed_bindings: {', '.join(unknown)}")

    gdelt_terms = region.get("gdelt_terms")
    if not isinstance(gdelt_terms, list) or not all(
        isinstance(term, str) and term.strip() for term in gdelt_terms or []
    ):
        errors.append("gdelt_terms must be a list of non-empty strings")
    ioda_countries = region.get("ioda_countries")
    if not isinstance(ioda_countries, list) or not all(
        isinstance(code, str) and len(code) == 3 and code.isupper()
        for code in ioda_countries or []
    ):
        errors.append("ioda_countries must be a list of 3-letter uppercase codes")

    places = region.get("places")
    if not isinstance(places, list):
        errors.append("places must be a list")
        places = []
    elif kind != "global_watch" and not places:
        errors.append("places must not be empty")
    for place in places:
        if not isinstance(place, dict):
            errors.append("each place must be a dict")
            continue
        if not isinstance(place.get("name"), str) or not place["name"].strip():
            errors.append("each place needs a name")
        if not _valid_lat_lon(place.get("lat"), place.get("lon")):
            errors.append("each place needs valid lat/lon")

    monitored = region.get("monitored_points")
    if not isinstance(monitored, list):
        errors.append("monitored_points must be a list")
        monitored = []
    elif kind != "global_watch" and not monitored:
        errors.append("monitored_points must not be empty")
    for point in monitored:
        if not isinstance(point, dict):
            errors.append("each monitored point must be a dict")
            continue
        if not isinstance(point.get("name"), str) or not point["name"].strip():
            errors.append("each monitored point needs a name")
        if not _valid_lat_lon(point.get("lat"), point.get("lon")):
            errors.append("each monitored point needs valid lat/lon")

    if kind == "hot_zone":
        if not gdelt_terms:
            errors.append("hot_zone gdelt_terms must not be empty")
        if not ioda_countries:
            errors.append("hot_zone ioda_countries must not be empty")

    if region.get("tectonic_zone") not in {True, False}:
        errors.append("tectonic_zone must be a bool")

    bbox = region.get("bbox")
    polygon = region.get("polygon")
    center = region.get("center")

    if kind == "global_watch":
        if bbox is not None:
            errors.append("global_watch bbox must be None")
        if polygon not in ([], None):
            errors.append("global_watch polygon must be empty")
        if center is not None:
            errors.append("global_watch center must be None")
    else:
        if not isinstance(bbox, dict):
            errors.append("bbox must be a dict")
        else:
            keys = ("west", "south", "east", "north")
            if any(key not in bbox for key in keys):
                errors.append("bbox must have west, south, east, and north")
            elif not all(_is_number(bbox[key]) for key in keys):
                errors.append("bbox values must be numbers")
            else:
                west, south, east, north = (
                    float(bbox["west"]),
                    float(bbox["south"]),
                    float(bbox["east"]),
                    float(bbox["north"]),
                )
                if not (-180 <= west < east <= 180):
                    errors.append("bbox west/east range is invalid")
                if not (-90 <= south < north <= 90):
                    errors.append("bbox south/north range is invalid")
                if not errors:
                    if not isinstance(polygon, list) or len(polygon) < 4:
                        errors.append("polygon must have at least 4 points")
                    else:
                        for point in polygon:
                            if (
                                not isinstance(point, (list, tuple))
                                or len(point) != 2
                                or not _valid_lat_lon(point[0], point[1])
                            ):
                                errors.append("polygon point must be a valid [lat, lon]")
                                break
                        else:
                            if list(polygon[0]) != list(polygon[-1]):
                                errors.append("polygon ring must be closed")
                            if not bbox_contains_polygon(bbox, polygon):
                                errors.append("bbox must contain the polygon")
                    if not isinstance(center, dict) or not _valid_lat_lon(
                        center.get("lat"), center.get("lon")
                    ):
                        errors.append("center must be a valid lat/lon dict")
                    elif not point_in_bbox(
                        float(center["lat"]), float(center["lon"]), bbox
                    ):
                        errors.append("bbox must contain the center")

    tier_policy = region.get("tier_policy")
    if not isinstance(tier_policy, dict):
        errors.append("tier_policy must be a dict")
    else:
        if not isinstance(tier_policy.get("auto_tiered"), bool):
            errors.append("tier_policy.auto_tiered must be a bool")
        for field in ("watchlist_tier", "max_tier", "min_dwell_days"):
            if not _is_number(tier_policy.get(field)):
                errors.append(f"tier_policy.{field} must be a number")
        if not isinstance(tier_policy.get("quiet_timer_days"), dict):
            errors.append("tier_policy.quiet_timer_days must be a dict")
        else:
            for key in ("2_to_1", "1_to_0"):
                value = tier_policy["quiet_timer_days"].get(key)
                if not _is_number(value) or float(value) <= 0:
                    errors.append(f"tier_policy.quiet_timer_days.{key} must be positive")
        upgrade = tier_policy.get("upgrade")
        if not isinstance(upgrade, dict):
            errors.append("tier_policy.upgrade must be a dict")
        else:
            for key in ("0_to_1", "1_to_2", "fast_upgrade"):
                if not isinstance(upgrade.get(key), dict):
                    errors.append(f"tier_policy.upgrade.{key} must be a dict")
            for key in ("0_to_1", "1_to_2"):
                entry = upgrade.get(key) or {}
                if not _is_number(entry.get("score")) or not _is_number(entry.get("days")):
                    errors.append(f"tier_policy.upgrade.{key} needs score and days")
            tier2 = upgrade.get("1_to_2") or {}
            if tier2.get("requires_analyst") is not True:
                errors.append("tier_policy.upgrade.1_to_2 must require an analyst")
            if not _is_number(tier2.get("baseline_days")):
                errors.append("tier_policy.upgrade.1_to_2 needs baseline_days")
            fast = upgrade.get("fast_upgrade") or {}
            if not _is_number(fast.get("score")) or not _is_number(fast.get("min_domains")):
                errors.append("tier_policy.upgrade.fast_upgrade needs score and min_domains")
        downgrade = tier_policy.get("downgrade")
        if not isinstance(downgrade, dict):
            errors.append("tier_policy.downgrade must be a dict")
        else:
            for key in ("2_to_1", "1_to_0"):
                entry = downgrade.get(key) or {}
                if not _is_number(entry.get("score")) or not _is_number(entry.get("days")):
                    errors.append(f"tier_policy.downgrade.{key} needs score and days")
        for field in ("coverage_hold", "tier2_requires_analyst"):
            if not isinstance(tier_policy.get(field), bool):
                errors.append(f"tier_policy.{field} must be a bool")
        initial_tier = region.get("initial_tier")
        if tier_policy.get("auto_tiered") is True:
            if initial_tier not in {0, 1, 2}:
                errors.append("auto-tiered pack needs initial_tier 0, 1, or 2")
        elif initial_tier not in {None, 0, 1, 2}:
            errors.append("initial_tier must be None, 0, 1, or 2")
    if kind == "global_watch" and region.get("initial_tier") is not None:
        errors.append("global_watch initial_tier must be None")

    alert_policy = region.get("alert_policy")
    if not isinstance(alert_policy, dict):
        errors.append("alert_policy must be a dict")
    else:
        for field in (
            "alignment_radius_km",
            "alignment_window_minutes",
            "min_baseline_days",
            "rolling_baseline_days",
            "sigma_threshold",
            "min_independent_domains",
            "min_corroborating_sources",
            "lightning_radius_km",
            "lightning_window_minutes",
            "notice_window_minutes",
        ):
            value = alert_policy.get(field)
            if not _is_number(value) or float(value) <= 0:
                errors.append(f"alert_policy.{field} must be positive")

    return errors


def validate_region(region: dict[str, Any]) -> None:
    errors = validate_region_errors(region)
    if errors:
        label = region.get("id") if isinstance(region, dict) else "unknown"
        raise ValueError(f"invalid region {label!r}: {'; '.join(errors)}")


for _region in REGIONS:
    validate_region(_region)
