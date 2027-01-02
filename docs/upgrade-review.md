# LATTICE fresh-eyes review and upgrade backlog

Reviewed: **2026-12-30**. This note records a whole-app review: what is live,
what is missing, which sources we should add, and which combinations would
produce more insight.

> **Implementation status (30 Dec 2026):** the first pass is implemented. The live alert stream now merges Part 7/8/9 promoted cues with Part 1 and automatic-region alerts. Automatic regions merge linked/same-place clusters and attach nearby natural-hazard context (GDACS RSS, NASA EONET) without adding to the score. New wired feeds: GDACS RSS, NASA EONET, adsb.lol live point API, and the daily OFAC SDN watchlist. The source catalog now includes `baro_pressure`, `swpc_dst`, `gdacs_rss`, `nasa_eonet`, `adsb_lol_live`, and `ofac_sdn`. A review pass then added contributor evidence to unified alerts, skipped OFAC rewrites on cached runs, dropped GDACS items with no timestamp, and corrected the merged-region rationale. The next batch is now wired as guarded context feeds: IMF PortWatch daily chokepoints, ReliefWeb reports (needs an approved `RELIEFWEB_APPNAME`; otherwise shown as a skipped gap), NOAA NDBC/CO-OPS observations, and FAA NAS airport status. They appear in the live map, automatic-region context, and brief without adding to alert scores. ReliefWeb reports stay country-level AOI context with no inferred points. Still deferred: GDELT Geo/Events, OpenAIP, Cloudflare Radar/OpenAQ keys, RIPE RIS, GLEIF/Companies House, and live entity-graph links.

## 1. Short version

LATTICE has a strong base: one event schema, guarded HTTP, source gaps shown
honestly, a map and brief, automatic regions, and a large source register.

The main problem is not a lack of ideas. It is that the live program is much
smaller than the app surface:

- Only the Part 1 ingest loop feeds the live map and brief. It has 19 connector
  runs. Several other parts are stubs, reference rows, or synthetic demo data.
- Part 7, Part 8 and Part 9 produce live observations and some alerts, but those
  results do **not** appear in the main anomaly list, map, or brief. The user
  must open separate tabs to see them.
- Automatic regions use only global FIRMS and USGS/EMSC events. The live
  regions on 2026-12-30 were ordinary seismic clusters (Crete and
  Bolivia/Argentina), not security tension. GDELT is fixed to a Hormuz query,
  so an automatic region outside Hormuz gets no news context.
- High-value free sources are already named in the register but not wired:
  Global Fishing Watch, adsb.lol, Cloudflare Radar, OpenAQ, Sentinel-5P,
  Copernicus Data Space, RIPE Atlas, abuse.ch, EarthScope, OpenSanctions,
  GLEIF, GEM, Climate TRACE, UCDP, ReliefWeb, OSM Overpass, and others.
- The app has grown into many parallel screens and scoring stacks. It needs one
  live pipeline and one source registry before adding many more feeds.

## 2. Current live picture

Wired in `run_live_ingest` as of this review:

| Feed | State and limit |
|---|---|
| NASA FIRMS VIIRS + MODIS | Keyless global 24h CSVs (NOAA-20, NOAA-21, MODIS) plus local Hormuz events; significant global clusters form the top 3 automatic regions and appear as map context. |
| USGS and EMSC | Global M2.5+ events, last 24 h. USGS 58 and EMSC 220 events in the reviewed run. |
| GDELT DOC 2.0 | Hormuz-only query; 40 AOI-scoped wire items; no point geometry. |
| Georgia Tech IODA | Country-level outage events for Iran, UAE, Oman; returned empty in the reviewed run. |
| NOAA SWPC Kp and Dst | Space-weather filter, global context only. |
| Open-Meteo pressure, air quality, lightning | Model/gridded proxies at fixed points, not local sensors. |
| OpenSky and adsb.fi | Air tracks around five zones; only airborne military/government or emergency flagged contacts become events. |
| NEXRAD Level II, NWS alerts | CONUS-only radar and weather gate; no Hormuz coverage. |
| FAA TFR, NWS marine | US airspace and US coastal notices only. |
| NGA MSI | Wired, but `msi.nga.mil` returned HTTP 503 (maintenance). |
| EPA AirNow | US ground monitors at three points; no AOI rows. |
| CelesTrak GP | Pass coverage for five satellites; context only. |

Other parts:

- Part 2 tradecraft: live claims/entities are not populated; the shadow-fleet
  case is a synthetic demo. SWPC Kp is the only live Part 2 source.
- Part 3 hub: 44-row register, 1 built-in wired row (snapshot hash), 28 stubs,
  13 reference, 1 paid hook, 1 private layer. Entity resolution code exists
  but receives no live ownership/vessel data.
- Part 4: 32 rows, 30 stubs, 2 reference, 0 live connectors.
- Part 5: 23 rows, 21 stubs, 1 manual form, 1 rule watch, 0 polled sources.
- Part 7 has live proxy observations and baselines. Part 8 has live radar
  observations and separate promoted radar alerts. Part 9 has live notice and
  air-quality observations. These three paths have separate tables, scoring,
  thresholds, APIs, and screens.

## 3. Fresh-eyes findings

Priority: **P0** = do first; **P1** = next; **P2** = later or cleanup.

### P0: Make it one live program

1. **One live alert stream.** Merge Part 7, Part 8, Part 9, and dynamic-region
   alerts into the main `alerts`/`signals` view, map, and brief. The reviewed
   live overview showed 1 multi-source alert and 15 signals, while the radar
   screen had its own promoted alerts that the main view did not show.
2. **Give each automatic region local context.** For each region, run nearby
   queries for news (GDELT Events/GKG and local RSS), AIS/port activity, air
   tracks, notices, weather/ocean, imagery, and facilities. Do not use only
   Hormuz-scoped GDELT.
3. **Stop calling ordinary natural events “tension.”** Crete and Salta were
   normal seismic activity. Label a region as a natural-hazard cluster unless
   a security-relevant domain also joins. Add baselines for background
   seismicity and fire season so the score measures change from normal.
4. **Deduplicate overlapping regions.** Two of the three live automatic regions
   overlapped near Crete. Cluster with a merging step (HDBSCAN/DBSCAN-style or
   overlap merge) before ranking the top 3. Also reverse-geocode region labels
   with a gazetteer (GeoNames/OSM) instead of coordinates.
5. **Source independence.** USGS and EMSC can describe the same earthquake.
   OpenSky and adsb.fi can see the same aircraft. Count independent physical
   events, not repeated feed rows. Track source lineage so one event does not
   become two corroborating source types.
6. **Live entity graph.** Connect Splink entity resolution, OpenSanctions/OFAC,
   GLEIF, Equasis, and vessel/aircraft identity to real live records. The
   shadow-fleet trigger is currently only a demo exercise.
7. **One canonical source registry.** `SOURCE_CATALOG`, `MULTI_INT_SOURCES`,
   part3/4/5/7/8/9 configs, docs, and UI lists disagree and have drifted.
   Generate the UI/docs counts from the connector registry. For example,
   `baro_pressure` and `swpc_dst` are ingest runs but missing from the main
   catalog, and README still says USGS is AOI-only/limit 50 and 125 tests.
8. **Reduce dead surface.** Move stub/demo-only parts to a “Roadmap / source
   register” area or remove them from the main live workspace. The same live
   behavior could be much smaller and easier to trust.

### P1: Smartness and correctness

- **Different rules for different speeds.** A 50 km / 6 h rule fits some
  events, not all. Aircraft need minutes, ships need hours, trade and ownership
  need days. Use rule templates per domain instead of one fixed radius/window.
- **History and baselines for everything.** The Part 7 rolling baseline is a
  good start. Extend it to FIRMS fire season, seismic aftershock sequences,
  port calls, air traffic, AIS gaps, air quality, and outage counts. Compare
  today with the last 14-30 days at the same place.
- **Make the score explain the insight.** Keep transparent score components,
  but add “why this matters”, source independence, data freshness, and data
  gaps to each alert. A score is priority, not probability.
- **Human feedback loop.** The analyst queue exists but is not connected to
  live alerts. Use `useful` / `false_positive` / `gap` feedback to tune rules
  and report precision.
- **Collection tasking after a cue.** When a region or alert fires, queue a
  check of nearby imagery, sensors, port calls, flights, notices, and RSS.
  Present the result as a checklist, not as automatic certainty.
- **Ingest safety.** There is no ingest lock, authentication, or rate limit.
  Add a lock to stop scheduler and button runs overlapping, and add auth/rate
  limits before any public deployment.
- **Longer retention.** Live events are pruned at 7 days. Keep aggregate
  counts and baselines longer so trends survive pruning.

### P2: Product and documentation quality

- Split the large files: `frontend/app.js` is about 3,969 lines,
  `frontend/styles.css` about 1,988, `backend/db.py` about 2,901, and
  `backend/http_guard.py` about 762. One file per view/engine would lower
  regression risk.
- The auxiliary tabs and demo seeds add a lot of code for little live value.
  Move slow-changing registries to one generated page.
- Fix stale docs: README still describes old demo startup and old connector
  limits; `docs/data-sources.md` and `docs/architecture.md` repeat older counts
  and behavior; Part 9 docs repeat the same Cloudflare Radar bullet.
- Map base tiles use Esri World Imagery. Check terms before public or heavy
  use; add an open basemap option.

## 4. Sources to add or wire

Status key: **Wired** = already live; **Listed** = already in a register but
not polled; **New** = not yet in the app. Access and licence notes must be
confirmed before production use.

### 4.1 Wire first: high value and low friction

| Source | Status | What it adds | Access and cadence | Good combinations | Caution |
|---|---|---|---|---|---|
| IMF PortWatch | New | Daily port calls, cargo activity, chokepoint transits and trade estimates for 2,000+ ports and 28 chokepoints. | Public ArcGIS REST API, no account; port/chokepoint data updated weekly (Tuesdays). | Chokepoint pressure: PortWatch + AIS gaps + GDELT news + notices + weather. | Dataset says “Custom License”; confirm commercial reuse terms. Trend data, not live vessel tracks. |
| GDELT Events/Geo + GKG | New (extend wired GDELT DOC) | Geocoded events, actors, themes, locations, sentiment; 15-minute updates. | Keyless bulk files and BigQuery; project data is free and open. | Conflict/security context for every automatic region; join with FIRMS, USGS/EMSC, UCDP, and news. | News-derived and noisy; dedupe and calibrate before calling it an incident. |
| GDELT translingual / per-region DOC queries | Extension | Local-language news around each active region instead of one fixed Hormuz query. | Same GDELT DOC API, keyless; keep 1 request / 5 s courtesy limit. | Automatic region + local-language wire + events. | GDELT returned HTTP 429 before; cache and back off. |
| GDACS | New | Multi-hazard official alerts with polygons and impact estimates for earthquakes, cyclones, floods, volcanoes, droughts. | Keyless RSS, KML, GeoJSON; event-driven near real time; 100 records per query. | Natural-hazard cascade: GDACS + USGS/EMSC + weather + PortWatch + ReliefWeb. | Attribute GDACS; API has maintenance windows. |
| NASA EONET v3 | New | Curated georeferenced natural events with links to imagery: fires, storms, volcanoes, ice, dust. | Keyless JSON API; continuously updated. | EONET + FIRMS + GDACS + satellite pass coverage. | Curated, not exhaustive; metadata only. |
| ReliefWeb API v2 / RSS | Listed (Part 4 stub) | Curated humanitarian reports, disasters, assessments, situation updates. | Wired as a context feed: API v2 needs a pre-approved `appname` (unapproved names return HTTP 403); the website RSS blocks automated access (HTTP 444 observed 2026-12-30). No scraping is used. | Regional crisis context + GDACS + local RSS + GDELT. | Partner copyright; do not republish report bodies without review. |
| NOAA tsunami warning feeds | New | Official US/Pacific/Caribbean tsunami warnings via ATOM/CAP. | Keyless; event-driven. | Seismic cluster + tsunami warning + coastal population/port data. | Warning responsibility is regional; silence is not global safety. |
| NOAA NDBC buoys + CO-OPS | New | Real buoy waves, sea-surface temperature, wind, pressure; coastal water level and currents. | Keyless text/RSS/REST; observations near current. | Sea state + maritime anomalies + thermal/smoke drift. | Preliminary QC; station outages; coverage outside US is limited. |
| Open-Meteo Marine | New | Wave height, swell, sea-surface temperature, currents forecast at points. | Keyless API; hourly. | Maritime weather risk + small-boat/loitering behavior. | Model output, not a buoy. |
| Cloudflare Radar | Listed (stub) | Regional traffic and DNS anomalies, BGP/attack trends. | Needs free API token (`CLOUDFLARE_RADAR_TOKEN`); near real time. | IODA + Radar + BGP + news for outage/jamming/cyber leads. | Free token only; terms and quotas apply. |
| RIPE RIS Live + RouteViews | Listed/New (Part 4 stub) | Real-time BGP messages and independent collector history for hijacks/leaks/outages. | RIS Live keyless WebSocket; RouteViews API keyless guest (~1 request/s). | BGP anomaly + IODA/Radar + outage news + ASN ownership. | Raw BGP is not an incident verdict; filter false positives. |
| abuse.ch URLhaus + ThreatFox | Listed (Part 2 reference) | Malware URLs and IOCs. | Free Auth-Key; fair use; URLhaus poll no faster than every 5 min. | IOC feed + CISA KEV + targeted outage/news. | Commercial use may need enhanced access; check terms. |
| CISA KEV + NVD CVE | Listed (stub/reference) | Exploited vulnerabilities and CVE details. | Keyless JSON/CSV (KEV); NVD API free key optional. | KEV + URLhaus + asset/news context. | Exploit existence does not prove use against a target. |
| OpenSanctions + OFAC + EU + UN lists | Listed (reference) | Sanctions designations for entities, vessels, owners. | OFAC SLS keyless CSV/XML; EU CSV/RSS; UN XML; OpenSanctions bulk/API (check licence). | Vessel/company/aircraft watchlist + GFW/Equasis + GLEIF. | Legal data, not investigative truth; use authoritative files and hashes. |
| GLEIF LEI | Listed (reference) | Legal entity identifiers and parent ownership trees. | Keyless API, CC0. | Company ownership + sanctions + Equasis + SEC/Companies House. | Legal entity data only; match quality matters. |
| UK Companies House + Canada BODS | Listed (Part 4 stubs) | Company officers, filings, beneficial ownership outside the US. | Free API key (UK, 600 req/5 min); open data (Canada). | Ownership graph + sanctions + trade + news. | Not proof of wrongdoing; licence terms. |
| SEC EDGAR data APIs | Listed (Part 4 stub) | US filings, XBRL financial and ownership-related disclosures. | Keyless JSON; declare User-Agent; limit 10 requests/s. | Corporate events + ownership + sanctions + trade. | Business-hours updates; fair-access policy. |
| adsb.lol | Listed (Part 4 reference) | Third independent ADS-B feed and ODbL daily archives. | Keyless 500 requests/day per IP; free key 1,000/day; 1 request/s. | Failover and coverage for OpenSky/adsb.fi; pattern detection. | Best-effort; ODbL attribution; verify terms for commercial use. |
| adsb.lol / OpenSky / adsb.fi pattern detection | Upgrade | Find tanker orbits, ISR racetracks, holding patterns, dark gaps, unusual military traffic. | Derived from already wired feeds; no new feed needed. | Air patterns + TFR/NOTAM + satellite passes + news. | Military flags are not intent; use as collection cues. |
| FAA NAS Status XML | New | US ground stops, delays, closures, en-route restrictions. | Keyless XML; changes about every minute during activity. | Flights + TFR + airport status + news. | No SLA or stable schema; normalize defensively; US only. |
| OpenAIP + OurAirports | Listed (Part 5 stub) | Global airports, airspace classes, navaids, runways. | OpenAIP keyless downloads/API; OurAirports open data. | ADS-B + airspace geometry + TFR/notices for context and route checks. | Community data; check licence and freshness. |
| OpenAQ | Listed (stub) | Ground-station PM2.5, NO2, SO2, CO from public monitors worldwide. | Free API key (`OPENAQ_API_KEY`); API v3 requires `X-API-Key`. | Air quality + FIRMS + TROPOMI + wind + industrial sites. | Coverage is sparse in many regions; per-source licences. |
| sensor.community + Safecast | Listed/New | Community particulate and radiation sensors. | sensor.community keyless map/API; Safecast CSV/API CC0. | Chemical/radiological anomaly + air quality + news. | Low-cost sensors need calibration; sparse coverage. |
| EarthScope API + USGS volcano/Smithsonian GVP | Listed/New | Dense seismic station data and official volcano activity bulletins. | EarthScope free IdM/bearer token; USGS/Smithsonian keyless bulletins/RSS. | Seismic swarm + volcano alert + thermal + ash/air quality. | Seismic data is technical; distinguish natural activity. |
| NASA GIBS/WMS + NOAA GOES imagery | New (GOES listed as stub) | Keyless near-real-time global imagery tiles and official geostationary imagery. | GIBS WMTS/WMS keyless; NOAA GOES on AWS unsigned S3 (raw NetCDF is large). | Visual confirm of thermal/storm/volcano regions; brief context. | Visualization not change detection; raw GOES needs a subsetting pipeline. |
| Copernicus Data Space STAC + Sentinel-1/2 | Listed (reference) | Sentinel-1 SAR change detection and Sentinel-2 optical imagery. | Public STAC/CSV catalogue; free CDSE token for download; quotas apply. | Post-alert SAR change + optical confirm; port/airfield change. | Account, quotas, cloud cover, processing cost. |
| Sentinel-5P TROPOMI | Listed (stub) | NO2, SO2, CO, aerosol columns for industrial/refinery/plume context. | Copernicus CDSE account and product pipeline; see `missing-data.md`. | FIRMS thermal + TROPOMI SO2/NO2 + wind + OSM/GEM facilities. | Coarse resolution and cloud gaps; not real-time per site. |
| Umbra Open Data (plus Vantor sample if allowed) | Listed (reference) | Open SAR sample scenes and optical disaster samples. | AWS open buckets; Umbra CC BY 4.0; Vantor CC BY-NC 4.0. | SAR change + dark vessel/airfield cue after an alert. | Sample coverage only; non-commercial limit for Vantor. |
| UCDP Candidate Events | Listed (reference) | Academically curated geocoded violence events, monthly releases, historical GED. | CSV/XLSX downloads free, CC BY 4.0; API now needs emailed token. | Validate and backtest GDELT/news-driven alerts. | Monthly lag; not a live trigger. |
| UCDP/UCDP-like validation + ACLED only if licensed | Reference | Ground-truth baseline for conflict events. | ACLED requires account/OAuth; commercial/government users need licensing; no competing product. | Measure precision/recall of live conflict leads. | Do not assume free commercial use; check licence first. |
| Bluesky AT Protocol + Mastodon public APIs + curated RSS | Listed (Part 3 stubs) | Early local reporting, port/airport disruption posts, local-language news. | Bluesky public reads keyless; Mastodon per-instance; RSS direct from local outlets. | Local RSS + GDELT + social posts + official notices. | Platform terms, verification, bot/spam noise; skip X paid API. |

### 4.2 Free account or key, but worth wiring next

| Source | What it adds | Access and caution |
|---|---|---|
| Global Fishing Watch | Vessel identity, encounters, loitering, port visits, SAR detections, dark gaps. | Free non-commercial account token; CC BY-NC 4.0. Do not use as general commercial AIS source. |
| Equasis | Vessel/company identity, inspections, ownership. | Free account/manual export; terms limit redistribution. |
| BarentsWatch / Kystverket (Norway) | Near-real-time open AIS for Norwegian waters. | OAuth client credentials; NLOD licence; regional coverage only. |
| Digitraffic (Finland) | Open AIS for Finnish waters. | Keyless/Open data; regional coverage only. |
| AISHub | Community AIS exchange. | Give-to-get: contribute a receiver to receive data; check terms. |
| NOAA MarineCadastre AIS | Historical US AIS archive for baselines. | Keyless bulk CSV/GeoParquet, quarterly, CC0/public domain; not live. |
| FAA NOTAM Management System | Airport/airspace NOTAMs beyond TFRs. | Requires FAA-registered OAuth client; not keyless. |
| EUROCONTROL NM B2B | European airspace restrictions, AUP/UUP, GNSS interference. | Eligibility/agreement-based; not keyless. |
| Copernicus Marine | Ocean currents, SST, waves, marine forecasts. | Free account and Toolbox; model data, not incident alerts. |
| OpenSanctions bulk | Broad sanctions/PEP/entity dataset. | Check licence; free/non-commercial terms may apply. |
| OpenAQ | Global ground air quality. | Free `X-API-Key`; coverage sparse. |
| EarthScope API | Dense seismic supplement. | Free IdM/bearer token. |
| Sentinel-5P/Copernicus download | Trace gas and SAR/optical products. | Free CDSE token, quotas; needs processing pipeline. |
| UK Companies House | UK company officers/filings/PSC. | Free API key; rate limits; UK only. |
| UCDP API | Structured candidate events. | Free token by email; CSV downloads are free and open. |
| Cloudflare Radar | Web/DNS/BGP anomaly context. | Free API token. |
| abuse.ch URLhaus/ThreatFox | IOC feeds. | Free Auth-Key; fair use; commercial enhanced tier may apply. |
| Open-Meteo paid/commercial tiers | Higher limits if the app grows. | Free tier is non-commercial with attribution; confirm terms before commercial use. |

### 4.3 Avoid, defer, or treat with care

- **X/Twitter:** paid credit-based pricing in 2026; old small free tier is not
  enough for broad monitoring. Use RSS, Bluesky, Mastodon, and official feeds.
- **Reddit Data API:** already skipped; keep it skipped.
- **ACLED:** account/OAuth, tier limits, and licence restrictions; not a
  general free commercial feed.
- **UKMTO incident page:** official and useful, but no documented public API.
  Ask for permission before production use. Do not rely on an unofficial
  endpoint without approval.
- **AIS providers:** commercial providers and Global Fishing Watch are not a
  free global live AIS replacement. Use GFW for insight, national open AIS for
  live tracks where covered, and historical AIS for baselines.
- **EOG VIIRS night lights, Google Popular Times, Strava:** no free automated
  API as before; manual/paid only.
- **Planet / sub-meter commercial imagery:** paid and tasked; keep out of the
  $0 live path.
- **KiwiSDR, Blitzortung, scraping:** respect terms; no scraping.
- **EUROCONTROL / FAA NOTAM:** useful, but access is not keyless. Add only
  after approval and credential setup.

## 5. Combinations that would add real insight

| Combination | Sources | Insight it adds | Guardrail |
|---|---|---|---|
| Chokepoint pressure | IMF PortWatch + AIS (GFW/national) + GDELT/local RSS + NGA MSI/UKMTO/notice + weather/waves + ADS-B patterns | Transits falling, ships loitering or going dark, notices/attacks, sea state, and military air activity around Hormuz/Bab el-Mandeb/Suez. | PortWatch is daily trend data; AIS gaps can be coverage loss, not hostile action. |
| Explosion or strike cue (never a strike verdict) | FIRMS thermal + USGS/EMSC seismic + barometer + lightning/weather filter + ADS-B/airspace closure + TFR/NOTAM + local RSS + Sentinel-1 SAR change | Convergence of thermal, seismic, pressure, air/notice, and news evidence near one place and time. | Thermal is never a strike; seismic has natural causes; report as a multi-domain cue for review. |
| Industrial/refinery event | FIRMS thermal + Sentinel-5P SO2/NO2/CO + Open-Meteo wind + OpenAQ/Safecast/AirNow + OSM/GEM/Climate TRACE facility + news | Separate wildfire from gas flare or leak; estimate plume direction and nearby population/ports. | TROPOMI is coarse; wind is model output; verify with local reports. |
| Dark vessel / sanctions evasion | GFW/AIS gaps + PortWatch port-call drops + Equasis/OpenSanctions/GLEIF ownership + GDELT/insurance news + SAR imagery | Link an anomalous vessel track to owners, flags, sanctions, and port behavior. | AIS gaps are not proof; name resolution must show confidence and sources. |
| Air order-of-battle | adsb.fi + OpenSky + adsb.lol + military/emergency flags + TFR/FAA NAS/OpenAIP + satellite passes + GDELT | Tanker orbits, ISR racetracks, unusual military traffic, airspace closures, and timing with world events. | Transponder flags are not intent; many military aircraft do not broadcast. |
| GNSS/RF interference | ADS-B-derived H3 gpsjam method + SWPC Kp/Dst + IODA + RIPE RIS/BGP + GPS-testing NOTAM | Separate jamming-like patterns from geomagnetic storms and scheduled tests; find regional interference leads. | Kp storm suppresses the cue; NOTAM-testing explains known events. |
| Internet disruption | IODA + Cloudflare Radar + Google Cloud status + RIPE RIS/BGP + CISA KEV + URLhaus/ThreatFox + news | Distinguish state shutdown, cable/route failure, cloud outage, DDoS, and cyber incident leads. | Attribution needs strong evidence; a single outage feed is not enough. |
| Natural-hazard cascade | USGS/EMSC + GDACS + EONET + tsunami feeds + FIRMS + weather + PortWatch + ReliefWeb | Earthquake/flood/volcano/cyclone impact on ports, routes, and infrastructure; when to queue imagery. | Label as natural hazard, not security tension. |
| Ownership network | GLEIF + UK Companies House + Canada BODS + SEC EDGAR + OpenSanctions/OFAC/EU/UN + ICIJ + GEM + Splink | Resolve companies, owners, vessels, and facilities into a graph; show sanction exposure and links between alerts. | Match confidence and source provenance must be visible; no automatic guilt labels. |
| Trade and energy flow | UN Comtrade + PortWatch + EIA + tanker AIS + Climate TRACE/GEM + GDELT | Export/import shifts, refinery or port outages, and tanker route changes before prices/news catch up. | Data lags vary; use trends, not live positions. |
| Event validation | UCDP/ACLED (licensed) + GDELT + curated RSS + analyst feedback | Measure live-alert precision/recall and tune scores instead of guessing weights. | Validation data lags; do not let it rewrite live alerts silently. |

## 6. Smartness upgrades beyond new feeds

1. **Region context cards.** Every automatic or static region gets a compact
   card: nearby ports/airfields, active ships/aircraft, latest local news, weather,
   satellite passes, recent earthquakes/fires, and top gaps. This turns a
   polygon into an intelligence picture.
2. **Temporal baselines instead of raw counts.** Compute 14-30 day baselines
   for each grid cell/region and score departures from normal. Fire season and
   aftershock sequences should raise the threshold, not create daily regions.
3. **Rule templates by domain.** Define reusable rules such as “port pressure”,
   “air surge”, “thermal + trace gas”, “seismic + pressure + news”, with their
   own distance/time windows and source independence classes.
4. **Historical backtest.** Replay stored events and free archives against new
   rules before changing production scores. Use UCDP/GDACS/PortWatch history as
   labels where possible.
5. **Source reliability and independence.** Give each source a reliability tier
   and independence group (for example, USGS and EMSC in the same seismic
   group; multiple ADS-B networks in the air group). Multiple rows from one
   group count once.
6. **Narrative brief per region.** Explain “what changed, why it matters, what
   is missing, what to check next” with links to every source item. Keep the
   current honest caveats.
7. **Alert lifecycle.** First seen, updated, resolved, stale. Avoid duplicate
   alerts every 30 minutes and show what changed since the last update.
8. **Collection queue.** Let an alert create tasks for imagery, local RSS,
   sensor checks, or analyst review. Record who checked what and the result.
9. **Notification sink.** The architecture already notes a webhook extension
   point; add Mattermost/Matrix/email for multi-source alerts only after the
   unified alert stream works.
10. **Clean data modes.** The app is live-only on the map. Keep synthetic demo
    data in a clearly separate test/demo area, and make sure no reference row
    is displayed as live coverage.

## 7. Suggested order

1. **Unify the live path.** One alert stream for Part 1 + Part 7/8/9 +
   automatic regions; one map, anomaly list, and brief. Add ingest lock.
2. **Fix automatic regions.** Baseline by location and season; merge overlaps;
   reverse-geocode names; label natural hazards; pull local context (GDELT
   Events/GKG + local RSS + PortWatch + nearby assets).
3. **Wire the context feeds with the best value for low effort:** IMF
   PortWatch, GDELT Events/GKG, GDACS, NASA EONET, ReliefWeb, NOAA NDBC/CO-OPS,
   FAA NAS Status, OpenAIP/OurAirports, adsb.lol.
4. **Wire maritime identity and ownership:** GFW (if non-commercial use fits),
   national open AIS where covered, historical AIS baseline, Equasis,
   OpenSanctions/OFAC/EU/UN, GLEIF, Companies House/SEC EDGAR. Connect to the
   existing Splink entity-resolution and tradecraft triggers.
5. **Wire cyber/connectivity:** Cloudflare Radar token, RIPE RIS Live,
   RouteViews, abuse.ch, CISA KEV/NVD. Join with IODA and news.
6. **Wire imagery and trace gas:** Copernicus Data Space STAC (Sentinel-1/2),
   Sentinel-5P TROPOMI, NASA GIBS/NOAA GOES; add an on-demand imagery queue
   after a cue rather than bulk downloads every 30 minutes.
7. **Wire validation and public social/RSS:** UCDP Candidate events, bluesky,
   Mastodon, local/Gulf/maritime RSS, GDELT translingual. Only connect ACLED if
   the licence fits.
8. **Clean up:** canonical source registry, generated docs counts, remove or
   hide stubs from the live workspace, split large frontend/backend files, add
   auth/rate limits/retention/backups.

## 8. What was checked

- Read the backend ingest path, source catalog, part registers, docs, and the
  current live API payload on 2026-12-30.
- Ran the full test suite: **143 passed**.
- Browser check: map loaded, automatic-region cards and labels showed, and
  clicking a region opened its area report.
- Independent read-only code/UI audit and web checks of current free feed
  access and licence cautions.

This review is a backlog, not a promise that every named source is free for
commercial use. Confirm licence, terms, quota, and redistribution rules before
wiring each source into a product.
