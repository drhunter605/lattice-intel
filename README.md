# LATTICE

**Open-source all-source fusion cockpit.** One priority intelligence requirement (PIR), one normalized event schema, two confidence tiers, and an automated daily brief. A Part 2 tradecraft layer adds FollowTheMoney-compatible entities, links, and claims, evidence snapshots, Admiralty ratings, an ACH matrix, an independence gate, and an SWPC Kp filter. A Part 3 Hub adds the remaining OSINT verticals, legal proxies behind hard-gap adapter stubs, Splink entity resolution, an AIS anti-spoofing gate, ICS 206-01 claim provenance, ops plumbing, a human ACH queue, and four cross-domain triggers. Part 4 adds free threat-intel, leak, energy, corporate, research, network, and EO slots on the same spine, reuses MISP, OpenCTI, OpenAleph/Aleph Pro, GEM, and Climate TRACE, and applies the 2026 ADS-B and patent overrides. Part 5 adds free mosaic triangulation across bureaucracy, physics, movement, and ownership, with 23 source slots, 5 cross-plane join patterns, and mandatory guardrails. Part 6 adds one guarded HTTP client with a 30-minute REST cadence, tuple-keyed TTL + ETag cache, persistent token bucket, Retry-After and exponential backoff, a 30-minute circuit breaker, a daily bulk/delta lane, and fail-closed rate-limit config. Part 7 adds free-tier cross-domain physical proxy fusion: SWPC Kp/Dst, USGS/EMSC seismic summaries, and Open-Meteo surface pressure are logged to proxy_observations for rolling 30-day baselines; anomalies above 2.5 sigma (static thresholds before 14 days) stay suppressed unless 2 or more independent domains align within 50 km and 60 minutes. Part 8 adds a free-tier weather radar particulate and chaff proxy: NEXRAD Level II from the AWS Open Data archive bucket (unsigned S3 requests) and NWS active alerts are polled at 30 minutes; high reflectivity (>= 20 dBZ) with low correlation coefficient (CC < 0.80) and no active weather alert is promoted only when 2 or more independent domains align within 50 km and 60 minutes. It uses public proxy feeds only: no classified sensors, raw intercepts, or classified weapons tables. Part 9 adds free-tier digital heartbeats, leading indicators, and environmental filters: IODA outage summaries, FAA TFR and NGA MSI notices, a keyless US NWS marine alert proxy for US coastal waters, a keyless Open-Meteo lightning-potential filter, CelesTrak GP satellite pass coverage, keyless Open-Meteo air-quality proxies at seven monitored points, and keyless EPA AirNow ground monitors near three CONUS stations. Readings log to context_observations; outage and air-quality readings flag at 2.5 sigma from a rolling 30-day baseline (static thresholds before 14 days); lightning within 50 km / 30 min and active notices suppress matching cues; promotion needs 2 or more independent domains within 50 km / 60 min. Strictly $0 public feeds.

Repository: [github.com/drhunter605/lattice-intel](https://github.com/drhunter605/lattice-intel)

![LATTICE common operating picture](docs/screenshot-cop.png)

## What is in this repository

This is the fusion, link-analysis, and briefing core of the stack described in the build spec. It is a working vertical slice, not a bundle of every external tool.

| Layer | What this repo does |
|---|---|
| One PIR | PIR-01 asks whether a disruptive maritime security event is developing in the Strait of Hormuz corridor in the last 24 hours. |
| Ingestion | Wired connectors for NASA FIRMS (VIIRS 375 m), USGS and EMSC earthquakes, GDELT DOC 2.0, Georgia Tech IODA, NOAA SWPC Kp/Dst (space-weather context/filter), Open-Meteo surface pressure, and free context feeds: IMF PortWatch, ReliefWeb (when `RELIEFWEB_APPNAME` is set), NOAA NDBC/CO-OPS, FAA NAS, Norfolk Fire-Rescue calls (Socrata), GDACS, NASA EONET, and the OFAC SDN watchlist. A separate scheduler process polls them. |
| Normalization | Every item maps to one event schema: `source`, `observed_at`, `freshness_seconds`, `confidence_tier`, `url`, plus optional point geometry. |
| Corroboration | Point clusters use a 50 km / 6 h rule. A transparent 0-100 score and two tiers (`unconfirmed`, `multi-source`). |
| Map UI | Leaflet map with Esri World Imagery, raw signal layers, multi-source alert rings, layer toggles, and a 24 h activity strip. |
| Link analysis | Evidence chain and an SVG link graph from each alert to its normalized source events. |
| Briefing | Typed HTML brief with print/PDF support and a downloadable Markdown edition. |
| Tradecraft (Part 2) | FollowTheMoney-compatible entity / link / claim tables, SHA-256 snapshots, Admiralty 6×6, ACH matrix, 2-group independence gate, shadow-fleet / space / ground / MASINT triggers, and a 23-source multi-INT register (1 wired, 22 reference-only). |
| Hub (Part 3) | 44-row vertical source register (1 wired: snapshot SHA-256; 28 stubs; 13 reference; 1 empty paid-CAI hook; 1 private layer), 6 hard-gap adapter stubs with legal proxies, Splink + DuckDB entity resolution, AIS anomaly/deception gate, ICS 206-01 provenance, schema-drift/429 quarantine, hashed cache, OPSEC routing and export sanitizers, human analyst queue, and 4 cross-domain triggers. No Part 3 external feed is polled. |
| Additions (Part 4) | 32-row register (30 stubs, 2 reference; 0 new wired), 6 OSS platform reuse slots (MISP, OpenCTI, OpenAleph, OCCRP Aleph Pro, GEM, Climate TRACE), 2026 ADS-B and patent overrides, 3 scope-boundary stubs, and reuse of the Part 3 spine. No Part 4 external source is polled. |
| Mosaic (Part 5) | 23-row register (21 stubs, 1 manual FCC ELS/EAS, 1 reference BIS rule watch; 0 polled), 5 cross-plane join patterns, 3 paid or manual-only sources excluded from automated polling (EOG, Google Popular Times, Strava), orthogonal/mundane-cause/entity-scope guardrails, 6 reused spine items, and 10 synthetic demo candidates (5 promoted, 4 mundane held, 1 needs more planes). No Part 5 source is polled. |
| Cadence (Part 6) | 44 provider policies: 37 active REST at 30 minutes or greater and 7 bulk/delta at daily cadence. One `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` wraps every connector. SQLite TTL + ETag cache, persistent token bucket in `api_usage_log`, Retry-After/backoff up to 5 retries, 30-minute circuit breaker logged to `ingest_health`, and fail-closed missing configs. |
| Proxy fusion (Part 7) | 12-row free-proxy register: 7 wired (`swpc_kp`, `swpc_dst`, `usgs_quake`, `emsc_quake`, `open_meteo_pressure`, `opensky`, `adsb_fi`), 3 reused (`part3_ais_gate`, `firms_viirs`, `gdelt_doc`), 1 stub (`igs_ionosphere`), 1 synthetic demo source. Every poll runs through the Part 6 guard at 30 minutes. 2.5σ rolling 30-day baseline (static thresholds before 14 days), 50 km / 60 min correlation, ≥2 independent domains and ≥2 sources, disconfirmation checks, and the required alert output tuple. No paid API, raw waveform, restricted telecom, or subsea data. |
| Radar proxy (Part 8) | 7-row free-radar register: 4 wired (`nexrad_level2`, `nws_alerts`, `opensky`, `adsb_fi`), 2 reused (`firms_viirs`, `gdelt_doc`), 0 stubs, 1 synthetic demo source. NEXRAD Level II comes from the AWS Open Data archive bucket with unsigned S3 requests; NWS active alerts use a custom User-Agent. Dual-pol filter (reflectivity >= 20 dBZ, CC < 0.80), weather gate fails closed, 50 km / 60 min alignment, ≥2 independent domains and ≥2 sources. Output: `(timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, corroborated_sources)`. |
| Context (Part 9) | 16-row free-context register: 11 wired (`ioda`, `ooni`, `faa_tfr`, `nga_msi`, `nws_marine`, `lightning_potential`, `celestrak`, `open_meteo_air`, `airnow`, `noaa_goes`, `noaa_drap`), 4 stubs (`cloudflare_radar`, `noaa_glm`, `openaq`, `sentinel5p_tropomi`), 1 synthetic demo source. Every catalog source carries a `source_role` (`direct_observation`, `derived_measurement`, `model_prediction`, `official_report`, `context_only`). Strictly $0 feeds through the Part 6 guard at 30 minutes; 6-hour TTL caches for FAA/NGA notices and orbital elements, and 1,800 s TTL for the NWS marine proxy. 2.5σ rolling 30-day baseline (static thresholds before 14 days), 50 km / 30 min lightning filter, 50 km / 60 min active-notice filter, coverage status (`satellite_overhead`, `pass_scheduled`, `no_satellite_overhead`, `unknown`), ≥2 independent domains and ≥2 sources. Output: `(timestamp, lat, lon, trigger_sources, suppressed_by, coverage_status, confidence_score)`. |
| Demo mode | A synthetic, clearly labelled dataset that refreshes when older than six hours. It includes a synthetic shadow-fleet exercise, synthetic Part 3 vertical items, ER alias profiles, AIS track, analyst queue, and timeline, plus 10 synthetic Part 5 mosaic candidates. Part 4 adds no synthetic rows. Part 6 is a control-plane view with no synthetic records. Part 7 seeds 30 synthetic baseline days, one aligned six-domain cluster, and one suppressed single-source seismic anomaly. Part 8 seeds one promoted KVBX cluster, one single-source KAKQ anomaly, one weather-suppressed KAMX anomaly, and one clear KESX scan. Part 9 seeds IODA/air-quality baselines, one promoted KVBX air-quality cluster (radar + overhead satellite), one lightning-suppressed KAMX cluster, and one active-notice-suppressed KESX cluster (`scheduled_warned`). |
| Tests | 165 unit and API tests, with no network calls. |

### Mapped, not bundled

The spec maps several layers to external open-source tools. This repo does **not** install or bundle them:

- Mattermost or Matrix for tactical chat.
- Neo4j Community for a persistent graph database. SQLite is enough for one PIR; the event/alert tables are easy to export to Neo4j.
- QGIS, viewshed plugins, and `milsymbol.js` for GEOINT and MIL-STD-2525D / APP-6 symbols.
- ODIN, ATAK / CivTAK, or TAK Server for C2 / COP.
- SIERRA or Maltego Casefile for deeper link analysis.
- CelesTrak pass prediction, Copernicus Data Space, ASF Vertex, and Off-Nadir Delta for overhead collection.
- Cloudflare Radar, ACLED, and UCDP connectors. They are in the source register as `reference` and are not in the live loop.
- Keyed Part 2 sources (Global Fishing Watch, Equasis, OpenSanctions, ICIJ, AIS, imagery, RIPE Atlas, EarthScope, Safecast / OpenAQ, abuse.ch) and the CelesTrak / GEBCO / WorldCover bulk datasets. NOAA SWPC Kp and the OFAC SDN watchlist are wired; the demo shadow-fleet case is synthetic.
- All Part 3 external sources: CourtListener, LegiScan, govinfo, eCFR, ProMED, CDC NWSS, WHO DON, EIA, gridstatus, LBNL, USGS WDFN, USACE CWMS/LPMS, Comtrade, Census, ransomware.live, RansomLook, ArchiveBox, FCC ULS, SatNOGS, gpsjam, Umbra, Wyvern, USPTO, CISA KEV, NVD, media/forensic pipelines, c2patool, Bluesky/Telegram/Mastodon/Discord/TikTok/X, and paid CAI. They stay stubs, reference rows, empty hooks, or isolated private-layer slots; Reddit Data API is skipped for new builds.
- All Part 4 external sources and platforms: MISP, OpenCTI, CIRCL, abuse.ch, CISA KEV, OTX, OpenAleph, OCCRP Aleph Pro, GEM GIPT/Ownership Tracker, Climate TRACE, UK Companies House, Canada BODS, OpenAlex, Crossref, Semantic Scholar, arXiv, ClinicalTrials.gov v2, PubMed, openFDA, World Bank, HDX HAPI, ReliefWeb, Shodan InternetDB, GreyNoise, crt.sh, RIPEstat, RIPE RIS, Microsoft Planetary Computer, OpenSky Network, adsb.fi, AvioADSB, and USPTO Open Data Portal. They are stubs or reference rows in Part 4; no Part 4 platform is installed, bundled, or polled. OpenSky and adsb.fi are polled separately by the Part 7/8 flight connector. ReliefWeb is polled separately as a live context feed when `RELIEFWEB_APPNAME` is set. Skipped: ADS-B Exchange, airplanes.live, OpenCorporates, and PatentsView.
- All Part 5 sources: FCC ELS/EAS, FAA Aircraft Registry, SAM.gov, USAspending.gov, EU TED v3, UK Find a Tender, NASA TEMPO, ESA Sentinel-5P, NASA Black Marble, EIA API v2, EPA ECHO, NGA MSI, FAA NMS, OurAirports, AWC Data API, SkyLink Free, EOG VNF/VBD, Trade.gov CSL, UK Sanctions List, BIS 50% rule watch, HeiGIT ohsome 2.0, Google Popular Times, and Strava Global Heatmap. All are stubs, manual slots, or rule watches; no Part 5 source is polled. EOG, Google Popular Times, and Strava are excluded from automated polling and are never scraped or mocked.

See [docs/software-stack.md](docs/software-stack.md) for the full mapping, [docs/multi-int.md](docs/multi-int.md) for the Part 2 tradecraft layer, [docs/part3-hub.md](docs/part3-hub.md) for Part 3, [docs/part4.md](docs/part4.md) for Part 4, [docs/part5.md](docs/part5.md) for Part 5, [docs/part6.md](docs/part6.md) for Part 6, [docs/part7.md](docs/part7.md) for Part 7, [docs/part8.md](docs/part8.md) for Part 8, [docs/part9.md](docs/part9.md) for Part 9, and [docs/missing-data.md](docs/missing-data.md) for live data that could not be obtained. A fresh-eyes review and feed upgrade backlog is in [docs/upgrade-review.md](docs/upgrade-review.md). The staged plan for multiple regions, global watch feeds, and hot-zone packs is in [docs/multi-region-plan.md](docs/multi-region-plan.md) (proposed, not implemented).

## Screens

| Alert detail + evidence chain | Daily brief |
|---|---|
| ![Alert detail with evidence chain](docs/screenshot-detail.png) | ![Daily brief](docs/screenshot-brief.png) |

| Tradecraft view (Part 2) | Live Kp filter and captured snapshot |
|---|---|
| ![Tradecraft entity graph, ACH matrix and triggers](docs/screenshot-tradecraft.png) | ![Live tradecraft view with SWPC Kp and captured snapshot](docs/screenshot-tradecraft-live.png) |

| Hub view (Part 3) | Cross-domain triggers |
|---|---|
| ![Hub hero with register and provenance summary](docs/screenshot-hub.png) | ![Four cross-domain trigger cards firing on synthetic demo data](docs/screenshot-hub-triggers.png) |

![Analyst ACH queue and synthetic vertical items](docs/screenshot-hub-queue.png)

| Hub live view (empty where not wired) | Method and sources view |
|---|---|
| ![Hub live view showing zero vertical items and honest gaps](docs/screenshot-hub-live.png) | ![Method and sources view](docs/screenshot-method.png) |

| Part 4 additions and overrides | Part 4 live view |
|---|---|
| ![Part 4 view with shared spine, OSS platform cards, overrides and scope stubs](docs/screenshot-part4.png) | ![Part 4 live view showing zero records and honest gaps](docs/screenshot-part4-live.png) |

| Part 5 mosaic triangulation | Part 5 live view |
|---|---|
| ![Part 5 view with join patterns, guardrails, candidates and exclusions](docs/screenshot-part5.png) | ![Part 5 live view showing zero records and honest gaps](docs/screenshot-part5-live.png) |

| Part 6 rate limits and cadence | Part 6 live local state |
|---|---|
| ![Part 6 view with guardrails, cadence, provider policies, cache and health](docs/screenshot-part6.png) | ![Part 6 live view with local guard state and fail-closed rules](docs/screenshot-part6-live.png) |

| Part 7 physical proxy fusion | Part 7 live view |
|---|---|
| ![Part 7 view with free proxy modules, alert logic and synthetic baseline summary](docs/screenshot-part7.png) | ![Part 7 live view with zero observations and honest gaps](docs/screenshot-part7-live.png) |

| Part 8 weather radar proxy | Part 8 live view |
|---|---|
| ![Part 8 view with dual-pol filter, target stations and promoted KVBX alert](docs/screenshot-part8.png) | ![Part 8 live view with radar scans, weather gate and honest gaps](docs/screenshot-part8-live.png) |

## Quick start

Requires Python 3.12 (3.11 should also work) and network access for the map tiles.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional: add a free FIRMS_MAP_KEY for a smaller area query
uvicorn backend.main:app --host 0.0.0.0 --port 3005
```

Open `http://localhost:3005`. The app starts in **Demo** mode so the workflow is visible without keys. Switch to **Live** and press **Collect live** to poll the wired public feeds (FIRMS, USGS, EMSC, GDELT, IODA, NOAA SWPC Kp/Dst, Open-Meteo surface pressure, NEXRAD Level II, NWS alerts, and US NWS marine alerts), or press **Collect live** from Demo mode. The **Tradecraft** tab shows the synthetic shadow-fleet case in Demo mode and the live Kp filter plus any captured snapshots in Live mode. The **Hub** tab shows the Part 3 layer: in Demo it exercises every trigger and cluster with synthetic, labelled records; in Live it is empty where no adapter is wired and lists the gaps. The **Part 4** tab shows the OSS platform reuse slots, the 2026 overrides, skipped sources, scope-boundary stubs, and the 32-row register; both Demo and Live return zero Part 4 records. The **Part 5** tab shows the 5 join patterns, guardrails, 2026 changes, synthetic demo candidates, paid/manual exclusions, shared-spine reuse, and the 23-row register; live mode has no candidates and no records. The **Part 6** tab shows the 7 outbound guards, the 30-minute cadence and retry baseline, the named provider rules, the 26-provider rate-limit registry, usage counters, health, cache, and schema. The **Part 7** tab shows the free proxy modules, rolling baselines, mobile dashboard alerts with the required output tuple and disconfirmation checks, suppressed single-source candidates, recent `proxy_observations`, guardrails, and the 12-row register; Demo has one promoted six-domain cue and one suppressed seismic candidate, while Live is empty until collection runs. The **Part 8** tab shows the dual-pol filter, NWS weather gate, four target NEXRAD stations, promoted and suppressed radar returns, filter logic and schema, recent radar/weather rows, guardrails, and the 7-row register; Demo has one promoted KVBX cluster and two suppressed candidates, while Live shows real scans once collection runs.

### Scheduled collection

The UI never polls feeds directly. Run the scheduler as a separate process:

```bash
python -m backend.scheduler --once     # one collection cycle, then exit
python -m backend.scheduler            # poll every INGEST_INTERVAL_SECONDS (default 1800, floored to 1800)
```

The API endpoint `POST /api/ingest` runs the same job synchronously and is what the **Collect live** button calls. Part 6 paces each provider through the guard: a manual repeat inside the 30-minute window uses the cache, not a new provider poll. A slow GDELT response can make a run take about 40 seconds on a shared IP.

### Put it online with Render (free)

The repository includes `render.yaml`, a Render Blueprint for one free Python web service.

1. Sign in at [render.com](https://render.com) with GitHub.
2. Choose **New → Blueprint** and select `drhunter605/lattice-intel`.
3. Click **Apply**. Render installs the requirements, runs `uvicorn backend.main:app --host 0.0.0.0 --port $PORT`, checks `/api/health`, and gives you a public HTTPS link.
4. Open the link. On a new instance the page starts a live collection by itself when the stored data is empty or older than two hours. Press **Run collection** at any time for a fresh run.

Free plan limits to expect:

- The service sleeps after 15 minutes with no visitors. The next visit takes about a minute to wake it. The page then collects live data again if the stored data is empty or over two hours old.
- The local filesystem is temporary. The database can reset on restart, redeploy, or sleep, so live data starts empty after a cold start.
- The site has no login by default. To protect it, set `LATTICE_ACCESS_PASSWORD` and `LATTICE_REQUIRE_LOGIN=1` in the Render dashboard under the service's **Environment** tab. Any username works. `GET /api/health` stays open for Render's health check.
- Collection runs in the background. The page shows progress (`Collecting 12/28…`) and you can refresh safely while it runs. If a run reports a failure, refresh the page to check the stored data.

## Configuration

Copy `.env.example` to `.env`. All values are optional.

| Variable | Default | Purpose |
|---|---|---|
| `LATTICE_DB_PATH` | `data/lattice.db` | SQLite database path. |
| `FIRMS_MAP_KEY` | empty | Optional free NASA FIRMS MAP_KEY. Without it, FIRMS uses the keyless global 24h CSV fallback (NOAA-20 VIIRS, NOAA-21 VIIRS, and MODIS; about 13.7 MB total, 6-hour cache). A key enables the smaller AOI-bbox query. Get one at [firms.modaps.eosdis.nasa.gov/api/map_key](https://firms.modaps.eosdis.nasa.gov/api/map_key/). |
| `GDELT_QUERY` | Hormuz / tanker / shipping terms | GDELT DOC 2.0 query string. Respect GDELT's one-request-per-five-seconds courtesy limit. |
| `INGEST_INTERVAL_SECONDS` | `1800` | Scheduler interval. Values below 1800 are floored to 1800 by Part 6. |
| `REQUEST_TIMEOUT_SECONDS` | `25` | HTTP client timeout per request. |
| `SNAPSHOT_RETENTION_DAYS` | `365` | Retention cap used by the manual snapshot prune helper. |
| `OPS_CACHE_TTL_SECONDS` | `3600` | Default TTL for hashed HTTP response cache. |
| `LATTICE_CACHE_SALT` | `lattice-local-cache` | HMAC salt for cache keys. Change for shared use. |
| `LATTICE_TARGET_PROXY` | empty | Opt-in egress proxy for sensitive target lookups. Empty blocks sensitive lookups before any network call. |
| `LATTICE_PRIVATE_LAYER_DIR` | `data/private` | Isolated directory for user-supplied CSV/GeoJSON layers. |
| `LATTICE_ER_EM` | `0` | Set `1` to enable Splink EM (needs >= 50 profiles; unstable on tiny data). |
| `LATTICE_ENABLE_SOCIAL_STUBS` | `0` | Marks optional social stubs as enabled; still no network requests are made. |
| `ARCHIVEBOX_URL`, `ARCHIVEBOX_API_KEY` | empty | Optional ArchiveBox capture slot; still a stub in v0.4. |
| `MISP_URL`, `MISP_API_KEY`, `OPENCTI_URL`, `OPENCTI_TOKEN`, `OPENCTI_MISP_CONNECTOR_ID`, `OPENALEPH_URL`, `OPENALEPH_API_KEY`, `ALEPH_PRO_URL`, `ALEPH_PRO_API_KEY`, `GEM_DATA_URL`, `GEM_API_KEY`, `CLIMATE_TRACE_API_KEY`, `COMPANIES_HOUSE_API_KEY`, `CANADA_BODS_URL` | empty | Optional Part 4 platform/registry slots. Setting them marks a slot `configured`; no connector is enabled and no request is sent in v0.4. |
| `OPENALEX_MAILTO`, `CROSSREF_MAILTO`, `SEMANTIC_SCHOLAR_API_KEY`, `NCBI_API_KEY`, `HDX_HAPI_APP_IDENTIFIER`, `RELIEFWEB_APPNAME`, `GREYNOISE_API_KEY`, `PC_SDK_SUBSCRIPTION_KEY`, `OPENSKY_USERNAME`, `OPENSKY_PASSWORD`, `AVIOADSB_API_KEY`, `OTX_API_KEY` | empty | Optional Part 4 free-source keys/contact fields. All Part 4 sources stay disabled stubs in v0.4. |
| `SAM_GOV_API_KEY`, `EARTHDATA_TOKEN`, `CDSE_TOKEN`, `EIA_API_KEY`, `FAA_NMS_CLIENT_ID`, `FAA_NMS_CLIENT_SECRET`, `SKYLINK_API_KEY`, `TRADE_GOV_CSL_API_KEY`, `OHSOME_API_KEY` | empty | Optional Part 5 free-source slots. Setting them marks a slot `configured`; no connector is enabled and no request is sent in v0.7. EOG, Google Popular Times, and Strava are excluded and have no credential slots. |
| `LATTICE_RETRY_BASE_SECONDS`, `LATTICE_MAX_RETRIES`, `LATTICE_CIRCUIT_COOLDOWN_SECONDS` | `2`, `5`, `1800` | Part 6 guard defaults: exponential backoff base, retry cap (5 retries after the first attempt), and circuit cooldown. The 30-minute REST cadence and 1,800-second scheduler floor are not lowered by env. |
| `LATTICE_MAX_RETRY_WAIT_SECONDS` | `30` | Longest wait the guard sleeps for a `Retry-After` reply. A provider that asks for a longer wait fails that feed and pauses it instead of stalling the run. |
| `LATTICE_MIN_429_RETRY_SECONDS` | `5` | Shortest retry delay after an HTTP 429 with no `Retry-After` header. |
| `LATTICE_MAX_CIRCUIT_WAIT_SECONDS` | `86400` | Cap for a long `Retry-After`. The guard holds the circuit open for the requested wait, so a daily quota reset is not polled again after 30 minutes. |
| `LATTICE_FETCH_WORKERS` | `6` | Number of feeds fetched in parallel in one collection. Results are stored in the normal connector order. Set `1` for sequential fetching. |
| `LATTICE_ACCESS_PASSWORD` | empty | Optional shared password for the whole site (HTTP Basic; any username works). It only applies when `LATTICE_REQUIRE_LOGIN` is `1`. `GET /api/health` stays open. |
| `LATTICE_REQUIRE_LOGIN` | empty | Set to `1` to turn on the password login. The login also needs a non-empty `LATTICE_ACCESS_PASSWORD`. |

## Data modes

- **Demo** uses synthetic signals built relative to the current time. Every screen, the brief, and the API label the data as synthetic. Demo rows never mix with live rows. Demo also seeds one synthetic shadow-fleet case (5 entities, 4 links, 6 claims, 6 snapshots, 5 independent groups, synthetic Kp 2.0) and synthetic Part 3 records (12 vertical items, 10 ER profiles -> 3 clusters, 9 AIS track points -> 2 anomalies, 1 analyst queue item, 3 timeline entries, synthetic gpsjam inactive state).
- **Live** uses results stored by the ingestion job. On a fresh database it is empty until collection runs. Skipped, empty, and failed feeds are stored as ingest runs and exposed as data gaps. Live tradecraft starts with no claim graph; the SWPC Kp state and snapshots captured through the API are the only live Part 2 data in v0.3. Live Hub starts with no vertical records, AIS tracks, ER alias profiles, or analyst queue items; all six hard-gap adapters return stub results with zero records. Part 4 adds no rows in either mode: its 30 stubs and 2 reference rows return zero records, and its shared-spine counts are read from Part 3 Hub. Part 5 demo adds 10 synthetic `Synthetic —` cross-plane candidates (5 promoted, 4 mundane held, 1 needs more planes) as review leads only; no Part 1 alert or Part 2 claim is written. Part 5 live has 0 candidates and 0 records: all 23 slots return zero records, and EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling. Part 6 is a control-plane view present in both modes: it shows the guard configuration and local SQLite counters, health, and cache state without polling any provider.

On a database created before v0.2/v0.3, the demo seed detects missing tradecraft or Part 3 rows and re-seeds the demo dataset on startup.

A typical live run from this environment returned 40 GDELT wire items, 8 FIRMS thermal clusters from the keyless global 24h CSV fallback (7 stored events after upsert), no USGS events above M2.5, no IODA country event, and a quiet NOAA SWPC Kp reading (about 0.7). GDELT becomes one **unconfirmed** AOI-scoped signal group, not a multi-source alert. A single feed cannot create a multi-source tier without a located anchor. The Kp state is stored separately for the space-weather filter.

## PIR-01 and the scoring rule

**Question:** Is a disruptive maritime security event developing in the Strait of Hormuz corridor within the last 24 hours?

- **AOI:** approximately 24-28 N, 54-59 E. The static AOI polygon and gazetteer are reference data, not telemetry.
- **Lookback:** 24 hours.
- **Tiers:**
  - `unconfirmed`: one raw feed spike, or only one corroborating source type.
  - `multi-source`: two or more independent source types inside **50 km** and **6 hours**.
- **Point anchors:** FIRMS thermal clusters and USGS earthquakes.
- **AOI-scoped feeds:** GDELT and IODA have no point geometry. They attach to a point cluster by time only. If they cannot attach, each feed becomes its own unconfirmed AOI-scoped signal group.
- **Thermal rule:** a thermal anomaly is never classified as a strike. It may be a wildfire, gas flare, or industrial heat.
- **Seismic rule:** the AOI is in the Zagros-Makran fold belt. Shallow earthquakes are common, so seismic counts as weak corroboration (weight 8 instead of 22) and cannot create a multi-source tier on its own.
- **Score (max 100):** category weights (thermal 24, seismic 22 or 8 in this AOI, outage 20, wire 16) + convergence 14 + proximity 6 / 3 + recency 8 / 5 / 2. Multiple items from one feed count once for tiering.

Full details are in [docs/architecture.md](docs/architecture.md) and [docs/data-handling.md](docs/data-handling.md).

## Part 2 tradecraft layer

| Piece | What it does in v0.2 |
|---|---|
| Schema | SQLite tables `entities`, `links`, `claims`, `snapshots`, `ach_cases`, `environment_state`, each scoped to `demo` or `live`. Entities use `Person`, `Company`, `Vessel`, `Satellite`, `Facility`, `Wallet`, `Domain`; links use `OWNS`, `OPERATES`, `TRANSFERRED_TO`, `SANCTIONED_BY`, `CONJUNCTION_WITH`, `RESOLVES_TO`. |
| Snapshots | `POST /api/snapshots?mode=live` captures supplied text or a public URL, stores the bytes with SHA-256, and blocks private / loopback / reserved hosts on every redirect hop. Metadata includes `captured_at`, hash, official status, and forgeability. |
| Admiralty | Every claim carries an A–F source-reliability grade and a 1–6 information-credibility grade. |
| ACH | Claims are scored Consistent / Inconsistent / N/A against each hypothesis. Ranking puts fewest inconsistent claims first; ties go to more consistent claims. |
| Gate | Requires 2+ distinct `independent_group_id` values. A syndicated copy keeps the group ID and counts once. |
| Space filter | NOAA SWPC planetary K index (1-min JSON, keyless) is stored as state, not an event. Kp >= 5, fresh within 60 min, marks the filter active and suppresses GNSS/RIPE-style outage cues. Quiet Kp never confirms jamming. |
| Other triggers | Shadow-fleet requires 2+ independent behavior groups, cable/transfer context, owner link, sanctions signal, and a passing gate. Ground route reports missing terrain inputs when FIRMS thermal and GDELT wire cues coexist. MASINT lists missing EarthScope / Safecast / OpenAQ / fault-history inputs. |
| Synthetic case | Demo mode ships `case-demo-shadowfleet`: MV SABLE HORIZON (synthetic), Tideway Maritime Holdings Ltd (synthetic), fake IDs, a syndicated duplicate claim, six hashed text snapshots, and a passing gate. It is an exercise, not real intelligence. |
| Register | 23 Part 2 source rows; 1 wired (SWPC), 22 reference-only, with access, licence, and handling notes. No aisstream.io, no RIPE Atlas v1, no KiwiSDR scraping. |

Full details, trigger rules, and limits: [docs/multi-int.md](docs/multi-int.md).

## Part 3 hub layer

| Piece | What it does in v0.3 |
|---|---|
| Source register | 44 rows across 17 modules: 1 wired (built-in snapshot SHA-256), 28 stubs, 13 reference, 1 empty paid-CAI hook, 1 private layer. Only `snapshot_sha256` is wired. Reddit Data API is skipped for new builds. |
| Hard-gap adapters | Six `AdapterInterface` stubs for clandestine HUMINT, restricted SIGINT/ELINT/FISINT, persistent sub-meter imagery/FMV, physical TECHINT, paid CAI, and friendly tracks/classified specs. Each maps to open legal proxies or empty hooks; every stub returns `available: false`, `records: []`. |
| Legal proxies | CourtListener/think-tank/testimony/debrief notes; FCC ULS/SatNOGS/gpsjam reference; Umbra/Wyvern open data + optional licensed imagery slot; USPTO/CISA KEV/NVD CVE 2.0 (CPE + CNA affected blocks before enabling); paid CAI empty hooks; isolated private CSV/GeoJSON layer that refuses classified-weapon-spec markers. |
| Entity resolution | `splink==4.0.17` + DuckDB Fellegi-Sunter (`fs-priors-v1`; optional EM with `LATTICE_ER_EM=1` and >= 50 profiles). Normalizes scripts/transliteration, DBAs, hop flags, IMO/MMSI/LEI/CIK. Stores `match_prob` and reversible cluster IDs; never merges `entities` rows. |
| Anti-spoofing gate | Tags AIS anomalies as `denied` (dropout) or `injected` (tight loop, teleportation/impossible speed, displacement). Cross-checks gpsjam state and SWPC Kp; if interference is active, downgrades to `interference_affected`. High-priority review needs injected motion outside interference + unmatched SAR + sanctions hit. Not proof of intent. |
| Provenance | ICS 206-01 fields on claims: `src_descriptor`, `summary_statement`, `permanent_url_or_store`, `retained_until` (>= 365 days for bottom-line findings), `archive_hash`, `bias_note`, `ai_model_limits`. AI/CV tags require `model_version`, `confidence`, and `fitness`. |
| Ops | Schema check and quarantine for silent drift and HTTP 429; `fetched_at` vs `raw_observed_at` lag; HMAC-keyed JSON cache; snapshot retention/prune helper; sensitive target lookups blocked without `LATTICE_TARGET_PROXY`; export sanitizer strips cookies/tokens/auth headers. |
| Analyst loop | Ambiguous multi-source conflicts route to a human ACH queue with PIR feedback (`useful`, `false_positive`, `gap`) and an optional note. The app never auto-asserts intent. |
| Cross-domain triggers | Supply-chain choke, cyber-to-physical, regulatory pre-signal (appends to entity timeline), and deception check. Demo exercises all four with synthetic records; live stays empty and honest. |
| Hub screen | Hero summary, triggers, provenance, ER clusters, AIS gate, analyst queue, vertical items, hard gaps, connector stubs, ops, timeline, and register. |

Full details, rules, and limits: [docs/part3-hub.md](docs/part3-hub.md).

## Part 4 free additions and 2026 overrides

| Piece | What it does in v0.4 |
|---|---|
| Source register | 32 rows across 11 modules: 30 stubs and 2 reference rows (`abusech_ioc`, `cisa_kev`). 0 new wired connectors. No Part 4 source is polled. |
| OSS platform reuse | Six `AdapterInterface` platform slots: MISP (AGPLv3, v2.5), OpenCTI (Apache 2.0, native MISP connector to STIX 2.1 GraphQL), OpenAleph (DARC fork, FollowTheMoney-compatible vault), OCCRP Aleph Pro, GEM (GIPT Sept 2026; Ownership Tracker Nov 2026), and Climate TRACE (v5.14.0, beta API low-volume). Each records its native path, reuse rule, schema mapping, and spine targets; every slot returns zero records. Do not rebuild core IOC graphs, leak indexes, energy inventories, or emissions estimators. |
| 2026 ADS-B override | Replaces Part 1 ADS-B Exchange. Uses adsb.lol (updated reference: 500 keyless/day, 1,000 free key/day, 7,200/day with feeder; ODbL 1.0 + daily GitHub archives), OpenSky Network (400 anon / 4,000 registered / 8,000 feeder credits/day; non-commercial), adsb.fi (1 req/sec; personal non-commercial), and AvioADSB (100/day anon; 10k/month contributor; adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks). Part 4 keeps these as stub slots; OpenSky and adsb.fi are wired as Part 7/8 flight connectors. Skipped: ADS-B Exchange and airplanes.live. |
| 2026 patent override | Part 3 `uspto_odp` note updated: USPTO Open Data Portal only. PatentsView API is skipped because it shut down 2026-03-20. Still a stub; no patent query. |
| Other skipped source | OpenCorporates (free only for qualifying journalists/NGOs/academics; Essentials starts at £2,250/yr for 500 calls/mo). Use UK Companies House API (OGL v3.0; officers, PSC filings), Canada BODS, and GLEIF LEI. |
| Scope boundary | Stub-only slots for paid commercial feeds (tasked sub-meter imagery, dark-web stealer corpora, shipping manifests), proprietary internal telemetry, and automated strategic intent. No records, no substitute telemetry, no mock; intent stays with the human ACH queue. |
| Shared spine | Reuses Part 3 Splink ER, ICS 206-01 provenance, ACH queue, anti-spoofing gate, and query OPSEC. No second scorer, schema, queue, gate, or HTTP/cache wrapper is added. |
| Part 4 screen | Hero summary, gaps, shared-spine reuse cards, six OSS platform cards, override groups with applied-register checks, skipped sources, scope-boundary stubs, and full register. Both Demo and Live show 0 Part 4 records. |

Full details, quotas, and limits: [docs/part4.md](docs/part4.md).

## Part 5 free mosaic triangulation

| Piece | What it does in v0.5 |
|---|---|
| Source register | 23 rows across 6 modules: 21 stubs, 1 manual web form (FCC ELS/EAS), and 1 reference rule watch (BIS 50% rule). 18 slots are eligible for automation later; 0 are polled now. |
| Excluded from automated polling | EOG VNF/VBD (paid programmatic access since 2026-06-01; manual free-account import only; VBD lags 45 days on free tier), Google Popular Times (not in Places API New; paid third-party lookups), and Strava Global Heatmap (no API; manual logged-in tiles, rolling 12-month window). Stubs only; no scrape, paid lookup, or mock. |
| Join patterns | 5 patterns: testbed (`geo_radius`, `date_window`, `mode_s_hex`, `n_number`), facility output (`lat_lon`, `hour_day`, `permit_id`), closure corridor (`polygon`, `valid_time`), evasion chain (`fuzzy_name`, `lei_imo`, `dark_ais_sar`), and early build (`h3_cell`, `changeset_ts`). |
| Guardrails | Orthogonal gate requires ≥2 independent planes from 2 independent groups; echo syndication is ignored. Mundane-cause filter checks VNP46A2 `Mandatory_Quality_Flag` (0 good; 2 SZA 102–108°, 3 eclipse, 4 aurora, 5 glint), SWPC Kp ≥5, N/R/C NOTAMs canceled/cancelled/replaced, maintenance window, and regional wind. Entity scope only: facility, vessel, aircraft, spectrum, company, infrastructure; private individuals are rejected. Local data cost $0; budget disk/bandwidth for HDF5/GeoParquet/raster caches and clip to AOIs. |
| Demo outcomes | 10 synthetic candidates: 5 promoted (one per pattern), 4 mundane-cause holds, 1 needs-more-planes hold (echo only), 0 scope rejected. Promoted cases are review leads only. |
| 2026 changes | FPDS.gov moved into SAM.gov on 2026-02-24; ohsome v1/OSHDB shut down after 2026-11-30 and v2 needs a free key; UKSL is the sole UK source since 2026-01-28; BIS 50% rule suspended through 2027-01-10; EOG paid programmatic access; Google/Strava excluded; FAA NMS not self-serve; NGA product changes. |
| Shared spine | Reuses Splink ER, ICS 206-01 provenance, human ACH queue, AIS anti-spoofing gate, query OPSEC/cache, and Part 2 SWPC Kp. No second engine. |
| Part 5 screen | Hero summary, gaps, join patterns, guardrails, 2026 changes, expandable candidates, paid/manual exclusions, shared-spine reuse, and full register. Live has 0 candidates. |

Full details, access facts, and limits: [docs/part5.md](docs/part5.md).

## Part 6 rate limiting and 30-minute cadence

| Piece | What it does in v0.6 |
|---|---|
| Uniform cadence | Every active REST provider uses 1,800 seconds or greater. The scheduler defaults to 1,800 seconds and floors lower intervals to 1,800. Bulk/delta feeds run once daily (86,400 seconds). |
| Shared HTTP client | `backend/http_guard.py` exposes `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` and a module-level wrapper. All twelve wired connectors use it; connector files have no raw HTTP get/fetch calls. |
| Local cache (TTL + ETag) | Responses persist in `http_guard_cache` keyed by `(provider, endpoint, params_hash)`. Within TTL the cache is returned without network. Re-checks send `If-None-Match` / `If-Modified-Since`. HTTP 304 reuses stored bytes with `not_modified: true` and zero new payload. |
| Token bucket | `api_usage_log` has exactly `(provider, window_start, req_count, last_429_at, circuit_open_until)`. Every network attempt, including retries, consumes one token; counters persist across restarts. |
| Backoff + circuit breaker | On 429/5xx/transport failure, honor `Retry-After`; otherwise sleep `base * 2^attempt + jitter`, up to 5 retries. After the failed loop, pause only that provider for 1,800 seconds and log `circuit_open` in `ingest_health`. |
| Provider rules | 17 active REST policies at 1,800 s: CourtListener v4, NIST NVD 2.0, abuse.ch URLhaus v2, EIA API v2, UN Comtrade, Climate TRACE, PubMed, Semantic Scholar, plus wired NASA FIRMS, OpenSky, adsb.fi, USGS, IODA, SWPC Kp/Dst, EMSC, Open-Meteo pressure, NEXRAD Level II, and NWS alerts. 7 bulk/delta policies at 86,400 s: adsb.lol, Trade.gov CSL, UK Sanctions List, FCC ULS, OFAC SDN, FAA Aircraft Registry, CelesTrak. |
| Fail closed | A missing or invalid rate-limit entry raises `RateLimitConfigError` before any network call. No provider without a valid policy is polled. |
| Part 6 screen | Hero summary, gaps, 7 guard cards, cadence/retry baseline, provider rules, 24-row registry with health/usage/cache, `api_usage_log`, `ingest_health`, cache stats, and schema. |

Full details and limits: [docs/part6.md](docs/part6.md).

## Part 7 cross-domain physical proxy fusion

| Piece | What it does in v0.7 |
|---|---|
| Proxy modules | Module 1 (RF/ionospheric): SWPC Kp/Dst context plus a local GNSS scintillation metric; flags localized anomalies without a global storm. Module 2 (acoustic/blast): USGS/EMSC seismic summaries and Open-Meteo 15-minute pressure, wind, and precipitation; flags shallow tremors or pressure spikes absent a weather front. Module 3: fuses flagged anomalies with flight diversions, Part 3 AIS gaps, FIRMS thermal, and GDELT within 50 km / 60 min. |
| Baseline and threshold | Every reading is logged to `proxy_observations`. Alerts trigger only when a metric deviates `> 2.5σ` from its rolling 30-day prior baseline. Until 14 distinct days accrue, static thresholds are used and the observation is marked `static`. |
| Corroboration and output | Single-source noise is suppressed. Promotion needs ≥2 independent domains and ≥2 sources aligned within 50 km / 60 min and a passing disconfirmation check. Output: `(timestamp, lat, lon, proxy_sources, confidence_score, disconfirmation_check)`. |
| Free inputs only | 7 wired, 3 reused, 1 stub, 1 demo source; all `$0` and waveform-free. OpenSky and adsb.fi report only possible military or emergency-squawk flight contacts. Open-Meteo is keyless model pressure (not a local barometer). EMSC is event summaries only. No paid API, raw waveform, restricted telecom, or subsea data. |
| Part 7 screen | Hero summary, gaps, mobile dashboard alerts with tuple and disconfirmation checks, suppressed candidates, module cards, rolling baselines, alert logic/schema, recent observations, guardrails, and 12-row register. Demo shows one promoted six-domain cue and one suppressed seismic candidate; Live shows whatever the guarded polls store. |

Full details and limits: [docs/part7.md](docs/part7.md).

## Part 8 weather radar particulate and chaff proxy

| Piece | What it does in v0.8 |
|---|---|
| Config and engine | `backend/part8_config.py`, `part8_engine.py`, `part8_seed.py`, `part8.py`. Two modules, four domains (`radar`, `air`, `thermal`, `news`), 7-source register, 6 guardrails. |
| Radar data | NEXRAD Level II on AWS Open Data, archive bucket `unidata-nexrad-level2`, unsigned S3 REST (`--no-sign-request` equivalent). The chunks bucket is documented as a slot; the deprecated `noaa-nexrad-level2` bucket is not used. |
| Weather gate | NWS Context API active alerts by point with a custom `User-Agent`. Active precipitation or storm alerts suppress radar candidates; missing or stale context (>90 min) fails closed. |
| Target stations | `KVBX` Vandenberg SFW, `KAKQ` Hampton Roads/Norfolk, `KAMX` South Florida/Homestead, `KESX` Nellis AFB/Nevada range. NEXRAD covers CONUS only; no Hormuz coverage. |
| Filter and fusion | Reflectivity >= 20 dBZ and CC < 0.80; 50 km / 60 min alignment; >= 2 domains and >= 2 sources; disconfirmation checks; output `(timestamp, station_id, lat, lon, cc_value, reflectivity_dbz, corroborated_sources)`. |
| Part 8 screen | Hero summary, gaps, promoted alert tuple and checks, suppressed returns, four-station table, module cards, filter logic/schema, recent radar/weather rows, guardrails, and 7-row register. Demo shows one promoted KVBX cluster and two suppressed candidates; Live shows real scans after collection. |

Full details and limits: [docs/part8.md](docs/part8.md).

## Part 9 digital heartbeats, leading indicators & environmental filters

Part 9 adds five free context modules on the same guarded spine. It polls IODA outage summaries, FAA TFR WFS notices, NGA MSI warnings, keyless US NWS marine alerts for US coastal waters, Open-Meteo air quality and lightning potential, EPA AirNow public hourly ground-monitor files, and CelesTrak GP elements. Readings are logged to `context_observations`; fused candidates are logged to `context_alerts`. Outage and air-quality metrics flag at 2.5σ from a rolling 30-day baseline (static thresholds before 14 days). Lightning within 50 km / 30 min or an active geolocated TFR/MSI notice within 50 km / 60 min suppresses matching candidates. Promotion needs ≥2 independent domains and ≥2 sources within 50 km / 60 min. The output tuple is `(timestamp, lat, lon, trigger_sources, suppressed_by, coverage_status, confidence_score)`.

| Part 9 screen | Hero summary, gaps, promoted alert tuple and checks, suppressed candidates, 7 monitored locations, 6 module cards, rolling baselines, thresholds/schema, recent context rows, guardrails, and 13-row register. Demo shows one promoted KVBX cluster and two suppressed candidates (lightning at KAMX, active notice at KESX); Live shows real readings after collection. |
| --- | --- |

Full details and limits: [docs/part9.md](docs/part9.md).

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Health and version. |
| `GET` | `/api/overview?mode=demo\|live` | PIR, metrics, alerts, unconfirmed signals, raw events, runs, source register, and data gaps. |
| `GET` | `/api/events?mode=demo\|live` | Raw normalized events in the 24 h lookback. |
| `POST` | `/api/ingest` | Run live ingestion synchronously, rebuild live alerts, return the connector summary and live overview. |
| `POST` | `/api/ingest/start` | Start one live collection in the background and return at once. If a run is already active, returns its current progress. |
| `GET` | `/api/ingest/status` | Progress and result of the current or latest background collection (`status`, `done`, `total`, `current_source`, `summary`). |
| `GET` | `/api/brief?mode=demo\|live` | Typed brief sections, Markdown, method note, and word count. |
| `GET` | `/api/brief.md?mode=demo\|live` | Markdown download. |
| `GET` | `/api/tradecraft?mode=demo\|live` | Part 2 entities, links, claims, snapshot metadata, ACH, gate, Kp summary, triggers, multi-INT register, and gaps. |
| `GET` | `/api/hub?mode=demo\|live` | Part 3 payload: provenance, vertical items, hard gaps, connector stubs, register, ER clusters, AIS gate, triggers, analyst queue, timeline, ops, gaps, and caveats. |
| `GET` | `/api/part4?mode=demo\|live` | Part 4 payload: shared-spine reuse, OSS platform slots, 32-row register, 2026 overrides, skipped sources, scope-boundary stubs, gaps, and caveats. |
| `GET` | `/api/part5?mode=demo\|live` | Part 5 payload: 23-row register, 3 excluded sources, 5 join patterns, evaluated candidates, guardrails, 2026 changes, shared-spine reuse, gaps, and caveats. |
| `GET` | `/api/part6?mode=demo\|live` | Part 6 payload: 32 provider policies, cap/cadence settings, guardrails, usage log, health, cache stats, schema, gaps, and caveats. |
| `GET` | `/api/part7?mode=demo\|live` | Part 7 payload: modules, thresholds, 12-row register, rolling baselines, observations, promoted alerts, suppressed candidates, disconfirmation checks, schema, gaps, and caveats. |
| `GET` | `/api/part8?mode=demo\|live` | Part 8 payload: modules, dual-pol thresholds, 7-row register, target stations, radar/weather rows, promoted alerts, suppressed candidates, disconfirmation checks, schema, gaps, and caveats. |
| `GET` | `/api/part9?mode=demo\|live` | Part 9 payload: modules, monitored locations, satellites, 13-row register, thresholds, rolling baselines, context observations, promoted alerts, suppressed candidates, disconfirmation checks, schema, gaps, and caveats. |
| `POST` | `/api/entity-resolution/run?mode=demo\|live` | Re-run Splink ER. Live mode builds profiles only from real stored entities and stays empty when none exist. |
| `POST` | `/api/analyst/queue/{item_id}/feedback?mode=demo\|live` | Save PIR feedback (`useful`, `false_positive`, or `gap`) with an optional note. |
| `POST` | `/api/snapshots?mode=live` | Capture a snapshot from `url` and/or supplied `text`; returns 201 with SHA-256 and verification. |
| `GET` | `/api/snapshots/{hash}?mode=...` | Snapshot metadata and hash verification. |
| `GET` | `/api/snapshots/{hash}/content?mode=...` | Raw stored snapshot bytes. |
| `GET` | `/api/meta` | PIR, scoring constants, source register, and caveats. |
| `GET` | `/api/pir` | PIR definition. |

Interactive API docs are at `/docs` when the server is running.

## Tests

```bash
.venv/bin/pytest -q
```

Current result: **151 passed** (the prior 143-test suite plus 8 tests for automatic-region context/merge, unified Part 7/8/9 alerts, GDACS, NASA EONET, OFAC SDN watchlist, adsb.lol live, and new source/guard rows). Tests use an isolated temporary SQLite database. Connector HTTP calls are stubbed, so the suite does not touch the network.

## Project layout

```text
backend/
  config.py        PIR, AOI, scoring constants, source registers, env
  models.py        NormalizedEvent, Entity, Link, Claim, Snapshot schemas
  normalize.py     distance, compass, freshness, and time helpers
  db.py            SQLite tables and queries (Part 1 + Part 2)
  scoring.py       clustering, tiering, scoring, leftover AOI-scoped groups
  seed.py          synthetic demo dataset
  tradecraft_seed.py synthetic shadow-fleet demo case
  tradecraft.py    Admiralty, ACH, independence gate, triggers, payload
  part3_config.py  Part 3 source register, hard-gap descriptors, env
  adapters.py      AdapterInterface, hard-gap/platform/capture stubs, private layer loader
  provenance.py    ICS 206-01 completeness, retention, AI-limit checks
  entity_resolution.py Splink + DuckDB Fellegi-Sunter, reversible clusters
  adversarial.py   AIS anomaly detector, deception cross-check gate
  opsec.py         sensitive lookup routing, HMAC cache, export sanitizers
  ops.py           schema drift, quarantine, timestamps, cache/storage payload
  part3_seed.py    synthetic Part 3 demo records and conflict queue
  part3.py         Hub payload, cross-domain triggers, ER runner, feedback
  part4_config.py  Part 4 register, OSS platform descriptors, overrides, scope boundary
  part4_adapters.py Part 4 platform/source/scope stubs and zero-record guard
  part4.py         Part 4 payload and shared-spine reuse view
  part5_config.py  Part 5 register, join patterns, guardrails, 2026 changes
  part5_adapters.py Part 5 source stubs, exclusions, zero-record guard
  part5_seed.py    synthetic Part 5 mosaic candidates
  part5.py         Part 5 join evaluator, guardrails, and shared-spine payload
  http_guard.py    shared outbound guard: cadence, cache, bucket, retries, circuit
  part6_config.py  Part 6 provider policies, guardrails, and schema map
  part6.py         Part 6 guard status payload
  part7_config.py  Part 7 modules, metrics, thresholds, source register, guardrails, schema
  part7_engine.py  rolling/static baselines, disconfirmation checks, 50 km / 60 min fusion
  part7_seed.py    synthetic Part 7 baseline and demo anomalies
  part7.py         proxy observation logging, analysis runner, Part 7 payload
  part8_config.py  Part 8 radar stations, thresholds, source register, guardrails, schema
  part8_engine.py  dual-polarization filter, weather gate, cross-domain fusion engine
  part8_seed.py    synthetic Part 8 demo radar and weather rows
  part8.py         radar observation logging, analysis runner, Part 8 payload
  part9_config.py  Part 9 locations, satellites, thresholds, source register, guardrails, schema
  part9_engine.py  rolling baseline, lightning/notice filters, coverage, cross-domain fusion engine
  part9_seed.py    synthetic Part 9 demo context rows
  part9.py         context observation logging, analysis runner, Part 9 payload
  snapshots.py     URL/text capture, SHA-256, SSRF checks
  ingest.py        live job, overview assembly, data gaps
  brief.py         typed HTML sections + Markdown brief
  main.py          FastAPI app and static console
  scheduler.py     separate collection loop
  connectors/      FIRMS, USGS, EMSC, GDELT, IODA, SWPC Kp, SWPC Dst, Open-Meteo pressure
frontend/
  index.html       console shell
  styles.css       interface and print styles
  app.js           map, rendering, state, interactions
  vendor/leaflet/  vendored Leaflet 1.9.4
  assets/fonts/    vendored Manrope, IBM Plex Mono, Instrument Serif
tests/             unit and API tests (no network)
docs/              architecture, multi-INT tradecraft, Part 3 hub, Part 4 additions, Part 5 mosaic, Part 6 cadence, Part 7 proxy fusion, Part 8 radar proxy, Part 9 context filters, software mapping, data sources, handling rules
data/              SQLite database (gitignored)
```

## Scope and limits

- This is a prototype for **one PIR** and one AOI. Changing the PIR means editing `backend/config.py`, the connectors' AOI usage, and the gazetteer.
- The score is a transparent heuristic, not a probability that an event occurred. Multi-source means independent feeds agree; it does not prove intent or attribution.
- GDELT can rate-limit or be slow. USGS and IODA may legitimately return no events in the AOI.
- The live job runs sequentially in one thread. Part 6 bounds retries and circuit state; there is no work queue or backfill. Events older than seven days are pruned on each live run.
- The brief is concise but not a formal ICD 203 product. A human analyst must review every item before use.
- The map uses Esri World Imagery through a public tile endpoint; check Esri's terms for your use. A self-hosted or offline map is not included.
- **Part 2 is a tradecraft core, not full multi-INT coverage.** Only NOAA SWPC Kp is wired from the 23-row Part 2 register. Keyed maritime, finance, imagery, RF, and MASINT feeds are reference-only. The shadow-fleet case is synthetic demo data; live claims and entities cannot be posted through the API yet.
- **Part 3 makes hard gaps visible, not filled.** Only the built-in snapshot SHA-256 is wired from the 44-row Part 3 register. CourtListener, LegiScan, eCFR, ransomware.live, CISA KEV, NVD, USACE LPMS, USGS WDFN, Comtrade/Census, FCC ULS, USPTO, MEDINT, grid/hydro, and forensic pipelines are stubs or reference-only. No live AIS, gpsjam, SAR/optical scene, paid CAI, or commercial imagery is polled; the AIS gate runs on synthetic demo track points only. No C2PA validation is executed. The Kpler 36.3% figure is cited from the spec and was not independently verified here. Splink priors are judgment values, not calibrated probabilities, and EM is optional/unstable on tiny data.
- **Part 4 reuses platforms; it does not connect them.** All 30 Part 4 stubs and 2 reference rows return zero records. MISP, OpenCTI, OpenAleph, OCCRP Aleph Pro, GEM, and Climate TRACE are described, not installed or bundled. Free-source quotas and licences are recorded from the spec and were not independently verified against provider sites. No ADS-B provider, patent API, corporate registry, network-exposure API, or Planetary Computer STAC query is polled. No paid commercial feed, proprietary internal telemetry, or automated strategic intent is accepted or mocked.
- **Part 5 runs only synthetic demo joins.** All 23 Part 5 slots return zero records; 0 are polled. EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling and never scraped, bought, or mocked. The 10 demo candidates are synthetic review drills; promotion does not write Part 1 alerts or Part 2 claims and never asserts intent. Free-source quotas, 2026 changes, and licences are recorded from the spec and were not independently verified against provider sites. No provider API, Earthdata/CDSE/TEMPO/Black Marble download, NGA/FAA query, or ohsome conversion is executed.
- **Part 6 paces all wired outbound calls; Part 7 wires three new free connectors; Part 8 wires two more; Part 9 wires seven more.** Nineteen live connectors use the guard across 17 wired policy rows (SWPC Kp and Dst share one; the NWS weather gate and marine proxy share `nws_api`); the 15 other policy rows are configuration for future adapters and send no request. Provider quotas and practical limits were taken from the Part 6 specification and were not independently verified against provider sites. The guard enforces cadence before every network attempt, including manual **Collect live** presses; a repeat inside 30 minutes uses the cache. Snapshot URL capture remains a manual evidence path with its own SSRF checks.
- **Part 9 is a free-tier context and filter layer, not a sensor feed.** NGA MSI is under maintenance and returned HTTP 503; the connector is wired and retries at the guarded cadence. A keyless US NWS marine alert proxy covers US coastal waters at three offshore proxy points near KVBX, KAKQ, and KAMX only; it does not cover the AOI or global maritime warnings and does not replace NGA MSI. Lightning uses the keyless Open-Meteo model lightning-potential proxy, not observed NOAA GLM flashes; Blitzortung is excluded by its terms. CelesTrak pass windows use approximate two-body propagation, not a precision ephemeris. EPA AirNow is wired through keyless public hourly files for three CONUS stations and has no hourly rows for the AOI or KAMX. OpenAQ, Cloudflare Radar, and Sentinel-5P TROPOMI need free keys or downloads and stay stubs. Rolling live baselines need 14 distinct days before the 2.5 sigma rule replaces static thresholds. IODA is country-scoped, and GDELT matches are AOI-scoped by time only. Promoted cues are analyst leads, not confirmation of an outage, release, or attack.
- **Part 8 is a free-tier radar proxy, not a sensor feed.** NEXRAD covers CONUS only; there is no NEXRAD coverage in the Strait of Hormuz. OpenSky and adsb.fi are wired and report only possible military or emergency-squawk contacts; a contact is a collection cue, not a confirmed diversion. GDELT has no point geometry and its PIR query is Hormuz-scoped, so it does not align with CONUS stations. Each scan parses only the first 8 bzip2 blocks and up to 360 radials. The archive bucket is polled instead of the chunks bucket. Low-CC returns are collection cues, not confirmation of chaff, smoke, fire, or an attack.
- **Part 7 is a free-tier proxy fusion layer, not a sensor feed.** Local GNSS/ionospheric summaries (IGS/EPOS) and live AIS polls remain stubs or reused empty tables; OpenSky and adsb.fi now supply flagged flight contacts, while live local RF and maritime coverage stays a documented gap. Open-Meteo surface pressure is gridded model output, not a local barometer. GDELT has no point geometry, so a GDELT match is AOI-scoped and time-window only. No paid API, raw high-frequency waveform, restricted telecom, or subsea data is ingested. Promoted cues are collection leads, not confirmation of an explosion, jamming, radar interference, or attack. Live network behaviour was not independently verified here; tests stub HTTP.
- Kp suppression is implemented and shown, but no GNSS-jamming or RIPE Atlas cue connector exists yet to be suppressed. Ground route scoring and the MASINT ACH queue report missing inputs only.
- Snapshots block private destinations, but the API has no authentication. Personal data in `Person` entities or claims needs a lawful basis, minimisation, retention, and redaction controls before real use.
- No authentication, multi-user support, or database migrations are included. Do not expose the app directly to the public internet.

## Licensing and attribution

- **Code:** MIT, see [LICENSE](LICENSE).
- **Map tiles:** Esri World Imagery; attribution is shown on the map. Leaflet 1.9.4 is BSD-2-Clause. Fonts are SIL OFL 1.1.
- **GDELT:** open, commercial use allowed with attribution. Live articles link to their publishers.
- **ACLED:** not wired. If added, the free tier is limited to non-commercial research only.
- **adsb.lol:** the live point API is wired as `adsb_lol_live` for five fixed zones (keyless, 500 requests/day, ODbL 1.0 attribution). The daily archive row remains reference only.
- **New unified live sources:** GDACS RSS and NASA EONET supply natural-hazard context only; OFAC SDN loads a daily watchlist for name screening only; Part 7/8/9 promoted cues are merged into the main alert stream. Automatic regions merge linked clusters and show nearby context labels without adding to the tension score. Each automatic region also carries a static 50 km area exposure card for nearby ports, airports, power plants, hospitals, and city population; it appears in the area report and the brief. The lead detail also shows nearby high-exposure assets from a point reference endpoint.
- **NASA FIRMS, USGS, IODA, NOAA SWPC:** public data; follow each provider's terms and attribution requests. SWPC Kp is NOAA open data.
- **Part 2 reference sources:** GFW (non-commercial, cite), Vantor (CC BY-NC 4.0), ICIJ (ODbL / CC BY-SA, cite), Umbra and Wyvern (CC BY 4.0), GLEIF and Safecast (CC0), OFAC and US government records (public domain), WorldCover (CC BY 4.0). Each row of the register in [docs/multi-int.md](docs/multi-int.md) states its access and licence; keyless access is not a licence for every use.
- **Part 3 reference sources:** CISA KEV (CC0 1.0), Umbra/Wyvern (CC BY 4.0), US government records (public domain), platform terms for Bluesky/Telegram/Mastodon/Discord/TikTok/X, and provider terms for CourtListener, LegiScan, ProMED, EIA, gridstatus, Comtrade, and ransomware.live. Paid CAI is not licensed here and has no substitute telemetry. Each of the 44 rows in [docs/part3-hub.md](docs/part3-hub.md) and the Hub register states its status, access, and licence; keyless access is not a licence for every use.
- **Part 4 platforms and sources:** MISP is AGPLv3 (v2.5); OpenCTI is Apache 2.0; OpenAleph, OCCRP Aleph Pro, GEM, Climate TRACE, and every Part 4 source have their own terms recorded in [docs/part4.md](docs/part4.md). UK Companies House is OGL v3.0; adsb.lol daily archives are ODbL 1.0; OpenSky Network and adsb.fi are non-commercial/personal; AvioADSB has its own terms. OpenCorporates, ADS-B Exchange, airplanes.live, and PatentsView are skipped. None of these platforms or feeds is bundled, polled, or licensed by this repository; keyless access is not a licence for every use.
- **Part 5 sources:** TED notices require citation to TED / © EU under Decision 2011/833/EU; UK Find a Tender is OGL v3.0; Sentinel-5P is CC BY-SA 3.0 IGO; NGA MSI carries the 10 U.S.C. 456/425 disclaimer; OurAirports is public domain; SkyLink Free is non-commercial; ohsome/OSM data is ODbL with attribution; US government sources are public data with their agency terms; EOG, Google Popular Times, and Strava are excluded and not licensed here. Each of the 23 rows in [docs/part5.md](docs/part5.md) and the Part 5 register states its status, access, and licence; keyless access is not a licence for every use.
- **Part 6 guard cache:** cached provider responses remain subject to each provider's terms. The cache stores response bytes and ETag/Last-Modified values in SQLite. The guard paces calls; it does not grant a licence.
- **Part 7 free feeds:** NOAA SWPC Kp/Dst are NOAA open data; USGS is U.S. government public data; EMSC public seismic data requires citation to EMSC; Open-Meteo free non-commercial API requires attribution; OpenSky is non-commercial; adsb.fi is personal non-commercial; NASA FIRMS and GDELT retain their Part 1 terms. IGS/EPOS remains a stub and is not polled. Part 7 demo readings are synthetic and must not be presented as live reporting.
- **Part 8 free feeds:** NEXRAD Level II is NOAA open data via AWS Open Data; NWS alerts are NOAA public data (custom User-Agent required). NASA FIRMS and GDELT retain their Part 1 terms. OpenSky (non-commercial) and adsb.fi (personal non-commercial) are wired as flight connectors. Part 8 demo rows are synthetic and must not be presented as live reporting.
- **Part 9 free feeds:** IODA is open research data (cite Georgia Tech IODA); FAA TFR WFS, NGA MSI, and EPA AirNow are U.S. government public data; CelesTrak GP is a public catalog; Open-Meteo air quality and lightning potential are free non-commercial APIs with attribution; NOAA GLM, Cloudflare Radar, OpenAQ, and Sentinel-5P TROPOMI are stubs or reference slots with their own terms. Part 9 demo rows are synthetic and must not be presented as live reporting.
- **Demo signals and the demo shadow-fleet case are synthetic** and must never be presented as live reporting.

More detail: [docs/data-sources.md](docs/data-sources.md), [docs/data-handling.md](docs/data-handling.md), and [docs/multi-int.md](docs/multi-int.md).
