# Data-handling and analytic rules

This page is the operating policy for the LATTICE prototype. It implements section 4 of the build spec.

## 1. Public sources only

LATTICE ingests public proxy feeds and nothing else. It does not connect to classified networks, sensors, intercept systems, or weapons databases. It does not reproduce classified tables, unit disposition data, or targeting data. The prototype produces a collection cue for analyst review; it is not an attribution or targeting system.

## 2. One schema, explicit provenance

Every observation becomes a `NormalizedEvent` with at least:

- `source`
- `observed_at`
- `freshness_seconds`
- `confidence_tier`
- `url`

Each event also stores its original source identifier, precision, and a small `raw` object. Original URLs are preserved in evidence rows so an analyst can read the primary item. Text is cleaned but not rewritten.

Part 2 records use separate FollowTheMoney-compatible tables (`entities`, `links`, `claims`, `snapshots`, `ach_cases`) under the same dataset split. Every claim carries an Admiralty source and credibility grade, an `independent_group_id`, and a `snapshot_hash`. Snapshot bytes are stored so the SHA-256 can be re-verified on read. Raw snapshot content is never returned in list or Tradecraft payloads.

Part 3 extends the claim schema with ICS 206-01 fields: `src_descriptor`, `summary_statement`, `permanent_url_or_store`, `retained_until` (at least 365 days after `observed_at` for bottom-line findings), `archive_hash`, `bias_note`, and `ai_model_limits` (`model_version`, `confidence`, `fitness`). Any claim tagged as AI/CV-assisted must state those limits. A complete provenance record describes the record; it does not make the claim true.

## 3. Confidence tiers

| Tier | Rule |
|---|---|
| `unconfirmed` | One raw feed spike, a group of items from one feed, or only one corroborating source type. |
| `multi-source` | Two or more independent source types converging inside 50 km and 6 h (PIR-01 rule). |

- Raw events are always stored as `unconfirmed`. Tiers apply to alerts, not to individual observations.
- Independent means a different source **category**. Articles from GDELT count as one `news` source regardless of how many outlets or languages appear. A thermal cluster counts as one `thermal` source.
- `multi-source` is evidence of convergence, not proof of intent, cause, or attribution. Shared upstream reporting or a common cause (for example, a storm affecting several feeds) can still correlate. The alert rationale states this.
- Unconfirmed signals remain visible. They are not deleted or relabelled to make the picture look cleaner.

## 4. Thermal anomalies are never strikes

A FIRMS hotspot is consistent with wildfire, gas flaring, industrial heat, or other thermal sources. LATTICE labels it a thermal anomaly and says so in every event summary, alert rationale, and brief. It never converts a standalone thermal hit into a strike classification. An analyst must check fire, flare, and industrial-heat inventories before calling anything an incident.

## 5. Seismic corroboration in this AOI

The AOI sits in the Zagros-Makran fold belt. Shallow earthquakes are common there, so a seismic event is weak evidence of an incident. In PIR-01:

- The seismic category weight is reduced from 22 to 8.
- Seismic is excluded from the categories that count toward the `multi-source` tier.
- Rationale text explains the tectonic caveat whenever seismic is present.

If the app is retargeted to a non-tectonic AOI, set `tectonic_zone` to `false` in `backend/config.py` and reassess the weight.

## 6. Geometry honesty

- Point events are plotted only when the source provides coordinates (FIRMS clusters and USGS epicenters).
- GDELT and IODA have no point geometry here. They are AOI-scoped. They are attached to a point cluster by time only; otherwise they become an unconfirmed AOI-scoped signal group.
- An AOI-scoped item is never assigned the AOI centroid or an arbitrary location as if it were a sensor fix. The map shows AOI-scoped counts in the activity strip and support panels, not as fake points.
- Multi-source alerts use the centroid of the point cluster. The place description comes from a small static gazetteer and is approximate.
- The AOI polygon, bounding box, and place names are static reference layers. They are labelled as static and styled separately from live telemetry.

## 7. Do not interpolate missing coverage

If a source is skipped, empty, late, or broken:

- Record the connector status and message in `ingest_runs`.
- Show it in `data_gaps` in the overview, the notice strip, the Method screen, and the brief's source-health section.
- Do not fill the gap with synthetic values, a previous value, a regional average, or a guessed position.
- Do not read an empty feed as a negative finding. It is an unknown.
- Demo data is labelled as synthetic in the UI, API, and brief, and is stored under a separate dataset. It never fills a live gap.
- The same rule applies to Part 2. If SWPC is missing or older than 60 minutes, live Kp is `unknown` or `stale` and the filter is inactive; the synthetic demo Kp value is never copied into `live`. If a keyed maritime, finance, imagery, or MASINT source is not wired, the Tradecraft screen says so with an explicit gap; no placeholder claims or snapshots are created for it.

## 8. Reference layers versus live telemetry

- The AOI polygon, gazetteer labels, and scoring caveats are static reference data.
- "Reference" in the source register means not in the live loop. Reference sources are not shown on the map as live layers.
- Multi-source alerts render by default. Raw layers can be toggled independently so a raw spike is not mistaken for a corroborated alert.
- Basemap labels and imagery come from Esri. The basemap is presentation, not an intelligence layer.

## 9. Licensing discipline

- GDELT: attribution is required and given. Keep article links and source domains.
- ACLED: free tier is for non-commercial research only. It is not wired. Do not integrate ACLED data into a commercial offering without a separate license.
- adsb.lol: archives are ODbL 1.0. It is not wired.
- Copernicus, ASF, Off-Nadir Delta, CelesTrak, Cloudflare Radar, AIS Hub/Open Waters AIS, and UCDP each have their own terms. Review them before adding a connector.
- Part 2 licence rules on the register stay attached to every source: Global Fishing Watch is non-commercial with citation; Vantor is CC BY-NC 4.0; ICIJ is ODbL / CC BY-SA with citation to ICIJ. Umbra and Wyvern are CC BY 4.0; GLEIF and Safecast are CC0; OFAC and US government records are public domain; ESA WorldCover is CC BY 4.0. Keyless access does not override a licence.
- LATTICE does not use aisstream.io (shutdown 2026-12-31 UTC), RIPE Atlas v1, or KiwiSDR scraping. Do not add them.
- Do not remove the map attribution or the source credit lines.

## 10. Data lifecycle

- **Demo:** generated relative to the time of the first seed in a database; refreshed when older than six hours. Stored in dataset `demo`.
- **Live:** stored in dataset `live`. Re-polling updates matching rows by stable external IDs. Events older than seven days are pruned at the end of each live run.
- **Alerts:** live alerts are rebuilt from live events after every run. Overview filters alerts to the 24 h lookback.
- **Kp state:** one `environment_state` row per dataset (`kind = 'kp'`), overwritten by each SWPC run or the demo seed.
- **Snapshots:** stored in `snapshots` with the raw bytes and SHA-256 key. Re-capturing identical bytes updates the same row. They are dataset-scoped and are not pruned automatically. There is no delete endpoint yet; remove rows through SQLite if a retention policy requires it.
- **Tradecraft claims and entities:** demo rows are reseeded if missing on a database made before v0.2. Live rows are not created in v0.2 because no write API exists. They are not pruned automatically.
- **Secrets:** `FIRMS_MAP_KEY` and other environment values stay in `.env` or the process environment. `.env` is gitignored. Keys are never written to the database, API responses, logs, or briefs.
- **Exports:** a downloaded Markdown brief contains only public-source material and carries the public-source classification line. Synthetic demo briefs say so.

## 10b. Part 3 handling additions

- **Hard gaps stay visible.** Only the built-in snapshot SHA-256 path is wired in the Part 3 register. CourtListener, LegiScan, eCFR, ransomware.live, CISA KEV, NVD, USACE LPMS, USGS WDFN, Comtrade/Census, FCC ULS, USPTO, MEDINT, grid/hydro, and forensic pipelines are stubs or reference-only. A stub returns `available: false`, `records: []`.
- **No substitute telemetry.** Paid CAI hooks remain empty. No ad-tech location, stealer dump, credit graph, or bill-of-lading data is collected, purchased, or simulated.
- **Private layer isolation.** Friendly tracks or other user-supplied layers are CSV/GeoJSON under `data/private/` (gitignored), limited to 5 MB, refused if outside that directory, and refused if they carry classified-weapon-spec markers. They never enter public events, alerts, or feeds. Classified weapon specifications are never accepted.
- **Entity resolution is non-destructive.** Matches store `match_prob`; clusters store reversible IDs and membership. Rows in `entities` are never merged or rewritten. Splink priors are judgment values, not calibrated probabilities.
- **AIS anomalies split denied vs injected.** Dropout is missing data. Tight loops, teleportation/impossible speed, and displacement are tagged injected. Regional GNSS interference (gpsjam state or SWPC Kp storm) downgrades the result to `interference_affected`. High-priority review needs injected motion outside interference, plus unmatched SAR, plus a sanctions hit. Spoofing is an early lead, not standalone proof; the Kpler 36.3% figure is cited from the spec and not independently verified.
- **Query OPSEC.** Sensitive target lookups are blocked before any network call unless `LATTICE_TARGET_PROXY` is set. Cache keys are HMAC-SHA256 hashes and do not store raw query URLs. Cookies, tokens, and auth headers are stripped from ArchiveBox/SingleFile exports before sharing.
- **Ops visibility.** Schema drift and HTTP 429s are quarantined and shown in Hub ops. `fetched_at` and `raw_observed_at` are logged separately with lag seconds. Snapshot retention is capped by `SNAPSHOT_RETENTION_DAYS` and pruned manually with `prune_snapshots()`; no automatic deletion runs on read.
- **Analyst loop.** Ambiguous multi-source conflicts go to a human ACH queue. Feedback is explicit (`useful`, `false_positive`, `gap`) with an optional note. The app never auto-asserts intent.
- **C2PA and forensics.** `c2patool`, OCR, ASR, EXIF, perceptual hashing/reverse image search, and deepfake checks are stub slots. If enabled later, validate Trust List + CRL/OCSP + full cert chain (Interim Trust List frozen 2026-01-01); self-signed manifests can be forged. C2PA is provenance, not proof of truth.

## 10c. Part 4 handling additions

- **Platforms are reused, not rebuilt.** MISP, OpenCTI, OpenAleph/OCCRP Aleph Pro, GEM, and Climate TRACE are recorded as native integration paths with reuse rules and schema mappings. None is installed, bundled, connected, or polled in v0.4. The Part 3 spine stays authoritative for ER, provenance, ACH, anti-spoofing, and query OPSEC.
- **Everything Part 4 is a stub or reference row.** All 30 stubs and 2 reference rows return `available: false`, `records: []`. Live and Demo part4 payloads return 0 records. Demo adds no synthetic Part 4 rows; shared-spine counts come from the synthetic Part 3 demo.
- **Scope boundary.** Paid commercial feeds (tasked sub-meter imagery, dark-web stealer corpora, shipping manifests), proprietary internal telemetry, and automated strategic intent are stub-only with `mock_allowed: false`. No substitute telemetry is invented. Intent ambiguity goes to the human ACH queue.
- **2026 overrides.** ADS-B Exchange and airplanes.live are skipped for adsb.lol, OpenSky Network, adsb.fi, and AvioADSB. PatentsView is skipped (shutdown 2026-03-20) for USPTO Open Data Portal only. OpenCorporates is skipped for UK Companies House API (OGL v3.0) and Canada BODS. No Part 4 ADS-B or patent connector is live; OpenSky and adsb.fi are polled separately by the Part 7/8 flight connector.
- **OPSEC and terms.** All Part 4 platform and source slots reuse the Part 3 `LATTICE_TARGET_PROXY` gate, HMAC cache keys, and export sanitizers. Free-source quotas and licences are recorded from the Part 4 specification and were not independently verified against provider sites; verify current terms before enabling a connector. MISP is AGPLv3 and OpenCTI is Apache 2.0; integrating or distributing them carries separate obligations.

## 10d. Part 5 handling additions

- **No Part 5 source is polled.** All 21 free-source stubs, the FCC ELS/EAS manual web form slot, and the BIS rule watch return `available: false`, `records: []`. Live Part 5 has zero candidates and zero records. Demo candidates are synthetic and prefixed `Synthetic —`.
- **Paid and manual-only exclusions.** EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap stay out of automated polling (`eligible_for_automation: false`, `automated_polling: false`, `paid_or_manual_only: true`). They are stubs only and are never scraped, bought, or mocked. EOG allows manual free-account import only; VBD historically lags 45 days on the free tier.
- **Orthogonal gate.** A case is promoted only when at least 2 independent planes converge from 2 independent groups. Echo syndication (`echo_of` or `syndicated`) is ignored and does not count as another plane. Promotion creates a review lead only; it does not write Part 1 alerts or Part 2 claims and does not assert intent.
- **Mundane-cause filter.** Runs before escalation. VNP46A2 `Mandatory_Quality_Flag` must be 0 (good); flags 2 (SZA 102–108°), 3 (eclipse), 4 (aurora), and 5 (glint) suppress. SWPC Kp ≥ 5, N/R/C NOTAMs canceled/cancelled/replaced, regional maintenance windows, and regional wind also suppress. Suppressed cases route to human review.
- **Entity scope only.** Targets are limited to facility, vessel, aircraft, spectrum, company, and infrastructure. `private_individual`, `person`, unknown types, mixed sets containing them, and empty target sets are rejected. No private-individual tracking dossiers.
- **Shared spine and local cost.** Part 5 reuses Splink ER, ICS 206-01 provenance, the human ACH queue, the AIS anti-spoofing gate, query OPSEC/cache, and Part 2 SWPC Kp. Data is $0; budget local disk and bandwidth for HDF5, GeoParquet, and raster caches and clip to AOIs. No Part 5 download or API call runs in v0.5.

## 10e. Part 6 outbound handling additions

- **One guarded outbound path.** Every wired connector calls `HttpClient.fetch_with_guard(provider, url, params, ttl_s)`. Connector files have no raw HTTP get or fetch calls. A missing or invalid provider rate-limit policy raises `RateLimitConfigError` before any network call (fail closed).
- **30-minute REST baseline.** Active REST providers use `interval_seconds = 1800` or greater. The scheduler defaults to 1,800 seconds and floors lower values to 1,800. Bulk/delta policies use 86,400 seconds and are not on the REST loop.
- **Cache and conditional re-checks.** Responses are stored in `http_guard_cache` keyed by `(provider, endpoint, params_hash)`. Within TTL, cached bytes are returned without network. Re-checks send `If-None-Match` and `If-Modified-Since`; HTTP 304 reuses stored bytes as a zero-payload cache hit. Attempt state in `http_guard_state` enforces cadence even after a failed non-retryable attempt.
- **Token bucket and circuit breaker.** `api_usage_log` has `provider`, `window_start`, `req_count`, `last_429_at`, and `circuit_open_until`; counters persist across restarts. Every network attempt, including retries, consumes a token. On 429/5xx/transport failure the guard honors `Retry-After` or sleeps `base * 2^attempt + jitter`, up to 5 retries. After the failed loop, that provider is paused for 1,800 seconds; other providers continue. Health is logged to `ingest_health`.
- **No new source is wired by Part 6.** Part 6 only paces the existing live connectors. Part 7 later adds three guarded free connectors and two REST policies; Part 8 adds two more guarded free connectors and two REST policies; the other policy rows remain configuration for future adapters. Snapshot URL capture remains a manual evidence path with its own SSRF checks.

## 10f. Part 7 physical proxy handling additions

- **Strictly $0 public proxies.** Every Part 7 source has `cost_usd = 0` and `waveform_free = true`. No paid API, raw high-frequency waveform, restricted telecom, or subsea data is ingested. EMSC, USGS, SWPC, Open-Meteo, and the reused FIRMS/GDELT feeds provide summaries, indices, events, or gridded model values only.
- **Rolling baseline.** Every reading is logged to `proxy_observations` with source, metric, value, location, observed time, role, baseline statistics, raw JSON, and a synthetic flag. Baselines use up to 30 days of prior readings; a trigger requires `abs(z) > 2.5`. Until 14 distinct days accrue, documented static thresholds are used and the row is marked `static`.
- **Corroboration gate.** Single-source noise is suppressed. A candidate is promoted only when ≥2 independent domains and ≥2 sources align within 50 km and 60 min, and every disconfirmation check passes. The required alert output is `(timestamp, lat, lon, proxy_sources, confidence_score, disconfirmation_check)`.
- **Mundane-cause checks.** RF anomalies are held when global Kp >= 5 or Dst <= -50 nT, and fail closed when no fresh Kp/Dst context exists within 2 hours. Pressure spikes are held when weather-front context shows strong wind or precipitation. Shallow quakes in this tectonic AOI are weak corroboration and need another domain.
- **Demo isolation.** Part 7 demo rows are synthetic and stored only in the `demo` dataset. Live never mixes demo rows. The base demo and Part 7 seed markers refresh together so the aligned demo cluster stays stable.
- **Honest gaps.** Local GNSS/ionospheric summary (IGS/EPOS) and live AIS polling remain stubs or empty reused tables; OpenSky and adsb.fi now supply flagged flight contacts. Open-Meteo pressure is model output, not a local barometer. GDELT matching is AOI-scoped and time-window only because GDELT has no point geometry. A promoted cue is a collection lead, not confirmation of an explosion, jamming, radar interference, or attack.

## 10g. Part 8 radar proxy handling additions

- **Strictly $0 public radar and weather.** Every Part 8 source has `cost_usd = 0` and `waveform_free = true`. NEXRAD Level II is read from the AWS Open Data archive bucket with unsigned HTTPS S3 requests (the `--no-sign-request` equivalent). NWS active alerts use `api.weather.gov` with a custom User-Agent. No paid API key or restricted data is ingested.
- **Dual-polarization filter.** A radar gate is flagged only when reflectivity is at least 20 dBZ and the correlation coefficient (CC) is below 0.80, with at least one flagged gate. Only REF and RHO summaries from the first 8 bzip2 blocks and up to 360 radials are parsed per scan to keep Always Free CPU low.
- **Weather gate fails closed.** An active NWS precipitation or storm alert suppresses the candidate. Missing NWS context or context older than 90 minutes also suppresses it. Clear alert context is not proof that no rain exists.
- **Corroboration gate.** Single-source radar anomalies are suppressed. A candidate is promoted only when ≥2 independent domains and ≥2 sources align within 50 km and 60 min, and every disconfirmation check passes. The required alert output is `(timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, corroborated_sources)`.
- **NEXRAD covers CONUS only.** Target stations are `KVBX`, `KAKQ`, `KAMX`, and `KESX`. The Strait of Hormuz has no NEXRAD coverage. One radar station cannot triangulate a return; lat/lon is derived from site, azimuth, and gate range.
- **Demo isolation.** Part 8 demo rows are synthetic and stored only in the `demo` dataset. Live never mixes demo rows. The base demo and Part 8 seed markers refresh together.
- **Honest gaps.** OpenSky and adsb.fi are live flight connectors and report only possible military/government or emergency-squawk airborne contacts (aircraft on the ground are ignored unless they declare an emergency); a contact is a collection cue, not a confirmed diversion. GDELT has no point geometry and its PIR query is Hormuz-scoped, so it does not align with CONUS stations. The archive bucket is polled instead of the chunks bucket. Low-CC returns are collection cues, not confirmation of chaff, smoke, fire, or an attack.

## 10h. Part 9 context and environmental filter handling additions

- **Strictly $0 public context feeds.** Every Part 9 source has `cost_usd = 0` and `waveform_free = true`. No paid API key, raw waveform, or restricted data is ingested. IODA is open research data; FAA TFR and NGA MSI are U.S. government public data; CelesTrak GP is a public catalog; Open-Meteo air quality and lightning potential are free non-commercial APIs with attribution. EPA AirNow hourly files are public U.S. government data with no key. US NWS marine alerts are NOAA public data with no key and use a custom User-Agent.
- **Guarded cadence and caching.** Every live poll uses `fetch_with_guard` at 30 minutes or greater with TTL + ETag cache, token bucket, retries, circuit breaker, and fail-closed policy. Orbital elements and FAA/NGA notices pass a 6-hour client TTL cache to keep Always Free CPU and bandwidth small; the NWS marine alert proxy uses an 1,800 s TTL because active warnings can change quickly.
- **Observation log.** Outage, notice, lightning, satellite-pass, and air-quality readings are logged to `context_observations` with dataset, source, domain, metric, value, location, observed time, and raw JSON. Alert candidates are stored in `context_alerts`. `delete_dataset` clears both tables and the Part 9 demo seed marker.
- **2.5-sigma rule.** Outage and air-quality metrics flag only when they deviate by more than 2.5 sigma from a rolling 30-day baseline built from rows older than 24 hours. Until 14 distinct days accrue, documented static thresholds apply and the check is marked `static`. Air-quality spikes or drops must persist across recent hours.
- **False-positive filters.** Lightning proxy activity within 50 km / 30 min sets `suppressed_by = lightning`. An active geolocated TFR/MSI notice within 50 km / 60 min tags the candidate `scheduled_warned` and sets `suppressed_by = active_notice`. No covering notice gives `notice_status = unannounced`.
- **Corroboration gate.** Single-domain or single-source anomalies are suppressed. Promotion needs ≥2 independent domains and ≥2 sources within 50 km / 60 min, with no lightning or active-notice suppression. Output: `(timestamp, lat, lon, trigger_sources, suppressed_by, coverage_status, confidence_score)`. Coverage is `satellite_overhead`, `pass_scheduled`, `no_satellite_overhead`, or `unknown`.
- **Proxy honesty.** IODA is country-scoped with the AOI center as a labelled proxy point. Lightning uses the Open-Meteo model lightning-potential proxy, not observed NOAA GLM flashes; Blitzortung is excluded by its terms. CelesTrak passes use approximate two-body propagation, not a precision ephemeris. Open-Meteo air quality is model/station-assimilated, not a local regulatory sensor; EPA AirNow adds ground monitors near KVBX, KAKQ, and KESX but has no hourly rows for the AOI or KAMX. GDELT matching is AOI-scoped by time only. NGA MSI is under maintenance and returned HTTP 503; it retries at the guarded cadence. A keyless US NWS marine alert proxy covers US coastal waters at three offshore proxy points near KVBX, KAKQ, and KAMX; it has no AOI or global coverage and is not an NGA MSI replacement. OpenAQ, Cloudflare Radar, NOAA GLM, and Sentinel-5P TROPOMI stay stubs or reference slots.
- **Demo isolation.** Part 9 demo rows are synthetic and stored only in the `demo` dataset. Live never mixes demo rows. The base demo, Part 8, and Part 9 seed markers refresh together.

## 11. Analyst use

Before escalating a cue:

1. Read the data gaps and source timestamps.
2. Read the primary wire items and check whether they repeat one report.
3. Check thermal anomalies against fire, flare, and industrial-heat records.
4. Seek an independent second source type. Do not lower thresholds to manufacture convergence. In the Tradecraft view, check that the gate's independent group count is real and that syndicated copies share one group ID.
5. Check Admiralty grades, snapshot hash verification, and the ACH matrix before treating a claim as a finding. A lead ACH hypothesis is still a judgement, not proof.
6. Before accepting a GNSS-jamming or outage claim, check the Kp card. When Kp is >= 5 or the reading is stale, do not flag jamming from those cues.
7. Attribute uncertainty in plain language: "unconfirmed", "single-source", "does not meet the rule", "data gap", "tectonic seismicity", "synthetic demo".

## 12. Part 2 tradecraft rules

- **Snapshots:** capture the bytes or supplied text, store the SHA-256, and keep `captured_at`, official status, and forgeability. A verified hash proves the stored bytes are unchanged. It does not prove the page is authentic, official, or true. `official_status` and `forgeability` are analyst-entered fields.
- **SSRF protection:** snapshot URL fetches accept only `http` and `https`, resolve the host, and reject private, loopback, link-local, multicast, reserved, and unspecified addresses. Every redirect hop is re-checked, up to 3 hops. Content is capped at 5 MB.
- **Admiralty:** every claim needs an A–F source reliability grade and a 1–6 information credibility grade. The labels are defined in [multi-int.md](multi-int.md).
- **ACH:** claims are marked consistent, inconsistent, or N/A for each hypothesis. Ranking puts fewest inconsistent first, then most consistent. ACH is an aid to judgement, not a truth machine.
- **Gate:** two or more independent groups are required. A syndicated copy keeps the original group ID and counts once. Do not create a new group ID for a copy.
- **Space weather:** Kp >= 5 or stale > 60 min suppresses GNSS/RIPE-style outage cues. A storm never confirms jamming; quiet Kp never proves that jamming is absent.
- **Screening is not designation:** a synthetic or automated sanctions match is a lead. Confirm against the official OFAC or OpenSanctions record before calling an entity sanctioned.
- **Synthetic demo isolation:** the demo case uses fake names, IDs, claims, snapshots, and Kp. Demo rows stay in `demo`; live views never show them. A live snapshot capture does not create a live claim or case.

## 13. Personal data and privacy

- `Person` is a valid entity type and claims can contain personal data. The demo person is synthetic.
- For real personal data: define a lawful basis, collect the minimum fields needed, set retention and deletion rules, restrict access, and redact before publication or sharing. A DPIA may be required in some jurisdictions.
- This prototype has no authentication, role-based access, audit trail, or export/erasure workflow. Do not load real personal data into a shared or public deployment without adding those controls first.
- Snapshot content can contain personal data or copyrighted material. Capture only what the analytic task requires, store it under the same retention rules, and respect the source licence.

## 14. Known limitations

- The 0-100 score is a heuristic ordering aid, not a probability and not an ICD 203 confidence estimate.
- The brief is an automated draft. It is concise by design and can miss context. A human analyst owns the final product.
- Source coverage is partial by design and visible as gaps. The wired event feeds, SWPC Kp/Dst, Open-Meteo pressure, and OpenSky/adsb.fi flight contacts do not cover live AIS, local GNSS interference summaries, imagery, or any keyed Part 2 source. Twenty-two Part 2 register rows are reference-only; Part 7 stubs and reused-empty tables are shown as gaps.
- Everything is scoped to one AOI. Shared upstream data, translation errors, and GDELT indexing lag can affect results.
- The shadow-fleet trigger is exercised on synthetic data. It is not connected to real vessels, cables, registries, or sanctions lists.
- Ground route scoring and the MASINT ACH queue report missing inputs only; they do not compute routes or queue ACH cases.
- No authentication or audit trail exists in v0.2. Do not expose the app or database to untrusted users.
