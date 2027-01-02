# Part 9: Digital heartbeats, leading indicators & environmental filters (v0.9)

Part 9 adds five free context modules on top of Parts 1-8: internet outage telemetry, airspace and maritime notices, a lightning false-positive filter, satellite pass coverage, and trace-gas / air-quality proxies. Every live request uses the Part 6 outbound guard at a 30-minute cadence. Readings are written to `context_observations`; fused candidates and alerts are written to `context_alerts`.

Strict limits: **$0 public or keyless feeds only**. No paid API key, no raw waveform, and no restricted data. A baseline deviation or a notice is a lead for analyst review. It is not confirmation of an outage, release, attack, or attribution.

## What changed

- `backend/part9_config.py`: six modules, monitored locations, five satellites, thresholds, 13-source register, guardrails, output tuple fields, and schema map.
- `backend/part9_engine.py`: rolling 30-day baseline keyed by source, static fallback, persistence check for air quality (including reconstruction from stored same-source hourly history for AirNow), lightning filter, active-notice filter, coverage status, 50 km / 60 min alignment, two-domain promotion, disconfirmation checks, confidence score, and alert output.
- `backend/part9_seed.py`: synthetic demo baseline and current rows for one promoted KVBX cluster, one lightning-suppressed KAMX cluster, and one active-notice-suppressed KESX cluster.
- `backend/part9.py`: connector context logging, `run_part9_analysis`, and the `/api/part9` payload.
- New guarded connectors: `faa_tfr`, `nga_msi`, `nws_marine`, `open_meteo_air`, `airnow`, `open_meteo_lightning`, and `celestrak`. Each calls `fetch_with_guard`; there are no raw HTTP calls. `nws_marine` reuses the shared `nws_api` policy.
- `backend/connectors/ioda.py`: IODA outage summaries now also produce `context_observations` availability rows, including on an empty outage response.
- SQLite tables `context_observations` and `context_alerts` with upsert, replace, list, prune, and delete helpers. `delete_dataset` clears both tables and the Part 9 demo seed marker.
- `backend/part6_config.py`: six new REST policies (`faa_tfr`, `nga_msi`, `open_meteo_air`, `airnow`, `open_meteo_lightning`, `celestrak_gp`). `nws_marine` reuses the existing `nws_api` policy and adds no policy row. Part 6 now has **32 provider policies** (25 REST, 7 bulk/delta).
- `backend/config.py`: seven new or updated source catalog rows (`faa_tfr`, `nga_msi`, `nws_marine`, `open_meteo_air`, `airnow`, `open_meteo_lightning`, `celestrak`).
- `backend/ingest.py`: logs context observations, runs Part 9 analysis after each live run, and returns `context_observations_logged`, `context_alerts`, and `context_suppressed`.
- `GET /api/part9?mode=demo|live` and a **Part 9** tab in the mobile console.
- Version is `0.9.0`; the Part 9 payload `version_tag` is `v0.9`.

## Data sources and cadence

| Source | Module | Live status | Cadence / cache |
|---|---|---|---|
| Georgia Tech IODA outage summaries | 1. Internet outage | Wired, keyless | 30-min poll; availability rows in `context_observations` |
| Cloudflare Radar | 1. Internet outage | Stub; free token required | No request |
| FAA Temporary Flight Restrictions WFS | 2. NOTAMs / MSI | Wired, keyless | 30-min poll; **6-hour TTL cache** |
| NGA Maritime Safety Information | 2. NOTAMs / MSI | Wired, keyless; site under maintenance and returned HTTP 503 | 30-min poll; **6-hour TTL cache** |
| US NWS marine alerts | 2. NOTAMs / MSI | Wired, keyless proxy for US coastal waters only; three offshore proxy points near KVBX, KAKQ, and KAMX | 30-min poll through the shared `nws_api` policy; 1,800 s TTL |
| Open-Meteo lightning potential | 3. Lightning filter | Wired, keyless model proxy | 30-min poll |
| NOAA GOES GLM flash summaries | 3. Lightning filter | Stub; raw NetCDF-4 needs a reader and heavy bandwidth | No request |
| CelesTrak GP elements | 4. Satellite pass coverage | Wired, keyless | 30-min poll; **6-hour TTL cache** |
| Open-Meteo air quality | 5. Trace gas / air quality | Wired, keyless model/assimilated proxy | 30-min poll |
| EPA AirNow public hourly files | 5. Trace gas / air quality | Wired, keyless ground monitors at KVBX, KAKQ, KESX | 30-min poll; latest complete UTC hour with 2-hour lag |
| OpenAQ | 5. Trace gas / air quality | Stub; free API key required | No request |
| Sentinel-5P TROPOMI | 5. Trace gas / air quality | Stub; account and product download required | No request |
| Synthetic demo rows | All | Demo only | Generated in the `demo` dataset |

All live providers use `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` with the Part 6 token bucket, TTL + ETag cache, retries, circuit breaker, and fail-closed policy. Orbital elements and FAA/NGA notices pass a 6-hour client TTL to reduce Always Free CPU and bandwidth; the NWS marine alert proxy uses an 1,800 s TTL because active warnings can change quickly. IODA is reused from Part 1; its outage events still feed the Part 1/Part 7 path, and Part 9 also logs a country-level availability index (1.0 when no event is reported; 0.25 when one is reported).

## Monitored locations (7)

- **PIR AOI:** Strait of Hormuz center (proxy point for country-scoped IODA rows for Iran, UAE, and Oman), Bandar Abbas port/refinery, Ras Tanura refinery/port.
- **Ukraine/Russia live area:** Kyiv, Odesa, Kharkiv, Dnipro, Lviv, Sevastopol, Rostov-on-Don, Moscow, and Saint Petersburg (Open-Meteo air and lightning points; Kyiv and Moscow are the labelled proxy points for Ukraine and Russia IODA rows).
- **CONUS range, port, and airfield sites:** KVBX Vandenberg SFB / Western Range, KAKQ Hampton Roads / Norfolk, KAMX South Florida / Homestead, KESX Nellis AFB / Nevada range.
- **Satellites (5):** Sentinel-5P (TROPOMI context), NOAA-20 (VIIRS), Terra (MODIS), Aqua (MODIS), Landsat 9 (OLI-2/TIRS-2).

## Modules and alert logic

| Module | Trigger or filter | Rule |
|---|---|---|
| 1. Internet outage and routing | Trigger (`outage`) | Log IODA availability index. Flag a reading more than **2.5 sigma below** the rolling 30-day baseline. Until 14 distinct days accrue, flag below the documented static threshold 0.75. Country scope has no point geometry; the AOI center is a labelled proxy point. |
| 2. NOTAMs and maritime warnings | Filter (`notice`) | Parse active FAA TFRs, NGA MSI warnings, and keyless US NWS marine alerts (US coastal waters only) for TFR, GPS-testing, rocket-launch, naval live-fire, security, and hazard keywords. A geolocated notice within **50 km / 60 min** tags the candidate `scheduled_warned` and suppresses it. No covering notice tags it `unannounced`. |
| 3. Lightning filter | Filter (`lightning`) | Any positive Open-Meteo lightning-potential value within **50 km / 30 min** suppresses the candidate with `suppressed_by = lightning`. This is a model proxy, not an observed GLM flash count. |
| 4. Satellite pass coverage | Context (`space`) | Approximate two-body pass windows over each monitored point. `coverage_status` is `satellite_overhead`, `pass_scheduled`, `no_satellite_overhead`, or `unknown`. It separates “no thermal event detected” from “no satellite overhead”. |
| 5. Trace gas and air quality | Trigger (`air_quality`) | Flag persistent PM2.5, NO2, or SO2 spikes more than **2.5 sigma above** the rolling 30-day baseline, or sudden drops below it. Static thresholds apply before 14 distinct days (PM2.5 35, NO2 80, SO2 40 ug/m3). Spikes must persist across recent hours. |
| 6. Cross-domain fusion | Promotion gate | Align against OpenSky / adsb.fi flight contacts, AIS gaps, NASA FIRMS thermal events, seismic events, weather radar low-CC returns, and GDELT alerts within **50 km / 60 min**. Promote only when **2 or more independent domains** and **2 or more sources** align, with no lightning or active-notice suppression. |

**Baselines:** the rolling baseline uses rows older than 24 hours inside the 30-day window, so the current anomaly does not dilute its own baseline. The current reading is evaluated against mean +/- 2.5 sigma. Before 14 distinct days, the payload marks the check `static` and shows the static threshold.

**Output tuple:** `(timestamp, lat, lon, trigger_sources, suppressed_by, coverage_status, confidence_score)`. `confidence_score` is a 0-100 heuristic ordering aid, not a probability. `lat` and `lon` are separate fields and display as lat/lon.

**Lookback:** 24 hours. Suppression checks use the trigger time: lightning within 30 minutes, notices within 60 minutes.

## Source register (13 rows)

- **Wired (8):** `ioda`, `faa_tfr`, `nga_msi`, `nws_marine`, `lightning_potential`, `celestrak`, `open_meteo_air`, `airnow`.
- **Stubs (4):** `cloudflare_radar`, `noaa_glm`, `openaq`, `sentinel5p_tropomi`.
- **Demo (1):** `demo_synthetic`, synthetic-only rows in the `demo` dataset.
- Every row has `cost_usd = 0` and `waveform_free = true`.

## Demo mode

Demo mode is wholly synthetic and clearly labelled. `part9_seed.py` creates a 30-day baseline and current rows for:
- **KVBX promoted:** persistent PM2.5 spike aligns with the Part 8 synthetic low-CC radar return; Terra and Sentinel-5P are overhead (`satellite_overhead`), notice status `unannounced`.
- **KAMX suppressed:** persistent PM2.5 spike with active lightning proxy (`suppressed_by` includes `lightning`).
- **KESX suppressed:** persistent NO2 spike covered by a synthetic GPS-testing TFR (`active_notice`, `scheduled_warned`).

The IODA baseline is quiet (index 1.0). Demo and live rows never mix.

## Limits and honest gaps

The full record of requested live data that is still missing, with causes and recovery steps, is in [missing-data.md](missing-data.md).

- **NGA MSI:** the connector is wired, but `msi.nga.mil` is under maintenance and returned HTTP 503. Errors are logged and retried at the guarded cadence. FAA TFR WFS is the live geolocated notice feed. A keyless US NWS marine alert proxy (`nws_marine`) polls three offshore proxy points near KVBX, KAKQ, and KAMX for active NWS marine warnings. It covers US coastal waters only, has no AOI or global coverage, and does not supply naval live-fire, missile, GPS, or exercise notices. Zone-level alerts often have no polygon, so the proxy point is used. It is not an NGA MSI replacement.
- **Lightning:** NOAA GOES GLM raw LCFA files are available on public S3, but they are 20-second HDF5 granules and need a NetCDF/HDF5 reader plus about 90 files per 30 minutes per satellite, so they are not polled. Blitzortung is excluded because its terms prohibit automatic download. The live filter uses keyless Open-Meteo lightning potential as a documented model proxy.
- **Air quality:** EPA AirNow is wired through keyless public `HourlyData` files at `files.airnowtech.org` for ground monitors near KVBX (Santa Maria PM2.5, NRP NO2), KAKQ (Shirley Plantation PM2.5/NO2/SO2), and KESX (Jean PM2.5, RT NO2). AirNow has no hourly rows for the AOI or KAMX, so those points use keyless Open-Meteo model/station-assimilated data. OpenAQ and Sentinel-5P TROPOMI still need free keys or product downloads and stay stubs.
- **NASA FIRMS:** the keyless Suomi NPP CSV path returns only a header row. When `FIRMS_MAP_KEY` is blank, the connector uses the keyless global 24h CSVs for NOAA-20 VIIRS (`J1`), NOAA-21 VIIRS (`J2`), and MODIS (`MODIS_C6_1`) with a 6-hour cache. A free `FIRMS_MAP_KEY` enables the smaller AOI-bbox area query.
- **Cloudflare Radar:** needs a free API token and stays a stub; IODA covers the live outage proxy.
- **Cloudflare Radar:** needs a free API token and stays a stub; IODA covers the live outage proxy.
- **Rolling baseline:** live needs 14 distinct days before the 2.5 sigma rule replaces static thresholds. Open-Meteo history is logged from first run.
- **Orbital passes:** approximate two-body propagation, not a precision SGP4 ephemeris. Coverage context only; not satellite tasking.
- **IODA scope:** country-level only; the AOI center is a labelled proxy point. **GDELT:** AOI-scoped by time only; no point geometry.
- **No NEXRAD in the Strait of Hormuz.** AIS depends on the configured Part 3 feed.
- No single feed confirms a strike, chemical release, or blackout. Every promoted alert is a lead for analyst review.
