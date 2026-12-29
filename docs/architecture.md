# Architecture

## Design goals

1. Scope the prototype to one actionable PIR.
2. Map every source into one normalized event record.
3. Keep ingestion separate from the UI. The browser only reads stored data.
4. Show a corroborated cue only when independent source types converge inside one rule.
5. Never present a single-feed signal, a thermal hit, or a synthetic item as more than it is.
6. Document missing coverage instead of filling it with guesses.

## System flow

```mermaid
flowchart LR
    subgraph Public feeds
        F[NASA FIRMS<br/>VIIRS thermal]
        U[USGS ComCat<br/>earthquakes]
        G[GDELT DOC 2.0<br/>wire articles]
        I[Georgia Tech IODA<br/>outage events]
    end
    subgraph Collection process
        S[Scheduler<br/>backend.scheduler]
        C[Connectors<br/>fetch + normalize]
    end
    F --> C
    U --> C
    G --> C
    I --> C
    S -->|POST /api/ingest or direct call| C
    C -->|NormalizedEvent| DB[(SQLite<br/>events, alerts, ingest_runs)]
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
| Connectors | `backend/connectors/*.py` | One function per source: HTTP request, parsing, normalization, clustering for FIRMS. Return `ConnectorResult`. |
| Storage | `backend/db.py` | SQLite tables and queries. Events are keyed by a hash of `dataset`, `source`, and `external_id`, so reruns update instead of duplicating. |
| Scoring | `backend/scoring.py` | Build point clusters, attach AOI-scoped feeds, compute tiers, scores, titles, and rationale. |
| Ingest job | `backend/ingest.py` | Run connectors in order, record a run per source, prune old live rows, rebuild live alerts, assemble the overview. |
| Demo seed | `backend/seed.py` | Synthetic events for one multi-source alert and two unconfirmed signals, refreshed when older than six hours. |
| Brief | `backend/brief.py` | Turn an overview into typed sections plus a Markdown rendition. |
| Scheduler | `backend/scheduler.py` | Separate process. `--once` or an interval loop. |
| API | `backend/main.py` | Read endpoints, synchronous ingest endpoint, and static frontend hosting. |
| Frontend | `frontend/` | Leaflet map, layer controls, alert cards, evidence view, brief, method view. |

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
| `source` | string | Connector ID: `firms_viirs`, `usgs_quake`, `gdelt_doc`, `ioda`. |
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

- **FIRMS:** If `FIRMS_MAP_KEY` is empty, return `skipped` with instructions and no events. Otherwise request the VIIRS SNPP NRT area CSV for the AOI. Keep rows inside the bbox and lookback window (plus two hours of margin), then group hotspots within 20 km and 2 hours into one thermal cluster. A single hotspot is still a thermal anomaly, not a strike.
- **USGS:** Query ComCat GeoJSON for M2.5+ inside the AOI bbox in the last 24 hours, up to 50 events. No key.
- **GDELT:** Query DOC 2.0 article list for 24 hours, up to 40 records. Retry once after six seconds on HTTP 429. Keep only `http(s)` URLs with a title and a valid `seendate`. Deduplicate by URL. All items are AOI-scoped.
- **IODA:** Query v2 `/outages/events` for `IRN`, `ARE`, and `OMN` over 24 hours. Keep only country-level events (drop `geoasn` children). All items are AOI-scoped.

Each connector records `status` as `ok`, `empty`, `skipped`, or `error`. A thrown exception becomes an `error` run for that source and does not stop the remaining connectors.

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

SQLite runs in WAL mode. Live events older than seven days are pruned during each live run.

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

The UI never calls FIRMS, USGS, GDELT, or IODA. It only calls the API above.

## Frontend

- Leaflet 1.9.4, vendored under `frontend/vendor/leaflet/`. No build step.
- Esri World Imagery basemap, darkened with a CSS filter. Attribution is kept on the map.
- **Multi-source alert layer** is on by default. Raw layers (thermal, seismic, outage, wire) are toggled separately. AOI-scoped feeds are not plotted as points; they appear in the activity strip and support panels.
- Selecting an alert opens the evidence rail with rationale, evidence table, and an SVG link graph (alert, sources, events). Selecting a raw point opens the raw event card.
- The activity strip shows binned event counts and the unlocated count. It does not guess coordinates for AOI-scoped items.
- Static reference layers (AOI polygon, place names) use distinct styling and a "static reference" label.
- Mode is stored in `localStorage`. The notice strip always states which dataset is active: amber for synthetic demo, cyan for live public feeds.
- Brief view includes print CSS with 12 mm page margins, so the browser print dialog can export a clean PDF. Method view lists the source register, scoring weights, and caveats.

## Brief

`build_brief(overview)` returns:

1. `bluf`: bottom line and dataset caveat.
2. `pir`: question, rule, AOI, dataset.
3. `alerts`: each multi-source alert with score, window, rationale, and evidence table.
4. `signals`: unconfirmed signals.
5. `health`: latest ingest run per source and data gaps.
6. `next`: collection checks derived from the alert categories or the largest gaps.

Both the HTML sections and the Markdown rendition use the same sections. The demo brief is about 750 words.

## Failure behavior and limits

- **Missing FIRMS key:** FIRMS is `skipped`; live overview and brief show the gap. No synthetic thermal data is substituted.
- **GDELT 429:** one automatic retry after six seconds. A second 429 becomes an `error` run with a clear message.
- **Empty feed:** recorded as `empty`. It is not treated as evidence that nothing happened.
- **Ingest concurrency:** none. Do not run the scheduler and click **Collect live** at the same moment on a busy deployment. SQLite WAL handles readers, but two ingest jobs could prune and rebuild at the same time.
- **No auth:** the API has no authentication or rate limiting. It is a local or private-network prototype.
- **One PIR, one AOI:** see the comments in `backend/config.py` before retargeting.

## Extension points

- Add a connector in `backend/connectors/`, return `NormalizedEvent` objects, and register it in `CONNECTORS` in `backend/ingest.py`.
- Add a category weight and label in `backend/config.py`. If it has no point geometry, add it to `CONTEXT_CATEGORIES` in `backend/scoring.py` and give it a group title in `_make_context_alert`.
- Add a notification sink after `_rebuild_alerts` in `run_live_ingest` (for example, a Mattermost webhook for `multi-source` alerts only).
- Export `events` and `alerts` to Neo4j or GeoJSON if you need persistent graph queries or an external COP.
