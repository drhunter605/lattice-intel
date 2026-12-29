# Part 4: Final free additions and 2026 overrides

This page covers the **Part 4** build (v0.4). Part 4 adds a free-source and open-source platform layer on the **Part 3 shared spine**. It reuses existing open-source platforms before any custom rebuild, applies the 2026 ADS-B and patent overrides over Parts 1–3, and keeps paid, proprietary, and intent-inference functions out of scope as stubs.

**v0.5 note:** Part 5 adds free mosaic triangulation on this shared spine, including 2026 changes for SAM.gov/FPDS.gov, ohsome 2.0, and UKSL. Part 4 counts and rules are unchanged; see [part5.md](part5.md).

## Status in v0.4

**No Part 4 external source is live.** The Part 4 register has **32 rows across 11 modules**:

- **30 stubs** — adapter exists, disabled, returns `available: false` and `records: []`.
- **2 reference rows** — `abusech_ioc` and `cisa_kev`, reused from the Part 2 and Part 3 registers.
- **0 new wired connectors.**

The only wired external check in the whole app remains the Part 3 built-in `snapshot_sha256` path. The Part 4 layer has **0 live connectors** and returns **0 records**. The Hub and Part 4 screens show this gap.

Part 4 reuses the Part 3 spine:

| Spine piece | Reused behaviour | Part 4 contributors |
|---|---|---|
| Splink ER | Same `splink==4.0.17` + DuckDB Fellegi-Sunter scorer, explicit priors, reversible cluster IDs, no entity merges. | OpenAleph, Aleph Pro, GEM Ownership Tracker, UK Companies House, Canada BODS, MISP, OpenCTI. |
| ICS 206-01 provenance | Same seven claim fields, ≥365-day retention for bottom-line findings, required AI/CV limits. | OpenAlex, Crossref, Semantic Scholar, arXiv, ClinicalTrials.gov v2, PubMed, openFDA, World Bank, HDX HAPI, ReliefWeb, GEM, Climate TRACE, OpenAleph, Aleph Pro. |
| Human ACH queue | Same PIR feedback values (`useful`, `false_positive`, `gap`) and optional note. No automatic intent labels. | MISP, OpenCTI, OpenAleph, Aleph Pro, GEM ownership. |
| Anti-spoofing gate | Same denied-vs-injected classifier, gpsjam and SWPC Kp cross-check, and lead-not-proof rule. | adsb.lol, OpenSky Network, adsb.fi, AvioADSB, MISP, OpenCTI. No ADS-B connector is live, so no air track is scored. |
| Query OPSEC + cache | Same `LATTICE_TARGET_PROXY` gate, HMAC-SHA256 cache keys, export sanitizers. No second HTTP or cache wrapper. | All Part 4 platform and source slots. |

Live mode starts with 0 Part 4 records. Demo mode adds **no synthetic Part 4 rows**; its shared-spine counts come from the synthetic Part 3 demo.

## OSS platforms: reuse before rebuild

| Platform | Version and licence | Native integration | Reuse rule | Spine target |
|---|---|---|---|---|
| MISP | v2.5, AGPLv3 | Ingest free IOC feeds (CIRCL, abuse.ch, CISA KEV, OTX) in MISP. | Do not rebuild the core IOC graph. Keep MISP as the IOC store and feed source. | Claims + provenance, ACH queue, Splink ER. |
| OpenCTI | Current, Apache 2.0 | Native MISP connector → STIX 2.1 GraphQL graph of actors, campaigns, and TTPs. | Do not build a custom IOC graph, STIX parser, or GraphQL client. | Splink ER, claims + provenance, ACH queue. |
| OpenAleph | DARC fork, open source | FollowTheMoney-compatible vault; OCR and index scanned PDFs and spreadsheets; auto cross-reference names, phones, and tax IDs across leaks and registries. | Reuse the vault and its indexing/OCR. Do not build a custom leak indexer. | Splink ER, claims + provenance, ACH queue. |
| OCCRP Aleph Pro | Managed Aleph Pro, OCCRP terms | FollowTheMoney-compatible vault with document search and cross-reference. | Use when a managed vault is already licensed; do not duplicate its search or cross-reference engine. | Splink ER, claims + provenance, ACH queue. |
| Global Energy Monitor (GEM) | GIPT Sept 2026; Ownership Tracker Nov 2026; GEM terms | GIPT covers 31,000+ assets. Ownership Tracker covers 27,000+ entities with PermID, LEI, and ownership trees. | Reuse GEM asset and ownership data instead of building a power-asset or ownership inventory. | Splink ER, claims + provenance, Part 2 ownership links. |
| Climate TRACE | v5.14.0; Climate TRACE terms | Monthly satellite-backed emissions across 901M assets and 11,575 power plants. Beta API: keep volume low. Use as a plant-activity proxy when filings lag. | Reuse Climate TRACE data as a proxy; do not build a custom emissions estimator or bulk scraper. | Claims + provenance. |

Every platform adapter is a stub in v0.4. Each payload includes `native_integration`, `reuse_rule`, `schema_mapping`, `schema_fields`, `required_env`, and `spine_targets`. No platform connection is made and no records are returned. Schema mapping is descriptive; no MISP feed, OpenCTI connector, Aleph vault, GEM export, or Climate TRACE API call runs here.

## Part 4 source register (32 rows)

All rows have status `stub` except where marked `reference`. No request is sent for any row.

| Module | Source | Status | Access / quota note | Licence note |
|---|---|---|---|---|
| Threat Intel / Platforms | MISP | stub | AGPLv3, v2.5; self-hosted; API key; free IOC feeds (CIRCL, abuse.ch, CISA KEV, OTX) | AGPLv3 |
| Threat Intel / Platforms | OpenCTI | stub | Apache 2.0; native MISP connector; STIX 2.1 GraphQL graph | Apache 2.0 |
| Threat Intel / IOC Feeds | CIRCL IOC feeds | stub | Free feeds through MISP feed integration | CIRCL terms; verify per feed |
| Threat Intel / IOC Feeds | abuse.ch IOC feeds | reference (Part 2 row `abusech`) | Free Auth-Key; URLhaus no faster than every 5 min; through MISP | abuse.ch terms |
| Threat Intel / IOC Feeds | CISA KEV JSON feed | reference (Part 3 row) | Keyless JSON; through MISP | CC0 1.0 |
| Threat Intel / IOC Feeds | AlienVault OTX | stub | Free account/API key; pulses | OTX terms; verify |
| Document / Leak | OpenAleph (DARC fork) | stub | Self-hosted FollowTheMoney-compatible vault; OCR/index scanned PDFs and spreadsheets; auto cross-reference names, phones, tax IDs | OpenAleph OSS (DARC fork); verify dataset terms |
| Document / Leak | OCCRP Aleph Pro | stub | Managed deployment/account; FollowTheMoney-compatible | OCCRP Aleph Pro terms; verify |
| Global Energy / Industrial | GEM GIPT (Sept 2026) | stub | 31,000+ assets | GEM terms; cite; verify |
| Global Energy / Industrial | GEM Ownership Tracker (Nov 2026) | stub | 27,000+ entities; PermID, LEI, ownership trees | GEM terms; cite; verify |
| Global Energy / Industrial | Climate TRACE v5.14.0 | stub | Monthly emissions; 901M assets, 11,575 power plants; beta API, low volume | Climate TRACE terms; cite; verify |
| Non-US Corporate / UBO | UK Companies House API | stub | Free API key; officers, PSC filings; OGL v3.0 | OGL v3.0 |
| Non-US Corporate / UBO | Canada BODS | stub | Federal beneficial-ownership register | OGL Canada; verify |
| R&D / TECHINT | OpenAlex | stub | Free API; polite pool; CC0 | CC0 |
| R&D / TECHINT | Crossref | stub | Free REST API; polite pool | Crossref metadata terms; verify |
| R&D / TECHINT | Semantic Scholar | stub | Free API; free key advised to avoid 429s | Semantic Scholar terms; verify |
| R&D / TECHINT | arXiv | stub | Keyless API | arXiv terms; per-paper metadata licence |
| Biotech / MEDINT | ClinicalTrials.gov v2 | stub | Keyless API; 480k+ studies | US government public data |
| Biotech / MEDINT | PubMed | stub | 37M papers; free NCBI API key advised | NLM terms; verify |
| Biotech / MEDINT | openFDA | stub | Keyless API | US government public data |
| Macro / Humanitarian | World Bank | stub | Keyless API; 16,000+ series | World Bank terms; cite |
| Macro / Humanitarian | HDX HAPI | stub | Free API; app identifier | HDX terms; cite |
| Macro / Humanitarian | ReliefWeb | stub | Free API; appname; IDP, refugee, food-security baselines | ReliefWeb terms; cite |
| Network Exposure | Shodan InternetDB | stub | Keyless; open ports and CVEs for an IP | Shodan terms; verify |
| Network Exposure | GreyNoise | stub | Community/API access; verify free tier and key | GreyNoise terms; verify |
| Network Exposure | crt.sh | stub | Keyless CT log search | crt.sh terms; verify |
| Network Exposure | RIPEstat | stub | Keyless data API | RIPE NCC terms; cite |
| Network Exposure | RIPE RIS | stub | Keyless dumps/API; passive DNS history, BGP route leaks | RIPE NCC terms; cite |
| Cloud EO | Microsoft Planetary Computer (STAC + NASA HLS v2.0) | stub | STAC + HLS v2.0 harmonized Landsat/Sentinel-2 COGs; data free; Azure compute paid only if used | Terms; HLS open data; Azure paid only if used |
| Override / Air ADS-B | OpenSky Network | stub | 400 anon / 4,000 registered / 8,000 feeder credits/day; non-commercial | Non-commercial; verify |
| Override / Air ADS-B | adsb.fi | stub | 1 request/sec; personal non-commercial | Personal, non-commercial; verify |
| Override / Air ADS-B | AvioADSB | stub | 100/day anonymous; 10,000/month contributor; adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks | AvioADSB terms; verify |

`adsb.lol` and `uspto_odp` are updated in the Part 1 and Part 3 registers and appear in the overrides below. Their rows are not counted twice in the 32-row Part 4 register.

## 2026 overrides applied over Parts 1–3

### Air ADS-B (replaces Part 1 ADS-B Exchange)

**Skipped:** ADS-B Exchange (no free API; RapidAPI Community $10/mo, 10k req) and airplanes.live (starts at $25/mo).

| Provider | Status | Access and quota | Licence |
|---|---|---|---|
| adsb.lol | reference (Part 1 updated) | 500 keyless/day, 1,000 free key/day, 7,200/day with feeder; daily GitHub archives | ODbL 1.0 for daily archives |
| OpenSky Network | stub | 400 anonymous / 4,000 registered / 8,000 feeder credits per day | Non-commercial; verify OpenSky terms |
| adsb.fi | stub | 1 request/sec; personal non-commercial | Personal, non-commercial; verify |
| AvioADSB | stub | 100 requests/day anonymous; 10,000/month contributor; adds ACARS/VDL2/HFDL/SATCOM/ADS-C datalinks | AvioADSB terms; verify |

Applied changes: `adsb_lol` in `SOURCE_CATALOG` is updated to the 2026 quotas and ODbL 1.0 archives; OpenSky Network, adsb.fi, and AvioADSB are added as `reference` rows. No ADS-B connector is wired. No datalink text is collected.

### Patents (reinforces Part 3)

**Skipped:** PatentsView API — shut down 2026-03-20.

**Use:** USPTO Open Data Portal only. The Part 3 `uspto_odp` row stays a `stub`, with its note updated to state that PatentsView is skipped and USPTO Open Data Portal is the only patent source. No patent query is sent.

### Other skipped source

**OpenCorporates:** skipped. Free access is limited to qualifying journalists, NGOs, and academics; Essentials starts at **£2,250/yr** for 500 calls/mo. Use UK Companies House API, Canada BODS, and GLEIF LEI (Part 2) instead.

## Scope boundary: stubs only, do not mock

| Slot | Examples | Rule |
|---|---|---|
| Paid commercial feeds | Tasked sub-meter imagery, dark-web stealer corpora, shipping manifests | Out of scope. No purchase, no substitute telemetry, no simulated records. |
| Proprietary internal telemetry | Private sensor, operator, or corporate internal telemetry | Out of scope. No internal feed is accepted, inferred, or simulated. |
| Automated strategic intent | Automatic intent labels or scores for an actor or state | The app does not infer or assert strategic intent automatically. Ambiguity goes to the human ACH queue with PIR feedback. |

Each slot is an `AdapterInterface` stub with `out_of_scope: true`, `mock_allowed: false`, and a fetch result of `status: "stub"`, `available: false`, `records: []`.

## API, UI and tests

- **API:** `GET /api/part4?mode=demo|live`. The payload includes `summary`, `oss_platforms`, `register`, `sources`, `overrides`, `skipped`, `scope_boundary`, `spine`, `gaps`, and `caveats`. Invalid mode returns HTTP 422.
- **UI:** the **Part 4** tab shows the shared-spine reuse cards, OSS platform cards, 2026 overrides with applied-register checks, skipped sources, scope-boundary stubs, and the full 32-row register. Demo and Live both show 0 records; the gaps text changes by mode.
- **Config:** optional environment variables are listed in `.env.example`. Setting them marks a slot `configured` but does **not** enable a connector in v0.4. No request is made.
- **Tests:** `tests/test_part4.py` covers the register counts, platform reuse metadata, overrides applied in Part 1/3 registers, scope stubs, shared-spine reuse, Demo/Live API honesty, schema/env declarations, and the zero-record guard.

## Limits and honesty

- No Part 4 external source is polled, downloaded, or connected. All 30 stubs and 2 reference rows return zero records; the three scope-boundary stubs return zero records.
- Free-source quotas, access tiers, and licences are recorded from the Part 4 specification. They were **not independently verified** against provider sites in this build. Verify current terms before enabling any connector.
- OSS platforms are not installed or bundled here. MISP is AGPLv3 and OpenCTI is Apache 2.0; integrating or distributing them carries their own licence obligations. MISP, OpenCTI, OpenAleph, OCCRP Aleph Pro, GEM, and Climate TRACE terms still apply to their data.
- `configured` means the named environment variables exist. It does not mean a connector is implemented or safe to call. Query OPSEC stays blocked until `LATTICE_TARGET_PROXY` is set.
- The shared-spine counts in Demo mode come from synthetic Part 3 records. No Part 4 row is synthetic telemetry, and no platform record is mocked.
