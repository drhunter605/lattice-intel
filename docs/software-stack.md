# Software stack mapping

The build spec maps classified software layers to open-source replacements. This table states exactly what LATTICE implements, what it only maps, and how to connect the rest.

| Classified equivalent | Open-source rebuild from the spec | Status in LATTICE | Notes |
|---|---|---|---|
| Tactical chat (SIPR/JWICS mIRC, Mattermost) | Self-hosted Mattermost or Matrix (Olm/Megolm E2EE) | **Not included** | LATTICE is single-analyst. Add a Mattermost incoming webhook or Matrix bot after `_rebuild_alerts` in `backend/ingest.py` to post only `multi-source` alerts. Keep chat outside the collection path. |
| Fusion / graph / DCGS (Palantir Gotham/Gaia) | Custom web map + Neo4j Community Edition | **Partly included** | The custom web map, normalization, scoring, and API are here. Neo4j is not. SQLite stores normalized events and alerts for one PIR; export `events` and `alerts` to Neo4j if you need multi-hop graph queries. The spec names Osiris and OpenWar Intelligence as reference architectures; no code from them is copied. |
| Link analysis (IBM i2 Analyst's Notebook) | SIERRA, Maltego Casefile, or a custom browser link graph | **Partly included** | The alert detail rail has an evidence chain and an interactive SVG link graph (alert -> sources -> events -> raw links). There is no persistent graph workspace, transform library, or case file. SIERRA and Maltego are not bundled. |
| GEOINT / mission planning (ArcGIS, FalconView) | QGIS + Viewshed / Visibility Analysis over DEMs + Military Cartography Tools (`milsymbol.js`, MIL-STD-2525D / APP-6) | **Not included** | LATTICE draws a static AOI polygon, place names, and an Esri World Imagery basemap. It does not compute viewsheds, radar horizon gaps, terrain masking, or MIL-STD-2525D symbols. QGIS is the recommended offline companion: export the AOI polygon and cue coordinates as GeoJSON, then run line-of-sight and range-ring analysis there. |
| C2 / COP (GCCS-J) | ATAK / CivTAK + TAK Server (Distribution A), or ODIN (AGPL-3.0, offline-first, MIL-STD-2525C, Matrix-encrypted C2IS) | **Partly included** | LATTICE provides a browser-based common operating picture with default multi-source alerts, toggleable raw layers, and a data-gap panel. It is not ATAK, TAK Server, or ODIN. It does not emit CoT, MIL-STD-2525C, or Matrix traffic. A GeoJSON or CoT export would be the next bridge. |
| Order of battle / events (MIDB / MARS) | GDELT (15-min), ACLED (myACLED), UCDP (free API with token) | **Wired in part** | GDELT DOC 2.0 is wired for wire-velocity signals. ACLED and UCDP are reference-only and listed as baseline/validation sources. No order-of-battle units or equipment tables are included. |
| Collection management (PRISM) | CelesTrak public TLEs + pass-prediction scripts over the AOI | **Mapped only** | CelesTrak appears in the source register as `reference`. There is no TLE fetch or pass predictor. Public and commercial satellites only. |
| Briefing stack (PowerPoint) | LibreOffice, automated Markdown/HTML reports, or StoryMaps-style interactive briefs | **Included (automated output)** | The brief view is a print-ready HTML page; the same content is downloadable as Markdown. No LibreOffice or slide deck is generated. Long-form narrative sections are intentionally capped. |
| OSINT tradecraft / entity graph (Palantir Gaia, Analyst's Notebook) | FollowTheMoney-compatible entities, links, and claims; evidence snapshots; Admiralty 6×6; ACH; independent-source gate | **Included (Part 2 core)** | SQLite tables and a Tradecraft view are implemented. The shadow-fleet case is synthetic demo data; live claims cannot be posted through the API yet. See [multi-int.md](multi-int.md). |

## Proxy feed coverage in this repo

| Proxy area | Spec source | Status |
|---|---|---|
| Thermal / strike warning | NASA FIRMS VIIRS 375 m + MODIS 1 km | **Wired** (optional free `FIRMS_MAP_KEY`; keyless NOAA-20 + NOAA-21 VIIRS and MODIS global 24h CSV fallback). Never treated as a strike. |
| Seismic cross-reference | USGS Earthquake Catalog | **Wired**, keyless, M2.5+ in AOI. Weak corroboration in this tectonic AOI. |
| Internet / grid disruption | Georgia Tech IODA | **Wired**, keyless, country-level BGP/network outage events for IRN, ARE, OMN. |
| Internet disruption (second feed) | Cloudflare Radar; Georgia Tech IODA | **Part 9:** IODA is wired as the outage proxy and logs availability context; Cloudflare Radar stays a stub until a free token is supplied. See [part9.md](part9.md). |
| Context filters (Part 9) | IODA, FAA TFR WFS, NGA MSI, US NWS marine alerts, Open-Meteo air quality / lightning potential, CelesTrak GP, EPA AirNow, NOAA GLM, OpenAQ, Sentinel-5P TROPOMI | **8 wired / 4 stubs / 1 demo source.** Keyless feeds through the guard with 6-hour caches for FAA/NGA notices and orbital elements; the NWS marine proxy uses 1,800 s TTL. AirNow uses public hourly files near three CONUS stations. US NWS marine alerts cover US coastal waters only as a proxy for part of the NGA MSI gap. Lightning uses the Open-Meteo model proxy; GLM raw NetCDF and Blitzortung are not polled. See [part9.md](part9.md). |
| Narrative velocity | GDELT DOC 2.0 | **Wired**, keyless, rate-limited. One source for tiering. |
| GNSS jamming | gpsjam.org methodology (aircraft NIC aggregated onto H3 hexes) | **Not included.** No flight data or H3 code in this repo. |
| Air order of battle | adsb.lol, OpenSky Network, adsb.fi, AvioADSB (2026 override); ADS-B Exchange and airplanes.live skipped | **Part 4 slots remain reference/stub; OpenSky and adsb.fi are wired as Part 7/8 flight connectors.** See [part4.md](part4.md). |
| Maritime order of battle | AISHub or Open Waters AIS | **Not included.** The spec says not to use aisstream.io (permanent shutdown 2026-12-31; no new keys); LATTICE does not. |
| Overhead imagery / SAR | Copernicus Data Space (Sentinel-1 SAR, Sentinel-2 optical), ASF Vertex, Off-Nadir Delta | **Reference only.** The brief recommends an imagery check after a multi-source cue; it does not fetch scenes. |
| Human-verified conflict baseline | ACLED, UCDP | **Reference only.** Slower cadence; respect ACLED's non-commercial research license. |
| Collection planning | CelesTrak public TLEs | **Reference only.** No pass prediction. GP/TLE epoch diffing is also a Part 2 Space register row. |

## Part 2 multi-INT coverage

| Module | Spec sources | Status in v0.2 |
|---|---|---|
| Space / EW | NOAA SWPC Kp | **Wired**, keyless, filter state only (not an event). Kp >= 5 or stale > 60 min suppresses GNSS/RIPE-style outage cues. |
| Space | CelesTrak, SatNOGS DB, NCEI archive, gpsjam H3 method | **Reference only.** No TLE fetch, RF poll, or GNSS-jamming connector. |
| Maritime / Undersea | GFW, Equasis, Open Waters / AISHub / Digitraffic / Kystverket, Rynda / VesselFinder, GEBCO_2026, TeleGeography cable map | **Reference only.** No AIS socket, GFW poll, registry lookup, or cable geometry import. aisstream.io is excluded. |
| Ground | Copernicus DEM, ESA WorldCover, OSM Overpass, Umbra, Vantor | **Reference only.** Ground route trigger reports missing inputs; no route scoring or raster download. |
| SIGINT / RF / Cyber | RIPE Atlas, abuse.ch URLhaus / ThreatFox, KiwiSDR | **Reference only.** No RIPE v1, no URLhaus polling, no KiwiSDR scraping. |
| MASINT | EarthScope, Safecast, OpenAQ, Wyvern, Constellr | **Reference only.** Seismic input marks the MASINT ACH queue inputs as missing; it does not queue a case. |
| FININT | OpenSanctions, OFAC SDN static lists, GLEIF, US records, ICIJ | **Reference only.** Demo shadow-fleet case uses a synthetic sanctions match. No fuzzy screening or ownership resolution. |
| Tradecraft | Snapshot capture, Admiralty 6×6, ACH, 2-group gate | **Included.** Snapshots cap at 5 MB, block non-public hosts and unsafe redirects, and verify SHA-256 on read. |

## Part 3 hub coverage (v0.3)

| Area | Sources / tools named in Part 3 | Status in v0.3 |
|---|---|---|
| SOCMINT and capture | Bluesky AT Protocol, Telegram, Mastodon, Discord, TikTok, X, ArchiveBox, SingleFile, ransomware.live, RansomLook | **Stubs or reference only.** Optional TOS-compliant connector stubs are disabled by default; ArchiveBox is an optional stub. Reddit Data API is skipped. Built-in snapshot SHA-256 is the one wired path. |
| Legal, litigation, regulatory | CourtListener REST v4.7 + MCP, LegiScan, govinfo, eCFR | **Stubs or reference only.** Demo uses synthetic docket/rule/bill items; cached client is required before any real call. |
| MEDINT / BIOINT | ProMED, CDC NWSS, WHO Disease Outbreak News | **Stubs or reference only.** No health data is polled. |
| Economic, grid, hydro, trade | EIA v2, gridstatus, LBNL Queued Up, USGS WDFN, USACE CWMS/LPMS, UN Comtrade, US Census trade | **Stubs or reference only.** Demo synthetic lock/stage/trade items exercise the supply-chain trigger. |
| Media and forensics | OCR, ASR, EXIF, perceptual hash/reverse image, deepfake checks, c2patool | **Stub slots.** No engine or model bundled; no C2PA validation is run. |
| Hard-gap proxies | FCC ULS, SatNOGS, gpsjam, Umbra, Wyvern, licensed webcam/commercial slot, USPTO, CISA KEV, NVD CVE 2.0, paid CAI hooks, private layer | **Adapters stubbed.** Six `AdapterInterface` hard-gap stubs return zero records; paid CAI hooks are empty; private CSV/GeoJSON is isolated and refuses classified weapon specs. |
| Entity resolution | Splink + DuckDB Fellegi-Sunter | **Included.** `splink==4.0.17`; explicit priors by default, optional EM at >= 50 profiles, deterministic fallback if Splink is absent. |
| AIS anti-spoofing gate | Denied vs injected anomalies, gpsjam, SWPC Kp, SAR and sanctions cross-check | **Included on stored data.** No live AIS or gpsjam feed; demo uses a synthetic track. |
| Provenance and ops | ICS 206-01 fields, schema drift/429 quarantine, timestamps, hashed cache, snapshot retention, OPSEC routing, export sanitizers, analyst queue, cross-domain triggers | **Included.** No external feed is polled; live Hub stays empty where nothing is wired. |

## Part 4 additions (v0.4)

| Area | Sources / platforms named in Part 4 | Status in v0.4 |
|---|---|---|
| Threat intel platforms | MISP (AGPLv3, v2.5), OpenCTI (Apache 2.0, native MISP connector to STIX 2.1 GraphQL) and free IOC feeds (CIRCL, abuse.ch, CISA KEV, OTX) | **Reuse slots stubbed.** No MISP server, OpenCTI graph, or IOC feed is connected. Do not rebuild the core IOC graph. |
| Document / leak cross-reference | OpenAleph (DARC fork), OCCRP Aleph Pro | **Reuse slots stubbed.** FollowTheMoney-compatible vault, OCR/index of scanned PDFs and spreadsheets, and cross-reference of names, phones, tax IDs are described only. No vault or leak corpus. |
| Energy and industrial | GEM GIPT (Sept 2026), GEM Ownership Tracker (Nov 2026), Climate TRACE v5.14.0 | **Reuse slots stubbed.** GEM 31,000+ assets and 27,000+ entities (PermID, LEI, ownership trees); Climate TRACE monthly emissions (901M assets, 11,575 power plants) with beta API kept low-volume and plant-activity proxy when filings lag. No download or API call. |
| Non-US corporate / UBO | UK Companies House API (OGL v3.0), Canada BODS; OpenCorporates skipped | **Stubs/reference.** UK officers and PSC filings, Canada federal beneficial ownership. OpenCorporates free access is narrow and Essentials starts at £2,250/yr. |
| R&D, biotech, macro | OpenAlex (CC0), Crossref, Semantic Scholar, arXiv, ClinicalTrials.gov v2, PubMed, openFDA, World Bank, HDX HAPI, ReliefWeb | **Stubs.** No API calls. Key/contact env slots declared; Semantic Scholar and PubMed keys advised. |
| Network exposure and cloud EO | Shodan InternetDB, GreyNoise, crt.sh, RIPEstat, RIPE RIS, Microsoft Planetary Computer (STAC + NASA HLS v2.0 COGs) | **Stubs.** No queries. Planetary Computer data free; Azure compute paid only if used and not used here. |
| ADS-B override | adsb.lol (500 keyless/day, 1,000 free key/day, 7,200/day with feeder; ODbL 1.0), OpenSky Network, adsb.fi, AvioADSB | **Part 4 reference/stubs; OpenSky and adsb.fi are wired in Part 7/8.** ADS-B Exchange and airplanes.live skipped. AvioADSB adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks; no datalink text collected. |
| Patent override | USPTO Open Data Portal only; PatentsView skipped | **Stub.** PatentsView shut down 2026-03-20; Part 3 `uspto_odp` note updated. |
| Scope boundary | Paid commercial feeds, proprietary internal telemetry, automated strategic intent | **Stubs only.** No records, no substitute telemetry, no mock. Human ACH queue handles ambiguity. |
| Shared spine | Splink ER, ICS 206-01 provenance, ACH queue, anti-spoofing, query OPSEC | **Reused from Part 3.** No second scorer, schema, queue, gate, or OPSEC wrapper. |

## Part 5 mosaic coverage (v0.5)

| Area | Sources / join keys named in Part 5 | Status in v0.5 |
|---|---|---|
| Hidden tech / test programs | FCC ELS/EAS (manual forms), FAA Aircraft Registry, SAM.gov (replaces FPDS.gov 2026-02-24), USAspending.gov, EU TED v3, UK Find a Tender | **Stubs/manual.** FCC is manual only (no official REST API, no paid wrapper). SAM/TED/FTS/registry slots return zero records; no query. |
| Industrial / unreported output | NASA TEMPO, ESA Sentinel-5P, NASA Black Marble VNP46A2, EIA API v2 (EIA-930), EPA ECHO REST | **Stubs.** No Earthdata/CDSE/EIA/ECHO request. Quality flags and mundane-cause suppression are implemented in the evaluator only. |
| Military tests and closures | NGA MSI, FAA NMS API, OurAirports, AWC Data API, SkyLink Free; EOG VNF/VBD excluded | **Stubs + exclusion.** No NGA/FAA/weather request. EOG is manual-only and out of automated polling. |
| Sanctions / shadow supply chains | Trade.gov CSL, UK Sanctions List, BIS 50% rule watch | **Stubs/reference.** No CSL/UKSL fetch. BIS rule suspended through 2027-01-10; ownership tracing stays on the graph. |
| Ground changes before news | HeiGIT ohsome 2.0, ohsome-planet | **Stub.** No API key or PBF conversion. v1/OSHDB dead after 2026-11-30. |
| Tempo proxies | Google Popular Times and Strava Global Heatmap excluded; SAM.gov sudden-solicitation bursts only | **Excluded stubs.** No scrape, no paid lookup, no mock. |
| Join patterns and guardrails | 5 join patterns; orthogonal gate, mundane-cause filter, entity scope, local cost | **Included on synthetic demo data.** Live returns 0 candidates. 10 synthetic demo candidates: 5 promoted, 4 mundane held, 1 needs more planes. |
| Shared spine | Splink ER, ICS 206-01 provenance, ACH queue, AIS gate, query OPSEC, SWPC Kp | **Reused.** No second engine. |

## Part 6 rate limiting and cadence (v0.6)

| Area | Rule | Status in v0.6 |
|---|---|---|
| Uniform cadence | Active REST polling at 30 minutes or greater; never faster unless a bulk/delta drop | **Included.** Scheduler default and floor are 1,800 seconds. |
| Shared HTTP client | `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` used by every adapter; no raw connector HTTP calls | **Included.** FIRMS, USGS, EMSC, GDELT, IODA, SWPC Kp/Dst, Open-Meteo pressure, flights, NEXRAD/NWS, and Part 9 context feeds use the guard (19 connectors across 17 wired policy rows; `nws_marine` reuses `nws_api`). |
| Local caching | TTL + ETag/Last-Modified keyed by `(provider, endpoint, params_hash)`; 304 is a zero-payload cache hit | **Included.** SQLite `http_guard_cache` and `http_guard_state`. |
| Token bucket | Per-provider fixed window persisted across restarts | **Included.** `api_usage_log` with `provider`, `window_start`, `req_count`, `last_429_at`, `circuit_open_until`. |
| Backoff and circuit breaker | Honor Retry-After; else base * 2^attempt + jitter; max 5 retries; one failed loop opens a 30-minute provider circuit | **Included.** Circuit status is logged to `ingest_health`; other providers continue. |
| Bulk / delta preference | Daily bulk/delta feeds for adsb.lol, Trade.gov CSL, UK Sanctions List, FCC ULS, OFAC SDN, FAA Aircraft Registry, CelesTrak | **Policy only.** 7 bulk/delta rows at 86,400 s; no bulk job is wired. |
| Named active REST rules | CourtListener v4, NVD 2.0, OpenSky, adsb.fi, URLhaus v2, FIRMS, GDELT, EIA v2, UN Comtrade, Climate TRACE, PubMed, Semantic Scholar, EMSC, Open-Meteo, NEXRAD Level II, NWS Context API | **Policy rows.** FIRMS, GDELT, USGS, IODA, SWPC Kp/Dst, EMSC, Open-Meteo, OpenSky, adsb.fi, NEXRAD, and NWS are wired; the other REST rows are stubs at 1,800 s. Total: 26 policies (19 REST, 7 bulk/delta). |
| Fail closed | Missing rate-limit config refuses to poll | **Included.** Raises `RateLimitConfigError` before network; no provider is contacted. |

## Part 7 physical proxy coverage (v0.7)

| Area | Sources named in Part 7 | Status in v0.7 |
|---|---|---|
| Ionospheric / RF disturbance | NOAA SWPC Kp and Kyoto Dst; EPOS/IGS hourly local summary | **Kp/Dst wired** as global storm context; **IGS/EPOS stub** (no keyless endpoint wired). Local GNSS scintillation metric exists in the engine and demo; live local RF coverage is a gap. |
| Acoustic / blast detection | USGS and EMSC seismic summaries; Open-Meteo 15-minute surface pressure, wind, precipitation | **Wired, guarded, $0.** Event summaries and gridded model pressure only; no waveforms. NOAA NWS (US-only) and OpenWeather (needs key) are not used. |
| Cross-domain fusion | Part 3 AIS gate, NASA FIRMS, GDELT DOC 2.0; OpenSky, adsb.fi | **Reused/read-only** for AIS, FIRMS, GDELT; **OpenSky and adsb.fi flight connectors are wired**. 50 km / 60 min alignment, ≥2 independent domains and ≥2 sources. |
| Baseline and alert logic | `proxy_observations`, `proxy_alerts`, rolling 30-day baseline | **Included.** `> 2.5σ` trigger; static thresholds until 14 distinct days; disconfirmation checks; suppressed single-source noise; output tuple required by the spec. |
| Part 7 screen | 3 modules, 12-row register, baselines, observations, alerts, suppressed candidates, guardrails, schema | **Included.** Demo has one promoted six-domain cue and one suppressed seismic candidate; Live stays empty until guarded collection logs readings. |

## Part 8 radar proxy coverage (v0.8)

| Area | Sources named in Part 8 | Status in v0.8 |
|---|---|---|
| Dual-polarization filter | NEXRAD Level II on AWS Open Data (`unidata-nexrad-level2`) | **Wired, guarded, $0.** Unsigned S3 REST (the `--no-sign-request` equivalent). First 8 bzip2 blocks and up to 360 radials per scan. The chunks bucket is documented as a slot; the deprecated `noaa-nexrad-level2` bucket is not used. |
| Weather gate | NWS Context API active alerts by point | **Wired, guarded, $0.** Custom User-Agent required. Active precipitation or storm alerts suppress radar candidates; missing or stale context (>90 min) fails closed. |
| Cross-domain fusion | OpenSky, adsb.fi flight connectors; NASA FIRMS; GDELT DOC 2.0 | **OpenSky and adsb.fi are wired; FIRMS/GDELT are reused.** 50 km / 60 min alignment, ≥2 independent domains and ≥2 sources. GDELT has no point geometry and is AOI-scoped by time only. |
| Alert logic | `radar_observations`, `radar_alerts`, dual-pol filter | **Included.** Reflectivity >= 20 dBZ and CC < 0.80; disconfirmation checks; suppressed single-source and weather-affected returns; output `(timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, corroborated_sources)`. |
| Part 8 screen | 2 modules, 7-row register, four target stations, radar/weather rows, alerts, suppressed candidates, guardrails, schema | **Included.** Demo has one promoted KVBX cluster and two suppressed candidates; Live shows real scans after guarded collection. |

## Why the new UI and not ODIN / ATAK?

The spec allows ODIN, TAK, or a lightweight web map. A browser console was chosen because it needs no server install, runs beside the FastAPI process, and makes the fusion logic and its caveats visible in one place. TAK or ODIN would be a better fit if the requirement grows to field users, offline-first operation, or encrypted tactical chat. In that case keep LATTICE as the ingestion and scoring service and publish selected alerts to the COP as CoT or GeoJSON.

## Practical integration order

1. **Mattermost or Matrix notification:** post multi-source alerts and data-gap changes to a watch channel.
2. **Neo4j export:** create `Source`, `Event`, `Alert`, and `Place` nodes plus `CONTRIBUTED_TO` edges. The API already returns stable event and alert IDs.
3. **CelesTrak pass prediction:** an offline script that reads the static AOI and the latest alert coordinates and writes candidate pass windows into the brief's "Next collection" section.
4. **Second outage feed:** Cloudflare Radar connector in the `outage` category. Two outage feeds would still share the `outage` category, so tiering stays category-based; add a per-source independence check before treating them as two corroborating types.
5. **Imagery handoff:** deep links to Copernicus Browser or ASF Vertex using the alert footprint and time window.
6. **GEOINT enrichment:** QGIS viewshed and range rings on free DEMs, stored as static reference layers, not live telemetry.
7. **COP bridge:** CoT or GeoJSON export for ATAK, ODIN, or another map client.
8. **First keyed Part 2 feeds:** Global Fishing Watch for encounters / loitering / SAR, Equasis for IMO -> owner, and OFAC or OpenSanctions for screening. Add an authenticated write path for entities, links, and claims before loading live rows.
9. **Reference geometry:** TeleGeography cable geometry, GEBCO terrain, ESA WorldCover, and OSM Overpass. Keep them as static layers, separate from live telemetry.
10. **Filter consumers:** a GNSS-jamming or RIPE Atlas read-only connector that checks the stored SWPC Kp state before raising an outage cue.
11. **Snapshot retention and access control:** add authentication, an audit log, retention limits, and deletion before handling real personal data or restricted material.

## Licensing of external tools

LATTICE's own code is MIT. Tools listed above are not distributed here, so their licenses do not apply to this repository. If you integrate them, review their current terms: for example, ODIN is AGPL-3.0 per the spec, Neo4j Community has its own license, and Mattermost, Matrix, QGIS, SIERRA, and Maltego each have separate terms. Source-data terms are in [data-sources.md](data-sources.md); Part 2 source access and licences (GFW non-commercial, Vantor CC BY-NC 4.0, ICIJ ODbL / CC BY-SA, Umbra and Wyvern CC BY 4.0, GLEIF and Safecast CC0, OFAC public domain) are in [multi-int.md](multi-int.md); Part 3 access, licences, and proxy rules are in [part3-hub.md](part3-hub.md); Part 4 platform reuse, source quotas, licences, and scope rules are in [part4.md](part4.md); Part 5 source access facts, exclusions, join patterns, and guardrails are in [part5.md](part5.md); Part 6 provider policies, guard rules, and schema are in [part6.md](part6.md); Part 7 free-proxy modules, baselines, alert tuple, and limits are in [part7.md](part7.md); Part 8 radar stations, dual-pol filter, weather gate, and limits are in [part8.md](part8.md).
