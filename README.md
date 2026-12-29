# LATTICE

**Open-source all-source fusion cockpit.** One priority intelligence requirement (PIR), one normalized event schema, two confidence tiers, and an automated daily brief. It uses public proxy feeds only: no classified sensors, raw intercepts, or classified weapons tables.

Repository: [github.com/drhunter605/lattice-intel](https://github.com/drhunter605/lattice-intel)

![LATTICE common operating picture](docs/screenshot-cop.png)

## What is in this repository

This is the fusion, link-analysis, and briefing core of the stack described in the build spec. It is a working vertical slice, not a bundle of every external tool.

| Layer | What this repo does |
|---|---|
| One PIR | PIR-01 asks whether a disruptive maritime security event is developing in the Strait of Hormuz corridor in the last 24 hours. |
| Ingestion | Wired connectors for NASA FIRMS (VIIRS 375 m), USGS earthquakes, GDELT DOC 2.0, and Georgia Tech IODA. A separate scheduler process polls them. |
| Normalization | Every item maps to one event schema: `source`, `observed_at`, `freshness_seconds`, `confidence_tier`, `url`, plus optional point geometry. |
| Corroboration | Point clusters use a 50 km / 6 h rule. A transparent 0-100 score and two tiers (`unconfirmed`, `multi-source`). |
| Map UI | Leaflet map with Esri World Imagery, raw signal layers, multi-source alert rings, layer toggles, and a 24 h activity strip. |
| Link analysis | Evidence chain and an SVG link graph from each alert to its normalized source events. |
| Briefing | Typed HTML brief with print/PDF support and a downloadable Markdown edition. |
| Demo mode | A synthetic, clearly labelled dataset that refreshes when older than six hours. |
| Tests | 20 unit and API tests, with no network calls. |

### Mapped, not bundled

The spec maps several layers to external open-source tools. This repo does **not** install or bundle them:

- Mattermost or Matrix for tactical chat.
- Neo4j Community for a persistent graph database. SQLite is enough for one PIR; the event/alert tables are easy to export to Neo4j.
- QGIS, viewshed plugins, and `milsymbol.js` for GEOINT and MIL-STD-2525D / APP-6 symbols.
- ODIN, ATAK / CivTAK, or TAK Server for C2 / COP.
- SIERRA or Maltego Casefile for deeper link analysis.
- CelesTrak pass prediction, Copernicus Data Space, ASF Vertex, and Off-Nadir Delta for overhead collection.
- Cloudflare Radar, adsb.lol, ACLED, and UCDP connectors. They are in the source register as `reference` and are not in the live loop.

See [docs/software-stack.md](docs/software-stack.md) for the full mapping and integration notes.

## Screens

| Alert detail + evidence chain | Daily brief |
|---|---|
| ![Alert detail with evidence chain](docs/screenshot-detail.png) | ![Daily brief](docs/screenshot-brief.png) |

![Method and sources view](docs/screenshot-method.png)

## Quick start

Requires Python 3.12 (3.11 should also work) and network access for the map tiles.

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional: add a free FIRMS_MAP_KEY
uvicorn backend.main:app --host 0.0.0.0 --port 3005
```

Open `http://localhost:3005`. The app starts in **Demo** mode so the workflow is visible without keys. Switch to **Live** and press **Collect live** to poll the four wired public feeds, or press **Collect live** from Demo mode.

### Scheduled collection

The UI never polls feeds directly. Run the scheduler as a separate process:

```bash
python -m backend.scheduler --once     # one collection cycle, then exit
python -m backend.scheduler            # poll every INGEST_INTERVAL_SECONDS (default 300)
```

The API endpoint `POST /api/ingest` runs the same job synchronously and is what the **Collect live** button calls. A slow GDELT response can make a run take about 40 seconds on a shared IP.

## Configuration

Copy `.env.example` to `.env`. All values are optional.

| Variable | Default | Purpose |
|---|---|---|
| `LATTICE_DB_PATH` | `data/lattice.db` | SQLite database path. |
| `FIRMS_MAP_KEY` | empty | Free NASA FIRMS MAP_KEY. Without it the FIRMS connector is `skipped` and the gap is shown. Get one at [firms.modaps.eosdis.nasa.gov/api/map_key](https://firms.modaps.eosdis.nasa.gov/api/map_key/). |
| `GDELT_QUERY` | Hormuz / tanker / shipping terms | GDELT DOC 2.0 query string. Respect GDELT's one-request-per-five-seconds courtesy limit. |
| `INGEST_INTERVAL_SECONDS` | `300` | Scheduler interval. Values below 30 are floored to 30. |
| `REQUEST_TIMEOUT_SECONDS` | `25` | HTTP client timeout per request. |

## Data modes

- **Demo** uses synthetic signals built relative to the current time. Every screen, the brief, and the API label the data as synthetic. Demo rows never mix with live rows.
- **Live** uses results stored by the ingestion job. On a fresh database it is empty until collection runs. Skipped, empty, and failed feeds are stored as ingest runs and exposed as data gaps.

A typical live run from this environment returned 40 GDELT wire items, no FIRMS data (no key), no USGS events above M2.5, and no IODA country event. That becomes one **unconfirmed** AOI-scoped signal group, not a multi-source alert. A single feed cannot create a multi-source tier without a located anchor.

## PIR-01 and the scoring rule

**Question:** Is a disruptive maritime security event developing in the Strait of Hormuz corridor within the last 24 hours?

- **AOI:** approximately 24-28 N, 54-59 E. The static AOI polygon and gazetteer are reference data, not telemetry.
- **Lookback:** 24 hours.
- **Tiers:**
  - `unconfirmed`: one raw feed spike, or only one corroborating source type.
  - `multi-source`: two or more independent source types inside **50 km** and **6 hours**.
- **Point anchors:** FIRMS thermal clusters and USGS earthquakes.
- **AOI-scoped feeds:** GDELT and IODA have no point geometry. They attach to a point cluster by time only. If they cannot attach, each feed becomes its own unconfirmed AOI-scoped signal group.
- **Thermal rule:** a thermal anomaly is never classified as a strike. It may be a wildfire, gas flare, or industrial heat.
- **Seismic rule:** the AOI is in the Zagros-Makran fold belt. Shallow earthquakes are common, so seismic counts as weak corroboration (weight 8 instead of 22) and cannot create a multi-source tier on its own.
- **Score (max 100):** category weights (thermal 24, seismic 22 or 8 in this AOI, outage 20, wire 16) + convergence 14 + proximity 6 / 3 + recency 8 / 5 / 2. Multiple items from one feed count once for tiering.

Full details are in [docs/architecture.md](docs/architecture.md) and [docs/data-handling.md](docs/data-handling.md).

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Health and version. |
| `GET` | `/api/overview?mode=demo\|live` | PIR, metrics, alerts, unconfirmed signals, raw events, runs, source register, and data gaps. |
| `GET` | `/api/events?mode=demo\|live` | Raw normalized events in the 24 h lookback. |
| `POST` | `/api/ingest` | Run live ingestion, rebuild live alerts, return the connector summary and live overview. |
| `GET` | `/api/brief?mode=demo\|live` | Typed brief sections, Markdown, method note, and word count. |
| `GET` | `/api/brief.md?mode=demo\|live` | Markdown download. |
| `GET` | `/api/meta` | PIR, scoring constants, source register, and caveats. |
| `GET` | `/api/pir` | PIR definition. |

Interactive API docs are at `/docs` when the server is running.

## Tests

```bash
.venv/bin/pytest -q
```

Current result: **20 passed**. Tests use an isolated temporary SQLite database. Connector HTTP calls are stubbed, so the suite does not touch the network.

## Project layout

```text
backend/
  config.py        PIR, AOI, scoring constants, source register, env
  models.py        NormalizedEvent schema
  normalize.py     distance, compass, freshness, and time helpers
  db.py            SQLite tables and queries
  scoring.py       clustering, tiering, scoring, leftover AOI-scoped groups
  seed.py          synthetic demo dataset
  ingest.py        live job, overview assembly, data gaps
  brief.py         typed HTML sections + Markdown brief
  main.py          FastAPI app and static console
  scheduler.py     separate collection loop
  connectors/      FIRMS, USGS, GDELT, IODA
frontend/
  index.html       console shell
  styles.css       interface and print styles
  app.js           map, rendering, state, interactions
  vendor/leaflet/  vendored Leaflet 1.9.4
  assets/fonts/    vendored Manrope, IBM Plex Mono, Instrument Serif
tests/             unit and API tests (no network)
docs/              architecture, software mapping, data sources, handling rules
data/              SQLite database (gitignored)
```

## Scope and limits

- This is a prototype for **one PIR** and one AOI. Changing the PIR means editing `backend/config.py`, the connectors' AOI usage, and the gazetteer.
- The score is a transparent heuristic, not a probability that an event occurred. Multi-source means independent feeds agree; it does not prove intent or attribution.
- GDELT can rate-limit or be slow. USGS and IODA may legitimately return no events in the AOI.
- The live job runs sequentially in one thread. There is no queue, retry state machine, or backfill. Events older than seven days are pruned on each live run.
- The brief is concise but not a formal ICD 203 product. A human analyst must review every item before use.
- The map uses Esri World Imagery through a public tile endpoint; check Esri's terms for your use. A self-hosted or offline map is not included.
- No authentication, multi-user support, or database migrations are included. Do not expose the app directly to the public internet.

## Licensing and attribution

- **Code:** MIT, see [LICENSE](LICENSE).
- **Map tiles:** Esri World Imagery; attribution is shown on the map. Leaflet 1.9.4 is BSD-2-Clause. Fonts are SIL OFL 1.1.
- **GDELT:** open, commercial use allowed with attribution. Live articles link to their publishers.
- **ACLED:** not wired. If added, the free tier is limited to non-commercial research only.
- **adsb.lol:** not wired. Daily archives are ODbL 1.0.
- **NASA FIRMS, USGS, IODA:** public data; follow each provider's terms and attribution requests.
- **Demo signals are synthetic** and must never be presented as live reporting.

More detail: [docs/data-sources.md](docs/data-sources.md) and [docs/data-handling.md](docs/data-handling.md).
