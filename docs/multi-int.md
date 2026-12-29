# Part 2: Multi-INT OSINT tradecraft layer

This page covers the **Part 2** build: a FollowTheMoney-compatible entity graph, evidence snapshots, Admiralty ratings, an ACH matrix, an independence gate, and linked fusion triggers. It joins Part 1 inside the same SQLite database and the same browser console.

**Status in v0.2:** a working vertical slice. One Part 2 source is wired live (NOAA SWPC Kp, as a filter). Twenty-two other sources are mapped in the register as `reference` only. The shadow-fleet case is a **synthetic demo exercise**, not real intelligence.

**v0.3 note:** Part 3 extends this layer in the Hub screen and [part3-hub.md](part3-hub.md): ICS 206-01 provenance is now on all demo claims, and Splink entity resolution, a hard-gap adapter layer, an AIS anti-spoofing gate, ops plumbing, and cross-domain triggers are added. Part 2 counts and rules are unchanged.

**v0.4 note:** Part 4 adds free-source and OSS platform reuse slots on the same spine in the Part 4 screen and [part4.md](part4.md), plus 2026 ADS-B and patent overrides. It adds no Part 2 rows and no live Part 4 connectors.

**v0.5 note:** Part 5 adds free mosaic triangulation on the same spine in the Part 5 screen and [part5.md](part5.md). It reuses Part 2 SWPC Kp and graph ownership tracing, adds no Part 2 rows, and polls no Part 5 source.

No classified, clandestine, or restricted feeds are used.

## What is wired

| Piece | State | Notes |
|---|---|---|
| NOAA SWPC planetary K index (1-min JSON) | **Wired live** | Keyless. Runs in the live loop and stores a Kp state row, not an event. |
| Entity / link / claim store | **Implemented** | FollowTheMoney-style tables in `backend/db.py`. Demo rows are seeded; live rows have no write API yet. |
| Snapshot capture and hash verification | **Implemented** | `POST /api/snapshots` captures text or a public URL, stores the bytes, and verifies SHA-256. |
| Admiralty 6×6 ratings | **Implemented** | A–F source reliability and 1–6 information credibility on every claim. |
| ACH matrix | **Implemented** | Consistent / Inconsistent / N/A per claim and hypothesis, with a transparent ranking rule. |
| Independence gate | **Implemented** | Requires 2+ independent groups. A syndicated copy keeps the group ID and counts once. |
| Shadow-fleet trigger | **Implemented, demo data only** | Requires dark/loiter/STS or SAR behavior, cable/transfer context, owner link, sanctions signal, and a passing gate. |
| Space/EW filter | **Implemented** | Kp >= 5 or stale > 60 min suppresses GNSS/RIPE-style outage cues. |
| Ground route cue | **Partial** | Detects FIRMS thermal + GDELT wire activity and lists the missing terrain inputs. No route scoring yet. |
| MASINT ACH queue | **Guard only** | USGS seismic input marks the required Safecast/OpenAQ/fault-history inputs as missing. It does not queue an ACH case yet. |
| Everything else in the register | **Reference only** | Listed in `MULTI_INT_SOURCES` in `backend/config.py` and on the Tradecraft screen. Not polled. |

## Source register

The Tradecraft view shows the full 23-row register. The table below groups it by module.

| Module | Sources | Access | Licence / rule | Status |
|---|---|---|---|---|
| Space | NOAA SWPC Kp | Keyless JSON | NOAA open data | **Wired** |
| Space | CelesTrak GP / TLE / SATCAT | Keyless, non-5-digit IDs; SATCAT split below ID 70000 | Public catalog, check series notes | Reference |
| Space | SatNOGS DB + NCEI archive | SatNOGS API token; NCEI archive | Open / per dataset | Reference |
| Space | GNSS jamming (gpsjam H3 method) | No ADS-B connector in v0.2 | Method reference only | Reference |
| Maritime | Global Fishing Watch | Free non-commercial API key; cite GFW | Non-commercial, attribution | Reference |
| Maritime | Equasis registry | Free account; manual or export | Equasis terms; cite | Reference |
| Maritime | Open Waters / AISHub / Digitraffic / Kystverket | WebSocket or receiver exchange; regional feeds | Per provider; AISHub is give-to-get | Reference |
| Maritime | GEBCO_2026 + TeleGeography Cable Map | GEBCO bulk NetCDF (~7 GB); TeleGeography keyless API v3 | GEBCO open; TeleGeography terms, cite | Reference |
| Maritime | Rynda / VesselFinder fallbacks | Free tier / commercial API | Per provider | Reference |
| Ground | Copernicus DEM GLO-30 / GLO-90 | Free Copernicus account | Copernicus open data | Reference |
| Ground | ESA WorldCover v200 (2021) | S3 `--no-sign-request`, 10 m | CC BY 4.0 | Reference |
| Ground | OSM Overpass API | Keyless | ODbL, attribution | Reference |
| Ground | Umbra Open Data + Vantor Open Data | AWS open buckets; sample scenes | Umbra CC BY 4.0; Vantor CC BY-NC 4.0 | Reference |
| SIGINT / Cyber | RIPE Atlas | Keyless read; avoid v1 | RIPE Atlas terms | Reference |
| SIGINT / Cyber | abuse.ch URLhaus + ThreatFox | Free Auth-Key | abuse.ch terms; URLhaus poll no faster than 5 min | Reference |
| SIGINT / Cyber | KiwiSDR | Manual / permitted use only | Not open source; no scraping | Reference |
| MASINT | EarthScope Consortium API | Free IdM + bearer token | EarthScope terms, cite | Reference |
| MASINT | Safecast + OpenAQ | Safecast CSV/API; OpenAQ API (2026 provenance rules) | Safecast CC0; OpenAQ per source | Reference |
| MASINT | Wyvern + Constellr sample data | Sample scenes | Wyvern CC BY 4.0; Constellr sample terms | Reference |
| FININT | OpenSanctions + OFAC SDN static lists | OpenSanctions bulk/MCP; OFAC SLS keyless SDN CSV/XML | OpenSanctions terms; OFAC public domain | Reference |
| FININT | GLEIF LEI | Keyless, CORS, parent trees | CC0 | Reference |
| FININT | SEC EDGAR / USAspending / Federal Register / Grants.gov / FiscalData / api.data.gov | Keyless JSON/XBRL; free api.data.gov key for SAM.gov, Census, FRED, BLS, Congress.gov | US government public data | Reference |
| FININT | ICIJ Offshore Leaks | Bulk database | ODbL / CC BY-SA, cite ICIJ | Reference |

### Hard constraints honoured

- **No aisstream.io.** It is excluded because the spec says it shuts down on 2026-12-31 UTC and issues no new keys.
- **No RIPE Atlas v1.** Not used at all in v0.2; the register points future work to the current keyless read path.
- **No KiwiSDR scraping.** KiwiSDR is listed as manual/permitted use only and no code automates it.
- **Non-commercial / citation rules are kept on the register:** GFW (non-commercial, cite), Vantor (CC BY-NC 4.0), ICIJ (ODbL / CC BY-SA, cite ICIJ).
- **Open-licence paths are recorded:** Umbra and Wyvern (CC BY 4.0), GLEIF and Safecast (CC0), OFAC and US government records (public domain).
- **No classified, clandestine, or restricted sources.** Every register row is a public or public-account source.

## Data model

Every Part 2 table carries a `dataset` column (`demo` or `live`). Rows never cross datasets.

### entities

| Field | Type | Notes |
|---|---|---|
| `dataset` | text | `demo` or `live`. |
| `entity_id` | text | Stable ID such as `vessel:demo-sable`. |
| `entity_type` | enum | `Person`, `Company`, `Vessel`, `Satellite`, `Facility`, `Wallet`, `Domain`. |
| `name` | text | Display name. |
| `identifiers` | object | Known schemes: `IMO`, `MMSI`, `LEI`, `NORAD_ID`, `CIK`, `EIN`. Stored as JSON. |
| `source_list` | array | Source labels that observed the entity. |
| `observed_at` | UTC time | Last observation time. |
| `lat`, `lon` | float or null | Optional coordinates; validated to valid ranges. |
| `summary`, `url` | text | Analyst context and reference link. |

### links

`src_id`, `dst_id`, `relation`, `valid_from`, `valid_to`, `url`. Allowed relations: `OWNS`, `OPERATES`, `TRANSFERRED_TO`, `SANCTIONED_BY`, `CONJUNCTION_WITH`, `RESOLVES_TO`. Primary key is `(dataset, src_id, dst_id, relation)`.

### claims

`claim_id`, `entity_id`, `statement`, `admiralty_source` (A–F), `admiralty_cred` (1–6), `independent_group_id`, `snapshot_hash`, `ach_scores` (map of hypothesis ID to `consistent`, `inconsistent`, or `n/a`), plus `tags`, `observed_at`, `source_label`, and `url`.

`tags` drive the trigger logic. The synthetic case uses tags such as `ais_dark`, `sar_detection`, `loitering_sts`, `cable_proximity`, and `sanctions_match`.

### snapshots

`snapshot_hash` (SHA-256 hex), `url`, `captured_at`, `http_status`, `content_type`, `bytes`, `title`, `official_status`, `forgeability`, and the captured `content` bytes. The primary key is `(dataset, snapshot_hash)`. Re-capturing identical bytes updates the same row.

### ach_cases and environment_state

- `ach_cases`: `case_id`, `title`, `question`, `hypotheses`, `created_at`.
- `environment_state`: typed environmental state. The first kind is `kp` (`value`, `observed_at`, `source`, `message`), written by the live SWPC connector and by the demo seed.

### What joins Part 1

Part 1 **events** and **alerts** remain separate. The triggers read Part 1 events (GDELT wire and FIRMS thermal counts, USGS seismic counts) and Part 2 claims without rewriting Part 1 IDs or scores. The Tradecraft payload joins both per request.

## Snapshots

`POST /api/snapshots?mode=live` (the default mode is `live`) accepts:

```json
{
  "url": "https://example.gov/notice",
  "text": "",
  "official_status": "Official — agency page",
  "forgeability": "Low for the capture; source authentication not checked"
}
```

- Provide `text` to capture analyst-supplied text. If `text` is omitted, the server fetches the URL and stores the response bytes. PDFs are stored as bytes; no PDF rendering or OCR is done.
- `text` and fetched content are capped at **5 MB**.
- Only `http` and `https` URLs are allowed. Hosts are resolved and rejected if private, loopback, link-local, multicast, reserved, or unspecified. **Every redirect hop is checked again** (max 3 redirects).
- The SHA-256 is computed over the stored bytes. `hash_verified` is recomputed on read by hashing the BLOB again.
- `captured_at` is UTC capture time. `freshness_seconds` is computed at read time.
- `official_status` and `forgeability` are analyst-entered text. The system does not independently certify that a page is official.
- Raw bytes are returned only by `GET /api/snapshots/{hash}/content?mode=...`. Metadata endpoints and the Tradecraft payload exclude `content`.

The live view shows captured snapshots even when no live claim graph exists. A snapshot capture does not create a claim or a case by itself.

## Tradecraft logic

### Admiralty 6×6

| Source reliability | Label | Information credibility | Label |
|---|---|---|---|
| A | Completely reliable | 1 | Confirmed by other sources |
| B | Usually reliable | 2 | Probably true |
| C | Fairly reliable | 3 | Possibly true |
| D | Not usually reliable | 4 | Doubtful |
| E | Unreliable | 5 | Improbable |
| F | Cannot be judged | 6 | Cannot be judged |

Every claim must carry both values. The API adds `admiralty_source_label` and `admiralty_cred_label` without overwriting the claim's own `source_label`.

### Independence gate

`compute_gate(claims)` counts **distinct** `independent_group_id` values, not rows:

```text
required = 2 independent groups
duplicate_claims = claims - independent_groups
passes = independent_groups >= 2
```

Two claims copied from one syndicated report share a group ID. They count once. The gate result is shown on the case and on the background card list. It is a gate, not a truth score.

### ACH matrix

Each claim marks each hypothesis `consistent`, `inconsistent`, or `n/a`. The ranking rule is:

1. Fewest `inconsistent` claims first.
2. Ties go to more `consistent` claims.
3. Remaining ties keep hypothesis order.

The matrix UI reorders columns by rank after the first build. ACH organises judgement and exposes contradictions; it does **not** prove a hypothesis. A lead hypothesis is still an analytic judgement for a human.

## Fusion triggers

### Shadow fleet / cable proximity

The trigger picks the best vessel candidate and evaluates:

1. **Behavior:** at least 2 independent groups among vessel claims tagged `ais_dark`, `sar_detection`, `loitering_sts`, or `cable_proximity`.
2. **Context:** at least one vessel claim tagged `cable_proximity`, `loitering_sts`, or `sts_transfer`.
3. **Owner:** an `OWNS` or `OPERATES` link from an entity to the vessel.
4. **Sanctions:** a `SANCTIONED_BY` link touching the vessel or owner, or a `sanctions_match` claim tag.
5. **Gate:** at least 2 independent groups across the vessel and owner claim set.

It returns `triggered`, `partial`, `unconfirmed`, or `no-data`. The output includes reasons, missing conditions, evidence claim IDs, behavior groups, owner, and gate. A triggered result is a cue for review, never proof of intent or a legal designation.

### Space / EW filter

- NOAA SWPC `planetary_k_index_1m.json` is fetched with a 1-min cadence; the newest row within a small clock-skew tolerance is stored in `environment_state` (`kind = 'kp'`). The `estimated_kp` value is preferred, then `kp_index`.
- **Kp >= 5.0** (and fresh) gives `storm`, `suppress_outage_cues = true`, and a `space-ew-filter` state of `filter_active = true`. The named suppressed cues are `gnss_jamming` and `outage`.
- **Kp < 5.0** gives `quiet`.
- **Older than 3600 s** gives `stale`; the filter is **not** applied on stale data.
- **No stored value** gives `unknown`.
- A storm suppresses GNSS/RIPE-style cues; it never confirms jamming. No GNSS or RIPE connector exists in v0.2, so the filter currently protects future connectors and is shown on the Tradecraft screen.

### Ground route cue

- Reads Part 1 events. `queued_inputs_missing` when at least one FIRMS thermal event and one GDELT wire event exist in the lookback.
- `partial` when only one side is present.
- `clear` when neither is present.
- Lists the reference-only inputs needed for route scoring: Copernicus DEM, ESA WorldCover, OSM Overpass, and Copernicus/Umbra SAR. No route scoring runs.

### MASINT ACH queue

- Reads USGS seismic events from the Part 1 event list.
- With seismic input it returns `reference_only_inputs_missing` and names the missing EarthScope, Safecast, OpenAQ, and fault-history inputs. It does not create an ACH case.
- With no seismic input it returns `clear`.

## Synthetic demo exercise

Dataset `demo` seeds one clearly labelled case, `case-demo-shadowfleet`, in `backend/tradecraft_seed.py`:

- **Entities:** MV SABLE HORIZON (synthetic) with fake IMO/MMSI, Tideway Maritime Holdings Ltd (synthetic) with a fake LEI, A. R. Vale (synthetic person), a synthetic sanctions-listing facility, and `tideway-demo.example`.
- **Links:** owner -> company, company -> vessel, company -> sanctions listing, company -> domain.
- **Claims:** 6 claims from 5 independent groups. Claim 02 is a syndicated copy of claim 01 and shares group `grp-ais-sar`. Admiralty ratings range from B2 to C3. ACH scores fill the 6-claim × 3-hypothesis matrix.
- **Snapshots:** 6 synthetic text captures with real SHA-256 hashes over the synthetic text. Hash verification is real; the content is not.
- **Kp:** a synthetic 2.0 value stored only in `demo`.
- **Result:** gate passes (6 claims, 5 groups, 1 duplicate); ACH ranks H1 Shadow fleet first (5 consistent, 0 inconsistent, 1 N/A), then H3 Fishing/fault, then H2 Routine transit; shadow-fleet trigger is `triggered`; space filter is `quiet`; ground route is `queued_inputs_missing`; MASINT queue is `reference_only_inputs_missing`.

Live dataset starts with **no claims, no entities, no case**. It shows the SWPC Kp card, triggers built from live Part 1 events, and any live snapshots captured through the API. No synthetic row is copied into `live`.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/tradecraft?mode=demo\|live` | Entities, links, claims, snapshots (metadata only), ACH cases, gate, Kp summary, triggers, 23-row source register, gaps. |
| `POST` | `/api/snapshots?mode=live` | Capture a snapshot from `url` and/or supplied `text`. Returns 201 with metadata and `hash_verified`. Defaults to `live`. |
| `GET` | `/api/snapshots/{snapshot_hash}?mode=...` | Snapshot metadata and verification state. |
| `GET` | `/api/snapshots/{snapshot_hash}/content?mode=...` | Raw stored bytes as stored. |

Validation errors return `400` for bad schemes, empty text, oversized content, blocked hosts, and redirect loops; unknown snapshots return `404`; invalid modes return `422`.

There is **no write API for live entities, links, claims, or ACH cases** in v0.2. They are created by the demo seed only. Adding them requires an authenticated ingest path and review step.

## Tests

`tests/test_tradecraft.py`, `tests/test_snapshots.py`, `tests/test_swpc.py`, and the shared Part 1 API tests cover:

- Admiralty labels, gate deduplication, ACH ranking.
- Kp quiet / storm / stale / unknown and filter activation.
- SWPC normalization and connector status handling.
- Demo case integrity, snapshot hash verification, label enrichment.
- Shadow-fleet trigger: triggered, rejected for a single group, rejected for missing sanctions.
- Snapshot capture, hash, re-capture dedupe, raw content retrieval, private-host and redirect blocking.
- Live tradecraft with a storm Kp and a live snapshot-only dataset.

Connector HTTP calls are stubbed in the suite; one manual check fetched `https://example.com/` through `POST /api/snapshots` and verified the stored bytes.

## Limits and gaps

- Only one of 23 Part 2 sources is live. Keyed feeds (GFW, Equasis, OpenSanctions, ICIJ, AIS, imagery, RIPE Atlas, EarthScope, Safecast/OpenAQ, abuse.ch) are **not** polled.
- The shadow-fleet trigger runs on synthetic claims. It is not connected to real vessel tracks, cable geometry, registries, or sanctions lists.
- Kp suppression is implemented and shown, but no GNSS-jamming or RIPE Atlas cue connector exists yet to be suppressed.
- Ground route scoring and the MASINT ACH queue are guardrails with missing-input reporting only.
- Snapshot capture stores arbitrary HTTP(S) content up to 5 MB. It does not render PDFs, run OCR, verify signatures, or certify official status. Private destinations are blocked at capture, but the API has no authentication, so do not expose it to untrusted users.
- **Privacy:** `Person` entities and claims can contain personal data. The demo person is synthetic. For real personal data, establish a lawful basis, minimise fields, set retention, restrict access, and redact before publication. There is no authentication, audit log, or GDPR workflow in this prototype.
- There are no database migrations. Delete `data/lattice.db` if an older local database does not pick up the new tables.
