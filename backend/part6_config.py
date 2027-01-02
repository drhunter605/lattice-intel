"""Part 6: rate limiting and the 30-minute polling cadence.

Every outbound HTTP request must resolve to a provider policy below. If a
provider is missing a policy (or its rate-limit fields are invalid), the
HttpClient refuses to poll. No connector may bypass the guard.
"""

from __future__ import annotations

import os

PART6_VERSION = "v0.6"
PART6_STANDARD = "Pt 6 / rate limiting & 30-minute cadence"

MIN_POLL_INTERVAL_SECONDS = 1800
DEFAULT_POLL_INTERVAL_SECONDS = max(
    MIN_POLL_INTERVAL_SECONDS,
    int(os.getenv("INGEST_INTERVAL_SECONDS", str(MIN_POLL_INTERVAL_SECONDS))),
)
BULK_DAILY_INTERVAL_SECONDS = 24 * 3600
DEFAULT_TTL_SECONDS = MIN_POLL_INTERVAL_SECONDS
DEFAULT_RETRY_BASE_SECONDS = float(os.getenv("LATTICE_RETRY_BASE_SECONDS", "2"))
DEFAULT_MAX_RETRIES = int(os.getenv("LATTICE_MAX_RETRIES", "5"))
DEFAULT_CIRCUIT_COOLDOWN_SECONDS = int(
    os.getenv("LATTICE_CIRCUIT_COOLDOWN_SECONDS", "1800")
)

ACTIVE_REST_RULE = "active_rest_30m"
BULK_DELTA_RULE = "bulk_delta_daily"
BULK_WEEKLY_RULE = "bulk_delta_weekly"


def _policy(
    provider: str,
    name: str,
    *,
    mode: str = "rest",
    interval_seconds: int = MIN_POLL_INTERVAL_SECONDS,
    requests_per_window: int,
    window_seconds: int | None = None,
    aliases: tuple[str, ...] = (),
    note: str = "",
    rule_group: str = ACTIVE_REST_RULE,
) -> dict[str, object]:
    if mode == "bulk_delta":
        if rule_group == ACTIVE_REST_RULE:
            rule_group = BULK_DELTA_RULE
    else:
        if rule_group == BULK_DELTA_RULE:
            rule_group = ACTIVE_REST_RULE
    window = int(window_seconds or interval_seconds)
    return {
        "provider": provider,
        "name": name,
        "mode": mode,
        "rule_group": rule_group,
        "interval_seconds": int(interval_seconds),
        "cadence_seconds": int(interval_seconds),
        "bulk_or_delta": mode == "bulk_delta",
        "requests_per_window": int(requests_per_window),
        "window_seconds": window,
        "default_ttl_seconds": int(interval_seconds),
        "ttl_seconds": int(interval_seconds),
        "retry_base_seconds": DEFAULT_RETRY_BASE_SECONDS,
        "max_retries": DEFAULT_MAX_RETRIES,
        "circuit_cooldown_seconds": DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
        "aliases": list(aliases),
        "note": note,
    }


# Active REST providers. Wired connectors (firms, usgs, gdelt, ioda, swpc) are
# included so every existing live adapter is covered by the 30-minute baseline.
PROVIDERS: list[dict[str, object]] = [
    _policy(
        "firms_viirs", "NASA FIRMS", requests_per_window=10,
        aliases=("nasa_firms", "firms"),
        note="VIIRS thermal feed. Poll at most once per 30-minute provider cadence; the provider can refresh faster than the poll interval.",
    ),
    _policy(
        "usgs_quake", "USGS Earthquake Catalog", requests_per_window=20,
        aliases=("usgs",),
        note="ComCat GeoJSON. Wired connector; 30-minute baseline applies even though provider updates faster.",
    ),
    _policy(
        "gdelt_doc", "GDELT DOC 2.0", requests_per_window=30,
        aliases=("gdelt",),
        note="Article list. Retry-After and backoff are honored by the shared guard instead of a local retry loop.",
    ),
    _policy(
        "google_news_rss", "Google News RSS", requests_per_window=6,
        aliases=("google_news",),
        note="Keyless RSS search for Ukraine/Russia war news. One request per cycle; poll at the 30-minute baseline.",
    ),
    _policy(
        "ioda", "Georgia Tech IODA", requests_per_window=12,
        aliases=("georgia_tech_ioda",),
        note="Five country requests per cycle (Iran, UAE, Oman, Ukraine, Russia) plus bounded retries fit inside 12 requests per 1,800 seconds.",
    ),
    _policy(
        "swpc_kp", "NOAA SWPC Kp / Dst", requests_per_window=10,
        aliases=("swpc", "noaa_swpc", "swpc_dst"),
        note="Space-weather context. Part 7 polls both planetary K and Kyoto Dst at 30 minutes under this provider policy; provider still publishes faster.",
    ),
    _policy(
        "emsc_quake", "EMSC Seismic Portal", requests_per_window=20,
        aliases=("emsc",),
        note="Part 7 seismic event API. Public keyless FDSN query; poll at 30 minutes; event summaries only, no waveforms.",
    ),
    _policy(
        "open_meteo_pressure", "Open-Meteo surface pressure", requests_per_window=10,
        aliases=("open_meteo",),
        note="Part 7 barometric pressure proxy. Keyless 15-minute model pressure at Hormuz and Ukraine/Russia stations; poll at 30 minutes.",
    ),
    _policy(
        "courtlistener", "CourtListener v4", requests_per_window=10,
        note="Active REST rule: CourtListener v4 is set to the 30-minute cadence. Stub in v0.6; no request is sent.",
    ),
    _policy(
        "nist_nvd", "NIST NVD 2.0", requests_per_window=5,
        aliases=("nvd",),
        note="Active REST rule: NVD 2.0 is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "opensky", "OpenSky Network", requests_per_window=8,
        aliases=("opensky_network",),
        note="Active REST rule: OpenSky states polling is set to 30 minutes. Wired in v0.8 over the PIR AOI, four radar station boxes, and one Ukraine/Black Sea box (6 requests per cycle; up to 288 credits/day under the 400 anonymous limit).",
    ),
    _policy(
        "adsb_fi", "adsb.fi", requests_per_window=10,
        note="Active REST rule: adsb.fi is set to the 30-minute cadence. Wired in v0.8 for the PIR AOI, four radar station zones, and Ukraine/Black Sea zones (7 requests per cycle, 1.1 s spacing; keyless personal non-commercial use).",
    ),
    _policy(
        "adsb_lol_live", "adsb.lol live point API", requests_per_window=10,
        note="Live ADS-B point queries for the PIR AOI, four radar zones, and Ukraine/Black Sea zones (7 requests per cycle; keyless 500/day limit; ODbL 1.0 attribution).",
    ),
    _policy(
        "gdacs_rss", "GDACS RSS natural hazards", requests_per_window=6,
        aliases=("gdacs",),
        note="Keyless global natural-hazard RSS (24 h). Context only; poll at 30 minutes.",
    ),
    _policy(
        "nasa_eonet", "NASA EONET v3 natural events", requests_per_window=6,
        aliases=("eonet",),
        note="Keyless EONET v3 open-events query. Context only; poll at 30 minutes.",
    ),
    _policy(
        "portwatch", "IMF PortWatch daily chokepoints", requests_per_window=10,
        aliases=("imf_portwatch",),
        note=("Keyless ArcGIS daily chokepoint transits: max-date and daily queries per "
              "cycle with a 6-hour cache and static reference coordinates. Context only; "
              "poll at 30 minutes."),
    ),
    _policy(
        "reliefweb", "ReliefWeb API v2", requests_per_window=6,
        aliases=("reliefweb_api",),
        note=("Keyless with an approved RELIEFWEB_APPNAME; one reports request per cycle "
              "when configured. Context only; skipped with a gap when unset."),
    ),
    _policy(
        "noaa_ndbc", "NOAA NDBC latest observations", requests_per_window=6,
        aliases=("ndbc",),
        note="Keyless NDBC latest-observations snapshot; one request per cycle. Context only.",
    ),
    _policy(
        "noaa_coops", "NOAA CO-OPS Tides and Currents", requests_per_window=20,
        aliases=("coops",),
        note=("Keyless CO-OPS water-level readings for three fixed tide gauges per cycle; "
              "context only."),
    ),
    _policy(
        "faa_nas", "FAA NAS airport status", requests_per_window=6,
        aliases=("faa_nas_status",),
        note="Keyless FAA airport-status XML; one request per cycle. Context only.",
    ),
    _policy(
        "abusech_urlhaus", "abuse.ch URLhaus v2", requests_per_window=10,
        aliases=("urlhaus", "abusech"),
        note="Active REST rule: URLhaus v2 is set to 30 minutes. Prefer the bulk dump when available.",
    ),
    _policy(
        "eia_v2", "EIA API v2", requests_per_window=10,
        aliases=("eia", "eia_930"),
        note="Active REST rule: EIA API v2 (including EIA-930) is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "un_comtrade", "UN Comtrade", requests_per_window=5,
        aliases=("comtrade", "un_comtrade_api"),
        note="Active REST rule: UN Comtrade is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "climate_trace", "Climate TRACE", requests_per_window=5,
        note="Active REST rule: Climate TRACE beta API is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "pubmed", "PubMed", requests_per_window=10,
        note="Active REST rule: PubMed is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "semantic_scholar", "Semantic Scholar", requests_per_window=10,
        note="Active REST rule: Semantic Scholar is set to the 30-minute cadence. Stub in v0.6.",
    ),
    _policy(
        "nexrad_level2", "NEXRAD Level II on AWS Open Data", requests_per_window=30,
        aliases=("nexrad",),
        note="Part 8 radar proxy. Unsigned HTTPS S3 REST to the unidata-nexrad-level2 archive bucket: up to 3 hourly listings plus 1 object GET per station, 4 stations per 30-minute cycle. The deprecated noaa-nexrad-level2 bucket is not used.",
    ),
    _policy(
        "nws_api", "NWS Context API", requests_per_window=20,
        aliases=("nws", "api_weather_gov"),
        note="Part 8 weather gate and Part 9 US marine alert proxy. Keyless api.weather.gov alerts/active by point with a custom User-Agent: 4 weather-gate requests plus 3 offshore marine-proxy requests per 30-minute cycle.",
    ),
    # Bulk / delta feeds execute once daily or weekly, not on the REST loop.
    _policy(
        "adsb_lol", "adsb.lol daily bulk", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        note="Daily bulk sync from GitHub archives instead of per-entity REST loops.",
    ),
    _policy(
        "trade_gov_csl", "Trade.gov CSL", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        aliases=("trade_gov_csl_api",),
        note="Daily bulk/delta drop; CSL refreshes at 5 AM ET. Do not run a per-entity REST loop.",
    ),
    _policy(
        "uk_sanctions_list", "UK Sanctions List", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        aliases=("uksl",),
        note="Daily bulk file download; key new rows on Unique ID.",
    ),
    _policy(
        "fcc_uls", "FCC ULS", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        note="Daily bulk/delta download instead of per-entity REST loops. FCC ELS/EAS stays manual.",
    ),
    _policy(
        "ofac_sdn", "OFAC SDN", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        aliases=("ofac",),
        note="Daily bulk SDN list; prefer bulk files over per-entity REST calls.",
    ),
    _policy(
        "faa_aircraft_registry", "FAA Aircraft Registry", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        aliases=("faa_registry",),
        note="Daily bulk registry download; map N-number and Mode S hex locally.",
    ),
    _policy(
        "celestrak_catalog", "CelesTrak catalog", mode="bulk_delta",
        interval_seconds=BULK_DAILY_INTERVAL_SECONDS, requests_per_window=5,
        aliases=("celestrak",),
        note="Daily bulk TLE/GP catalog download instead of per-object REST loops.",
    ),
    _policy(
        "faa_tfr", "FAA Temporary Flight Restrictions WFS",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=8,
        note="Part 9 active TFR GeoJSON with a 6-hour client TTL cache.",
    ),
    _policy(
        "nga_msi", "NGA Maritime Safety Information",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=20,
        note="Part 9 broadcast warnings with a 6-hour client TTL cache; 20 allows a full retry loop plus the next cycle.",
    ),
    _policy(
        "open_meteo_air", "Open-Meteo Air Quality",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        note="Part 9 keyless multi-location air quality for seven monitored points.",
    ),
    _policy(
        "airnow", "EPA AirNow public hourly files",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        note="Part 9 keyless AirNow ground-sensor hourly files with a 2-hour publication lag.",
    ),
    _policy(
        "open_meteo_lightning", "Open-Meteo Lightning Potential",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        note="Part 9 keyless lightning-potential proxy for seven monitored points.",
    ),
    _policy(
        "celestrak_gp", "CelesTrak GP pass coverage",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=10,
        aliases=("celestrak_passes",),
        note="Part 9 five fixed GP objects with a 6-hour client TTL cache; not the daily bulk catalog.",
    ),
    _policy(
        "noaa_goes", "NOAA SWPC GOES X-ray flux",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        aliases=("goes", "swpc_goes"),
        note="Part 9 keyless SWPC GOES primary X-ray flux JSON (6-hour window); one request per cycle logged to context_observations as RF/ionospheric context.",
    ),
    _policy(
        "noaa_drap", "NOAA SWPC D-RAP HF absorption",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        aliases=("drap", "swpc_drap"),
        note="Part 9 keyless SWPC D-RAP tabular text product; one request per cycle logged to context_observations as RF/ionospheric context (model prediction).",
    ),
    _policy(
        "ooni", "OONI Explorer aggregation API",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=10,
        aliases=("ooni_explorer",),
        note="Part 9 keyless OONI aggregation queries for three AOI countries per cycle logged to context_observations as connectivity context.",
    ),
    _policy(
        "norfolk_socrata", "City of Norfolk Open Data (Socrata)",
        interval_seconds=MIN_POLL_INTERVAL_SECONDS, requests_per_window=6,
        aliases=("socrata_norfolk", "norfolk_cad"),
        note="Keyless Socrata daily Fire-Rescue calls-for-service counts near KAKQ; one request per cycle. Context only.",
    ),
]

PROVIDER_CONFIGS: dict[str, dict[str, object]] = {
    str(row["provider"]): row for row in PROVIDERS
}
PROVIDER_BY_ID = PROVIDER_CONFIGS
PROVIDER_ALIASES: dict[str, str] = {}
for _row in PROVIDERS:
    PROVIDER_ALIASES[str(_row["provider"])] = str(_row["provider"])
    for _alias in _row.get("aliases", []):
        PROVIDER_ALIASES[str(_alias)] = str(_row["provider"])

ACTIVE_REST_PROVIDER_IDS: list[str] = [
    str(row["provider"]) for row in PROVIDERS if row["mode"] == "rest"
]
BULK_DELTA_PROVIDER_IDS: list[str] = [
    str(row["provider"]) for row in PROVIDERS if row["mode"] == "bulk_delta"
]

# The named provider rules from Pt 6, resolved to canonical provider IDs.
REQUIRED_ACTIVE_REST_RULES = {
    "CourtListener v4": "courtlistener",
    "NIST NVD 2.0": "nist_nvd",
    "OpenSky Network": "opensky",
    "adsb.fi": "adsb_fi",
    "abuse.ch URLhaus v2": "abusech_urlhaus",
    "NASA FIRMS": "firms_viirs",
    "GDELT": "gdelt_doc",
    "EIA API v2": "eia_v2",
    "UN Comtrade": "un_comtrade",
    "Climate TRACE": "climate_trace",
    "PubMed": "pubmed",
    "Semantic Scholar": "semantic_scholar",
}
REQUIRED_BULK_DELTA_RULES = {
    "adsb.lol": "adsb_lol",
    "Trade.gov CSL": "trade_gov_csl",
    "UK Sanctions List": "uk_sanctions_list",
    "FCC ULS": "fcc_uls",
}

PART6_GUARDRAILS: list[dict[str, object]] = [
    {
        "id": "uniform_cadence",
        "title": "Uniform 30-minute cadence",
        "rule": "All active REST endpoint polling uses an interval of 1,800 seconds or greater. Never poll faster than 30 minutes unless processing a bulk or delta drop.",
        "fields": ["interval_seconds", "mode"],
    },
    {
        "id": "local_cache_etag",
        "title": "Local cache with TTL + ETag",
        "rule": "Responses are persisted in SQLite under (provider, endpoint, params_hash). Re-checks send If-None-Match and If-Modified-Since. A 304 is a zero-payload cache hit.",
        "fields": ["default_ttl_seconds", "etag", "last_modified"],
    },
    {
        "id": "token_bucket",
        "title": "Per-provider token bucket",
        "rule": "Every outbound call acquires a token from a central fixed-window bucket (requests_per_window, window_seconds). Counters persist across restarts in api_usage_log.",
        "fields": ["requests_per_window", "window_seconds"],
    },
    {
        "id": "backoff_jitter",
        "title": "Exponential backoff + jitter",
        "rule": "On HTTP 429 or 5xx, honor Retry-After; otherwise sleep base * 2^attempt + random jitter. Stop after 5 retries, then trip the circuit breaker.",
        "fields": ["retry_base_seconds", "max_retries"],
    },
    {
        "id": "circuit_breaker",
        "title": "Circuit breaker",
        "rule": "After one failed retry loop, pause that provider for the 30-minute cooldown without blocking other providers. Log status to ingest_health and api_usage_log.",
        "fields": ["circuit_cooldown_seconds"],
    },
    {
        "id": "bulk_delta_preference",
        "title": "Bulk / delta preference",
        "rule": "Use daily or weekly bulk files or delta feeds for adsb.lol, Trade.gov CSL, UK Sanctions List, FCC ULS, OFAC, FAA Registry, and CelesTrak instead of per-entity REST loops.",
        "fields": ["bulk_or_delta"],
    },
    {
        "id": "fail_closed",
        "title": "Fail closed",
        "rule": "If a provider has no valid rate-limit entry, fetch_with_guard refuses to poll before any network call. No raw requests.get or fetch call is allowed in connector files.",
        "fields": ["provider_config_required"],
    },
]

API_USAGE_COLUMNS = [
    "provider", "window_start", "req_count", "last_429_at", "circuit_open_until",
]

PART6_SCHEMA = {
    "api_usage_log": API_USAGE_COLUMNS,
    "ingest_health": [
        "provider", "status", "last_status_code", "last_error", "last_attempt_at",
        "last_network_at", "last_success_at", "last_429_at", "circuit_open_until",
        "consecutive_failures", "retries", "cache_hit", "updated_at",
    ],
    "http_guard_cache": [
        "provider", "endpoint", "params_hash", "status_code", "content_type",
        "etag", "last_modified", "body", "fetched_at", "checked_at", "expires_at",
    ],
    "http_guard_state": [
        "provider", "endpoint", "params_hash", "last_attempt_at",
        "last_status_code", "last_error", "updated_at",
    ],
}


def resolve_provider(provider: str | None) -> str | None:
    if not provider:
        return None
    return PROVIDER_ALIASES.get(str(provider).strip().lower())


def get_provider_policy(provider: str | None) -> dict[str, object] | None:
    canonical = resolve_provider(provider)
    if canonical is None:
        return None
    return PROVIDER_CONFIGS.get(canonical)


def validate_policy(policy: dict[str, object] | None) -> tuple[bool, str]:
    """Return (ok, detail). A policy without a usable rate-limit entry fails closed."""
    if not policy:
        return False, "Provider has no rate-limit configuration entry."
    try:
        requests_per_window = int(policy.get("requests_per_window", 0))
        window_seconds = int(policy.get("window_seconds", 0))
        interval_seconds = int(policy.get("interval_seconds", 0))
    except (TypeError, ValueError):
        return False, "Rate-limit fields must be integers."
    if requests_per_window <= 0:
        return False, "requests_per_window must be greater than 0."
    if window_seconds <= 0:
        return False, "window_seconds must be greater than 0."
    minimum = 1 if policy.get("bulk_or_delta") else MIN_POLL_INTERVAL_SECONDS
    if interval_seconds < minimum:
        return False, f"interval_seconds must be at least {minimum}."
    return True, "Rate-limit entry is valid."
