# Part 3: Hub, missing verticals, hard-gap proxies and core plumbing

This page covers the **Part 3** build (v0.3). It adds the remaining OSINT domains, legal proxies for collection hard gaps, Splink entity resolution, an AIS anti-spoofing gate, ICS 206-01 claim provenance, ops plumbing, a human analyst queue, and four cross-domain triggers. It joins Part 1 and Part 2 in the same SQLite database and browser console.

**v0.4 note:** Part 4 reuses this spine and applies the 2026 overrides (the `uspto_odp` note now skips PatentsView for USPTO Open Data Portal only). Part 3 counts and rules are unchanged; see [part4.md](part4.md).

**v0.5 note:** Part 5 free mosaic triangulation reuses the same spine (Splink ER, ICS 206-01 provenance, ACH queue, AIS anti-spoofing gate, query OPSEC/cache) and adds 23 mostly stubbed source slots and 3 excluded paid/manual-only sources. Part 3 counts and rules are unchanged; see [part5.md](part5.md).

## Status in v0.3

**Only the built-in snapshot SHA-256 path is wired in the Part 3 source register.** Everything else is one of:

| Status | Count | Meaning |
|---|---|---|
| `wired` | 1 | Built-in path exists: `POST /api/snapshots` hashes captured text with SHA-256. |
| `stub` | 28 | Adapter interface exists; disabled by default and returns no records. |
| `reference` | 13 | Documented target; no adapter code path and not polled. |
| `hooks` | 1 | Paid CAI schema hooks are empty; no telemetry is collected, purchased, or simulated. |
| `private` | 1 | User-supplied CSV/GeoJSON layer, isolated from every public feed. |

Register total: **44 rows across 17 modules**. No Part 3 external feed is polled live. No paid, classified, or restricted feed is mocked as live telemetry. Register details are in `backend/part3_config.py` and on the Hub screen.

> **Demo vs Live.** Demo contains synthetic Part 3 records, labelled `Synthetic —`, that exercise every feature. Live starts with zero vertical items, zero AIS tracks, zero ER alias profiles, and an empty analyst queue. The Hub shows those gaps explicitly.

No live endpoint verification was done for the Part 3 register. Access tiers, quotas, and endpoints are recorded from the Part 3 specification and must be verified again before enabling a real adapter (for example LegiScan's query cap on registration, X/TikTok current access tiers, or NVD's 120-day window and rate limits).

## What is implemented

| Piece | State in v0.3 | Where |
|---|---|---|
| Part 3 source register | Implemented; 44 rows, 1 wired, 28 stubs, 13 reference, 1 hooks, 1 private | `backend/part3_config.py` |
| Hard-gap adapters | Six `AdapterInterface` implementations; every stub returns `available: false`, `records: []` | `backend/adapters.py` |
| SOCMINT and capture stubs | Optional TOS-compliant stubs for Bluesky AT Protocol, Telegram, Mastodon, Discord, TikTok, X, and ArchiveBox. No requests are sent. Reddit Data API is skipped for new builds. | `backend/adapters.py` |
| Legal, MEDINT, economic/grid/hydro/trade verticals | Register rows and adapter slots only; demo uses synthetic vertical items to exercise triggers | `backend/part3_config.py`, `backend/part3_seed.py` |
| Forensics and C2PA | Pipeline stubs (OCR, ASR, EXIF, perceptual hash/reverse image, deepfake checks) and c2patool slot. C2PA is provenance, not proof of truth. | `backend/part3_config.py` |
| Private layer | Local CSV/GeoJSON loader with path isolation, 5 MB cap, and refusal of classified-weapon-spec markers | `backend/adapters.py` (`load_private_layer`) |
| Splink entity resolution | Splink 4.0.17 + DuckDB Fellegi-Sunter. Explicit priors by default; optional EM (`LATTICE_ER_EM=1`, >= 50 profiles). Deterministic fallback if Splink is absent. | `backend/entity_resolution.py` |
| Anti-spoofing gate | Denied (dropout) vs injected (tight loop, teleport, impossible-speed displacement) tags; cross-checks gpsjam state and SWPC Kp before deception attribution | `backend/adversarial.py` |
| ICS 206-01 provenance | Seven new claim fields; retention >= 365 days for bottom-line findings; AI/CV model limits required on tagged claims | `backend/provenance.py`, `backend/models.py` |
| Ops, drift, storage | Schema check and quarantine, raw vs fetched timestamps, lag seconds, hashed JSON cache, snapshot retention/prune helper | `backend/ops.py`, `backend/db.py` |
| Query OPSEC | Sensitive lookups blocked before network I/O unless `LATTICE_TARGET_PROXY` is set; HMAC cache keys; export sanitizer strips cookies/tokens/auth headers | `backend/opsec.py` |
| Analyst loop | Ambiguous multi-source conflicts route to a human ACH queue; PIR feedback `useful | false_positive | gap`; intent is never auto-asserted | `backend/part3_seed.py`, `backend/part3.py` |
| Cross-domain triggers | Supply-chain choke, cyber-to-physical, regulatory pre-signal, deception check | `backend/part3.py` |
| Hub UI | Hero summary, triggers, provenance, ER clusters, AIS gate, analyst queue, vertical items, hard gaps, connector stubs, ops, timeline, register | `frontend/app.js`, `frontend/styles.css` |

## Hard gaps → legal proxy adapters

`AdapterInterface` has `describe()`, `fetch()`, `normalize()`, and `health()`. All six hard-gap adapters return stub results with zero records.

| Hard gap | Why it stays unavailable | Allowed open proxies | Schema fields |
|---|---|---|---|
| Clandestine HUMINT | No clandestine collection exists here | CourtListener dockets/RECAP; public testimony; think-tank briefs; structured analyst debrief notes | `entity_id`, `claim_id`, `statement`, `src_descriptor`, `bias_note` |
| Restricted SIGINT / ELINT / FISINT | No intercept, classified sensor, or restricted spectrum feed is accepted | FCC ULS bulk licences; Part 2 SatNOGS DB; Part 2 gpsjam methodology (reference) | `licensee`, `callsign`, `frequency_hz`, `location`, `valid_from` |
| Persistent sub-meter imagery / FMV | No persistent sub-meter or full-motion video feed | Part 2 Umbra open SAR and Wyvern open data; optional licensed webcam/commercial imagery stub | `scene_id`, `sensor`, `captured_at`, `license`, `geometry` |
| Physical TECHINT | No physical collection | USPTO Open Data Portal; CISA KEV JSON (CC0 1.0); NIST NVD CVE API 2.0 (stub parses both CPE and CNA affected blocks before enabling; 120-day window; cache required) | `cve_id`, `vendor`, `product`, `version`, `cpe`, `cna_affected` |
| Paid CAI | Not licensed; no substitute telemetry | None. Hooks for ad-tech location, stealer dumps, credit graphs, and bills of lading stay empty (`records: []`). | `hook_type`, `entity_id`, `observed_at`, `vendor`, `licence` |
| Friendly tracks / classified weapon specs | Private user-supplied layer only | None. Classified specs are refused. | `layer_id`, `feature_type`, `coordinates`, `source_label` |

### Private layer isolation

`load_private_layer(path, base_dir="data/private")`:

- Resolves paths and refuses anything outside the private directory.
- Accepts only `.csv` or `.geojson`/`.json`, up to 5 MB.
- Refuses obvious classified-weapon-spec markers.
- Returns a layer summary with SHA-256 and `isolated: true`, `public_feed_mix: false`.
- Never writes to public event, alert, or feed tables.

`data/private/` is gitignored.

## Entity resolution (Splink + DuckDB)

- **Engine:** `splink==4.0.17` with DuckDB, `dedupe_only`.
- **Default model version:** `splink-4.0.17-duckdb/fs-priors-v1` (explicit Fellegi-Sunter m/u priors).
- **Optional EM:** set `LATTICE_ER_EM=1` and have at least 50 profiles. Model version becomes `splink-4.0.17-duckdb/em-v1`. On tiny/demo data EM is unstable and stays off by default.
- **Fallback:** if Splink is not installed, a deterministic Fellegi-Sunter fallback runs and says so.
- **Normalization:** Unicode NFKD, Cyrillic/Greek transliteration, lowercase, punctuation stripping, trailing legal-suffix removal, synthetic label removal, vessel prefix normalization (`M. V.` → `MV`), DBA normalization.
- **Identifiers:** LEI, IMO, MMSI, CIK exact comparisons when present. Comparisons with all-null columns are omitted, not faked.
- **DBA and hops:** `dba_norm` exact comparison; profiles carry `hop_count`; a cluster is hop-flagged when any member has a hop.
- **Probabilities:** stored `match_prob` and `match_weight` per pair; link candidate threshold 0.5, cluster threshold 0.85 (configurable constants in `backend/part3_config.py`).
- **Reversible clusters:** `cluster_id = "ercl-" + sha1(sorted member profile IDs)[:10]`. Membership is stored in `er_clusters`; matches in `er_matches`. `entities` rows are never merged or rewritten.
- **Persistence:** profiles live in `er_profiles`. Demo seeds 10 profiles (5 entity anchors plus synthetic aliases, including a Cyrillic person name and a DBA hop). `POST /api/entity-resolution/run?mode=demo|live` re-scores. In live mode it builds profiles from stored entities; with no entities it leaves the tables empty and says so.

Demo ER result on the synthetic profiles: 10 profiles, 5 candidate matches, 3 clusters (Tideway company with 3 members and a hop flag; MV SABLE HORIZON with 2; A. R. Vale with 2 via transliteration). Unrelated Harborline and the facility/domain stay unclustered.

## Adversarial and anti-spoofing gate

`backend/adversarial.py` classifies AIS track anomalies separately:

| Kind | Category | Rule in this prototype |
|---|---|---|
| `denied_dropout` | `denied` | AIS gap >= 120 min. This is missing data, not evidence of deception. |
| `injected_teleport` | `injected` | Position jump >= 120 km over a gap shorter than the dropout threshold. |
| `injected_displacement` | `injected` | 20–120 km jump implying > 45 kn. |
| `injected_tight_loop` | `injected` | Four or more points held within a 2 km radius with path length >= 4 km. |

The deception trigger then cross-checks:

1. Regional GNSS interference: stored `gpsjam` environment state (`active`) and SWPC Kp storm (`suppress_outage_cues`). If either is active, the gate returns `interference_affected` and does not trigger high-priority review.
2. Unmatched SAR: a claim tagged `unmatched_sar`.
3. Sanctions signal: a claim tagged `sanctions_match` or a `SANCTIONED_BY` link to the vessel or its owner.

High-priority review fires only when injected anomalies sit outside active interference, **and** unmatched SAR is present, **and** a sanctions signal is present. Otherwise the result is `dropout_only`, `partial`, or `clear`. Every response carries `not_proof: true` and the Kpler caveat: spoofing preceded sanction designation in 36.3% of Kpler's 2025–2026 sample (900+ vessels); it is an early lead, not standalone proof. That figure is cited from the Part 3 specification and was not independently verified here.

Demo synthetic track (9 points, `AOI-Corridor-1`): one `denied_dropout` (160 min silence, 6.1 km drift) and one `injected_teleport` (138.6 km in 5 min, ~898 kn). Demo gpsjam state is synthetic and inactive; Kp is synthetic quiet. Combined with claim 03 (`unmatched_sar`, `ai_assisted`) and claim 05 (`sanctions_match`), the demo deception trigger fires `high_priority_review`.

## Provenance standard (ICS 206-01)

`claims` gains seven fields:

| Field | Rule |
|---|---|
| `src_descriptor` | Plain description of the source or exercise record. |
| `summary_statement` | One-line summary of what the claim says. |
| `permanent_url_or_store` | Permanent link or store locator (`lattice://snapshots/<hash>` in demo). |
| `retained_until` | Must be at least 365 days after `observed_at` for a complete claim / bottom-line finding. |
| `archive_hash` | SHA-256 of the archived evidence; checked against the linked snapshot hash when present. |
| `bias_note` | Known bias, ambiguity, or alternative explanation. |
| `ai_model_limits` | `{model_version, confidence, fitness}`. Required when tags include `ai_assisted`, `cv_classifier`, `llm_assisted`, `asr`, or `ocr`, or when limits are supplied. |

Demo seeds provenance for all six claims (6/6 complete, bottom-line retention passes). Claim 03 (synthetic SAR) carries `unmatched_sar` and `ai_assisted` tags and a complete `ai_model_limits` block. A complete provenance record describes the record; it does not make the claim true.

## Ops, drift, cache, storage and query OPSEC

- **Schema drift:** `check_swpc_schema()` validates SWPC rows (`time_tag` plus `estimated_kp`/`kp_index`). If the shape changes, the run is recorded and a `schema_drift` quarantine row is written instead of silently normalizing nothing.
- **Rate limits:** connectors returning HTTP 429 / rate-limit messages write a `rate_limit` quarantine row. Quarantine is shown in Hub ops.
- **Timestamps:** `ingest_runs` stores `fetched_at` and `raw_observed_at`. Hub ops computes and shows lag seconds per source. SWPC uses its row `time_tag`; event feeds use the newest event `observed_at`.
- **Cache:** `http_cache` stores response bodies keyed by HMAC-SHA256 of `method|url|body`; raw query URLs are not stored. `OPS_CACHE_TTL_SECONDS` defaults to 3600. Required before enabling low-quota APIs such as CourtListener and NVD.
- **Heavy blobs:** tabular history stays in SQLite tables; snapshot bytes stay in `snapshots.content`. `prune_snapshots(dataset, keep_days)` deletes older snapshots; `SNAPSHOT_RETENTION_DAYS` defaults to 365 and Hub ops shows a prunable count. No automatic deletion runs on read. WARC/raster blobs are not stored.
- **Query OPSEC:** a sensitive lookup is blocked before any network call unless `LATTICE_TARGET_PROXY` is set. Proxy credentials are redacted in API output. Cache keys are HMAC hashes.
- **Export cleanup:** `sanitize_export_headers()` removes Cookie, Set-Cookie, Authorization, proxy auth, API-key, and session headers. `sanitize_archive_export()` recursively strips cookies, tokens, auth headers, and URL query tokens before ArchiveBox/SingleFile exports are shared.

## Analyst loop

`derive_conflict_items()` routes an entity's claims to the human ACH queue when:

- the entity has at least two claims from at least two independent groups, and
- those claims support at least two hypotheses in their ACH scores.

The queue item lists the related claim IDs, the full claim evidence, and a question that states alternatives and says intent is not asserted. Feedback is explicit: `useful`, `false_positive`, or `gap`, with an optional analyst note. Feedback persists with the item; POSTing again updates it. Hub ops and the queue show the saved status. The app never auto-asserts intent from the queue.

Demo queue: one open item, `Ambiguous conflict: MV SABLE HORIZON (synthetic)` (claims 01–06, groups, hypotheses H1/H2/H3).

## Cross-domain triggers

| Trigger | Inputs | Rule | Demo result |
|---|---|---|---|
| Supply-chain choke | USACE LPMS lock outage/queue, USGS WDFN stage anomaly, Comtrade/Census flow shift | Lock status outage/closed or queue >= 8 h; WDFN stage anomaly >= 1 m or z >= 3; trade change >= 20%; all three must name a shared corridor | Triggered on `AOI-Corridor-1` (lock L7 outage, 14 h queue; stage +3.4 m, z=4.1; flow +38%) |
| Cyber-to-physical | ransomware.live victim sector, CISA KEV / NVD CVE exposure, IODA dip | Victim in Energy/Water/Defense; KEV/NVD item matching the victim CVE; IODA dip record or IODA event | Triggered (Energy victim; CVE-2099-0001 with CPE + CNA blocks; 4-network BGP dip) |
| Regulatory pre-signal | CourtListener docket, eCFR rule, LegiScan bill touching tracked LEI/CIK entity | Entity matches by `entity_refs` identifier or `entity_ids`; all three sources present; entries appended to `entity_timeline` idempotently | Triggered for `company:demo-tideway`; 3 timeline entries (docket, rule, bill) |
| Deception check | AIS anomalies, gpsjam state, SWPC Kp, SAR and sanctions claims/links | See anti-spoofing gate above | Triggered `high_priority_review` only outside active interference with unmatched SAR + sanctions |

All triggers are cues for human review. A triggered supply-chain, cyber, or regulatory correlation does not assign cause or intent.

## Demo vs Live

**Demo** is synthetic and labelled:

- 12 vertical items across 12 sources (`usace_lpms`, `usgs_wdfn`, `un_comtrade`, `ransomware_live`, `cisa_kev`, `nvd_cve`, `ioda`, `courtlistener`, `ecfr`, `legiscan`, `fcc_uls`, `uspto_odp`), all prefixed `Synthetic —`.
- 10 ER profiles → 3 clusters, 5 matches.
- 9 AIS track points → 2 anomalies (denied dropout, injected teleport).
- Synthetic gpsjam state (inactive) and synthetic Kp 2.0.
- 1 analyst queue item, 3 timeline entries, 6 claims with full provenance.
- Demo ingest rows exist for the vertical sources so ops lag/raw vs fetched timestamps are visible.

**Live** shows only what is stored. On a fresh database, Hub live has zero vertical items, zero provenance claims, zero ER profiles, zero AIS points, zero queue items, zero triggered triggers, all six hard gaps as stubs, and the source register at 1 wired. `POST /api/entity-resolution/run?mode=live` builds profiles only from real stored entities; with none it stays empty. Live Hub gaps state that only snapshot SHA-256 is wired and that the Kpler figure was not independently verified.

Part 3 vertical ingest runs are excluded from the daily brief health section so the one-page brief stays under its word cap; they remain visible in Hub ops.

## API additions

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/hub?mode=demo\|live` | Full Part 3 payload: summary, provenance, claims, vertical items, hard gaps, connector stubs, register, private layer info, ER clusters, AIS/gate, triggers, analyst queue, timeline, ops, gaps, caveats. |
| `POST` | `/api/entity-resolution/run?mode=demo\|live&rebuild_profiles=false` | Re-run Splink ER; live mode profiles come only from stored entities. Returns engine, model version, matches, clusters, notes. |
| `POST` | `/api/analyst/queue/{item_id}/feedback?mode=demo\|live` | Body `{feedback: useful|false_positive|gap, note?: string}`. 200 on success, 404 for unknown item, 422 for invalid value. |

## Tests

`tests/test_part3.py` covers adapters, register honesty, private-layer isolation/refusal, provenance retention and AI limits, Splink ER clusters/probabilities/hop flag/reversibility/fallback, AIS anomaly classification, deception downgrade under gpsjam or Kp storm, OPSEC blocking and export sanitizers, ops quarantine/lag/prune, trigger requirements, Hub demo/live payloads, analyst feedback persistence and validation, and live schema-drift quarantine through `/api/ingest`.

Full suite: **54 passed** (35 prior + 19 Part 3).

## Limits and things not done

- No Part 3 external source is polled. Real adapters for CourtListener, LegiScan, eCFR, ransomware.live, CISA KEV, NVD, USACE LPMS, USGS WDFN, Comtrade/Census, FCC ULS, USPTO, ProMED, CDC NWSS, WHO DON, EIA, gridstatus, and media/forensics pipelines are not implemented.
- No live AIS feed, gpsjam feed, SAR/optical scene fetch, or commercial imagery. The AIS gate runs only on stored synthetic demo track points in v0.3.
- No paid CAI data and no substitute telemetry.
- No C2PA validation is executed; `c2patool` is a stub slot. If enabled later, validate Trust List + CRL/OCSP + full cert chain (Interim Trust List frozen 2026-01-01); self-signed manifests can be forged.
- No ArchiveBox server or SingleFile binary is bundled. Snapshot hashing in `POST /api/snapshots` is the built-in path.
- No authentication. The privacy/PII caveats from Part 1/2 still apply, especially for person entities, claims, and private layers.
- Splink explicit priors are judgment values for small data, not calibrated probabilities. EM is optional and unstable on tiny datasets.
- The Kpler 36.3% figure comes from the Part 3 spec, not from replication here.
- Full-text OCR/ASR/EXIF/perceptual hashing/deepfake pipelines are not built.

See also: [multi-int.md](multi-int.md) for Part 2, [architecture.md](architecture.md), [data-sources.md](data-sources.md), [data-handling.md](data-handling.md), and [software-stack.md](software-stack.md).
