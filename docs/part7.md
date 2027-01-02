# Part 7: Cross-domain physical proxy fusion (v0.7)

Part 7 adds free-tier physical proxy fusion on top of Parts 1-6. It polls free public feeds through the Part 6 outbound guard, logs every reading to `proxy_observations`, builds rolling 30-day baselines, and promotes a mobile dashboard alert only when two or more independent domains align within **50 km / 60 min**.

Strict limits: **$0 public proxy feeds only**. No paid API, no raw high-frequency waveform, no restricted telecom or subsea data. A promoted cue is a collection lead, not confirmation of an explosion, jamming, radar interference, or attack.

## What changed

- `backend/part7_config.py`: modules, domains, metrics, static thresholds, 12-source register, 6 guardrails, output tuple fields, and schema map.
- `backend/part7_engine.py`: rolling/static baseline evaluation, `space_weather_state`, `weather_front_state`, context signals from events/AIS, 50 km / 60 min clustering, disconfirmation checks, confidence score, alert output, and baseline summary.
- `backend/part7_seed.py`: synthetic demo data with 30 baseline days, one aligned multi-domain cluster, and one suppressed single-source seismic anomaly.
- `backend/part7.py`: connector observation logging, `run_part7_analysis`, and the `/api/part7` payload.
- New guarded connectors: `emsc_quake`, `open_meteo_pressure`, and `swpc_dst`. All call `fetch_with_guard`; no raw HTTP calls.
- SQLite tables `proxy_observations` and `proxy_alerts` with upsert, analysis flags, replace, and list helpers. `delete_dataset` also clears proxy rows and the Part 7 demo seed marker.
- `backend/ingest.py` logs proxy observations from connector results, runs Part 7 analysis after each live run, and returns `proxy_observations_logged`, `proxy_alerts`, and `proxy_suppressed`.
- `GET /api/part7?mode=demo|live` and a **Part 7** tab in the mobile console.
- Version is `0.7.0`; Part 7 payload `version_tag` is `v0.7`.

## Cadence and baseline storage

- Live proxy feeds use the standardized 30-minute cadence through the Part 6 `HttpClient.fetch_with_guard(provider, url, params, ttl_s)`.
- Responses use the existing TTL + ETag cache, persistent token bucket, Retry-After/backoff, 30-minute circuit breaker, and fail-closed provider config.
- Every reading is logged to `proxy_observations` with dataset, source, metric, value, unit, location, observed time, role, baseline fields, raw JSON, and a synthetic flag.
- The engine uses prior readings from up to 30 days. Context rows (Kp/Dst) feed disconfirmation, not alerts. Signal rows (flight diversion, AIS gap, thermal, GDELT) are aligned with flagged physical anomalies.

## Free proxy modules

| Module | Domain(s) | Free inputs | Rule |
|---|---|---|---|
| 1. Ionospheric / RF disturbance (GNSS scintillation proxy) | `rf` | NOAA SWPC Kp and Kyoto Dst (wired); EPOS/IGS hourly ionospheric summary (stub); synthetic demo readings | Flag a local scintillation reading above baseline only when it does not correlate with a global solar or geomagnetic storm. RF candidates fail closed if no fresh Kp/Dst context exists within 2 hours. |
| 2. Acoustic / blast detection (infrasound, seismic, barometric proxy) | `seismic`, `pressure` | USGS, EMSC (wired); Open-Meteo 15-minute surface pressure, wind, and precipitation (wired); synthetic demo readings | Flag shallow earthquakes and sudden pressure spikes above baseline. A weather front suppresses the pressure reading; tectonic background makes a lone shallow quake weak corroboration. No infrasound waveform is ingested. |
| 3. Cross-domain fusion and correlation | `air`, `maritime`, `thermal`, `news` | Part 3 AIS gate, NASA FIRMS, GDELT DOC 2.0 (reused); OpenSky and adsb.fi flight connectors (wired); synthetic demo readings | Cross-reference flagged physical anomalies within 50 km / 60 min. Suppress single-source noise; promote only when 2 or more independent domains and 2 or more sources align. |

Open-Meteo values are gridded model output, not a local barometer. It is used instead of NOAA NWS (US-only) or OpenWeather (free tier needs a key) because it is keyless and $0. EMSC event summaries are used instead of waveforms.

## Alert logic

- **Rolling baseline:** trigger only when `abs(z) > 2.5` versus the rolling prior baseline. The baseline needs at least **14 distinct days**.
- **Static fallback:** until 14 days accrue, documented static thresholds are used and the observation is marked `static`.
- **Corroboration:** suppress single-source noise. Promote only when `>= 2` independent domains and `>= 2` sources align within **50 km** and **60 min**.
- **Disconfirmation check:** every candidate carries pass/fail/not-applicable checks for baseline maturity, global space weather, weather front, tectonic background, single-source noise, and free public inputs. Any failed check suppresses the candidate.
- **Lookback:** alerts evaluate readings and events in the last 24 hours.
- **Output tuple:** `(timestamp, lat, lon, proxy_sources, confidence_score, disconfirmation_check)`. `confidence_score` is a 0-100 heuristic ordering aid, not a probability.

### Static thresholds (used before 14 distinct days)

| Metric | Threshold |
|---|---|
| `gnss_scintillation_index` | `>= 0.65` |
| `kp_global` | `>= 5.0` (global storm context; not an alert source) |
| `dst_global` | `<= -50 nT` (global storm context; not an alert source) |
| `earthquake_magnitude` | `>= 3.0` and `depth <= 10 km` |
| `surface_pressure` | `abs(delta) >= 3.0 hPa` vs the previous reading within 90 min |
| `flight_diversion` | `>= 1 diversion` |
| `ais_gap` | `>= 1 AIS gap` |
| `thermal_anomaly` | `>= 10 MW FRP` |
| `gdelt_alert` | `>= 1 alert` |

## Source register (12 rows)

- **Wired (7):** `swpc_kp`, `swpc_dst` (under the shared `swpc_kp` policy), `usgs_quake`, `emsc_quake`, `open_meteo_pressure`, `opensky`, `adsb_fi`.
- **Reused (3):** `part3_ais_gate` (reads existing AIS anomaly/track rows), `firms_viirs`, `gdelt_doc`.
- **Stubs (1):** `igs_ionosphere`. Stubs send no request.
- **Demo (1):** `demo_synthetic`, synthetic-only rows in the `demo` dataset.
- Every row has `cost_usd = 0` and `waveform_free = true`.

### Provider policies

Part 7 adds two Part 6 REST policies (`emsc_quake`, `open_meteo_pressure`) and maps `swpc_dst` to the existing `swpc_kp` policy. Part 6 now has **26 provider policies**: **19 active REST** and **7 bulk/delta**. Twelve live connectors use the guard across 11 wired policy rows; the other 15 policy rows remain configuration for future adapters. OpenSky (8 requests / 1,800 s) poll the PIR AOI, four radar station zones, and one Ukraine/Black Sea box (six requests per cycle). adsb.fi (10 requests / 1,800 s) polls the PIR AOI, four radar stations, and Ukraine/Black Sea zones (seven requests per cycle, 1.1 s spacing).

## Data schema

| Table | Columns |
|---|---|
| `proxy_observations` | `dataset`, `observation_id`, `module`, `domain`, `source`, `metric`, `value`, `unit`, `lat`, `lon`, `observed_at`, `ingested_at`, `role`, `is_anomaly`, `anomaly_direction`, `z_score`, `baseline_mean`, `baseline_std`, `baseline_days`, `baseline_mode`, `static_threshold`, `raw_json`, `synthetic` |
| `proxy_alerts` | `dataset`, `alert_id`, `timestamp`, `lat`, `lon`, `proxy_sources_json`, `domains_json`, `confidence_score`, `disconfirmation_check_json`, `summary`, `status`, `anchor_observation_id`, `z_score`, `created_at`, `synthetic` |

## API and screen

`GET /api/part7?mode=demo|live` returns `generated_at`, `mode`, `synthetic`, `version_tag`, `summary`, `thresholds`, `alert_output_fields`, `domains`, `modules`, `guardrails`, `sources`, `baselines`, `observations` (up to 160 newest), `alerts`, `suppressed`, `flagged_observations`, `schema`, `gaps`, and `caveats`. Invalid mode returns HTTP 422.

The **Part 7** tab shows the hero summary, gaps, mobile dashboard alerts with the full output tuple and disconfirmation checks, suppressed single-source candidates, module cards, rolling baselines, alert logic and schema, recent observations, guardrails, and the 12-row source register.

## Demo and live behaviour

- **Demo** seeds 30 synthetic baseline days for GNSS, pressure, and seismic metrics, quiet Kp/Dst context, one aligned cluster (`rf`, `pressure`, `air`, `maritime`, `thermal`, `news`), and one far single-source seismic anomaly. Result: 188 observations, 3 ready baselines, 3 flagged physical anomalies, **1 promoted alert, 1 suppressed candidate**. The base demo and Part 7 seed markers are refreshed together so the aligned cluster stays stable.
- **Live** starts with 0 observations, 0 baselines, 0 alerts, and 0 suppressed candidates. Pressing **Collect live** polls the wired free feeds, logs Kp, Dst, seismic, and pressure readings, and stores OpenSky/adsb.fi possible military/government or emergency-squawk airborne contacts as unconfirmed `air` events. The demo dataset never mixes with live data.

## Tests

`tests/test_part7.py` has 11 tests: config/guardrails, rolling baseline, static thresholds, RF storm disconfirmation, pressure weather-front disconfirmation, 50 km / 60 min boundaries, output tuple and disconfirmation shape, schema/upsert, connector mocks/cache, normalizers, and API/demo/live ingest. Full suite: **112 passed**.

## Limits and honest gaps

- **Local GNSS/ionospheric summary (IGS/EPOS) is a stub.** Live local RF anomaly readings have no wired free feed yet; SWPC Kp and Dst are global storm context only. Demo supplies synthetic local scintillation.
- **OpenSky and adsb.fi are live flight connectors.** They report only contacts flagged as possible military/government (database flag or callsign heuristic) or emergency-squawk/emergency-state aircraft, over the PIR AOI and radar station zones. Aircraft on the ground are ignored unless they declare an emergency. The adsb.fi AOI zone uses a 180 NM radius to cover the AOI corners; radar station zones stay at 100 NM. The live Ukraine/Russia area adds adsb.fi zones over Ukraine (Odesa, 250 NM) and the Black Sea (180 NM), plus an OpenSky Ukraine/Black Sea box. A contact is a collection cue, not a confirmed diversion or mission.
- **No live AIS poll.** Maritime correlation reuses existing Part 3 AIS anomaly/track rows. These are empty in live mode until a free AIS track is stored; demo AIS is synthetic.
- **Open-Meteo pressure is model output**, not a local barometer. Weather-front disconfirmation uses supplied wind speed and precipitation fields when present.
- **GDELT has no point geometry.** A GDELT match is AOI-scoped and time-window only; it cannot establish a point location.
- **No infrasound waveform or raw seismic waveform** is requested. Acoustic/blast inference rests on event summaries, barometric pressure, and corroborating domains.
- **Not independently network-verified in this session.** Tests stub HTTP. Live behavior depends on provider availability, terms, and data quality; verify quotas and licences before operational use.
