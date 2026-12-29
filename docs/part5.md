# Part 5: Free mosaic triangulation add-on (2026)

**v0.6 note:** Part 6 adds the shared outbound rate-limit and cadence guard. It changes no Part 5 counts, exclusions, or join outcomes; no Part 5 source is polled. See [part6.md](part6.md).

This page covers the **Part 5** build (v0.5). Part 5 joins orthogonal planes (bureaucracy, physics, movement, ownership) on the shared Part 2–4 spine. It adds 23 free-source slots, 5 cross-plane join patterns, mandatory guardrails, and 2026 source changes.

## Status in v0.5

**No Part 5 source is polled.** The register has **23 slots across 6 modules**:

- **21 stubs** — free-source adapter slots with zero records.
- **1 manual slot** — FCC ELS / EAS web forms (no official REST API; no scraper and no paid wrapper).
- **1 reference rule watch** — BIS 50% Affiliates Rule (no feed).
- **3 paid or manual-only sources excluded from automated polling**: EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap.
- **18 slots** are eligible for automation later; **0** are automated now.
- **0 records** are returned.

The only wired external check in the app remains the Part 3 built-in `snapshot_sha256` path. Part 5 reuses the shared spine:

| Spine piece | Reused behaviour | Part 5 contributors |
|---|---|---|
| Splink ER | Same Part 3 scorer and reversible clusters; no second resolver. | FAA Aircraft Registry, FAA NMS, adsb.lol, Trade.gov CSL, UKSL, GEM ownership, Companies House. |
| ICS 206-01 provenance | Same seven fields and ≥1 year retention. Promoted mosaic cases are draft leads only; no claim is stored in v0.5. | All Part 5 sources. |
| Human ACH queue | Cases held for more planes or suppressed by a mundane cause go to human review. No automatic intent labels. | FCC ELS/EAS, SAM.gov, EU TED, UK FTS, NGA MSI, FAA NMS. |
| AIS anti-spoofing gate | Closure and evasion cases reuse denied-vs-injected tags and Part 2 AIS/SAR inputs. No second classifier. | NGA MSI, FAA NMS, Part 2 AIS, Part 3 SAR/AIS gate. |
| Query OPSEC + cache | Any future Part 5 fetch uses the Part 3 `LATTICE_TARGET_PROXY` gate, HMAC cache keys, and export sanitizers. | All Part 5 slots. |
| SWPC Kp state | Part 2 Kp state feeds the Part 5 mundane-cause filter. | NOAA SWPC Kp (Part 2), TEMPO, Sentinel-5P, Black Marble. |

## Handled guardrails

1. **Orthogonal gate** — promote only when at least **2 independent planes** converge from 2 independent groups. Echo syndication (`echo_of` or `syndicated`) is ignored and does not count as another plane.
2. **Mundane-cause filter** — runs before escalation. Any of these suppresses promotion and routes the case to human review:
   - VNP46A2 `Mandatory_Quality_Flag` ≠ 0: 1 not good, 2 SZA 102–108°, 3 eclipse, 4 aurora, 5 glint. 0 is good.
   - NOAA SWPC Kp spike: Kp ≥ 5.0 (Part 2 state or candidate value).
   - N/R/C NOTAM status canceled, cancelled, or replaced.
   - Regional maintenance window.
   - Regional wind.
3. **Entity scope only** — targets must be `facility`, `vessel`, `aircraft`, `spectrum`, `company`, or `infrastructure`. `private_individual` and `person` targets, or mixed sets containing them, are rejected. No private-individual tracking dossiers.
4. **Local cost** — data is **$0**. Budget disk and bandwidth for HDF5, GeoParquet, and raster caches; clip downloads to AOIs.

## Free sources and access (23 slots)

| Module | Source | Status | Plane | Access and handling note | Licence |
|---|---|---|---|---|---|
| Hidden Tech / Test Programs | FCC ELS / EAS | manual | bureaucracy | Free web forms; no official REST API; avoid paid wrappers. Form 442 / STA ≤6 months; FCC IDs, grants, exhibits, TCBs and test firms. | US government public data; FCC terms |
| Hidden Tech / Test Programs | FAA Aircraft Registry | stub | movement | Free downloadable DB; maps N-number / Mode S hex to owner and model. | US public data; FAA terms |
| Hidden Tech / Test Programs | SAM.gov Contract Awards API | stub | bureaucracy | Replaces FPDS.gov (moved into SAM.gov 2026-02-24). Free Login.gov for full access; FPDS ATOM feed retiring. Fallback: USAspending.gov. | US public data; SAM.gov terms |
| Hidden Tech / Test Programs | USAspending.gov | stub | bureaucracy | Keyless fallback for federal awards. | US public data |
| Hidden Tech / Test Programs | EU TED v3 | stub | bureaucracy | Keyless POST `api.ted.europa.eu/v3/notices/search`; 250/page; use `ITERATION` past 15k rows; dedupe `classification-cpv`; read `estimated-value-cur-proc`. | Cite TED / © EU under Decision 2011/833/EU |
| Hidden Tech / Test Programs | UK Find a Tender | stub | bureaucracy | Keyless GET OCDS release packages; 100/page; client-side keyword/CPV filter; dedupe amended IDs. | OGL v3.0; cite |
| Industrial / Unreported Output | NASA TEMPO | stub | physics | Free Earthdata/ASDC login. V04 std ~6 hr; V02 NRT ~2–3 hr; hourly North America (~2 × 4.75 km center; L3 0.02° × 0.02°); NO₂ vs Pandora R² ≈ 0.73. Strictly a NO2 proxy. | NASA open data; Earthdata terms |
| Industrial / Unreported Output | ESA Sentinel-5P | stub | physics | Non-North-America coverage; free CDSE account. | CC BY-SA 3.0 IGO |
| Industrial / Unreported Output | NASA Black Marble VNP46A2 | stub | physics | v2.0 / Collection 2; free Earthdata token via BlackMarblePy; float radiance, no flare saturation; land + water. Quality flags as above. | NASA open data; Earthdata terms |
| Industrial / Unreported Output | EIA API v2 | stub | physics | Free key; includes EIA-930 grid load. | US public data; EIA terms |
| Industrial / Unreported Output | EPA ECHO REST | stub | bureaucracy | Free federal permits, compliance, violations. | US public data; EPA terms |
| Military Tests / Sea-Air Closures | NGA MSI | stub | bureaucracy | Keyless; 15-min warning refresh; JSON/XML/CSV; 10 U.S.C. 456/425 disclaimer. Notice to Mariners frozen at 11/2026 (archive 29/1999–11/2026); DNC ended Mar 2026 (S-57 ENC). | US public data; 10 U.S.C. 456/425 disclaimer |
| Military Tests / Sea-Air Closures | FAA NMS API | stub | bureaucracy | No published fee (confirm on signup); OAuth 2.0; AIXM 5.1/GeoJSON; N/R/C delta sync with 5-min overlap; not self-serve (request via NMS site / NOTAMS@faa.gov). USNS retired Apr 2026, FNS pending, ICAO late 2027/early 2028. | FAA terms; no published fee |
| Military Tests / Sea-Air Closures | OurAirports CSVs | stub | movement | Free CSV fallback. | Public domain |
| Military Tests / Sea-Air Closures | AWC Data API | stub | movement | Free aviation weather fallback. | US public data; NOAA/NWS terms |
| Military Tests / Sea-Air Closures | SkyLink Free | stub | movement | 1,000 requests/month; non-commercial. | Non-commercial; verify |
| Military Tests / Sea-Air Closures | **EOG VNF / VBD** | **stub, excluded** | movement | Since 2026-06-01 programmatic OpenID/OAuth2 is limited to paid subscribers (nominal non-commercial fee); VNF detections require a subscription (academic access available). Manual web downloads need a free verified EOG account; VBD historically lags 45 days on the free tier. **Manual import only; not polled.** | EOG terms; not licensed here |
| Sanctions / Shadow Supply Chains | Trade.gov CSL API | stub | ownership | Free; daily 5 AM ET; fuzzy-name scoring; CSV/TSV/JSON. | US public data; Trade.gov terms |
| Sanctions / Shadow Supply Chains | UK Sanctions List (UKSL) | stub | ownership | Free CSV/XML; sole UK source since 2026-01-28 (OFSI Consolidated List closed); key new rows on Unique ID. | UK government terms; verify |
| Sanctions / Shadow Supply Chains | BIS 50% Affiliates Rule | reference | ownership | Suspended through 2027-01-10 (FR Doc. 2026-22793); rule watch only. Still run Part 2–4 graph ownership tracing. | US rule notice; cite FR Doc |
| Ground Changes Before News | HeiGIT ohsome 2.0 | stub | physics | Free API key required; collaborative higher quota for research/NGOs. v1/OSHDB shut down after 2026-11-30. `ohsome-planet` converts OSM history PBF to GeoParquet locally. OSM/ODbL attribution. Verify edits against Sentinel-1/2 or VNP46A2. | OSM ODbL; ohsome terms |
| Tempo Proxies (Stub Only) | **Google Popular Times / Busyness** | **stub, excluded** | movement | No Popular Times field in Google Places API (New). Third-party APIs charge per 1k lookups (e.g. Outscraper lists only the first 500 free). **Not polled; no scrape, purchase, or mock.** | Not licensed here |
| Tempo Proxies (Stub Only) | **Strava Global Heatmap** | **stub, excluded** | movement | Strava's API does not expose the heatmap. Full-resolution tiles are manual/logged-in only (free account, rolling 12-month window updated monthly). **Not polled; no scrape or mock.** | Not licensed here |

For tempo, the only allowed signal is **SAM.gov sudden-solicitation bursts**. Google Popular Times and Strava are not used.

## Cross-plane join patterns (5)

| Pattern | Join keys | Rule |
|---|---|---|
| Testbed | `geo_radius`, `date_window`, `mode_s_hex`, `n_number` | FCC ELS/EAS ↔ SAM/TED/FTS by radius and date window; FAA Registry Mode S hex / N-number ↔ Part 4 adsb.lol. |
| Facility output | `lat_lon`, `hour_day`, `permit_id` | TEMPO/S5P NO₂ + VNP46A2 radiance + EIA-930 load at lat/lon + hour/day vs EPA ECHO permit ID. |
| Closure corridor | `polygon`, `valid_time` | NGA MSI warnings ∩ FAA NMS N/R/C NOTAMs ∩ Part 2 AIS/SAR dropouts. |
| Evasion chain | `fuzzy_name`, `lei_imo`, `dark_ais_sar` | Fuzzy name (CSL + UKSL + OFAC/OpenSanctions) → LEI/IMO (Part 2/4 registries) → dark AIS/SAR match. Ownership tracing continues while BIS 50% is suspended. |
| Early build | `h3_cell`, `changeset_ts` | ohsome v2 / `ohsome-planet` changeset → Sentinel-1/2 delta → EPA ECHO / SAM.gov award. |

## Demo cases and outcomes

Demo mode uses **10 clearly labelled `Synthetic —` candidates**. They are not live records, claims, or evidence of wrongdoing. Demo adds no synthetic data to other layers; no Part 1 alert or Part 2 claim is written.

- **5 promoted** (one per join pattern): testbed, facility output, closure corridor, evasion chain, early build. Each has ≥2 independent planes, no mundane cause, entity-scope targets, and routes to analyst review only.
- **4 mundane-cause holds**: Black Marble quality flag 2 (SZA 102–108°), SWPC Kp 6.0 spike, replaced N/R/C NOTAM, and maintenance window with regional wind.
- **1 needs-more-planes hold**: two procurement records where one echoes the other; only one independent plane, so the orthogonal gate holds it.
- **0 scope rejected** in demo; unit tests verify rejection of `private_individual`, `person`, unknown types, mixed target sets, and empty targets.

Live mode has **0 candidates**, 0 promoted, 0 suppressed, and 0 records. No join can be promoted without plane records.

## 2026 changes recorded

- **FPDS.gov → SAM.gov:** moved into SAM.gov on 2026-02-24; FPDS ATOM feed retiring for the SAM.gov Contract Awards API; USAspending.gov is the no-key fallback.
- **HeiGIT ohsome:** v1/OSHDB shut down after 2026-11-30; 2.0 requires a free API key; `ohsome-planet` runs locally from OSM history PBF to GeoParquet.
- **UK sanctions:** UK Sanctions List is the sole UK source since 2026-01-28; OFSI Consolidated List closed; key new rows on Unique ID.
- **BIS 50% Affiliates Rule:** suspended through 2027-01-10 (FR Doc. 2026-22793); graph ownership tracing still runs.
- **EOG and tempo exclusions:** EOG programmatic access is paid since 2026-06-01; Google Popular Times and Strava heatmap are excluded. None is polled.
- **FAA NMS and NGA products:** FAA NMS is not self-serve; USNS retired Apr 2026, FNS pending, ICAO late 2027/early 2028. NGA Notice to Mariners frozen at 11/2026 (archive 29/1999–11/2026); DNC ended Mar 2026 (S-57 ENC).

## API, UI and tests

- **API:** `GET /api/part5?mode=demo|live` returns `summary`, `sources`, `register`, `excluded_automation`, `join_patterns`, `candidates`, `guardrails`, `changes_2026`, `spine`, `gaps`, and `caveats`. Invalid mode returns HTTP 422.
- **UI:** the **Part 5** tab shows join patterns, mandatory guardrails, 2026 changes, candidate cases with filter checks, paid/manual exclusions, shared-spine reuse, and the full 23-row register. Both Demo and Live show 0 source records; Live shows 0 candidates.
- **Config:** `backend/part5_config.py` holds the register, join patterns, guardrail constants, and 2026 changes. `backend/part5_adapters.py` holds source stubs and the zero-record guard. `backend/part5.py` holds the join evaluator and payload. `backend/part5_seed.py` holds the 10 synthetic demo cases.
- **Tests:** `tests/test_part5.py` covers register counts and access facts, paid/manual exclusions, orthogonal gate and echo handling, mundane-cause flags and windows, entity scope, demo outcomes, guardrails, 2026 changes, shared spine, and Demo/Live API honesty.

## Limits and honesty

- No Part 5 source is polled, downloaded, or connected. All 21 stubs, 1 manual slot, 1 reference rule watch, and 3 excluded sources return zero records.
- Promotion is a review cue only in v0.5. It does not write Part 1 alerts or Part 2 claims, and it does not assert intent, wrongdoing, or attribution.
- Free-source quotas, access tiers, 2026 changes, and licences are recorded from the Part 5 specification and were **not independently verified** against provider sites. Verify current terms before enabling a connector.
- EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are stub-only and excluded from automated polling. The app does not scrape them, buy lookups, or mock records.
- Part 5 adds no second ER scorer, provenance schema, ACH queue, spoofing gate, HTTP client, or OPSEC cache. Any future connector must reuse the Part 3 OPSEC gate and HMAC cache.
