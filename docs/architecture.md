# Architecture

## Design goals

1. Scope the prototype to one actionable PIR.
2. Map every source into one normalized event record.
3. Keep ingestion separate from the UI. The browser only reads stored data.
4. Show a corroborated cue only when independent source types converge inside one rule.
5. Never present a single-feed signal, a thermal hit, or a synthetic item as more than it is.
6. Document missing coverage instead of filling it with guesses.
7. Keep Part 2 tradecraft evidence separate from Part 1 event scoring, and gate claims by independent groups rather than item count.

## System flow

```mermaid
flowchart LR
    subgraph Public feeds
        F[NASA FIRMS<br/>VIIRS thermal]
        U[USGS ComCat<br/>earthquakes]
        G[GDELT DOC 2.0<br/>wire articles]
        I[Georgia Tech IODA<br/>outage events]
        W[NOAA SWPC<br/>planetary K index]
    end
    subgraph Collection process
        S[Scheduler<br/>backend.scheduler]
        C[Connectors<br/>fetch + normalize]
    end
    F --> C
    U --> C
    G --> C
    I --> C
    W --> C
    S -->|POST /api/ingest or direct call| C
    C -->|NormalizedEvent + Kp state| DB[(SQLite<br/>events, alerts, ingest_runs,<br/>entities, links, claims, snapshots)]
    DB --> SC[Scoring<br/>clusters + tiers + rationale]
    SC --> DB
    DB --> API[FastAPI JSON]
    API --> UI[Browser COP<br/>map + evidence graph]
    API --> BR[Daily brief<br/>HTML + Markdown]
    API --> CLI[curl / other clients]
```

## Components

| Component | File | Responsibility |
|---|---|---|
| Config and PIR | `backend/config.py` | AOI, scoring constants, source register, environment variables. |
| Event schema | `backend/models.py` | Pydantic `NormalizedEvent`, the only shape passed from connectors to storage. |
| Connectors | `backend/connectors/*.py` | One function per source: HTTP request, parsing, normalization, clustering for FIRMS. Return `ConnectorResult`. SWPC returns a Kp state value in `data`, not events. |
| Storage | `backend/db.py` | SQLite tables and queries. Events are keyed by a hash of `dataset`, `source`, and `external_id`, so reruns update instead of duplicating. |
| Scoring | `backend/scoring.py` | Build point clusters, attach AOI-scoped feeds, compute tiers, scores, titles, and rationale. |
| Ingest job | `backend/ingest.py` | Run connectors in order, record a run per source, prune old live rows, rebuild live alerts, assemble the overview. |
| Demo seed | `backend/seed.py` | Synthetic events for one multi-source alert and two unconfirmed signals, refreshed when older than six hours. Also seeds the Part 2 demo case. |
| Tradecraft seed | `backend/tradecraft_seed.py` | Synthetic shadow-fleet case: 5 entities, 4 links, 6 claims from 5 independent groups, 6 text snapshots, one ACH case, synthetic Kp 2.0. |
| Tradecraft logic | `backend/tradecraft.py` | Admiralty labels, `compute_gate`, `compute_ach`, Kp summary, four trigger evaluators, and the `/api/tradecraft` payload. |
| Part 3 config and adapters | `backend/part3_config.py`, `backend/adapters.py` | 44-row Part 3 register, six hard-gap `AdapterInterface` stubs, optional platform/capture stubs, and the isolated private CSV/GeoJSON loader. |
| Entity resolution | `backend/entity_resolution.py` | Splink 4.0.17 + DuckDB Fellegi-Sunter, transliteration/DBA/hop handling, persisted `match_prob`, reversible cluster IDs. |
| Adversarial gate | `backend/adversarial.py` | AIS denied/injected anomaly classification and gpsjam/SWPC Kp cross-check; never stands alone as proof. |
| Provenance and OPSEC | `backend/provenance.py`, `backend/opsec.py`, `backend/ops.py` | ICS 206-01 completeness and retention, sensitive routing, HMAC cache, export sanitizers, schema drift/429 quarantine, ops payload. |
| Part 3 hub | `backend/part3.py`, `backend/part3_seed.py` | Hub payload, four cross-domain triggers, analyst queue/feedback, ER runner, synthetic demo records. |
| Part 4 config and stubs | `backend/part4_config.py`, `backend/part4_adapters.py` | 32-row Part 4 register, six OSS platform reuse slots, 2026 overrides, three scope-boundary stubs, and the zero-record guard. |
| Part 4 layer | `backend/part4.py` | `/api/part4` payload and shared-spine reuse view. No Part 4 external source is live. |
| Part 5 config and stubs | `backend/part5_config.py`, `backend/part5_adapters.py` | 23-row Part 5 register, 5 join patterns, guardrail constants, 2026 changes, source stubs, paid/manual exclusions, and the zero-record guard. |
| Part 5 mosaic | `backend/part5.py`, `backend/part5_seed.py` | Cross-plane join evaluator, orthogonal gate, mundane-cause filter, entity-scope filter, synthetic demo candidates, and shared-spine reuse payload. No Part 5 source is polled. |
| Part 6 outbound guard | `backend/http_guard.py` | Single `HttpClient.fetch_with_guard(provider, url, params, ttl_s)` wrapper: 30-minute cadence, tuple-keyed TTL + ETag cache, persistent token bucket, Retry-After/backoff, circuit breaker, and fail-closed provider config. |
| Part 6 config and payload | `backend/part6_config.py`, `backend/part6.py` | 24 provider policies (17 REST, 7 bulk/delta), guardrail descriptions, schema map, and the `/api/part6` status payload merged with SQLite guard state. |
| Part 7 config and connectors | `backend/part7_config.py`, `backend/connectors/emsc.py`, `baro.py`, `swpc_dst.py` | Proxy modules, domains, metrics, static thresholds, 12-source free register, 6 guardrails, schema map, and three guarded keyless connectors. |
| Part 7 engine and payload | `backend/part7_engine.py`, `backend/part7.py`, `backend/part7_seed.py` | Rolling/static baseline evaluation, Kp/Dst and weather-front state, 50 km / 60 min fusion, disconfirmation checks, confidence score, alert output, synthetic demo seed, and `/api/part7` payload. |
| Part 8 config and connectors | `backend/part8_config.py`, `backend/connectors/nexrad.py`, `nws.py` | Radar stations, dual-pol thresholds, 7-source free register, 6 guardrails, schema map, and two guarded keyless connectors for NEXRAD Level II and NWS alerts. |
| Part 8 engine and payload | `backend/part8_engine.py`, `backend/part8.py`, `backend/part8_seed.py` | Dual-polarization filter, NWS weather gate, 50 km / 60 min cross-domain fusion, disconfirmation checks, confidence score, alert output, synthetic demo seed, and `/api/part8` payload. |
| Snapshots | `backend/snapshots.py` | Capture supplied text or a public URL, hash bytes with SHA-256, store the BLOB, block non-public hosts and unsafe redirects, cap at 5 MB. |
| Brief | `backend/brief.py` | Turn an overview into typed sections plus a Markdown rendition. |
| Scheduler | `backend/scheduler.py` | Separate process. `--once` or an interval loop. |
| API | `backend/main.py` | Read endpoints, synchronous ingest endpoint, and static frontend hosting. |
| Frontend | `frontend/` | Leaflet map, layer controls, alert cards, evidence view, brief, Tradecraft view, Hub view, Part 4 view, Part 5 view, Part 6 view, Part 7 view, Part 8 view, method view. |

## PIR-01

- **ID and name:** PIR-01, Hormuz maritime disruption.
- **Question:** Is a disruptive maritime security event developing in the Strait of Hormuz corridor within the last 24 hours?
- **AOI:** bounding box 24-28 N, 54-59 E, with a static reference polygon and six gazetteer places (Bandar Abbas, Qeshm, Khasab, Fujairah, Ras Al Khaimah, Jask).
- **Rule:** 2+ independent corroborating source types within 50 km and 6 hours.
- **Lookback:** 24 hours.
- **Tectonic flag:** `tectonic_zone: true`. Seismic weight is reduced from 22 to 8 and seismic cannot count toward the multi-source tier.

The AOI polygon and gazetteer are static reference geometry. They are drawn beneath live telemetry and are never counted as observations.

## Normalized event schema

Every connector emits a `NormalizedEvent`:

| Field | Type | Notes |
|---|---|---|
| `source` | string | Connector ID: `firms_viirs`, `usgs_quake`, `gdelt_doc`, `ioda`. `swpc_kp` runs in the same loop but writes Kp state, not events. |
| `external_id` | string | Stable per source so re-polling overwrites instead of duplicating. |
| `category` | enum | `thermal`, `seismic`, `news`, `outage`, `maritime`, `air`, `other`. |
| `title`, `summary` | string | Analyst-facing text. Titles are cleaned and capped at 300 characters. |
| `lat`, `lon` | float or null | Null for AOI-scoped feeds. Ranges are validated. |
| `observed_at` | UTC datetime | Source observation time, normalized to UTC. |
| `freshness_seconds` | integer | Recomputed against now whenever an event is read. |
| `confidence_tier` | enum | Raw events are stored as `unconfirmed`. Tiers belong to alerts. |
| `url` | string | Source link for the evidence table. |
| `location_name` | string | Gazetteer description or AOI-scoped label. |
| `location_precision` | enum | `point`, `aoi`, or `unknown`. This controls spatial eligibility. |
| `raw` | object | Small source-specific payload: FRP, hotspot count, magnitude, IODA data source, and so on. |

The five contract fields required by the spec are `source`, `observed_at`, `freshness_seconds`, `confidence_tier`, and `url`. They are present on every stored event and in every API response.

Abbreviated example:

```json
{
  "id": "evt_4f1c9a2b7d3e5f6a8b9c",
  "dataset": "live",
  "source": "firms_viirs",
  "source_name": "NASA FIRMS",
  "external_id": "firms:20261229:26.57:56.38",
  "category": "thermal",
  "title": "VIIRS thermal cluster — 7 hotspots",
  "lat": 26.57,
  "lon": 56.38,
  "observed_at": "2026-12-29T11:05:00Z",
  "freshness_seconds": 3300,
  "confidence_tier": "unconfirmed",
  "url": "https://firms.modaps.eosdis.nasa.gov/map/",
  "location_precision": "point",
  "raw": {"hotspots": 7, "max_frp_mw": 18.4}
}
```

## Connector behavior

- **FIRMS:** If `FIRMS_MAP_KEY` is set, request the VIIRS SNPP NRT area CSV for the AOI. If it is empty, request the keyless global 24-hour CSVs for NOAA-20 VIIRS, NOAA-21 VIIRS, and MODIS with a 6-hour cache. Merge rows from all three sources, keep rows inside the lookback window (plus two hours of margin), then group hotspots within 20 km and 2 hours into one thermal cluster. Inside the AOI every cluster stays local, including single hotspots. Outside the AOI, low-confidence detections under 5 MW are dropped; global clusters are kept at 2+ hotspots or FRP >= 8 MW (low-confidence-only clusters need 15+ MW), ranked by size, and capped at 200. Global FIRMS clusters also appear as map and brief context. Automatic regions treat 8+ hotspots or FRP >= 30 MW as a strong thermal cluster. A single hotspot is still a thermal anomaly, not a strike.
- **USGS:** Query ComCat GeoJSON for M2.5+ inside the AOI bbox in the last 24 hours, up to 50 events. No key.
- **GDELT:** Query DOC 2.0 article list for 24 hours, up to 40 records. Retry once after six seconds on HTTP 429. Keep only `http(s)` URLs with a title and a valid `seendate`. Deduplicate by URL. All items are AOI-scoped.
- **IODA:** Query v2 `/outages/events` for `IRN`, `ARE`, and `OMN` over 24 hours. Keep only country-level events (drop `geoasn` children). All items are AOI-scoped.
- **SWPC:** Query the keyless `planetary_k_index_1m.json` feed. Pick the newest row that is not more than five minutes in the future, preferring `estimated_kp` and falling back to `kp_index`. Store it in `environment_state` (`kind = 'kp'`) for the live dataset. The connector returns `ok` with 0 events, `empty` if no usable row exists, or `error` on HTTP failure. Kp is a filter input, not a cue.

Each connector records `status` as `ok`, `empty`, `skipped`, or `error`. A thrown exception becomes an `error` run for that source and does not stop the remaining connectors. For SWPC, `ok` means Kp state was stored, even though `stored` is 0 events; the UI notice therefore says "usable data", not "events".

## Clustering and tiering

`build_alerts_from_events` is a pure function over stored rows and the current time.

1. Drop rows older than the lookback (24 h) or more than five minutes in the future.
2. Split rows into:
   - **Point events:** `location_precision == "point"` with coordinates.
   - **Context events:** category `news` or `outage` without point geometry.
3. Seed point clusters. Sort point events by located first, then category weight, then newest. Pop a seed, gather every remaining event within **50 km** and **6 hours** of the seed, then repeat. Membership is checked against the seed, not chained through intermediate points. The alert position is the cluster centroid.
4. Attach each context event to the eligible cluster with the closest newest-item time inside 6 hours. It can attach once.
5. Group leftover context events by feed. Each group becomes one unconfirmed AOI-scoped signal.
6. Keep alerts whose latest contributing signal is inside the lookback (plus one minute of tolerance).

```
tier = "multi-source"  if count(corroborating categories) >= 2
       "unconfirmed"   otherwise
```

`corroborating categories` excludes `seismic` when the AOI has `tectonic_zone: true`.

### Score

| Ingredient | Value |
|---|---|
| Thermal category | 24 |
| Seismic category | 22 (8 in this tectonic AOI) |
| Outage category | 20 |
| Wire / news category | 16 |
| Maritime / air / other | 18 / 14 / 10 |
| Convergence bonus | +14 when the alert is `multi-source` |
| Proximity bonus | +6 when the largest point-to-point distance is <= 25 km; +3 when <= 50 km; 0 otherwise |
| Recency bonus | +8 if the newest item is <= 1 h old; +5 if <= 3 h; +2 if <= 6 h; 0 otherwise |

`score = min(100, base weights + convergence + proximity + recency)`.

Each alert returns its full `score_breakdown`, so the UI can show why it scored as it did. Scores compare cues and make the display sortable. They are **not** probabilities.

The demo alert scores 93: thermal 24 + seismic 8 + outage 20 + news 16 + convergence 14 + proximity 6 + recency 5. Raw events from the same feed never add extra category weight.

### Alert IDs

- `ALT-<hash>` for multi-source alerts.
- `SIG-<hash>` for unconfirmed signals.

The hash is an eight-character SHA-1 prefix of the sorted member event IDs. It is stable as long as the membership is stable.

## Storage

| Table | Contents |
|---|---|
| `events` | Normalized events per dataset. `dataset` is `demo` or `live`. |
| `alerts` | Scored alerts with JSON fields for categories, sources, event IDs, rationale, and score breakdown. Rebuilt on every live run. |
| `ingest_runs` | One row per source per run: status, fetched, stored, duration, message. |
| `meta` | Small key/value state, used for the demo seed timestamp. |
| `entities` | Part 2 FollowTheMoney-style entities per dataset: type, name, identifier JSON, source list, observed time, optional coordinates, summary, URL. |
| `links` | Directed relations (`OWNS`, `OPERATES`, `TRANSFERRED_TO`, `SANCTIONED_BY`, `CONJUNCTION_WITH`, `RESOLVES_TO`) with optional validity window and URL. |
| `claims` | Statement, Admiralty source and credibility, independent group ID, snapshot hash, ACH score JSON, tags, observed time, source label, URL. |
| `snapshots` | SHA-256 key, URL, capture time, HTTP status, content type, bytes, title, official status, forgeability, and raw content BLOB. |
| `ach_cases` | Case title, question, hypothesis JSON, and creation time. |
| `environment_state` | Typed environmental state per dataset; `kp` holds the current Kp value, time, source, and message. |
| `proxy_observations` | Part 7 proxy readings per dataset: module, domain, source, metric, value, unit, location, observed time, role, baseline statistics/mode, anomaly flag, raw JSON, synthetic flag. |
| `proxy_alerts` | Part 7 candidates per dataset: timestamp, location, sources, domains, confidence score, disconfirmation check JSON, summary, status, anchor, z-score, created time, synthetic flag. |
| `radar_observations` | Part 8 radar scans, NWS weather context, and synthetic demo signals per dataset: kind, station, location, CC, reflectivity, flagged gates, weather status/events, raw JSON, synthetic flag. |
| `radar_alerts` | Part 8 candidates per dataset: timestamp, station, location, CC, reflectivity, corroborated sources, domains, confidence score, disconfirmation check JSON, summary, status, anchor, created time, synthetic flag. |

SQLite runs in WAL mode. Live events older than seven days are pruned during each live run. Part 2 tables are never pruned automatically. The demo re-seed check also verifies that tradecraft rows exist, so a Part 1 database upgrades on startup.

## Part 2 tradecraft layer

The Tradecraft payload joins stored tradecraft rows with the Part 1 overview. It does not change Part 1 event IDs, tiers, or scores.

1. `compute_gate(claims)` counts distinct `independent_group_id` values, requires at least 2, and reports duplicate claims.
2. `compute_ach(hypotheses, claims)` classifies each claim as consistent, inconsistent, or N/A for each hypothesis. Ranking is fewest inconsistent, then most consistent, then original order.
3. `space_weather_summary(state, now)` labels Kp as `quiet` (< 5), `storm` (>= 5), `stale` (> 3600 s old), or `unknown`. Only a fresh storm sets `suppress_outage_cues = true`.
4. `evaluate_shadow_fleet` requires two independent behavior groups, cable/transfer context, an `OWNS` or `OPERATES` owner link, a sanctions link or claim tag, and a passing gate. Other outcomes are `partial`, `unconfirmed`, or `no-data`.
5. `evaluate_space_trigger`, `evaluate_ground_trigger`, and `evaluate_masint_trigger` report filter state, queued state, or missing reference inputs. Ground route scoring and the MASINT queue are not implemented beyond these guards.
6. `build_tradecraft_payload` adds Admiralty labels and snapshot verification to claims, computes snapshot freshness, and returns the 23-row multi-INT register with honest gaps.

Snapshot capture is a separate service (`backend/snapshots.py`). Every redirect hop is resolved and checked against private, loopback, link-local, multicast, reserved, and unspecified ranges. The SHA-256 is stored as the snapshot key and re-checked on read. Raw bytes never appear in `/api/tradecraft` or snapshot metadata responses.

See [multi-int.md](multi-int.md) for the full schema, source register, and trigger rules.

## API and decoupling

| Method | Path | Notes |
|---|---|---|
| `GET` | `/api/health` | `{status, version, time}`. |
| `GET` | `/api/overview?mode=demo\|live` | Main payload for the console: PIR, scoring constants, metrics, alerts, signals, raw events, runs, source register, gaps, caveats. |
| `GET` | `/api/events?mode=...` | Raw normalized events in the 24 h window. |
| `POST` | `/api/ingest` | Runs live ingestion synchronously, then returns connector summary and the new live overview. The UI button calls this. The scheduler calls the same Python function directly. |
| `GET` | `/api/brief?mode=...` | Typed sections, Markdown, method note, filename, word count. |
| `GET` | `/api/brief.md?mode=...` | Markdown attachment for download. |
| `GET` | `/api/meta` | PIR, scoring constants, source catalog, and caveats. |
| `GET` | `/api/pir` | PIR definition. |
| `GET` | `/api/tradecraft?mode=demo\|live` | Part 2 entity graph, claims, snapshot metadata, ACH, gate, Kp summary, triggers, register, and gaps. |
| `POST` | `/api/snapshots?mode=live` | Capture a snapshot from `url` and/or supplied `text`; returns 201 with metadata and `hash_verified`. |
| `GET` | `/api/snapshots/{snapshot_hash}?mode=...` | Snapshot metadata and verification state. |
| `GET` | `/api/snapshots/{snapshot_hash}/content?mode=...` | Raw stored snapshot bytes. |

The UI never calls FIRMS, USGS, GDELT, IODA, or SWPC. It only calls the API above.

## Frontend

- Leaflet 1.9.4, vendored under `frontend/vendor/leaflet/`. No build step.
- Esri World Imagery basemap, darkened with a CSS filter. Attribution is kept on the map.
- **Multi-source alert layer** is on by default. Raw layers (thermal, seismic, outage, wire) are toggled separately. AOI-scoped feeds are not plotted as points; they appear in the activity strip and support panels.
- Selecting an alert opens the evidence rail with rationale, evidence table, and an SVG link graph (alert, sources, events). Selecting a raw point opens the raw event card.
- The activity strip shows binned event counts and the unlocated count. It does not guess coordinates for AOI-scoped items.
- Static reference layers (AOI polygon, place names) use distinct styling and a "static reference" label.
- Mode is stored in `localStorage`. The notice strip always states which dataset is active: amber for synthetic demo, cyan for live public feeds.
- Brief view includes print CSS with 12 mm page margins, so the browser print dialog can export a clean PDF. Method view lists the source register, scoring weights, and caveats.
- **Tradecraft view:** in Demo mode it shows the synthetic shadow-fleet case with an SVG entity graph, clickable entity filter, claim × hypothesis ACH matrix, gate status, four triggers, Kp card, selected-claim snapshot panel with SHA-256 verification, data gaps, and a collapsible 23-row source register. In Live mode it shows the live Kp card, triggers built from live Part 1 events, any captured snapshots, the register, and an explicit empty claim-graph state with a button to open the demo exercise.

## Brief

`build_brief(overview)` returns:

1. `bluf`: bottom line and dataset caveat.
2. `pir`: question, rule, AOI, dataset.
3. `alerts`: each multi-source alert with score, window, rationale, and evidence table.
4. `signals`: unconfirmed signals.
5. `health`: latest ingest run per source and data gaps.
6. `next`: collection checks derived from the alert categories or the largest gaps.

Both the HTML sections and the Markdown rendition use the same sections. The demo brief is about 770 words.

## Failure behavior and limits

- **Missing FIRMS key:** FIRMS uses the keyless NOAA-20 + NOAA-21 VIIRS and MODIS global 24h CSV fallback. If those files have no AOI hotspots, the run is `empty` and no synthetic thermal data is substituted.
- **GDELT 429:** one automatic retry after six seconds. A second 429 becomes an `error` run with a clear message.
- **Empty feed:** recorded as `empty`. It is not treated as evidence that nothing happened.
- **SWPC unavailable or stale:** Kp becomes `unknown` or `stale`; the geomagnetic filter is inactive and the gap is shown. The filter never fails open as a jamming confirmation.
- **Snapshot fetch failure:** bad schemes, blocked hosts, redirect loops, and oversized content raise `ValueError`, returned as HTTP 400. Failed captures store nothing.
- **Part 2 keyed feeds:** not wired. The register marks them `reference` and live tradecraft shows an explicit empty state instead of synthetic stand-ins.
- **Ingest concurrency:** none. Do not run the scheduler and click **Collect live** at the same moment on a busy deployment. SQLite WAL handles readers, but two ingest jobs could prune and rebuild at the same time.
- **No auth:** the API has no authentication or rate limiting. It is a local or private-network prototype.
- **One PIR, one AOI:** see the comments in `backend/config.py` before retargeting.

## Extension points

- Add a connector in `backend/connectors/`, return `NormalizedEvent` objects, and register it in `CONNECTORS` in `backend/ingest.py`.
- Add a category weight and label in `backend/config.py`. If it has no point geometry, add it to `CONTEXT_CATEGORIES` in `backend/scoring.py` and give it a group title in `_make_context_alert`.
- Add a notification sink after `_rebuild_alerts` in `run_live_ingest` (for example, a Mattermost webhook for `multi-source` alerts only).
- Export `events` and `alerts` to Neo4j or GeoJSON if you need persistent graph queries or an external COP. `entities`, `links`, and `claims` are already close to a property-graph import shape.
- Add authenticated write endpoints for live entities, links, claims, and ACH cases after adding the keyed feeds; today only the demo seed populates those tables.
- Add a connector for the SWPC 45-day forecast or a GNSS/RIPE cue source that consumes the Kp filter state.
