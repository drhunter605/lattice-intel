# Data-handling and analytic rules

This page is the operating policy for the LATTICE prototype. It implements section 4 of the build spec.

## 1. Public sources only

LATTICE ingests public proxy feeds and nothing else. It does not connect to classified networks, sensors, intercept systems, or weapons databases. It does not reproduce classified tables, unit disposition data, or targeting data. The prototype produces a collection cue for analyst review; it is not an attribution or targeting system.

## 2. One schema, explicit provenance

Every observation becomes a `NormalizedEvent` with at least:

- `source`
- `observed_at`
- `freshness_seconds`
- `confidence_tier`
- `url`

Each event also stores its original source identifier, precision, and a small `raw` object. Original URLs are preserved in evidence rows so an analyst can read the primary item. Text is cleaned but not rewritten.

## 3. Confidence tiers

| Tier | Rule |
|---|---|
| `unconfirmed` | One raw feed spike, a group of items from one feed, or only one corroborating source type. |
| `multi-source` | Two or more independent source types converging inside 50 km and 6 h (PIR-01 rule). |

- Raw events are always stored as `unconfirmed`. Tiers apply to alerts, not to individual observations.
- Independent means a different source **category**. Articles from GDELT count as one `news` source regardless of how many outlets or languages appear. A thermal cluster counts as one `thermal` source.
- `multi-source` is evidence of convergence, not proof of intent, cause, or attribution. Shared upstream reporting or a common cause (for example, a storm affecting several feeds) can still correlate. The alert rationale states this.
- Unconfirmed signals remain visible. They are not deleted or relabelled to make the picture look cleaner.

## 4. Thermal anomalies are never strikes

A FIRMS hotspot is consistent with wildfire, gas flaring, industrial heat, or other thermal sources. LATTICE labels it a thermal anomaly and says so in every event summary, alert rationale, and brief. It never converts a standalone thermal hit into a strike classification. An analyst must check fire, flare, and industrial-heat inventories before calling anything an incident.

## 5. Seismic corroboration in this AOI

The AOI sits in the Zagros-Makran fold belt. Shallow earthquakes are common there, so a seismic event is weak evidence of an incident. In PIR-01:

- The seismic category weight is reduced from 22 to 8.
- Seismic is excluded from the categories that count toward the `multi-source` tier.
- Rationale text explains the tectonic caveat whenever seismic is present.

If the app is retargeted to a non-tectonic AOI, set `tectonic_zone` to `false` in `backend/config.py` and reassess the weight.

## 6. Geometry honesty

- Point events are plotted only when the source provides coordinates (FIRMS clusters and USGS epicenters).
- GDELT and IODA have no point geometry here. They are AOI-scoped. They are attached to a point cluster by time only; otherwise they become an unconfirmed AOI-scoped signal group.
- An AOI-scoped item is never assigned the AOI centroid or an arbitrary location as if it were a sensor fix. The map shows AOI-scoped counts in the activity strip and support panels, not as fake points.
- Multi-source alerts use the centroid of the point cluster. The place description comes from a small static gazetteer and is approximate.
- The AOI polygon, bounding box, and place names are static reference layers. They are labelled as static and styled separately from live telemetry.

## 7. Do not interpolate missing coverage

If a source is skipped, empty, late, or broken:

- Record the connector status and message in `ingest_runs`.
- Show it in `data_gaps` in the overview, the notice strip, the Method screen, and the brief's source-health section.
- Do not fill the gap with synthetic values, a previous value, a regional average, or a guessed position.
- Do not read an empty feed as a negative finding. It is an unknown.
- Demo data is labelled as synthetic in the UI, API, and brief, and is stored under a separate dataset. It never fills a live gap.

## 8. Reference layers versus live telemetry

- The AOI polygon, gazetteer labels, and scoring caveats are static reference data.
- "Reference" in the source register means not in the live loop. Reference sources are not shown on the map as live layers.
- Multi-source alerts render by default. Raw layers can be toggled independently so a raw spike is not mistaken for a corroborated alert.
- Basemap labels and imagery come from Esri. The basemap is presentation, not an intelligence layer.

## 9. Licensing discipline

- GDELT: attribution is required and given. Keep article links and source domains.
- ACLED: free tier is for non-commercial research only. It is not wired. Do not integrate ACLED data into a commercial offering without a separate license.
- adsb.lol: archives are ODbL 1.0. It is not wired.
- Copernicus, ASF, Off-Nadir Delta, CelesTrak, Cloudflare Radar, AIS Hub/Open Waters AIS, and UCDP each have their own terms. Review them before adding a connector.
- Do not remove the map attribution or the source credit lines.

## 10. Data lifecycle

- **Demo:** generated relative to the time of the first seed in a database; refreshed when older than six hours. Stored in dataset `demo`.
- **Live:** stored in dataset `live`. Re-polling updates matching rows by stable external IDs. Events older than seven days are pruned at the end of each live run.
- **Alerts:** live alerts are rebuilt from live events after every run. Overview filters alerts to the 24 h lookback.
- **Secrets:** `FIRMS_MAP_KEY` and other environment values stay in `.env` or the process environment. `.env` is gitignored. Keys are never written to the database, API responses, logs, or briefs.
- **Exports:** a downloaded Markdown brief contains only public-source material and carries the public-source classification line. Synthetic demo briefs say so.

## 11. Analyst use

Before escalating a cue:

1. Read the data gaps and source timestamps.
2. Read the primary wire items and check whether they repeat one report.
3. Check thermal anomalies against fire, flare, and industrial-heat records.
4. Seek an independent second source type. Do not lower thresholds to manufacture convergence.
5. Attribute uncertainty in plain language: "unconfirmed", "single-source", "does not meet the rule", "data gap", "tectonic seismicity".

## 12. Known limitations

- The 0-100 score is a heuristic ordering aid, not a probability and not an ICD 203 confidence estimate.
- The brief is an automated draft. It is concise by design and can miss context. A human analyst owns the final product.
- Source coverage is partial by design and visible as gaps. The four wired feeds do not cover AIS, ADS-B, GNSS interference, or imagery.
- Everything is scoped to one AOI. Shared upstream data, translation errors, and GDELT indexing lag can affect results.
- No authentication or audit trail exists in v0.1. Do not expose the app or database to untrusted users.
