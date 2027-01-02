# Missing live data

Last checked: **2026-12-30** (UTC).

This note records live data that LATTICE requests or is expected to show, but
cannot get with the current free and keyless rules. Each item lists what was
tried, why it failed, and what is needed to recover it. This file is a status
record, not a promise that the data will be obtained. It also lists keyless
proxy feeds that now fill some gaps.

All items below stay outside the live data or remain clearly labelled as
unavailable. No synthetic row is used to fill a live gap.

## Blocked live sources

| Source | Requested data | Result on 2026-12-30 | Cause | How to recover |
|---|---|---|---|---|
| NGA Maritime Safety Information (`nga_msi`) | Active maritime warnings and notices for the notice filter | No live NGA rows. Connector is wired and retries. A keyless US NWS marine alert proxy added 2026-12-30 covers US coastal waters at three offshore proxy points only. | `msi.nga.mil` is under maintenance and returns HTTP 503. The root page shows `MAINTENANCE`; API variants also return 503. `www.nga.mil` works, but it has no public MSI API path from this environment. | Wait for NGA maintenance to end. The wired connector will log and retry at the guarded 30-minute cadence. Keep the NWS marine proxy as a US-only partial cover. |
| NOAA GOES GLM (`noaa_glm`) | Observed lightning flash summaries for the 50 km / 30 min false-positive filter | No live rows. Stub. Live filter uses the Open-Meteo lightning-potential model proxy. | Public S3 buckets `noaa-goes19` and `noaa-goes18` hold raw `GLM-L2-LCFA` 20-second HDF5/NetCDF-4 granules (about 330–365 KB each). There is no lighter summary prefix. A 30-minute window needs about 90 files per satellite (tens of MB per cycle), and this environment has no HDF5/NetCDF reader installed. | Add a NetCDF/HDF5 reader and a scheduled window processor, or find a published GLM summary product. Do not poll raw granules from the request path. |
| OpenAQ (`openaq`) | Ground-station air-quality readings at the monitored points | No live rows. Stub. Live air quality uses Open-Meteo and, where available, AirNow. | OpenAQ API v3 returns HTTP 401: `A valid API key must be provided in the X-API-Key header`. API v2 is retired (HTTP 410). The public S3 archive is keyless, but it lacks easy location metadata and coordinates without the API. | Register a free OpenAQ API key and set `OPENAQ_API_KEY`. |
| Cloudflare Radar (`cloudflare_radar`) | Second regional internet outage / traffic-drop proxy | No live rows. Stub. IODA is the live outage proxy. | The Radar API returns HTTP 401/400 without an API token; the public Radar page returns HTTP 403 from this environment. | Create a free Cloudflare API token with Radar read access and set the matching environment variable. |
| Sentinel-5P TROPOMI (`sentinel5p_tropomi`) | Trace-gas product context over the AOI | No live rows. Stub. Satellites still appear in CelesTrak pass coverage. | The Copernicus CDSE catalogue (`catalogue.dataspace.copernicus.eu`) timed out after 45 seconds with 0 bytes. Product download needs an account and a defined product pipeline. | Create a CDSE account, choose a public product subset, and add a guarded download/parse path. |
| ReliefWeb (`reliefweb`) | Humanitarian reports for automatic-region context | No live rows. Connector is wired and records a skipped run with this gap. | API v2 requires a pre-approved `appname`; an unapproved name returned HTTP 403 on 2026-12-30. The website RSS returned HTTP 444: not available for scraping. | Request an approved appname from ReliefWeb and set `RELIEFWEB_APPNAME`. No scraping or synthetic fill is used. |

## Recovered with a keyless proxy (2026-12-30)

| Source | Proxy used | What was checked | Limits |
|---|---|---|---|
| NASA FIRMS (`firms_viirs`) | Keyless global 24h CSVs: NOAA-20 VIIRS (`J1_VIIRS_C2_Global_24h.csv`), NOAA-21 VIIRS (`J2_VIIRS_C2_Global_24h.csv`), and MODIS (`MODIS_C6_1_Global_24h.csv`) under `https://firms.modaps.eosdis.nasa.gov/data/active_fire/` | HTTP 200 with real rows: about 6.5 MB and 79k rows per VIIRS file, about 0.6 MB and 8k rows for MODIS. The keyless Suomi NPP CSV path returned only a header. Rows from all three files are merged, filtered to the 24-hour lookback, and clustered. It uses a 6-hour cache. | The three global CSVs are larger than a keyed AOI query. A free `FIRMS_MAP_KEY` enables the smaller AOI-bbox area query. |

## Partial keyless proxy for NGA MSI (2026-12-30)

| Proxy used | What was checked | Limits |
|---|---|---|
| US NWS marine alerts through keyless `https://api.weather.gov/alerts/active?status=actual&message_type=alert&point=<lat,lon>` with a custom User-Agent. The `nws_marine` connector polls three fixed offshore proxy points near KVBX (34.75, -120.65), KAKQ (36.98, -76.50), and KAMX (25.55, -80.15) through the shared `nws_api` guard policy at 1,800 s. | HTTP 200. A live fetch returned 1 active marine alert at KVBX (Marine Weather Statement; zones PZZ645, PZZ650, PZZ655) and 0 active alerts at KAKQ and KAMX. Alerts are logged as Part 9 `notice` observations (`source = nws_marine`) and can suppress matching candidates within 50 km / 60 min. | US coastal waters only. No coverage for the PIR AOI (Strait of Hormuz), Ras Tanura, or any non-US water. These are NWS marine weather warnings (gale, storm, small craft, marine weather statement, and similar), not NGA MSI broadcasts. They do not cover naval live-fire, missile, GPS-testing, exercise, or global maritime warning notices. Zone-level alerts often have no polygon, so the fixed offshore proxy point is used as the labelled location. Three proxy points only; not a complete US coastline feed. Not an NGA MSI replacement. |

## Proxy coverage for remaining gaps

| Missing source | Existing proxy | What the proxy does not replace |
|---|---|---|
| NGA MSI (`nga_msi`) | FAA TFR WFS for airspace notices; keyless US NWS marine alerts for US coastal waters at three offshore proxy points; GDELT wire items for reported maritime warnings | No global geolocated maritime warning feed and no AOI coverage. The NGA connector stays wired for when the site returns. The NWS marine proxy covers only US coastal weather warnings. |
| NOAA GOES GLM (`noaa_glm`) | Open-Meteo lightning-potential model within 50 km / 30 min | It is a forecast/risk model, not observed flash counts. |
| OpenAQ (`openaq`) | EPA AirNow ground monitors at KVBX, KAKQ, and KESX; Open-Meteo air quality at all seven points | AirNow covers only three CONUS stations. Open-Meteo is model/station-assimilated, not a local sensor. |
| Cloudflare Radar (`cloudflare_radar`) | Georgia Tech IODA outage summaries, country-scoped to the AOI | IODA does not measure web traffic or DNS drops in real time. |
| Sentinel-5P TROPOMI (`sentinel5p_tropomi`) | CelesTrak pass coverage for Sentinel-5P; Open-Meteo and AirNow air quality; existing satellite context | It does not replace TROPOMI column products. |

## Partial source coverage

| Source | Missing part | What was checked | Current handling |
|---|---|---|---|
| EPA AirNow (`airnow`) | No AirNow hourly rows for the PIR AOI points or KAMX / Homestead. | Keyless hourly files at `files.airnowtech.org` returned rows for KVBX, KAKQ, and KESX only. No rows were found for the AOI, Ras Tanura, or KAMX in recent complete hours. | AirNow is wired and supplies 7 ground readings for KVBX, KAKQ, and KESX. Open-Meteo remains the air-quality source for the AOI and KAMX, clearly marked as a model/station-assimilated proxy. |
| AirNow (`airnow`) | Latest hour is never used. | Hourly files appear about 50 minutes after the hour; the current and previous hour files can be partial or missing. | The connector uses the latest complete UTC hour with a 2-hour lag and falls back one more hour if needed. |

## Not requested or excluded by terms

- **Blitzortung:** not polled. Its terms prohibit automatic download. The
  Open-Meteo lightning-potential proxy is the documented replacement.
- **Keyed or paid sources from Parts 2–8:** they remain stubs or reference
  rows as listed in their Part documents. They are not live data gaps in this
  review because no free key or public endpoint was found for them.

## Notes

- The live `/api/overview` and `/api/part9` payloads show these gaps at run
  time. This file gives the longer reason and recovery step.
- Do not add a paid key or a restricted feed to fill an item above.
- If a key is added later, keep it out of source files and commit history.
  Use project secrets or environment variables.
