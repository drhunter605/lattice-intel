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

## Proxy feed coverage in this repo

| Proxy area | Spec source | Status |
|---|---|---|
| Thermal / strike warning | NASA FIRMS VIIRS 375 m | **Wired** (needs free `FIRMS_MAP_KEY`). Never treated as a strike. |
| Seismic cross-reference | USGS Earthquake Catalog | **Wired**, keyless, M2.5+ in AOI. Weak corroboration in this tectonic AOI. |
| Internet / grid disruption | Georgia Tech IODA | **Wired**, keyless, country-level BGP/network outage events for IRN, ARE, OMN. |
| Internet disruption (second feed) | Cloudflare Radar | **Reference only.** Needs `CLOUDFLARE_RADAR_TOKEN`; not wired in v0.1. |
| Narrative velocity | GDELT DOC 2.0 | **Wired**, keyless, rate-limited. One source for tiering. |
| GNSS jamming | gpsjam.org methodology (aircraft NIC aggregated onto H3 hexes) | **Not included.** No flight data or H3 code in this repo. |
| Air order of battle | adsb.lol or ADS-B Exchange | **Reference only.** Not wired; PIR-01 is scoped to maritime disruption. |
| Maritime order of battle | AISHub or Open Waters AIS | **Not included.** The spec says not to use aisstream.io (permanent shutdown 2026-12-31; no new keys); LATTICE does not. |
| Overhead imagery / SAR | Copernicus Data Space (Sentinel-1 SAR, Sentinel-2 optical), ASF Vertex, Off-Nadir Delta | **Reference only.** The brief recommends an imagery check after a multi-source cue; it does not fetch scenes. |
| Human-verified conflict baseline | ACLED, UCDP | **Reference only.** Slower cadence; respect ACLED's non-commercial research license. |
| Collection planning | CelesTrak public TLEs | **Reference only.** No pass prediction. |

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

## Licensing of external tools

LATTICE's own code is MIT. Tools listed above are not distributed here, so their licenses do not apply to this repository. If you integrate them, review their current terms: for example, ODIN is AGPL-3.0 per the spec, Neo4j Community has its own license, and Mattermost, Matrix, QGIS, SIERRA, and Maltego each have separate terms. Source-data terms are in [data-sources.md](data-sources.md).
