# Public data sources

Live sources that are blocked, missing, or only partly covered are recorded in [missing-data.md](missing-data.md).

LATTICE uses public proxy feeds only. No classified sensors, raw intercepts, or classified weapons tables are used or accepted.

Status values:

- **wired**: polled by `run_live_ingest`. Event feeds are stored as normalized events and included in scoring. NOAA SWPC Kp is wired as a filter state; it creates no events.
- **reference**: listed in the source register and on the Method / Tradecraft screens, but not polled. No events, claims, or snapshots are created from these sources.

The Part 2 multi-INT register has 23 rows: 1 wired (SWPC) and 22 reference-only. Its per-source access, licence, and handling notes are in [multi-int.md](multi-int.md).

The **Part 3** register has 44 rows across 17 modules: 1 wired (built-in snapshot SHA-256), 28 stubs, 13 reference, 1 empty paid-CAI hook, and 1 private layer. No Part 3 external feed is polled in v0.3. Its per-source access, licence, proxy, and handling notes are in [part3-hub.md](part3-hub.md).

The **Part 4** register has 32 rows across 11 modules: 30 stubs and 2 reference rows (`abusech_ioc`, `cisa_kev`), with 0 new wired connectors. Six OSS platform slots describe native reuse paths for MISP, OpenCTI, OpenAleph, OCCRP Aleph Pro, GEM, and Climate TRACE; none is connected, installed, or polled. No Part 4 source is polled in v0.4. Per-source details and the 2026 overrides are in [part4.md](part4.md).

The **Part 5** register has 23 rows across 6 modules: 21 stubs, 1 manual web form (FCC ELS/EAS), and 1 reference rule watch (BIS 50% rule). No Part 5 source is polled in v0.5. EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling. Per-source access facts, 5 join patterns, and guardrails are in [part5.md](part5.md).

**Part 6** adds no source rows. It changes outbound pacing: every wired connector now runs through one guarded HTTP client at a 30-minute baseline. **Part 7** wires three new keyless $0 connectors (`emsc_quake`, `open_meteo_pressure`, `swpc_dst`) and adds a 12-row proxy register: 7 wired (`opensky` and `adsb_fi` added), 3 reused, 1 stub, and 1 synthetic demo source. **Part 8** wires two new keyless $0 connectors (`nexrad_level2`, `nws_alerts`), adds a 7-row radar register: 4 wired, 2 reused, 0 stubs, and 1 synthetic demo source, and adds two source catalog rows. **Part 9** wires seven new keyless $0 connectors (`faa_tfr`, `nga_msi`, `nws_marine`, `open_meteo_air`, `airnow`, `open_meteo_lightning`, `celestrak_gp` under source `celestrak`), reuses IODA availability logging, adds a 13-row context register: 8 wired, 4 stubs, and 1 synthetic demo source, and adds or updates seven source catalog rows. Part 6 now has **32 provider policies** (25 REST, 7 bulk/delta); 19 live connectors use the guard across 17 wired policy rows (`nws_marine` reuses `nws_api`), and the other 15 policy rows are configuration for future adapters. See [part6.md](part6.md), [part7.md](part7.md), [part8.md](part8.md), and [part9.md](part9.md).

- **Reddit Data API:** skipped for new builds. No Reddit adapter or stub is included.
- **Optional TOS-compliant stubs:** Bluesky AT Protocol, Telegram, Mastodon, Discord, TikTok, X, and ArchiveBox. Disabled by default; no request is made. Access tiers and quotas must be verified per platform before enabling.
- **No paid or classified telemetry:** the six hard-gap adapters return stub results with zero records. Paid CAI hooks stay empty. No Part 3 telemetry is mocked as live.
- **Part 4 scope boundary:** paid commercial feeds (tasked sub-meter imagery, dark-web stealer corpora, shipping manifests), proprietary internal telemetry, and automated strategic intent are stub-only. No substitute telemetry is mocked. Skipped sources: ADS-B Exchange, airplanes.live, OpenCorporates, and PatentsView (shut down 2026-03-20).
- **Part 5 exclusions:** EOG VNF/VBD (paid programmatic access since 2026-06-01; manual free-account import only), Google Popular Times (no Places API New field; paid third-party lookups), and Strava Global Heatmap (no API; manual logged-in tiles only) stay out of automated polling. Stub only; no scrape, paid lookup, or mock. FCC ELS/EAS is a free manual web form with no official REST API; avoid paid wrappers.

## Wired sources

| Source | Role and category | Connector | Endpoint | Auth | Cadence and scope | Handling and limits |
|---|---|---|---|---|---|---|
| NASA FIRMS VIIRS 375 m + MODIS 1 km | Thermal anomaly proxy (`thermal`) | `backend/connectors/firms.py` | FIRMS area API (`VIIRS_SNPP_NRT`); keyless fallback global 24h CSVs for NOAA-20 VIIRS (`J1`), NOAA-21 VIIRS (`J2`), and MODIS (`MODIS_C6_1`) | Optional free `FIRMS_MAP_KEY`; keyless global CSV fallback | Keyed path polls at most every 1,800 s; keyless fallback uses a 6-hour client TTL (~6.5 MB per VIIRS file, ~0.6 MB MODIS) | Rows from all sources are merged and filtered to the lookback (+2 h margin). Hotspots within 20 km and 2 h are grouped into one point event. Local AOI clusters keep every detection; global clusters need 2+ hotspots or FRP >= 8 MW (low-confidence-only clusters need 15+ MW) and are capped at 200. A thermal anomaly is **never** classified as a strike; it can be wildfire, gas flare, or industrial heat. |
| USGS Earthquake Catalog | Shallow seismic proxy (`seismic`) | `backend/connectors/usgs.py` | `earthquake.usgs.gov/fdsnws/event/1/query`, GeoJSON | None | 30-min guard cadence; last 24 h on each run | M2.5+, inside AOI bbox, limit 50. Carries magnitude, depth, and USGS link. In the Zagros-Makran fold belt, seismicity is common; weight is 8 and it cannot create a multi-source tier alone. |
| GDELT DOC 2.0 | Narrative velocity / wire activity (`news`) | `backend/connectors/gdelt.py` | `api.gdeltproject.org/api/v2/doc/doc`, article list mode | None | 30-min guard cadence; Retry-After/backoff handled centrally | Query defaults to Hormuz / Bandar Abbas / Gulf of Oman plus maritime-security terms; 24 h timespan, up to 40 records, sorted by hybrid relevance. Default URL dedupe. Retries once after 6 s on HTTP 429. All items are **AOI-scoped** with no point geometry and count as one source regardless of article count. |
| Georgia Tech IODA | Internet disruption proxy (`outage`) | `backend/connectors/ioda.py` | `api.ioda.inetintel.cc.gatech.edu/v2/outages/events` | None | 30-min guard cadence; 3 country requests per cycle; last 24 h on each run | Queries country entities `IRN`, `ARE`, `OMN`; keeps country-level events only and drops `geoasn` children. Country scope has no point geometry, so these are **AOI-scoped** signals. |
| NOAA SWPC planetary K index | Space weather / GNSS filter | `backend/connectors/swpc.py` | `services.swpc.noaa.gov/json/planetary_k_index_1m.json` | None | 30-min guard cadence; latest row on each run | Global Kp, not an AOI point. Prefers `estimated_kp`, then `kp_index`. Stored as `environment_state` (`kind = 'kp'`), not as an event. Fresh Kp >= 5 or age > 3600 s is shown on the Tradecraft screen; a fresh storm sets the suppression filter, a stale value does not. Kp never confirms jamming. |
| NOAA SWPC Kyoto Dst | Global geomagnetic context (Part 7) | `backend/connectors/swpc_dst.py` | SWPC Kyoto Dst JSON | None | 30-min guard cadence under the shared `swpc_kp` policy | Global context row in `proxy_observations`, not an alert source. Dst <= -50 nT counts as a global storm and suppresses RF anomalies. Stored as Dst and Kp context; no waveform. |
| EMSC Seismic Portal | Seismic / acoustic proxy (Part 7) | `backend/connectors/emsc.py` | EMSC FDSN event query JSON | None | 30-min guard cadence; event summaries only | Shallow earthquake summaries inside the AOI. No waveform or station data. Fed into `proxy_observations` for baseline and cross-domain correlation. |
| Open-Meteo surface pressure | Barometric pressure proxy (Part 7) | `backend/connectors/baro.py` | Open-Meteo 15-minute surface pressure, wind speed, precipitation | None | 30-min guard cadence; AOI stations | Keyless $0 gridded **model output**, not a local barometer. Logged to `proxy_observations`; weather-front context uses wind and precipitation when present. Chosen over NOAA NWS (US-only) and OpenWeather (free tier needs a key). |
| NEXRAD Level II on AWS Open Data | Weather radar particulate / chaff proxy (Part 8, `radar`) | `backend/connectors/nexrad.py` | Archive bucket `unidata-nexrad-level2`, unsigned HTTPS S3 REST (`--no-sign-request` equivalent) | None | 30-min guard cadence; first 8 bzip2 blocks and up to 360 radials per scan | Archive bucket is primary; `unidata-nexrad-level2-chunks` is the documented real-time slot and is not polled. The deprecated `noaa-nexrad-level2` bucket is not used. Four CONUS stations (`KVBX`, `KAKQ`, `KAMX`, `KESX`); no Hormuz coverage. |
| NWS Context API | Active precipitation / storm weather gate (Part 8) | `backend/connectors/nws.py` | `api.weather.gov/alerts/active` by point with custom `User-Agent` | None | 30-min guard cadence; 4 station requests per cycle | Active precipitation or storm alert names suppress radar candidates. Missing or stale context (>90 min) fails closed. Logged to `radar_observations` as `nws_weather` rows. |
| FAA Temporary Flight Restrictions | Airspace notice / leading indicator (Part 9, `notice`) | `backend/connectors/faa_tfr.py` | `tfr.faa.gov/geoserver/TFR/ows` WFS GeoJSON | None | 30-min guard cadence; 6-hour client TTL cache | Parses active TFR polygons and keywords (TFR, GPS-testing, rocket-launch, naval live-fire, security, hazard). Logged to `context_observations`; active geolocated notices within 50 km / 60 min tag matching candidates `scheduled_warned` and suppress them. |
| NGA Maritime Safety Information | Maritime warning / leading indicator (Part 9, `notice`) | `backend/connectors/nga_msi.py` | `msi.nga.mil/api/publications/broadcast-warn` | None | 30-min guard cadence; 6-hour client TTL cache | Connector is wired, but `msi.nga.mil` is under maintenance and returned HTTP 503. Errors are logged and retried at the guarded cadence. Parsed warnings join the notice filter when available. |
| US NWS marine alerts | US coastal marine warning proxy for part of the NGA MSI gap (Part 9, `notice`) | `backend/connectors/nws_marine.py` | `api.weather.gov/alerts/active` by offshore point with custom `User-Agent` | None | 30-min guard cadence under the shared `nws_api` policy; 1,800 s TTL; 3 offshore proxy points | Active NWS marine weather warnings near KVBX, KAKQ, and KAMX are logged to `context_observations` as `notice` rows. US coastal waters only; no AOI, global, naval live-fire, missile, or GPS notice coverage. Zone-level alerts often have no polygon, so the fixed proxy point is used. Not an NGA MSI replacement. |
| Open-Meteo air quality | Air-quality / industrial proxy (Part 9, `air_quality`) | `backend/connectors/open_meteo_air.py` | `air-quality-api.open-meteo.com/v1/air-quality` | None | 30-min guard cadence; one multi-location request for 7 points | PM2.5, NO2, SO2 (plus PM10, CO stored in raw) at the PIR ports/refineries and four CONUS stations. Model/station-assimilated proxy, not a local sensor. Logged to `context_observations`; persistent 2.5-sigma spikes or sudden drops become triggers. |
| EPA AirNow public hourly files | Ground-sensor air-quality / industrial proxy (Part 9, `air_quality`) | `backend/connectors/airnow.py` | `files.airnowtech.org/airnow/{YYYY}/{YYYYMMDD}/HourlyData_{YYYYMMDDHH}.dat` | None | 30-min guard cadence; latest complete UTC hour with 2-hour lag | Ground monitors near KVBX (Santa Maria PM2.5, NRP NO2), KAKQ (Shirley Plantation PM2.5/NO2/SO2), and KESX (Jean PM2.5, RT NO2). PM2.5 direct; NO2 ppb x 1.88 and SO2 ppb x 2.62 to ug/m3. No AirNow hourly rows for the AOI or KAMX. Logged to `context_observations`; persistent spikes need 3 same-source readings. |
| Open-Meteo lightning potential | Lightning false-positive filter (Part 9, `lightning`) | `backend/connectors/lightning.py` | `api.open-meteo.com/v1/forecast` hourly `lightning_potential` | None | 30-min guard cadence; one multi-location request for 7 points | Model lightning-potential proxy, not observed NOAA GLM flashes. Any positive value within 50 km / 30 min suppresses matching alerts with `suppressed_by = lightning`. |
| CelesTrak GP elements | Satellite pass coverage (Part 9, `space`) | `backend/connectors/celestrak.py` | `celestrak.org/NORAD/elements/gp.php` JSON by `CATNR` | None | 30-min guard cadence; 6-hour client TTL cache; 5 satellites | Sentinel-5P, NOAA-20, Terra, Aqua, and Landsat 9. Approximate two-body pass windows over monitored points set `coverage_status`. Coverage context only; not a precision ephemeris. |
| IMF PortWatch | Maritime / chokepoint context for automatic regions (`maritime`) | `backend/connectors/portwatch.py` | ArcGIS `Daily_Chokepoints_Data` query endpoint | None | 30-min guard cadence; 6-hour cache; latest daily date only | Two guarded ArcGIS queries (max date, daily rows) with the 28 chokepoint coordinates embedded as a static reference from the public PortWatch table. Stores the latest daily transit counts as global point context with a 7-day window because the public table is date-only and can lag a few days. Each successful run replaces the prior PortWatch snapshot rows. Context only; a transit count is not an incident attribution. |
| ReliefWeb | Humanitarian report context (`news`) | `backend/connectors/reliefweb.py` | `api.reliefweb.int/v2/reports` | Free pre-approved `RELIEFWEB_APPNAME` | 30-min guard cadence when configured; skipped with a data gap when unset | API v2 rejects unapproved appnames and the website RSS blocks automated access, so no scraping is used. Reports have country tags, not site coordinates, so they stay country-level AOI context with no point geometry. Context only; report bodies are not republished. |
| NOAA NDBC | Marine observation context for automatic regions (`maritime`) | `backend/connectors/noaa.py` | `ndbc.noaa.gov/data/latest_obs/latest_obs.txt` | None | 30-min guard cadence; fixed subset of 14 stations | Parses wind, gust, waves, pressure, air and water temperature for selected stations near monitored coastlines and automatic-region seas. The latest observation per station replaces the prior NDBC snapshot rows. Context only; a buoy reading is not a hazard or strike attribution. |
| NOAA CO-OPS Tides and Currents | Coastal water-level context for automatic regions (`maritime`) | `backend/connectors/noaa.py` | `api.tidesandcurrents.noaa.gov/api/prod/datagetter` | None | 30-min guard cadence; 3 fixed tide gauges | Latest water level in meters at MLLW for Sewells Point, Virginia Key, and Galveston Bay Entrance North Jetty. The latest reading per gauge replaces the prior CO-OPS snapshot rows. Context only; a tide reading is not flooding or strike attribution. |
| FAA NAS Airport Status | Airspace / airport status context for automatic regions (`air`) | `backend/connectors/faa_nas.py` | `nasstatus.faa.gov/api/airport-status-information` XML | None | 30-min guard cadence | Parses active ground delay programs, arrival/departure delays, and closure/restriction notices (which may be partial restrictions). Notices whose `Reopen` time is before `Update_Time` are dropped as expired. Airport coordinates come from a small static OurAirports public-domain reference table; unmapped airport codes are skipped, not guessed. The latest status per airport replaces the prior FAA snapshot rows. Context only; an airport status or restriction notice is not an incident attribution. |

### What a live run actually queries

- **FIRMS:** with `FIRMS_MAP_KEY`, `https://firms.modaps.eosdis.nasa.gov/api/area/csv/{FIRMS_MAP_KEY}/VIIRS_SNPP_NRT/{west,south,east,north}/1`. With no key, the keyless global 24h CSVs `J1_VIIRS_C2_Global_24h.csv` (NOAA-20), `J2_VIIRS_C2_Global_24h.csv` (NOAA-21), and `MODIS_C6_1_Global_24h.csv` (MODIS) are merged and filtered to the 24-hour lookback. The keyless Suomi NPP CSV path returns only a header row, so it is skipped.
- **USGS:** bbox 24-28 N, 54-59 E, start = now - 24 h, end = now, `minmagnitude=2.5`, `limit=50`.
- **GDELT:** `query=GDELT_QUERY`, `mode=artlist`, `maxrecords=40`, `format=json`, `timespan=24h`, `sort=hybridrel`.
- **IODA:** `from` = now - 24 h, `until` = now, `entityType=country`, `entityCode` in `IRN, ARE, OMN`, `limit=20` each.
- **SWPC:** `https://services.swpc.noaa.gov/json/planetary_k_index_1m.json`; the newest row at or near now is stored as Kp state for the live dataset. Part 7 also polls Kyoto Dst under the same provider policy and logs both Kp and Dst as context observations.
- **EMSC:** keyless FDSN event query for AOI seismic summaries; events are normalized and logged to `proxy_observations` as seismic readings. No waveforms.
- **Open-Meteo:** keyless 15-minute surface pressure, wind speed, and precipitation for AOI stations; logged to `proxy_observations` as pressure readings.
- **NEXRAD:** unsigned S3 list on recent hourly prefixes and archive object GET for the latest V06 scan per station; REF and RHO summaries are logged to `radar_observations` as `radar` rows.
- **NWS:** active alerts by point for each target station; matched precipitation/storm alert names are logged as `nws_weather` rows.
- **FAA TFR:** WFS `GetFeature` for `TFR:V_TFR_LOC` (up to 300 features, GeoJSON, EPSG:4326); active TFR keyword and centroid rows are logged to `context_observations`.
- **NGA MSI:** `broadcast-warn?output=json`; the endpoint returned HTTP 503 during build, so no live MSI rows were available. The connector records the error and retries at the guarded cadence.
- **US NWS marine alerts (`nws_marine`):** `api.weather.gov/alerts/active?status=actual&message_type=alert&point=<lat,lon>` for three fixed offshore proxy points near KVBX, KAKQ, and KAMX; custom `User-Agent` required; uses the shared `nws_api` guard policy at 30 minutes. US coastal waters only; not an NGA MSI replacement.
- **Open-Meteo air quality:** one multi-location request for 7 points with `hourly=pm2_5,pm10,nitrogen_dioxide,sulphur_dioxide,carbon_monoxide`, `past_days=2`, `forecast_days=1`, `timezone=UTC`.
- **Open-Meteo lightning:** one multi-location request for 7 points with `hourly=lightning_potential`, `past_days=1`, `forecast_days=1`, `timezone=UTC`. Values are a model proxy, not flash counts.
- **CelesTrak GP:** `CATNR=42969,43013,25994,27424,49260`, `FORMAT=json`; five requests per cycle with a 6-hour client TTL cache. Pass windows use approximate two-body propagation.
- **PortWatch:** ArcGIS queries for the maximum `date` in `Daily_Chokepoints_Data` and the rows for that date. Chokepoint coordinates are embedded static reference from the public PortWatch table. Only the latest date is stored; date-only observations use 00:00 UTC and a 7-day context window.
- **ReliefWeb:** `GET api.reliefweb.int/v2/reports?appname=...&limit=30&sort[]=date:desc` with an approved `RELIEFWEB_APPNAME`. The connector returns `skipped` with the env-var name when it is unset. No RSS scraping, no synthetic reports, and no inferred point coordinates.
- **NOAA NDBC:** one GET of `latest_obs/latest_obs.txt`; only the fixed station list is parsed and rows older than 48 hours are dropped.
- **NOAA CO-OPS:** one guarded water-level request per fixed station with `datum=MLLW`, `units=metric`, `time_zone=gmt`, `date=latest`. A failed station is recorded in the run message while other stations still save.
- **FAA NAS:** one GET of airport-status XML. `Update_Time` is the observation time; only airports with coordinates in the static reference map become point events.

## Static area exposure reference

Automatic regions carry a 50 km area exposure card. It is static reference data, not a live feed, and it is not polled. The extract lives in `backend/data/exposure_reference.json.gz` and is built offline by `scripts/build_exposure_reference.py` (extracted **2026-12-30**).

| Layer | Source | Licence | Filter and size |
|---|---|---|---|
| Ports | Natural Earth 10m ports | Public domain | All port points; 1,081 |
| Airports | Natural Earth 10m airports | Public domain | Major, mid-size, and military airport points; spaceports excluded; 890 |
| Power plants | WRI Global Power Plant Database | CC BY 4.0; cite World Resources Institute | Plants with capacity >= 100 MW and valid coordinates; 7,832 |
| Hospitals | Wikidata hospital-class items | CC0 | Items classified under hospital (Q16917) with coordinates and a label; 35,600 unique items |
| Population | Natural Earth 10m populated places | Public domain | Populated places with `POP_MAX` >= 50,000; 4,215 |

Each card shows the nearest three matches per layer and straight-line distance from the region center. Population is the sum of static city population estimates inside 50 km, with the largest places listed. `GET /api/exposure?lat=&lon=` returns the same static card for one point; the lead detail uses it for the nearby high-exposure asset list at the lead location.

Caveats shown in the API, UI, and brief:

- Static reference only; not live telemetry and not a complete registry.
- Distance is straight-line and ignores roads, terrain, and borders.
- Ports, airports, power plants, and hospitals show proximity only, not operating status, capacity, damage, ownership, or current activity.
- Population excludes towns under 50,000 and rural areas, and is not a current census count.
- A missing entry means unknown coverage, not zero.

The full card is attached to automatic regions and brief sections. The lead detail uses the point endpoint for a short nearby-asset list. Exposure data does not add to alert scores. `OurAirports` remains a separate static reference used by the FAA NAS connector.

## Reference sources (not polled)

| Source | Spec role | Why it is not wired in v0.2 | License or terms to respect | Integration note |
|---|---|---|---|---|
| Cloudflare Radar | Second regional DNS/web traffic drop proxy | Requires a free API token; Part 9 keeps it as a stub because IODA covers the outage category | Cloudflare API terms | Add as another `outage` connector when a free token is available. Two feeds in the same category would still need an independence check before counting as 2 corroborating types. |
| adsb.lol | Air order-of-battle proxy; tanker/AWACS darkening, holding patterns | PIR-01 is scoped to maritime disruption cues; adds an air layer and new scoring decisions | ODbL 1.0 for daily archives; 2026 quota tiers: 500 keyless/day, 1,000 free key/day, 7,200/day with feeder | 2026 override replaces ADS-B Exchange. OpenSky Network (400 anon / 4,000 registered / 8,000 feeder credits/day), adsb.fi (1 req/sec personal non-commercial), and AvioADSB (100/day anon; 10k/month contributor) are added as reference slots. adsb.lol's live point API is wired as `adsb_lol_live` (seven fixed zones: Hormuz AOI, four radar stations, Ukraine, and Black Sea; keyless, ODbL 1.0 attribution); its daily archives and AvioADSB remain reference only. OpenSky, adsb.fi, and adsb.lol are wired as Part 7/8 flight connectors. Skipped: ADS-B Exchange, airplanes.live. |
| CelesTrak | Public GP elements and satellite pass coverage | Wired by Part 9 for five public imaging, thermal, and trace-gas satellites with a 6-hour cache | Public catalog; check per-series notes. Public and commercial satellites only. | Part 9 pass coverage sets `coverage_status` on alerts. Approximate two-body propagation, not a precision ephemeris. Part 2 GP/TLE epoch diffing remains reference-only. |
| Copernicus Data Space | Sentinel-2 optical (10-20 m) and Sentinel-1 SAR (5-20 m, 6-day two-satellite / 12-day one-satellite repeat) | Manual or queued imagery check after a cue | Copernicus open data, free account | Replaces Sentinel Hub EO Browser, retired 2026-03-20. |
| ASF Vertex | Processed SAR / InSAR scenes | Needs free Earthdata Login; not a live trigger | NASA / ASF terms, Earthdata Login | Analyst follow-up link after a cue. |
| Off-Nadir Delta | No-login viewer for recent Sentinel-1 and NASA/ISRO NISAR L-band passes | No API integration in v0.2 | Check site terms | Analyst follow-up link after a cue. |
| ACLED | Human-verified conflict events for baseline and validation | Slower cadence, account required, non-commercial license | **Free tier is limited to non-commercial research only** | Do not put ACLED data into a commercial product or a live trigger without a suitable license. |
| UCDP | Human-verified conflict events for baseline and validation | Slower cadence, token required | UCDP terms; cite the dataset | Use for historical baseline and retrospective validation. |

### Sources named in the spec that LATTICE does not use

The Part 2 register in [multi-int.md](multi-int.md) lists the maritime, space, ground, SIGINT/cyber, MASINT, and FININT sources that are mapped but not polled. Key points:

- **aisstream.io:** excluded. The spec says it shuts down permanently on 2026-12-31 UTC and no new keys are issued. LATTICE has no AIS socket in v0.2. If maritime tracks are added, use Open Waters AIS, AISHub (give-to-get exchange with a local AIS receiver), Digitraffic, or Kystverket, and treat vessel presence as order-of-battle context, not proof of hostile intent.
- **RIPE Atlas v1:** not used. The Part 2 register points future read-only probes to the current API and explicitly avoids v1.
- **KiwiSDR:** listed as manual / permitted use only. LATTICE does not scrape or automate KiwiSDR.
- **Sentinel Hub EO Browser:** retired 2026-03-20 per the spec. Use Copernicus Data Space instead.
- **gpsjam.org:** the H3/NIC aggregation methodology is not implemented. There is no ADS-B or GNSS-jamming connector in this repo. The SWPC Kp filter is wired so future GNSS/RIPE cues can be suppressed during storms.
- **Classified sensors, raw intercepts, classified weapons tables:** out of scope by design.
- **Part 4 skipped and stub-only sources:** ADS-B Exchange and airplanes.live are skipped for the 2026 ADS-B override. OpenCorporates is skipped because free access is narrow and Essentials starts at £2,250/yr for 500 calls/mo; use UK Companies House API and Canada BODS. PatentsView API is skipped (shutdown 2026-03-20); use USPTO Open Data Portal only. Paid commercial feeds, proprietary internal telemetry, and automated strategic intent stay stubs and are never mocked. Full list in [part4.md](part4.md).

## Licensing rules in the live loop

- **GDELT:** open and commercial use allowed with attribution. Live evidence rows link to the original article URL and store the domain, language, and source country. The brief and README credit GDELT.
- **NASA FIRMS:** NASA open data. Link to the FIRMS map in evidence rows; follow NASA attribution guidance.
- **USGS:** public domain as a U.S. government work. Link to the USGS event page.
- **IODA:** open research data from Georgia Tech. Link to the IODA dashboard.
- **NOAA SWPC:** NOAA open data. Link to the SWPC planetary K index page; do not present Kp or Dst as proof of jamming.
- **EMSC:** public seismic data; cite EMSC. Event summaries only, no waveforms.
- **Open-Meteo:** free non-commercial API; attribution required. Pressure values are model output, not a local barometer.
- **NEXRAD Level II:** NOAA open data via AWS Open Data; unsigned S3 requests. **NWS:** NOAA public data; custom User-Agent required.
- **Part 2 register:** non-commercial and citation rules apply to GFW (non-commercial, cite), Vantor (CC BY-NC 4.0), and ICIJ (ODbL / CC BY-SA, cite ICIJ). Umbra and Wyvern are CC BY 4.0; GLEIF and Safecast are CC0; OFAC and US government records are public domain; WorldCover is CC BY 4.0. OFAC SDN is now loaded daily into the live watchlist for name screening only; the other Part 2 rows remain reference-only.
- **Map tiles:** Esri World Imagery. The Leaflet control shows Esri attribution. Review Esri's terms before public or high-volume use; a self-hosted or offline map is not included.
- **Vendored frontend code:** Leaflet 1.9.4 (BSD-2-Clause); Manrope, IBM Plex Mono, and Instrument Serif (SIL OFL 1.1).

## Freshness and gaps

- Freshness is computed at read time from `observed_at`, not frozen at ingest.
- A skipped, errored, or not-yet-run connector appears in `data_gaps` in the overview, brief, and UI notice. Empty is recorded as `empty` and described as unknown coverage, not as a negative finding.
- If GDELT or IODA items cannot attach to a point cluster, they remain visible as unconfirmed AOI-scoped signal groups. They are never plotted at invented coordinates.
- No interpolation, synthetic fill, or borrowed coordinates are used to cover a missing feed.
- A missing, stale, or failed SWPC reading leaves the Kp filter inactive (`unknown` or `stale`) and is shown as a gap. It is not replaced with a synthetic value in live mode.
- Live feeds can be delayed, rate-limited, revised, or wrong. Treat every event as a lead for verification.
