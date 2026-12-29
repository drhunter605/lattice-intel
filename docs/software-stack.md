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
| Thermal / strike warning | NASA FIRMS VIIRS 375 m | **Wired** (needs free `FIRMS_MAP_KEY`). Never treated as a strike. |
| Seismic cross-reference | USGS Earthquake Catalog | **Wired**, keyless, M2.5+ in AOI. Weak corroboration in this tectonic AOI. |
| Internet / grid disruption | Georgia Tech IODA | **Wired**, keyless, country-level BGP/network outage events for IRN, ARE, OMN. |
| Internet disruption (second feed) | Cloudflare Radar | **Reference only.** Needs `CLOUDFLARE_RADAR_TOKEN`; not wired in v0.2. |
| Narrative velocity | GDELT DOC 2.0 | **Wired**, keyless, rate-limited. One source for tiering. |
| GNSS jamming | gpsjam.org methodology (aircraft NIC aggregated onto H3 hexes) | **Not included.** No flight data or H3 code in this repo. |
| Air order of battle | adsb.lol or ADS-B Exchange | **Reference only.** Not wired; PIR-01 is scoped to maritime disruption. |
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

LATTICE's own code is MIT. Tools listed above are not distributed here, so their licenses do not apply to this repository. If you integrate them, review their current terms: for example, ODIN is AGPL-3.0 per the spec, Neo4j Community has its own license, and Mattermost, Matrix, QGIS, SIERRA, and Maltego each have separate terms. Source-data terms are in [data-sources.md](data-sources.md); Part 2 source access and licences (GFW non-commercial, Vantor CC BY-NC 4.0, ICIJ ODbL / CC BY-SA, Umbra and Wyvern CC BY 4.0, GLEIF and Safecast CC0, OFAC public domain) are in [multi-int.md](multi-int.md); Part 3 access, licences, and proxy rules are in [part3-hub.md](part3-hub.md).
