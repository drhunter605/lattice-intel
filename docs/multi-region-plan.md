# Multi-region expansion plan

Status: **Stage 1 implemented on 2026-12-30.** Stages 2 and later are not built.
Stage 1 added `backend/regions.py` and `tests/test_regions.py`. No connector,
guard, scoring, or UI code changed.

Goal: turn the fixed Hormuz setup into one shared core with a global watch
layer and focused hot-zone packs. Hormuz stays the first deep pack. The next
packs are the Red Sea / Bab el-Mandeb, the Black Sea, the Taiwan Strait, and
the Korean Peninsula. Keep the US stations as a separate calibration pack
because the radar, NWS, FAA, and AirNow feeds are US-only.

Zones are not all deep-monitored. Every enabled candidate is scored daily from
shared global watch data. Only zones with rising tension earn a budget slot for
deeper monitoring. Upgrading adds sources and attention. It does not poll
faster than the 1,800-second guard floor.

The plan keeps the current rules:

- Every outbound request goes through
  `HttpClient.fetch_with_guard(provider, url, params, ttl_s)`.
- REST cadence stays at 1,800 seconds or more. Bulk/delta stays daily.
- Missing provider policy fails closed.
- $0 public data only. No paid key, raw waveform, or restricted feed.
- Live and demo data stay separate. No synthetic row fills a live gap.
- Tests use an isolated SQLite database and no network calls.
- A lead is not proof. No single feed proves intent or attribution.

## 1. Core model

Add `backend/regions.py` as the single source for region packs. Keep
`config.PIR` as a temporary alias for the Hormuz pack so current callers and
tests keep working during the migration.

Each pack has one stable shape:

| Field | Purpose |
|---|---|
| `id`, `name`, `kind` | Stable ID, display name, and type: `hot_zone`, `calibration`, or `global_watch`. |
| `enabled`, `priority` | Controls rollout and display order. |
| `question` | The pack's intelligence question. |
| `aoi_name`, `bbox`, `polygon`, `center` | Static reference geometry. The polygon is a closed `[lat, lon]` ring. It is never telemetry. |
| `lookback_hours`, `window_hours`, `radius_km` | Defaults: 24 h, 6 h, 50 km. |
| `places` | Small gazetteer used only for labels. |
| `seismic_weight`, `weak_categories` | Per-pack scoring override. Seismic is weak by default in every hot zone. |
| `category_weights` | Defaults from `SCORE_WEIGHTS`; no silent changes. |
| `gdelt_terms`, `ioda_countries` | Query terms and country codes for shared global watch calls. |
| `monitored_points` | Points used for Open-Meteo air, lightning, pressure, and satellite passes. |
| `feed_bindings` | Feed IDs and parameters allowed for this pack. |
| `alert_policy` | Alignment radius/time, baseline days, sigma, and suppression rules. |
| `tier_policy` | Entry and exit thresholds, minimum dwell days, quiet timer days, and whether Tier 2 needs analyst approval. |
| `local_gaps` | Missing local coverage shown in the UI and `docs/missing-data.md`. |

`global_watch` is a view over shared global feeds and enabled packs. It is
not a geographic pack and does not promote alerts outside enabled packs.

### Compatibility rule

- Add an optional `region` parameter to scoped APIs. Use `region=all` as the
  default so current responses stay the same during the migration.
- `region=hormuz` filters only the Hormuz pack. `region=us_calibration` filters
  only the four CONUS stations. `region=all` merges packs as today.
- Existing `PIR`-based code paths resolve to Hormuz.
- Keep the current demo dataset unchanged. New packs start live-only and empty
  until data exists, with honest gaps shown.

## 2. Pack shapes and initial rules

The coordinates below are initial static reference geometry. Validate and
refine them before enabling a pack. They are not observations.

| Pack ID | Area shape (initial) | Gazetteer (initial) | Feeds | Initial scoring |
|---|---|---|---|---|
| `hormuz` | Existing bbox 24-28 N, 54-59 E and existing polygon | Bandar Abbas, Qeshm, Khasab, Fujairah, Ras Al Khaimah, Jask | Current global feeds; NGA MSI when online; no NEXRAD/NWS coverage | Current rules: 50 km / 6 h, seismic weak at 8, 2 categories for multi-source; Tier 2 hot pack |
| `red_sea_bab_el_mandeb` | Bbox 11.0-31.5 N, 31.5-45.5 E; ring: `[31.3,32.3] [30.0,32.5] [27.5,34.5] [24.0,36.5] [20.0,38.5] [16.0,41.5] [12.5,43.5] [11.8,44.5] [12.5,45.5] [15.0,45.0] [18.0,42.5] [22.0,39.0] [26.0,36.0] [29.0,34.0] [31.3,32.3]` | Suez, Hurghada, Port Sudan, Jeddah, Yanbu, Djibouti, Aden, Hodeidah, Bab el-Mandeb | Global watch: FIRMS, USGS/EMSC, GDELT terms, IODA `YEM, SAU, EGY`, Open-Meteo air/lightning/pressure, adsb.fi box; NGA MSI when online | 50 km / 6 h; seismic weak at 8; same category weights; starts Tier 0; Tier 2 needs 14-day baseline and analyst approval |
| `black_sea` | Bbox 40.5-47.2 N, 27.0-42.0 E; ring: `[41.0,29.0] [41.5,31.0] [42.0,35.0] [44.0,38.5] [46.5,39.5] [47.2,37.5] [46.5,33.5] [45.5,30.5] [43.5,28.5] [41.0,29.0]` | Odesa, Mykolaiv, Sevastopol, Novorossiysk, Istanbul/Bosphorus, Constanta, Burgas | Global watch feeds; IODA `UKR, RUS, TUR`; adsb.fi box; NGA MSI when online | 50 km / 6 h; seismic weak at 12; same category weights; starts Tier 0; Tier 2 needs 14-day baseline and analyst approval |
| `taiwan_strait` | Bbox 21.0-27.5 N, 117.0-123.5 E; ring: `[27.5,120.5] [27.5,122.5] [26.0,123.5] [22.0,121.5] [21.0,120.0] [21.5,118.0] [24.0,117.0] [26.0,118.5] [27.5,120.5]` | Kaohsiung, Taichung, Keelung/Taipei, Penghu, Kinmen, Xiamen, Fuzhou | Global watch feeds; IODA `TWN, CHN`; adsb.fi box; NGA MSI when online | 50 km / 6 h; seismic weak at 8; same category weights; starts Tier 0; Tier 2 needs 14-day baseline and analyst approval |
| `korean_peninsula` | Bbox 33.0-43.0 N, 123.5-132.0 E; ring: `[43.0,129.0] [42.0,132.0] [38.0,131.5] [34.0,129.5] [33.0,126.5] [34.5,124.0] [38.0,123.5] [41.0,124.5] [43.0,129.0]` | Busan, Incheon, Nampo, Wonsan, Jeju, Seoul/Incheon approaches | Global watch feeds; IODA `PRK, KOR`; adsb.fi box; NGA MSI when online | 50 km / 6 h; seismic weak at 12; same category weights; starts Tier 0; Tier 2 needs 14-day baseline and analyst approval |
| `us_calibration` | Existing KVBX, KAKQ, KAMX, KESX stations and boxes | Current four stations | NEXRAD, NWS weather gate, NWS marine proxy, FAA TFR, AirNow, Open-Meteo, flights | Keep current Part 7/8/9 rules and demo seeds; always-on calibration pack, not auto-tiered |

Local feeds: no free keyless local radar or marine-warning API is known for the
four new hot zones. Stage 6 must check official public feeds and record each
gap. Do not scrape, invent an endpoint, or reuse a US-only feed outside the
United States.

Part 7/8/9 family rules stay the same unless a pack records a tested override:
2.5 sigma rolling 30-day baseline with static fallback for 14 days, 50 km /
60 min alignment, 2 independent domains and 2 sources, lightning within 50 km /
30 min, and active notice within 50 km / 60 min. Baselines must be keyed by
`region_id` so regions never mix.

## 3. Global watch and guard budget

The guard budget is per provider, not per region. Global watch must fetch each
global source once per cycle and share the result across packs. Do not repeat
the same provider call for each pack.

| Provider | Current calls / cycle | Planned calls / cycle | Policy limit | Plan |
|---|---:|---:|---:|---|
| `firms_viirs` | 1 | 1 | 10 | Keep one global 24h CSV, 6 h cache; split rows into packs locally |
| `usgs_quake` | 1 | 6 | 20 | 5 pack bbox queries plus 1 global M5+ summary |
| `emsc_quake` | 1 | 5 | 20 | 1 query per hot-zone bbox |
| `gdelt_doc` | 1 | 1 | 30 | 1 combined multi-region query; classify articles by region terms |
| `ioda` | 3 | 12 or 15 | 12 | Terms check needed for 5 extra country codes; else cap at 12 and document rotation |
| `swpc_kp` | 2 | 2 | 10 | Shared global; no change |
| `open_meteo_pressure` | 1 | 2 | 10 | AOI stations plus pack coastal points |
| `opensky` | 5 | 5 | 8 | Do not add zones; anonymous 400 credits/day cap already close |
| `adsb_fi` | 5 | 9 | 10 | Add 1 box for each of 4 new packs; leaves 1 token for a retry |
| `nexrad_level2` | 8 | 8 | 30 | US calibration only |
| `nws_api` | 7 | 7 | 20 | US calibration only; 4 weather gate + 3 marine |
| `faa_tfr` | 1 | 1 | 8 | US calibration only |
| `nga_msi` | up to 6 | up to 6 | 20 | One shared call when site returns; still HTTP 503 |
| `open_meteo_air` | 1 | 1 | 6 | One multi-location request; split only if the API length limit requires it |
| `airnow` | 1 | 1 | 6 | US calibration only |
| `open_meteo_lightning` | 1 | 1 | 6 | One multi-location request for all monitored points |
| `celestrak_gp` | 5 | 5 | 10 | 6 h cache; pass math is local for new points |

Notes:

- Retries consume tokens. A failed retry loop for `gdelt_doc` can use 6
  attempts. Keep GDELT at one shared query in this plan. Do not add per-pack
  GDELT calls without a new budget test.
- The circuit breaker is provider-wide. One failed provider pauses that
  provider for all packs. The UI must show a per-pack provider cooldown and
  keep the other sources visible.
- `ioda` has 3 current country codes. The five packs need 13 unique codes:
  `IRN, ARE, OMN, YEM, SAU, EGY, UKR, RUS, TUR, TWN, CHN, PRK, KOR`.
  Verify IODA terms first. If allowed, raise the policy to 15 requests per
  1,800 s and add a policy test. If not, keep 12 and record which secondary
  country is omitted or rotated.
- No new provider policy row is needed for the core. Any future local feed
  needs its own policy row, terms check, and test before it can poll.

## 4. Dynamic zone tension and tiers

Zones are not all deep-monitored. Every enabled candidate is scored daily from
shared global watch data. Only zones with rising tension earn a budget slot for
deeper monitoring. Upgrading adds sources and attention. It does not poll
faster than the 1,800-second guard floor.

### Tiers

| Tier | Collection and analysis | Cost and use |
|---|---|---|
| 0 - Watchlist | Shared global feeds only. No zone-specific provider calls. Scored daily. Leads are shown without multi-source promotion. | Cheap. Keeps many candidate zones visible. |
| 1 - Active monitor | Zone-specific queries from the pre-approved feed list. Unconfirmed leads and daily digest. | Uses guard budget. Limit the number of active zones. |
| 2 - Hot zone | Full zone pack. Multi-source promotion, approved local feeds, priority digest, and analyst review. | Most expensive. Only a few zones hold this tier. |

`us_calibration` stays an always-on calibration pack. Tension tiers do not
downgrade it by default.

### Tension score

Score each zone from 0 to 100 with data already collected. Compare each part
with that zone's own 30-day baseline:

| Component | Max | Notes |
|---|---:|---|
| News activity (GDELT) | 20 | Volume and new region terms against the zone baseline. |
| Thermal anomalies (FIRMS) | 20 | Count and freshness inside the zone. |
| Internet outage (IODA) | 15 | Country availability drop mapped to the zone. |
| Aircraft activity (OpenSky / adsb.fi) | 10 | Unusual or military/emergency contacts near the zone. |
| Notices and marine warnings | 15 | Active, geolocated notice inside the zone. |
| Seismic activity | 10 | Weak where quakes are common. |
| Analyst judgment | 10 | Manual note or confirmed incident flag. |

The weights total **100**.

Rules:

- Normalize each part by the zone's own history, not by a global average.
- Cap every source so one feed cannot dominate.
- A high score needs at least two independent source domains.
- The score orders attention. It is not a probability.
- If coverage is too low or stale, mark `coverage_status = unknown` and hold
  the current tier. Missing data must never count as calm.
- Store one daily score row per zone per UTC day. Re-running on the same day
  updates the existing row.

### Upgrade, quiet timer, and downgrade

Use a buffer so zones do not flap. These are starting values; tune them after
60 days of live data.

| Change | Rule |
|---|---|
| 0 → 1 | Score >= 60 for 2 daily reads, or >= 80 on one read with 2 independent domains. |
| 1 → 0 | Score <= 35 for 5 consecutive daily reads. |
| 1 → 2 | Score >= 70 for 3 daily reads, a 14-day baseline exists, and analyst approves. |
| 2 → 1 | Score <= 40 for 7 consecutive daily reads after the quiet timer starts. |

Quiet timer:

- A zone stays in a tier for at least 7 days before an automatic downgrade.
- Start the quiet timer only when the score enters the lower band, coverage is
  adequate, and no active multi-source cue or analyst hold exists.
- Drop one tier at a time after the quiet period and the minimum stay are both
  met.
- If the score rises again, reset the timer and keep the current tier.
- If the score reaches >= 80 with two independent domains, or the analyst
  promotes it, move up at once without waiting for the daily count.
- If feeds fail or go stale, pause the timer and show `unknown`.
- Manual promote or demote is always allowed with a reason and actor recorded.

Example:

- Day 0: score 70. Tier 0 → Tier 1.
- Day 3: score 78 and analyst approves. Tier 1 → Tier 2.
- Days 4-10: score falls to 38. Quiet timer starts, but the 7-day minimum stay
  keeps Tier 2.
- Days 11-17: score remains <= 40. Tier 2 → Tier 1.
- Days 18-22: score remains <= 35. Tier 1 → Tier 0 watchlist.

### Budget slots and safeguards

- Each Tier 1 and Tier 2 zone occupies a budget slot. When slots are full, the
  highest score keeps the slot. A downgrade frees the slot for the next zone.
- Every zone-specific query must fit the provider budget in section 3. No tier
  may exceed `requests_per_window` or poll faster than 1,800 seconds.
- Automatic upgrades may only use feeds already approved for that zone. A new
  local feed, API, or free key still needs a human terms check and a guard
  policy row.
- Save the state, every score snapshot, and every transition with the reason
  and actor. Keep old data and the baseline after a downgrade so the zone can
  re-escalate.
- Daily scoring reads stored data and makes no new network calls. State changes
  apply on the next 30-minute cycle.
- An upgrade adds collection, which can raise the apparent score. Compare
  readings against the same-tier baseline, cap each source, and review the
  audit log before tuning thresholds.

## 5. Staged delivery

### Stage 0 - Baseline and scope lock (0.5 day)

- Keep this plan only. No runtime code change.
- Record the baseline: 126 tests, 32 provider policies (25 REST, 7 bulk/delta),
  19 live connectors, 7 Part 9 locations, 1 PIR.
- Exit: plan approved.

### Stage 1 - Region schema and geometry (implemented 2026-12-30)

- Add `backend/regions.py`: region model, validation, five hot-zone packs,
  `us_calibration`, and `global_watch`.
- Add `backend/config.py` compatibility alias:
  `PIR = region_as_legacy_pir(get_region("hormuz"))`, which keeps the existing
  `PIR-01` id.
- Keep every connector and engine unchanged.
- Add `tests/test_regions.py`:
  - unique IDs and enabled flags;
  - closed polygon rings and valid `[lat, lon]` ranges;
  - bbox contains the polygon and the center;
  - `cost_usd == 0`; candidate packs start Tier 0;
  - tier thresholds, minimum dwell, and quiet timer fields are present;
  - validation rejects a missing polygon, bad bbox, or empty places list.
- Exit: old 126 tests pass; new geometry tests pass; no network; current app
  output unchanged.

### Stage 2 - Data scoping and storage migration (2-3 days)

- Add `region_id` to `events`, `alerts`, `ingest_runs`,
  `proxy_observations`, `radar_observations`, `context_observations`, and
  `context_alerts`. Default old rows to `hormuz`.
- Use an idempotent migration in `backend/db.py` and add indexes for
  `(dataset, region_id, ...)`.
- Add `zone_state`, `zone_score_history`, and `zone_transitions` tables for the
  tier engine. `zone_state` holds the current tier, score, coverage, quiet
  timer, and analyst hold. `zone_score_history` holds one row per zone per day.
  `zone_transitions` is the append-only audit log.
- Make `normalize.in_bbox` and `nearest_place` accept a region, with the
  current behavior as the default.
- Make `scoring.build_alerts_from_events`, `part7_engine`, `part8_engine`, and
  `part9_engine` filter by region and key baselines by region. US-only rules
  return an explicit "US calibration only" gap for non-US packs.
- Keep `region=all` as the default API behavior.
- Add tests:
  - migration keeps old rows and default values;
  - an event in one pack cannot attach to another pack's alert or baseline;
  - Hormuz score and alert titles are unchanged;
  - invalid `region` returns HTTP 422;
  - demo rows never mix with live rows.
- Exit: one-region behavior is identical; migration passes on a copy of the
  current database; all tests pass.

### Stage 3 - Global watch layer and guard budget (2-4 days)

- Add `backend/global_watch.py` to fetch each global source once per cycle and
  distribute rows to packs.
- Split fetch and normalize where needed in `firms.py`, `usgs.py`, `emsc.py`,
  `gdelt.py`, `ioda.py`, `open_meteo_air.py`, `lightning.py`, and `baro.py`.
  Keep current functions as wrappers so old tests still pass.
- Add one shared GDELT query with region terms and deterministic keyword tags.
  Unmatched articles go to `global_watch`; no automatic promotion.
- Add one global USGS M5+ summary plus per-pack bbox queries.
- Add `tests/test_global_watch.py` and
  `tests/test_region_guard_budget.py`:
  - a fake full cycle with all packs stays within every
    `requests_per_window`;
  - FIRMS, CelesTrak, and GDELT are counted once, not once per pack;
  - connector files contain no raw HTTP calls; extend the existing guard file
    list in `test_part6.py`;
  - bucket exhaustion and an open circuit refuse safely before network;
  - a provider failure does not stop other providers;
  - GDELT combined query fallback uses cache when rate-limited.
- Exit: all-pack fake cycle passes the budget test; Hormuz live output keeps
  the same counts and rows, with `region_id` added.

### Stage 4 - Dynamic zone score and tier engine (2-4 days)

- Add `backend/zone_engine.py`: daily tension score, coverage check, quiet
  timer, tier state machine, manual overrides, and budget slot allocation.
- Use the `zone_state`, `zone_score_history`, and `zone_transitions` tables
  from Stage 2.
- Read from stored events and observations only. Do not add provider calls in
  this stage.
- Add `tests/test_zone_tiers.py`:
  - score components normalize and cap per source; a high score needs 2 domains;
  - missing or stale coverage gives `unknown` and holds the tier;
  - 0→1, 1→2, 2→1, and 1→0 threshold and persistence rules;
  - 7-day minimum stay, one-tier downgrade, timer reset on score rise, and
    analyst hold;
  - manual promote/demote records the reason and actor;
  - one daily score row per zone per UTC day; same-day rerun updates it;
  - budget slots keep the highest scores within the tier cap.
- Exit: deterministic 30-day test data produces the expected transitions; no
  network; existing tests pass.

### Stage 5 - Hormuz deep pack and US calibration split (1-2 days)

- Move Hormuz constants from `config.py`, connector filters, and
  `part7/8/9_config.py` into the `hormuz` pack.
- Move KVBX, KAKQ, KAMX, KESX, NEXRAD, NWS weather gate, NWS marine proxy,
  FAA TFR, and AirNow bindings into `us_calibration`.
- Part 9 monitored locations become 3 Hormuz points plus 4 US points.
- Initialize `hormuz` at Tier 2 hot zone and `us_calibration` as an always-on
  calibration pack that is not auto-tiered.
- `region=all` still shows the current combined view. `region=hormuz` shows
  only Hormuz. `region=us_calibration` shows only the US stations.
- Update docs and tests that assert location and source counts.
- Exit: default `region=all` live output matches the baseline; filtered views
  isolate correctly; existing tests pass with only region-field updates.

### Stage 6 - Wave 1: Red Sea / Bab el-Mandeb and Black Sea (2-4 days each)

- Add both packs with their shapes, places, global watch bindings, GDELT
  terms, IODA country codes, Open-Meteo points, adsb.fi boxes, and initial
  scoring overrides.
- Both start at Tier 0 watchlist. They collect shared global leads only until
  the tier rules move them up.
- Tier 2 promotion needs a 14-day baseline and analyst approval. No US-only
  feed is bound to these packs.
- Add tests for geometry, region-tagged rows, budget counts (adsb.fi 7/10,
  IODA 9/12), Tier 0 start, and promotion hold.
- Record missing local feeds in `docs/missing-data.md`.
- Exit: both packs run in a fake cycle without exceeding any provider limit;
  docs show honest gaps.

### Stage 7 - Wave 2: Taiwan Strait and Korean Peninsula (2-4 days each)

- Enable only after wave 1 passes guard budget and noise review.
- adsb.fi adds the last 2 boxes (total 9/10).
- Resolve the IODA 13-code issue first: raise to 15 only after a terms check,
  or keep 12 and document the omitted or rotated country.
- Enable one pack at a time. Start both at Tier 0. Add the same geometry,
  isolation, budget, and tier-rule tests.
- Exit: full five-pack fake cycle passes guard budget; live run stays under
  5 minutes or documents the new run time; no provider over its cap.

### Stage 8 - Region API, UI, docs, and zone board (2-3 days, can overlap Stage 6)

- Add `GET /api/zones?mode=...` with each zone's tier, score parts, coverage,
  quiet timer, last change, budget slot, and transition history.
- Add `POST /api/zones/{zone_id}/tier` for a manual promote or demote with a
  reason and actor. The endpoint records the audit row and enforces the guard
  budget cap.
- Add `GET /api/regions` with pack IDs, names, kinds, shapes, enabled flags,
  scoring notes, and gaps.
- Add `region` to scoped endpoints: overview, events, brief, Part 7, Part 8,
  and Part 9. Keep `all` as the default.
- Add a zone board, map fit-bounds, watchlist tier label, global watch view,
  and per-pack gap notes to the console. Keep the current view as the default.
- Add API tests for default `all`, each pack, invalid region, zone score and
  tier responses, and manual override audit. Run `node --check frontend/app.js`.
  Do not claim the UI is visually checked until a browser review is done.
- Write `docs/regions.md` after the build and update `README.md`,
  `docs/architecture.md`, `docs/data-sources.md`, `docs/missing-data.md`, and
  Parts 6-9 docs with pack counts and limits.

### Stage 9 - Later, separate plan (not this build)

- User-defined watchlists and personal regions.
- Email or chat alert delivery.
- Feedback that changes source weights or thresholds.
- Free-key sources that need accounts or terms review.
- Local-language news handling and translation.

## 6. Test and check gate per stage

Run only the checks the stage needs, then run the full suite before release:

- Stage 1: `tests/test_regions.py` plus existing suite.
- Stage 2: migration test on a copy of the current database, scoring golden
  test, Part 9 isolation test, API default test.
- Stage 3: guard budget test with fake HTTP, connector raw-HTTP scan, Part 6
  policy validation.
- Stage 4: deterministic zone score and tier tests, coverage hold, quiet
  timer, manual override audit, and budget slot cap.
- Stages 5-7: existing Part 1/7/8/9 tests, region isolation tests, and one
  optional live cycle only after the fake cycle passes.
- Stage 8: API tests, zone board payload tests, and
  `node --check frontend/app.js`.

Every new connector or refactored connector must keep the existing check that
connectors use only the shared guard. Every new provider needs a valid policy
or it cannot poll. No stage may add a paid key or a network call to tests.

## 7. Risks and open decisions

- **GDELT rate limit:** the shared IP already returns HTTP 429. A combined
  query saves quota but may reduce local recall. Measure before adding per-pack
  queries.
- **IODA quota:** 13 country codes do not fit the current 12-request policy.
  Decide after a terms check: raise to 15 or cap at 12 with documented
  rotation.
- **Flight budget:** OpenSky has no room for four more zones. adsb.fi reaches
  9 of 10 tokens with four new boxes, leaving little retry headroom.
- **Score feedback loop:** an upgrade adds collection and can raise the score.
  Compare against the same-tier baseline, cap each source, and review the
  audit log before tuning thresholds.
- **Missing data:** stale or failed feeds must pause the quiet timer and show
  `unknown`. Never downgrade on missing data alone.
- **Threshold tuning:** the score and tier thresholds are starting values.
  Review them after 60 days of live data. Analysts can always override.
- **Slot churn:** the minimum stay and quiet timer limit flapping. The highest
  score keeps a slot when the tier cap is full.
- **No local sensors:** the four new hot zones rely on global feeds. Do not
  present them as local radar, local media, or local maritime-warning
  coverage.
- **Seismic weight:** the initial weak weights (8 or 12) are conservative and
  need review after live baselines exist.
- **Geometry review:** all new polygons are approximate static guides and need
  analyst review before enabling.
- **Language and local media:** GDELT queries in English may miss local
  reporting. Record this as a gap until a tested local query set exists.
- **Noise:** five packs multiply rows and alerts. Keep new packs at Tier 0 or 1
  until each pack has a 14-day baseline and a false-positive review.
- **Storage and run time:** SQLite grows with more per-region observations
  and zone history. Keep the current prune rules, add region-aware prune tests,
  and measure the full cycle before enabling wave 2.

## 8. Next implementation step

Stage 1 is done: `backend/regions.py` holds the five hot-zone packs plus
`us_calibration` and `global_watch`, tier policy fields, and validation.
`backend/config.py` keeps the legacy `PIR-01` alias.

Build Stage 2 next: region-scoped storage and scoring, with no connector or UI
changes yet.
