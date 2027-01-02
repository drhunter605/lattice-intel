# Part 8: Weather radar particulate and chaff proxy (v0.8)

Part 8 adds a free-tier weather radar proxy on top of Parts 1-7. It polls NEXRAD Level II on AWS Open Data and active NWS alerts through the Part 6 outbound guard at the 30-minute cadence. It flags high-reflectivity returns with low correlation coefficient (CC < 0.80), suppresses them when NWS weather context shows an active precipitation or storm alert, and promotes a mobile dashboard alert only when two or more independent domains align within **50 km / 60 min**.

Strict limits: **$0 public radar and weather feeds only**. No paid API key, no raw waveform, and no restricted data. A low-CC return is a collection cue. It is not confirmation of chaff, smoke, fire, or an attack.

## What changed

- `backend/part8_config.py`: two modules, four domains, target stations, thresholds, 7-source register, 6 guardrails, output tuple fields, and schema map.
- `backend/part8_engine.py`: dual-pol filter, NWS weather gate, context signals, 50 km / 60 min clustering, disconfirmation checks, confidence score, and alert output.
- `backend/part8_seed.py`: synthetic demo rows for one promoted KVBX cluster, one single-source KAKQ anomaly, one weather-suppressed KAMX anomaly, and one clear KESX scan.
- `backend/part8.py`: radar/NWS observation logging, `run_part8_analysis`, and the `/api/part8` payload.
- New guarded connectors: `nexrad_level2` and `nws_alerts`. Both call `fetch_with_guard`; there are no raw HTTP calls.
- SQLite tables `radar_observations` and `radar_alerts` with upsert, replace, list, and delete helpers. `delete_dataset` also clears radar rows and the Part 8 demo seed marker.
- `backend/part6_config.py`: two new REST policies (`nexrad_level2`, `nws_api`). Part 6 now has **26 provider policies** (19 REST, 7 bulk/delta).
- `backend/config.py`: two new source catalog rows (`nexrad_level2`, `nws_alerts`).
- `backend/ingest.py`: logs radar and NWS rows, runs Part 8 analysis after each live run, and returns `radar_observations_logged`, `radar_alerts`, and `radar_suppressed`.
- `GET /api/part8?mode=demo|live` and a **Part 8** tab in the mobile console.
- Version is `0.9.0`; the Part 8 payload `version_tag` is `v0.8`.

## Data sources and cadence

- **NEXRAD Level II on AWS S3 Open Data:** unsigned HTTPS S3 REST requests against `unidata-nexrad-level2` (the `--no-sign-request` equivalent). Each cycle lists recent hourly prefixes, selects the newest V06 volume scan for each target station, and fetches the object. The archive bucket is primary. `unidata-nexrad-level2-chunks` is the documented real-time slot and is not polled. The deprecated `noaa-nexrad-level2` bucket is not used.
- **NWS Context API:** `GET https://api.weather.gov/alerts/active?status=actual&point={lat},{lon}` with a custom `User-Agent` header. Only active precipitation and storm alert names are kept.
- Both providers use the Part 6 `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` at 1,800 seconds, with TTL + ETag cache, token bucket, retries, circuit breaker, and fail-closed provider policy. Lists and objects for the same cycle are cached.
- **Target stations (CONUS):** `KVBX` Vandenberg SFB / Western Range, `KAKQ` Hampton Roads / Norfolk, `KAMX` South Florida / Homestead, and `KESX` Nellis AFB / Nevada range. NEXRAD has no coverage in the Strait of Hormuz; this gap is documented in the UI and payload.
- **CPU and storage guard:** each scan parses only the first 8 bzip2 blocks and up to 360 radials. A list request is made for at most three recent hourly prefixes per station. The token bucket allows 30 NEXRAD requests and 20 NWS requests per 30-minute window.

## Dual-polarization filter and weather gate

| Module | Domain(s) | Free inputs | Rule |
|---|---|---|---|
| 1. Dual-Polarization Filter | `radar` | NEXRAD Level II REF and RHO blocks; NWS active alerts | Parse radials from the first bzip2 blocks. Flag a gate when reflectivity >= 20 dBZ and CC < 0.80. The station must have fresh NWS context with no active precipitation or storm alert. Missing context older than 90 minutes fails closed. |
| 2. Cross-Domain Fusion | `air`, `thermal`, `news` | OpenSky and adsb.fi flight connectors (wired); NASA FIRMS and GDELT DOC 2.0 (reused); synthetic demo context | Cross-reference flagged returns within 50 km and 60 minutes against military or diverted flights, thermal hotspots, and GDELT alerts. Promote only when 2 or more independent domains and 2 or more sources align. |

The parser reads the 24-byte `AR2V` Archive II header, decompresses bzip2 blocks, walks CTM messages, and reads type-31 radials. It extracts `REF` and `RHO` blocks, decodes raw gate values with each block's scale and offset, skips raw 0 (missing) and raw 1 (range folded), and maps RHO to REF by range. Flagged gates are converted to lat/lon using the radar site, azimuth, and gate range. The scan records the minimum CC, maximum flagged reflectivity, flagged gate count, and peak scan reflectivity.

## Alert logic

- **Dual-pol trigger:** reflectivity >= 20 dBZ, CC < 0.80, and at least one flagged gate.
- **Weather gate:** active NWS precipitation or storm alert suppresses the candidate. Missing or stale context (more than 90 minutes from the scan) fails closed.
- **Corroboration:** suppress single-source noise. Promote only when `>= 2` independent domains and `>= 2` sources align within **50 km** and **60 min**.
- **Disconfirmation check:** every candidate carries pass/fail checks for dual-polarization thresholds, NWS weather context, single-source noise, and free public inputs. Any failed check suppresses the candidate.
- **Lookback:** alerts evaluate radar rows and context signals in the last 24 hours.
- **Output tuple:** `(timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, corroborated_sources)`. `confidence_score` is a 0-100 heuristic ordering aid, not a probability.

## Source register (7 rows)

- **Wired (4):** `nexrad_level2`, `nws_alerts`, `opensky`, `adsb_fi`.
- **Reused (2):** `firms_viirs`, `gdelt_doc` (Part 1 events within 50 km / 60 min; GDELT is AOI-scoped by time only).
- **Stubs (0).**
- **Demo (1):** `demo_synthetic`, synthetic-only rows in the `demo` dataset.
- Every row has `cost_usd = 0` and `waveform_free = true`.

### Provider policies

Part 8 adds two Part 6 REST policies (`nexrad_level2` at 30 requests / 1,800 s and `nws_api` at 20 requests / 1,800 s). Part 6 now has **26 provider policies**: **19 active REST** and **7 bulk/delta**. Twelve live connectors use the guard across 11 wired policy rows; the other 15 policy rows remain configuration for future adapters.

## Data schema

| Table | Columns |
|---|---|
| `radar_observations` | `dataset`, `observation_id`, `kind`, `station_id`, `station_name`, `lat`, `lon`, `station_lat`, `station_lon`, `observed_at`, `ingested_at`, `cc_value`, `reflectivity_dbz`, `flagged_gates`, `weather_status`, `weather_events_json`, `raw_json`, `synthetic` |
| `radar_alerts` | `dataset`, `alert_id`, `timestamp`, `station_id`, `lat`, `lon`, `cc_value`, `reflectivity_dbz`, `corroborated_sources_json`, `domains_json`, `confidence_score`, `disconfirmation_check_json`, `summary`, `status`, `anchor_observation_id`, `created_at`, `synthetic` |

`kind` is `radar` for scan rows, `nws_weather` for per-station weather context, and `demo_context` for synthetic demo signals.

## API and screen

`GET /api/part8?mode=demo|live` returns `generated_at`, `mode`, `synthetic`, `version_tag`, `summary`, `thresholds`, `alert_output_fields`, `domains`, `modules`, `guardrails`, `sources`, `stations`, `observations` (up to 160 newest), `alerts`, `suppressed`, `flagged_observations`, `schema`, `gaps`, and `caveats`. Invalid mode returns HTTP 422.

The **Part 8** tab shows the hero summary, gaps, mobile dashboard alerts with the full output tuple and disconfirmation checks, suppressed returns, the four target stations with latest CC, reflectivity, flagged gates, and NWS weather status, module cards, filter logic and schema, recent radar/weather rows, guardrails, and the 7-row source register.

## Demo and live behaviour

- **Demo** seeds 11 synthetic rows: a promoted KVBX cluster (radar + synthetic thermal + synthetic flight + GDELT context), a single-source KAKQ radar anomaly, a KAMX radar anomaly under an active Flood Warning, and a clear KESX scan. Result: 4 radar scans, 4 weather context rows, **1 promoted alert, 2 suppressed candidates**. The base demo and Part 8 seed markers are refreshed together.
- **Live** starts with 0 rows and 0 alerts. Pressing **Collect live** polls the unsigned AWS archive bucket and api.weather.gov, logs radar and NWS rows, and runs the filter. Live NWS active alerts suppress candidates. Demo rows never mix with live data.

## Tests

`tests/test_part8.py` has 12 tests: config/guardrails/version, dual-pol filter and weather gate fail-closed behaviour, 50 km / 60 min alignment and promotion, active or missing weather suppression, NWS normalizer and guarded connector cache with User-Agent, Archive II parser thresholds, NEXRAD unsigned S3 guarded connector cache, radar/Part 7 logging isolation, demo cases, API/demo/live/delete, deterministic demo seed, and military/diverted flight filtering. Full suite: **112 passed**.

## Limits and honest gaps

- **NEXRAD covers CONUS only.** The four target stations are US range, port, and airfield sites. The Strait of Hormuz has no NEXRAD coverage.
- **OpenSky and adsb.fi are live flight connectors.** They report only airborne contacts flagged as possible military/government (database flag or callsign heuristic) or emergency-squawk/emergency-state aircraft, within 50 km / 60 min of a radar return. Aircraft on the ground are ignored unless they declare an emergency. The adsb.fi AOI zone uses a 180 NM radius; radar station zones stay at 100 NM. A contact is a collection cue, not a confirmed diversion or mission. Demo covers the air domain with a synthetic flight row.
- **GDELT has no point geometry.** The PIR GDELT query is Hormuz-scoped, so a GDELT row does not align with CONUS radar stations. Any GDELT match is AOI-scoped by time only.
- **Weather context is an alert-name gate.** Active precipitation and storm keywords suppress a candidate. Clear NWS context is not proof that no rain exists.
- **One radar station cannot triangulate a return.** Lat/lon is derived from site, azimuth, and gate range; it is not a multi-radar fix.
- **Partial scan parsing.** Only the first 8 bzip2 blocks and up to 360 radials are parsed per scan to keep Always Free CPU low. A signature outside those blocks is missed.
- **Archive latency.** The archive bucket is polled instead of the real-time chunks bucket because latest-key discovery in the chunks bucket is ambiguous when volume numbers wrap. The chunks bucket is documented as a slot.
- **Live network behaviour was verified once in this session** for AWS S3 and api.weather.gov. Tests stub HTTP. Provider availability, schema changes, and quotas can change; verify terms and licence before operational use.
