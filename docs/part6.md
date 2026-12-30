# Part 6: Rate limiting and the 30-minute cadence

This page covers the **Part 6** build (v0.6), extended by Parts 7 and 8. Part 6 adds one shared outbound HTTP guard, a 30-minute polling baseline for active REST APIs, a daily bulk/delta lane, persistent cache and token-bucket state, bounded retries, and a circuit breaker. Part 7 adds three guarded free connectors (`emsc_quake`, `open_meteo_pressure`, `swpc_dst`) and two REST policies. Part 8 adds two guarded connectors (`nexrad_level2`, `nws_alerts`) and two REST policies (`nexrad_level2`, `nws_api`), so the registry now has **26 provider policies** (19 REST, 7 bulk/delta).

## What changed

- Active REST polling now runs at **1,800 seconds (30 minutes) or greater**. The scheduler defaults to 1,800 seconds and floors lower intervals to 1,800.
- Every existing connector (`firms_viirs`, `usgs_quake`, `gdelt_doc`, `ioda`, `swpc_kp`) calls `client.fetch_with_guard(provider, url, params, ttl_s)`.
- Connector files contain **no raw `client.get`, `requests.get`, `httpx.get`, or `httpx.Client` calls**.
- One new SQLite table, `api_usage_log`, has the required columns: `provider`, `window_start`, `req_count`, `last_429_at`, `circuit_open_until`.
- `ingest_health` records provider status, failures, retries, cache-hit flag, last network time, and circuit cooldown.
- Cache responses and attempt state are persisted in `http_guard_cache` and `http_guard_state`.
- A missing or invalid rate-limit configuration **fails closed** before any network call.

## Core outbound guards

| Guard | Behaviour |
|---|---|
| Uniform 30-minute cadence | Provider policy sets `interval_seconds` / `cadence_seconds` to 1,800 for REST. The guard tracks the last network attempt per `(provider, endpoint, params_hash)` and refuses an earlier poll. The scheduler floor is also 1,800. |
| Local caching (TTL + ETag) | Responses are stored in `http_guard_cache` keyed by `(provider, endpoint, params_hash)`. Within TTL the guard returns the cached body without a network call. After TTL, re-checks send `If-None-Match` and `If-Modified-Since` when stored. HTTP 304 returns the stored body with `not_modified: true`, `cache_hit: true`, and zero new response payload. |
| Per-provider token bucket | Before every network attempt, including retries, the guard consumes one token from a fixed-window bucket (`requests_per_window`, `window_seconds`). The counter lives in `api_usage_log` and survives process restarts. If the bucket is empty, the call is refused with HTTP 429 and error `token_bucket_exhausted` before network I/O. |
| Exponential backoff + jitter | On HTTP 429 or 5xx (and transport failures), the guard honors `Retry-After` seconds or HTTP-date when present. Otherwise it sleeps `base * 2^attempt + random_jitter`, with up to **5 retries** (6 total attempts). `base` defaults to 2 seconds. |
| Circuit breaker | After one failed retry loop, the guard opens that provider's circuit for **1,800 seconds** by default (`circuit_open_until` in `api_usage_log` and `ingest_health`). Later calls return HTTP 503 with error `circuit_open` and no network call. Other providers continue normally. A success after cooldown clears the circuit. |
| Bulk / delta preference | Bulk/delta providers use a daily interval of 86,400 seconds and are not scheduled on the 30-minute REST loop. Prefer daily/weekly bulk files for adsb.lol, Trade.gov CSL, UK Sanctions List, FCC ULS, OFAC SDN, FAA Aircraft Registry, and CelesTrak. |
| Fail closed | The guard resolves the provider to a policy and validates `requests_per_window > 0`, `window_seconds > 0`, and `interval_seconds >= 1800` for REST. If the policy is missing or invalid, it raises `RateLimitConfigError` and sends no request. |

### HTTP 304 handling

The guard sends conditional headers from the stored cache entry. A 304 response:

- updates cache expiry and check time;
- keeps the stored body and content type;
- returns `status_code = 304`, `cache_hit = true`, `not_modified = true`;
- exposes the cached body through `.text`, `.content`, and `.json()`;
- counts as a successful network check in `ingest_health` and consumes one token.

## Provider rules

### Active REST polling: 30-minute baseline

All active REST providers in the Part 6 list use `interval_seconds = 1800`:

| Provider rule | Canonical ID | Policy status |
|---|---|---|
| CourtListener v4 | `courtlistener` | Policy row; stub adapter |
| NIST NVD 2.0 | `nist_nvd` | Policy row; stub adapter |
| OpenSky Network | `opensky` | Wired in Part 7/8 flight connector (5 zones per cycle; 8 requests / 1,800 s) |
| adsb.fi | `adsb_fi` | Wired in Part 7/8 flight connector (5 zones per cycle; 10 requests / 1,800 s) |
| abuse.ch URLhaus v2 | `abusech_urlhaus` | Policy row; stub adapter; prefer bulk dump when available |
| NASA FIRMS | `firms_viirs` | **Wired**; guarded |
| GDELT | `gdelt_doc` | **Wired**; guarded |
| EIA API v2 | `eia_v2` | Policy row; stub adapter |
| UN Comtrade | `un_comtrade` | Policy row; stub adapter |
| Climate TRACE | `climate_trace` | Policy row; stub adapter |
| PubMed | `pubmed` | Policy row; stub adapter |
| Semantic Scholar | `semantic_scholar` | Policy row; stub adapter |
| EMSC Seismic Portal | `emsc_quake` | **Wired** by Part 7; guarded; event summaries only, no waveforms |
| Open-Meteo surface pressure | `open_meteo_pressure` | **Wired** by Part 7; guarded; keyless model pressure |

Existing wired REST connectors also run at 1,800 seconds: USGS (`usgs_quake`), IODA (`ioda`), and NOAA SWPC Kp/Dst (`swpc_kp`). `swpc_dst` aliases the `swpc_kp` policy and does not add a separate row, so both Kp and Dst are polled at 1,800 seconds under that policy. Part 8 adds `nexrad_level2` (30 requests per 1,800 s) and `nws_api` (20 requests per 1,800 s). Part 9 adds `faa_tfr` (8), `nga_msi` (20), `open_meteo_air` (6), `airnow` (6), `open_meteo_lightning` (6), and `celestrak_gp` (10 requests per 1,800 s; 6-hour client TTL cache). The Part 9 `nws_marine` proxy reuses the `nws_api` policy (3 offshore proxy requests per 30-minute cycle); it adds no policy row. That makes **25 REST policy rows** in total.

### Bulk / delta feeds: once daily

| Provider rule | Canonical ID | Interval |
|---|---|---|
| adsb.lol daily bulk | `adsb_lol` | 86,400 s |
| Trade.gov CSL | `trade_gov_csl` | 86,400 s |
| UK Sanctions List | `uk_sanctions_list` | 86,400 s |
| FCC ULS | `fcc_uls` | 86,400 s |
| OFAC SDN | `ofac_sdn` | 86,400 s |
| FAA Aircraft Registry | `faa_aircraft_registry` | 86,400 s |
| CelesTrak catalog | `celestrak_catalog` | 86,400 s |

That makes 7 bulk/delta policy rows and **32 provider policies** in total. Every policy has a valid token bucket: 5 to 30 requests per 1,800 seconds for REST, and 5 requests per 86,400 seconds for bulk/delta.

## Required code structure

| Piece | Location |
|---|---|
| Shared HTTP guard | `backend/http_guard.py`: `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` and module-level `fetch_with_guard(...)`. |
| Provider policies and constants | `backend/part6_config.py`: `PROVIDERS`, `PROVIDER_CONFIGS`, `PROVIDER_ALIASES`, required rule maps, guardrail descriptions, schema map. |
| Part 6 payload | `backend/part6.py`: `get_part6(mode)` and provider rows merged with health, usage, and cache state. |
| API | `GET /api/part6?mode=demo\|live`; invalid mode returns HTTP 422. |
| Database | `backend/db.py`: `api_usage_log`, `ingest_health`, `http_guard_cache`, `http_guard_state` tables and helpers. |
| Wired connectors | `backend/connectors/firms.py`, `usgs.py`, `emsc.py`, `gdelt.py`, `ioda.py`, `swpc.py`, `swpc_dst.py`, `baro.py`, `nexrad.py`, `nws.py` all call `fetch_with_guard`. |
| Ingest and scheduler | `backend/ingest.py` creates one `HttpClient` per live job; `backend/scheduler.py` defaults and floors at 1,800 seconds. |
| Frontend | **Part 6** tab shows guard rules, cadence, provider rules, 32-row provider table, usage log, health, cache, and schema. |
| Tests | `tests/test_part6.py` has 12 tests for policies, fail-closed, cache/304, cadence, persistent bucket, Retry-After, backoff/circuit, schema, connector guard usage, SWPC through the guard, and API. `tests/test_part7.py` adds Part 7 connector/guard and proxy-fusion tests. |

### Response metadata

`GuardedResponse` exposes `status_code`, `content`, `text`, `json()`, `raise_for_status()`, plus:

- `cache_hit`, `not_modified`, `stale`, `cadence_deferred`;
- `attempts`, `retry_delays`, `retry_after`;
- `error`, `circuit_open_until`.

Blocked responses use HTTP 503 for `circuit_open` / `cadence_not_due` and HTTP 429 for `token_bucket_exhausted`. The original provider status is kept for 429/5xx after retries, with `error = "circuit_open"`.

## 2026 status and limits

- **Part 6 wires no new provider; Part 7 wires three; Part 8 wires two; Part 9 wires seven; OpenSky and adsb.fi flight connectors are wired.** Nineteen live connectors make network calls across 17 wired policy rows (SWPC Kp and Dst share one; the NWS weather gate and marine proxy share `nws_api`). The other 15 policy rows describe cadence and limits for future adapters; they are not polled.
- Free-source quotas, provider terms, and practical rate limits were recorded from the Part 6 specification. They were **not independently verified** against provider sites. Adjust limits before wiring a new provider.
- The cache stores response bytes and ETag/Last-Modified values in SQLite. Clear or rotate the cache if a provider's terms require it.
- The guard paces and records calls; it does not grant a licence or make a source safe to use.
- `LATTICE_RETRY_BASE_SECONDS`, `LATTICE_MAX_RETRIES`, and `LATTICE_CIRCUIT_COOLDOWN_SECONDS` can override the defaults in `.env`. `INGEST_INTERVAL_SECONDS` is floored to 1,800 in code.
- Snapshot URL capture through `POST /api/snapshots` remains a manual, user-triggered evidence capture path, not an adapter polling loop. Its SSRF checks and SHA-256 snapshot behaviour are unchanged.

## Demo and live view

- **Demo** and **Live** show the same guard policies and the local SQLite guard state. Rendering Part 6 does not poll any provider.
- `GET /api/part6?mode=demo|live` returns `summary`, `cadence`, `guardrails`, `provider_rules`, `providers`, `usage_log`, `health`, `cache`, `schema`, `gaps`, and `caveats`.
- Part 7 extends the registry with `emsc_quake` and `open_meteo_pressure`, aliases `swpc_dst` to `swpc_kp`, and logs readings from guarded polls to `proxy_observations` for rolling baselines. See [part7.md](part7.md).
- On a fresh database there are no usage rows and no health rows. Pressing **Collect live** or running the scheduler exercises the guard; a repeat button press inside the 30-minute window uses the cache and does not trigger a new provider poll.
