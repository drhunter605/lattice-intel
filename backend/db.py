"""SQLite persistence for normalized events, alerts, and ingest runs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from .config import DB_PATH, SOURCE_BY_ID, source_name
from .models import (
    ClaimRecord,
    EntityRecord,
    LinkRecord,
    NormalizedEvent,
    SnapshotRecord,
    VerticalItemRecord,
)
from .normalize import freshness_seconds, from_iso, to_iso, utcnow


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for name, ddl in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def init_db() -> None:
    with closing(_connect()) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS events (
                id TEXT PRIMARY KEY,
                dataset TEXT NOT NULL,
                source TEXT NOT NULL,
                source_name TEXT NOT NULL,
                external_id TEXT NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                lat REAL,
                lon REAL,
                observed_at TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                freshness_seconds INTEGER NOT NULL DEFAULT 0,
                confidence_tier TEXT NOT NULL DEFAULT 'unconfirmed',
                url TEXT NOT NULL DEFAULT '',
                location_name TEXT NOT NULL DEFAULT '',
                location_precision TEXT NOT NULL DEFAULT 'unknown',
                raw_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE INDEX IF NOT EXISTS idx_events_dataset_time
                ON events (dataset, observed_at DESC);
            CREATE INDEX IF NOT EXISTS idx_events_dataset_category
                ON events (dataset, category);

            CREATE TABLE IF NOT EXISTS alerts (
                id TEXT PRIMARY KEY,
                dataset TEXT NOT NULL,
                tier TEXT NOT NULL,
                score INTEGER NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                lat REAL,
                lon REAL,
                location_name TEXT NOT NULL DEFAULT '',
                primary_category TEXT NOT NULL DEFAULT 'other',
                categories_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                event_ids_json TEXT NOT NULL DEFAULT '[]',
                rationale_json TEXT NOT NULL DEFAULT '[]',
                score_breakdown_json TEXT NOT NULL DEFAULT '{}',
                contributors_json TEXT NOT NULL DEFAULT '[]',
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                created_at TEXT NOT NULL,
                radius_km REAL NOT NULL DEFAULT 50,
                window_hours REAL NOT NULL DEFAULT 6,
                region_id TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_dataset
                ON alerts (dataset, tier, score DESC);

            CREATE TABLE IF NOT EXISTS dynamic_regions (
                dataset TEXT NOT NULL,
                region_id TEXT NOT NULL,
                score INTEGER NOT NULL DEFAULT 0,
                name TEXT NOT NULL,
                aoi_name TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'dynamic',
                center_lat REAL NOT NULL,
                center_lon REAL NOT NULL,
                bbox_json TEXT NOT NULL DEFAULT '{}',
                polygon_json TEXT NOT NULL DEFAULT '[]',
                places_json TEXT NOT NULL DEFAULT '[]',
                question TEXT NOT NULL DEFAULT '',
                intent TEXT NOT NULL DEFAULT '',
                local_gaps_json TEXT NOT NULL DEFAULT '[]',
                categories_json TEXT NOT NULL DEFAULT '[]',
                sources_json TEXT NOT NULL DEFAULT '[]',
                event_ids_json TEXT NOT NULL DEFAULT '[]',
                metrics_json TEXT NOT NULL DEFAULT '{}',
                exposure_json TEXT NOT NULL DEFAULT '{}',
                rationale_json TEXT NOT NULL DEFAULT '[]',
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                PRIMARY KEY (dataset, region_id)
            );
            CREATE INDEX IF NOT EXISTS idx_dynamic_regions_dataset
                ON dynamic_regions (dataset, score DESC);

            CREATE TABLE IF NOT EXISTS watchlist (
                dataset TEXT NOT NULL,
                list_id TEXT NOT NULL,
                entry_id TEXT NOT NULL,
                name TEXT NOT NULL,
                entity_type TEXT NOT NULL DEFAULT '',
                program TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                observed_at TEXT NOT NULL,
                PRIMARY KEY (dataset, entry_id)
            );
            CREATE INDEX IF NOT EXISTS idx_watchlist_dataset
                ON watchlist (dataset, list_id, name);

            CREATE TABLE IF NOT EXISTS ingest_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset TEXT NOT NULL,
                source TEXT NOT NULL,
                started_at TEXT NOT NULL,
                finished_at TEXT NOT NULL,
                status TEXT NOT NULL,
                fetched INTEGER NOT NULL DEFAULT 0,
                stored INTEGER NOT NULL DEFAULT 0,
                duration_ms INTEGER NOT NULL DEFAULT 0,
                message TEXT NOT NULL DEFAULT '',
                fetched_at TEXT,
                raw_observed_at TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_runs_dataset
                ON ingest_runs (dataset, id DESC);

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS alert_feedback (
                dataset TEXT NOT NULL,
                alert_id TEXT NOT NULL,
                verdict TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (dataset, alert_id)
            );
            CREATE INDEX IF NOT EXISTS idx_alert_feedback_dataset
                ON alert_feedback (dataset, updated_at DESC);

            CREATE TABLE IF NOT EXISTS entities (
                dataset TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                entity_type TEXT NOT NULL,
                name TEXT NOT NULL,
                identifiers_json TEXT NOT NULL DEFAULT '{}',
                source_list_json TEXT NOT NULL DEFAULT '[]',
                observed_at TEXT NOT NULL,
                lat REAL,
                lon REAL,
                summary TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (dataset, entity_id)
            );
            CREATE TABLE IF NOT EXISTS links (
                dataset TEXT NOT NULL,
                src_id TEXT NOT NULL,
                dst_id TEXT NOT NULL,
                relation TEXT NOT NULL,
                valid_from TEXT,
                valid_to TEXT,
                url TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (dataset, src_id, dst_id, relation)
            );
            CREATE TABLE IF NOT EXISTS snapshots (
                dataset TEXT NOT NULL,
                snapshot_hash TEXT NOT NULL,
                url TEXT NOT NULL,
                captured_at TEXT NOT NULL,
                http_status INTEGER,
                content_type TEXT NOT NULL DEFAULT 'application/octet-stream',
                bytes INTEGER NOT NULL DEFAULT 0,
                title TEXT NOT NULL DEFAULT '',
                official_status TEXT NOT NULL DEFAULT 'Unassessed',
                forgeability TEXT NOT NULL DEFAULT 'Not assessed',
                content BLOB NOT NULL,
                PRIMARY KEY (dataset, snapshot_hash)
            );
            CREATE TABLE IF NOT EXISTS claims (
                dataset TEXT NOT NULL,
                claim_id TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                statement TEXT NOT NULL,
                admiralty_source TEXT NOT NULL,
                admiralty_cred INTEGER NOT NULL,
                independent_group_id TEXT NOT NULL,
                snapshot_hash TEXT NOT NULL DEFAULT '',
                ach_scores_json TEXT NOT NULL DEFAULT '{}',
                tags_json TEXT NOT NULL DEFAULT '[]',
                observed_at TEXT NOT NULL,
                source_label TEXT NOT NULL DEFAULT '',
                url TEXT NOT NULL DEFAULT '',
                src_descriptor TEXT NOT NULL DEFAULT '',
                summary_statement TEXT NOT NULL DEFAULT '',
                permanent_url_or_store TEXT NOT NULL DEFAULT '',
                retained_until TEXT,
                archive_hash TEXT NOT NULL DEFAULT '',
                bias_note TEXT NOT NULL DEFAULT '',
                ai_model_limits_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (dataset, claim_id)
            );
            CREATE TABLE IF NOT EXISTS ach_cases (
                dataset TEXT NOT NULL,
                case_id TEXT NOT NULL,
                title TEXT NOT NULL,
                question TEXT NOT NULL DEFAULT '',
                hypotheses_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                PRIMARY KEY (dataset, case_id)
            );
            CREATE TABLE IF NOT EXISTS environment_state (
                dataset TEXT NOT NULL,
                kind TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                value_json TEXT NOT NULL DEFAULT '{}',
                source TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL DEFAULT '',
                fetched_at TEXT,
                PRIMARY KEY (dataset, kind)
            );
            CREATE TABLE IF NOT EXISTS er_profiles (
                dataset TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                entity_id TEXT,
                name TEXT NOT NULL,
                name_translit TEXT NOT NULL DEFAULT '',
                identifiers_json TEXT NOT NULL DEFAULT '{}',
                dba TEXT NOT NULL DEFAULT '',
                hop_count INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL DEFAULT '',
                observed_at TEXT NOT NULL,
                PRIMARY KEY (dataset, profile_id)
            );
            CREATE TABLE IF NOT EXISTS er_matches (
                dataset TEXT NOT NULL,
                match_id TEXT NOT NULL,
                profile_a TEXT NOT NULL,
                profile_b TEXT NOT NULL,
                entity_a TEXT,
                entity_b TEXT,
                match_prob REAL NOT NULL,
                match_weight REAL NOT NULL DEFAULT 0,
                model_version TEXT NOT NULL DEFAULT '',
                fields_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                PRIMARY KEY (dataset, match_id)
            );
            CREATE TABLE IF NOT EXISTS er_clusters (
                dataset TEXT NOT NULL,
                cluster_id TEXT NOT NULL,
                profile_id TEXT NOT NULL,
                entity_id TEXT,
                match_prob REAL NOT NULL DEFAULT 0,
                hop_flag INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                PRIMARY KEY (dataset, cluster_id, profile_id)
            );
            CREATE TABLE IF NOT EXISTS vertical_items (
                dataset TEXT NOT NULL,
                source TEXT NOT NULL,
                external_id TEXT NOT NULL,
                item_type TEXT NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                published_at TEXT,
                observed_at TEXT NOT NULL,
                url TEXT NOT NULL DEFAULT '',
                body_json TEXT NOT NULL DEFAULT '{}',
                fetched_at TEXT NOT NULL,
                schema_version TEXT NOT NULL DEFAULT 'v1',
                PRIMARY KEY (dataset, source, external_id)
            );
            CREATE TABLE IF NOT EXISTS entity_timeline (
                dataset TEXT NOT NULL,
                entry_id TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                source TEXT NOT NULL,
                event_date TEXT NOT NULL,
                title TEXT NOT NULL,
                url TEXT NOT NULL DEFAULT '',
                detail_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (dataset, entry_id)
            );
            CREATE TABLE IF NOT EXISTS ais_track_points (
                dataset TEXT NOT NULL,
                track_id TEXT NOT NULL,
                vessel_id TEXT NOT NULL,
                point_seq INTEGER NOT NULL,
                observed_at TEXT NOT NULL,
                lat REAL NOT NULL,
                lon REAL NOT NULL,
                speed_kn REAL,
                source TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                PRIMARY KEY (dataset, track_id, point_seq)
            );
            CREATE TABLE IF NOT EXISTS ais_anomalies (
                dataset TEXT NOT NULL,
                anomaly_id TEXT NOT NULL,
                track_id TEXT NOT NULL,
                vessel_id TEXT NOT NULL,
                kind TEXT NOT NULL,
                category TEXT NOT NULL,
                from_time TEXT,
                to_time TEXT,
                distance_km REAL,
                implied_speed_kn REAL,
                detail TEXT NOT NULL DEFAULT '',
                detected_at TEXT NOT NULL,
                PRIMARY KEY (dataset, anomaly_id)
            );
            CREATE TABLE IF NOT EXISTS analyst_queue (
                dataset TEXT NOT NULL,
                item_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                title TEXT NOT NULL,
                question TEXT NOT NULL DEFAULT '',
                related_claims_json TEXT NOT NULL DEFAULT '[]',
                evidence_json TEXT NOT NULL DEFAULT '[]',
                status TEXT NOT NULL DEFAULT 'open',
                feedback TEXT,
                feedback_note TEXT NOT NULL DEFAULT '',
                answered_at TEXT,
                pir_id TEXT NOT NULL DEFAULT 'PIR-01',
                PRIMARY KEY (dataset, item_id)
            );
            CREATE TABLE IF NOT EXISTS ops_quarantine (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                dataset TEXT NOT NULL,
                source TEXT NOT NULL,
                kind TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                raw_timestamp TEXT,
                fetched_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'quarantined'
            );
            CREATE TABLE IF NOT EXISTS http_cache (
                cache_key TEXT PRIMARY KEY,
                source TEXT NOT NULL DEFAULT '',
                status_code INTEGER,
                content_type TEXT NOT NULL DEFAULT 'application/json',
                body BLOB NOT NULL,
                fetched_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                sensitive INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS api_usage_log (
                provider TEXT NOT NULL,
                window_start TEXT NOT NULL,
                req_count INTEGER NOT NULL DEFAULT 0,
                last_429_at TEXT,
                circuit_open_until TEXT,
                PRIMARY KEY (provider, window_start)
            );
            CREATE TABLE IF NOT EXISTS ingest_health (
                provider TEXT PRIMARY KEY,
                status TEXT NOT NULL DEFAULT 'unknown',
                last_status_code INTEGER,
                last_error TEXT NOT NULL DEFAULT '',
                last_attempt_at TEXT,
                last_network_at TEXT,
                last_success_at TEXT,
                last_429_at TEXT,
                circuit_open_until TEXT,
                consecutive_failures INTEGER NOT NULL DEFAULT 0,
                retries INTEGER NOT NULL DEFAULT 0,
                cache_hit INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS http_guard_cache (
                provider TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                params_hash TEXT NOT NULL,
                status_code INTEGER,
                content_type TEXT NOT NULL DEFAULT '',
                etag TEXT NOT NULL DEFAULT '',
                last_modified TEXT NOT NULL DEFAULT '',
                body BLOB NOT NULL,
                fetched_at TEXT NOT NULL,
                checked_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                PRIMARY KEY (provider, endpoint, params_hash)
            );
            CREATE TABLE IF NOT EXISTS http_guard_state (
                provider TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                params_hash TEXT NOT NULL,
                last_attempt_at TEXT,
                last_status_code INTEGER,
                last_error TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (provider, endpoint, params_hash)
            );
            CREATE TABLE IF NOT EXISTS proxy_observations (
                dataset TEXT NOT NULL,
                observation_id TEXT NOT NULL,
                module TEXT NOT NULL,
                domain TEXT NOT NULL,
                source TEXT NOT NULL,
                metric TEXT NOT NULL,
                value REAL NOT NULL,
                unit TEXT NOT NULL DEFAULT '',
                lat REAL,
                lon REAL,
                observed_at TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'sensor',
                is_anomaly INTEGER NOT NULL DEFAULT 0,
                anomaly_direction TEXT NOT NULL DEFAULT '',
                z_score REAL,
                baseline_mean REAL,
                baseline_std REAL,
                baseline_days REAL NOT NULL DEFAULT 0,
                baseline_mode TEXT NOT NULL DEFAULT 'static',
                static_threshold TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, observation_id)
            );
            CREATE INDEX IF NOT EXISTS idx_proxy_obs_dataset_time
                ON proxy_observations (dataset, observed_at DESC);
            CREATE INDEX IF NOT EXISTS idx_proxy_obs_metric
                ON proxy_observations (dataset, metric, observed_at DESC);
            CREATE TABLE IF NOT EXISTS proxy_alerts (
                dataset TEXT NOT NULL,
                alert_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                lat REAL,
                lon REAL,
                proxy_sources_json TEXT NOT NULL DEFAULT '[]',
                domains_json TEXT NOT NULL DEFAULT '[]',
                confidence_score INTEGER NOT NULL DEFAULT 0,
                disconfirmation_check_json TEXT NOT NULL DEFAULT '{}',
                summary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'suppressed',
                anchor_observation_id TEXT NOT NULL DEFAULT '',
                z_score REAL,
                created_at TEXT NOT NULL,
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, alert_id)
            );
            CREATE INDEX IF NOT EXISTS idx_proxy_alerts_dataset
                ON proxy_alerts (dataset, status, confidence_score DESC);
            CREATE TABLE IF NOT EXISTS radar_observations (
                dataset TEXT NOT NULL,
                observation_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'radar',
                station_id TEXT NOT NULL,
                station_name TEXT NOT NULL DEFAULT '',
                lat REAL,
                lon REAL,
                station_lat REAL,
                station_lon REAL,
                observed_at TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                cc_value REAL,
                reflectivity_dbz REAL,
                flagged_gates INTEGER NOT NULL DEFAULT 0,
                weather_status TEXT NOT NULL DEFAULT '',
                weather_events_json TEXT NOT NULL DEFAULT '[]',
                raw_json TEXT NOT NULL DEFAULT '{}',
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, observation_id)
            );
            CREATE INDEX IF NOT EXISTS idx_radar_obs_dataset_time
                ON radar_observations (dataset, observed_at DESC);
            CREATE INDEX IF NOT EXISTS idx_radar_obs_station
                ON radar_observations (dataset, station_id, observed_at DESC);
            CREATE TABLE IF NOT EXISTS radar_alerts (
                dataset TEXT NOT NULL,
                alert_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                station_id TEXT NOT NULL,
                lat REAL,
                lon REAL,
                cc_value REAL,
                reflectivity_dbz REAL,
                corroborated_sources_json TEXT NOT NULL DEFAULT '[]',
                domains_json TEXT NOT NULL DEFAULT '[]',
                confidence_score INTEGER NOT NULL DEFAULT 0,
                disconfirmation_check_json TEXT NOT NULL DEFAULT '{}',
                summary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'suppressed',
                anchor_observation_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, alert_id)
            );
            CREATE INDEX IF NOT EXISTS idx_radar_alerts_dataset
                ON radar_alerts (dataset, status, confidence_score DESC);
            CREATE TABLE IF NOT EXISTS context_observations (
                dataset TEXT NOT NULL,
                observation_id TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'context',
                source TEXT NOT NULL DEFAULT '',
                domain TEXT NOT NULL DEFAULT '',
                metric TEXT NOT NULL DEFAULT '',
                value REAL,
                unit TEXT NOT NULL DEFAULT '',
                lat REAL,
                lon REAL,
                location_id TEXT NOT NULL DEFAULT '',
                location_name TEXT NOT NULL DEFAULT '',
                observed_at TEXT NOT NULL,
                ingested_at TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                summary TEXT NOT NULL DEFAULT '',
                raw_json TEXT NOT NULL DEFAULT '{}',
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, observation_id)
            );
            CREATE INDEX IF NOT EXISTS idx_context_obs_dataset_time
                ON context_observations (dataset, observed_at DESC);
            CREATE INDEX IF NOT EXISTS idx_context_obs_domain
                ON context_observations (dataset, domain, observed_at DESC);
            CREATE TABLE IF NOT EXISTS context_alerts (
                dataset TEXT NOT NULL,
                alert_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                lat REAL,
                lon REAL,
                trigger_sources_json TEXT NOT NULL DEFAULT '[]',
                domains_json TEXT NOT NULL DEFAULT '[]',
                suppressed_by_json TEXT NOT NULL DEFAULT '[]',
                coverage_status TEXT NOT NULL DEFAULT 'unknown',
                confidence_score INTEGER NOT NULL DEFAULT 0,
                notice_status TEXT NOT NULL DEFAULT 'unannounced',
                disconfirmation_check_json TEXT NOT NULL DEFAULT '{}',
                summary TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'suppressed',
                anchor_observation_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                synthetic INTEGER NOT NULL DEFAULT 0,
                PRIMARY KEY (dataset, alert_id)
            );
            CREATE INDEX IF NOT EXISTS idx_context_alerts_dataset
                ON context_alerts (dataset, status, confidence_score DESC);
            """
        )
        _ensure_columns(
            conn,
            "claims",
            {
                "src_descriptor": "TEXT NOT NULL DEFAULT ''",
                "summary_statement": "TEXT NOT NULL DEFAULT ''",
                "permanent_url_or_store": "TEXT NOT NULL DEFAULT ''",
                "retained_until": "TEXT",
                "archive_hash": "TEXT NOT NULL DEFAULT ''",
                "bias_note": "TEXT NOT NULL DEFAULT ''",
                "ai_model_limits_json": "TEXT NOT NULL DEFAULT '{}'",
            },
        )
        _ensure_columns(
            conn,
            "alerts",
            {
                "region_id": "TEXT NOT NULL DEFAULT ''",
                "contributors_json": "TEXT NOT NULL DEFAULT '[]'",
            },
        )
        _ensure_columns(
            conn,
            "events",
            {"scope": "TEXT NOT NULL DEFAULT 'local'"},
        )
        _ensure_columns(
            conn,
            "dynamic_regions",
            {"exposure_json": "TEXT NOT NULL DEFAULT '{}'"},
        )
        _ensure_columns(
            conn,
            "ingest_runs",
            {"fetched_at": "TEXT", "raw_observed_at": "TEXT"},
        )
        _ensure_columns(conn, "environment_state", {"fetched_at": "TEXT"})
        conn.commit()


def make_event_id(dataset: str, source: str, external_id: str) -> str:
    digest = hashlib.sha1(f"{dataset}|{source}|{external_id}".encode()).hexdigest()[:20]
    return f"evt_{digest}"


def _event_from_row(row: sqlite3.Row, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    observed_at = row["observed_at"]
    freshness = freshness_seconds(from_iso(observed_at), now)
    source = row["source"]
    catalog = SOURCE_BY_ID.get(source, {})
    return {
        "id": row["id"],
        "dataset": row["dataset"],
        "source": source,
        "source_name": row["source_name"],
        "external_id": row["external_id"],
        "category": row["category"],
        "category_label": _category_label(row["category"]),
        "title": row["title"],
        "summary": row["summary"],
        "lat": row["lat"],
        "lon": row["lon"],
        "observed_at": observed_at,
        "ingested_at": row["ingested_at"],
        "freshness_seconds": freshness,
        "confidence_tier": row["confidence_tier"],
        "url": row["url"],
        "location_name": row["location_name"],
        "location_precision": row["location_precision"],
        "scope": row["scope"] if "scope" in row.keys() else "local",
        "raw": json.loads(row["raw_json"] or "{}"),
        "source_url": catalog.get("url", ""),
    }


def _category_label(category: str) -> str:
    from .config import CATEGORY_META

    return CATEGORY_META.get(category, CATEGORY_META["other"])["label"]


def upsert_events(
    dataset: str,
    events: Iterable[NormalizedEvent],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    count = 0
    with closing(_connect()) as conn:
        for event in events:
            name = source_name(event.source)
            freshness = freshness_seconds(event.observed_at, now)
            event_id = make_event_id(dataset, event.source, event.external_id)
            conn.execute(
                """
                INSERT INTO events (
                    id, dataset, source, source_name, external_id, category,
                    title, summary, lat, lon, observed_at, ingested_at,
                    freshness_seconds, confidence_tier, url, location_name,
                    location_precision, raw_json, scope
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    source_name = excluded.source_name,
                    category = excluded.category,
                    title = excluded.title,
                    summary = excluded.summary,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    observed_at = excluded.observed_at,
                    ingested_at = excluded.ingested_at,
                    freshness_seconds = excluded.freshness_seconds,
                    confidence_tier = excluded.confidence_tier,
                    url = excluded.url,
                    location_name = excluded.location_name,
                    location_precision = excluded.location_precision,
                    raw_json = excluded.raw_json,
                    scope = excluded.scope
                """,
                (
                    event_id,
                    dataset,
                    event.source,
                    name,
                    event.external_id,
                    event.category,
                    event.title,
                    event.summary,
                    event.lat,
                    event.lon,
                    to_iso(event.observed_at),
                    to_iso(now),
                    freshness,
                    event.confidence_tier,
                    event.url,
                    event.location_name,
                    event.location_precision,
                    json.dumps(event.raw, ensure_ascii=False, default=str),
                    event.scope,
                ),
            )
            count += 1
        conn.commit()
    return count


def list_events(
    dataset: str,
    since_hours: float = 24,
    now: datetime | None = None,
    limit: int = 500,
    scope: str | None = None,
    sources: list[str] | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    since = to_iso(now - timedelta(hours=since_hours))
    sql = "SELECT * FROM events WHERE dataset = ? AND observed_at >= ?"
    params: list[Any] = [dataset, since]
    if scope is not None:
        sql += " AND scope = ?"
        params.append(scope)
    if sources:
        placeholders = ",".join("?" for _ in sources)
        sql += f" AND source IN ({placeholders})"
        params.extend(sources)
    sql += " ORDER BY observed_at DESC LIMIT ?"
    params.append(limit)
    with closing(_connect()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_event_from_row(row, now) for row in rows]


def get_events_by_ids(
    dataset: str,
    event_ids: list[str],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    if not event_ids:
        return []
    now = now or utcnow()
    placeholders = ",".join("?" for _ in event_ids)
    with closing(_connect()) as conn:
        rows = conn.execute(
            f"SELECT * FROM events WHERE dataset = ? AND id IN ({placeholders})",
            (dataset, *event_ids),
        ).fetchall()
    events = [_event_from_row(row, now) for row in rows]
    events.sort(key=lambda item: item["observed_at"], reverse=True)
    return events


def get_event_rows(dataset: str) -> list[sqlite3.Row]:
    with closing(_connect()) as conn:
        return conn.execute(
            "SELECT * FROM events WHERE dataset = ? ORDER BY observed_at DESC",
            (dataset,),
        ).fetchall()


def delete_dataset(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM events WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM alerts WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM dynamic_regions WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM watchlist WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM ingest_runs WHERE dataset = ?", (dataset,))
        for table in (
            "entities", "links", "snapshots", "claims", "ach_cases", "environment_state",
            "er_profiles", "er_matches", "er_clusters", "vertical_items", "entity_timeline",
            "ais_track_points", "ais_anomalies", "analyst_queue", "ops_quarantine",
            "proxy_observations", "proxy_alerts",
            "radar_observations", "radar_alerts",
            "context_observations", "context_alerts",
        ):
            conn.execute(f"DELETE FROM {table} WHERE dataset = ?", (dataset,))
        if dataset == "demo":
            conn.execute("DELETE FROM meta WHERE key = 'part7_demo_seeded_at'")
            conn.execute("DELETE FROM meta WHERE key = 'part8_demo_seeded_at'")
            conn.execute("DELETE FROM meta WHERE key = 'part9_demo_seeded_at'")
        conn.commit()


def delete_alert_rows(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM alerts WHERE dataset = ?", (dataset,))
        conn.commit()


def delete_source_events(dataset: str, source: str) -> None:
    """Clear prior snapshot rows for one latest-value source."""
    with closing(_connect()) as conn:
        conn.execute(
            "DELETE FROM events WHERE dataset = ? AND source = ?",
            (dataset, source),
        )
        conn.commit()


def insert_alerts(dataset: str, alerts: Iterable[dict[str, Any]]) -> None:
    now = utcnow()
    with closing(_connect()) as conn:
        for alert in alerts:
            conn.execute(
                """
                INSERT OR REPLACE INTO alerts (
                    id, dataset, tier, score, title, summary, lat, lon,
                    location_name, primary_category, categories_json,
                    sources_json, event_ids_json, rationale_json,
                    score_breakdown_json, contributors_json, window_start, window_end,
                    created_at, radius_km, window_hours, region_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    alert["id"],
                    dataset,
                    alert["tier"],
                    alert["score"],
                    alert["title"],
                    alert["summary"],
                    alert.get("lat"),
                    alert.get("lon"),
                    alert.get("location_name", ""),
                    alert.get("primary_category", "other"),
                    json.dumps(alert.get("categories", [])),
                    json.dumps(alert.get("sources", [])),
                    json.dumps(alert.get("event_ids", [])),
                    json.dumps(alert.get("rationale", [])),
                    json.dumps(alert.get("score_breakdown", {})),
                    json.dumps(alert.get("contributors", [])),
                    alert["window_start"],
                    alert["window_end"],
                    to_iso(now),
                    alert.get("radius_km", 50),
                    alert.get("window_hours", 6),
                    alert.get("region_id") or "",
                ),
            )
        conn.commit()


def _alert_from_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["categories"] = json.loads(data.pop("categories_json") or "[]")
    data["sources"] = json.loads(data.pop("sources_json") or "[]")
    data["event_ids"] = json.loads(data.pop("event_ids_json") or "[]")
    data["rationale"] = json.loads(data.pop("rationale_json") or "[]")
    data["score_breakdown"] = json.loads(data.pop("score_breakdown_json") or "{}")
    data["contributors"] = json.loads(data.pop("contributors_json", None) or "[]")
    return data


def _contributor_evidence(
    contributor: dict[str, Any],
    alert: dict[str, Any],
    now: datetime,
    index: int,
) -> dict[str, Any] | None:
    if not isinstance(contributor, dict):
        return None
    source = str(contributor.get("source") or "other")
    domain = str(contributor.get("domain") or "contributor")
    metric = str(contributor.get("metric") or "observation")
    unit = str(contributor.get("unit") or "")
    value = contributor.get("value")
    try:
        observed = from_iso(str(contributor.get("observed_at") or alert["window_end"]))
    except (TypeError, ValueError):
        observed = now
    lat = contributor.get("lat")
    lon = contributor.get("lon")
    try:
        lat = float(lat) if lat is not None else None
        lon = float(lon) if lon is not None else None
    except (TypeError, ValueError):
        lat = lon = None
    bits: list[str] = []
    if value is not None:
        bits.append(f"{metric} {value}{(' ' + unit) if unit else ''}".strip())
    else:
        bits.append(metric)
    if contributor.get("cc_value") is not None:
        bits.append(f"CC {contributor['cc_value']}")
    if contributor.get("flagged_gates"):
        bits.append(f"{contributor['flagged_gates']} flagged gate(s)")
    if contributor.get("distance_km") is not None:
        bits.append(f"{contributor['distance_km']} km from anchor")
    if contributor.get("time_gap_minutes") is not None:
        bits.append(f"{contributor['time_gap_minutes']} min gap")
    if contributor.get("spatial_alignment"):
        bits.append(str(contributor["spatial_alignment"]).replace("_", " "))
    if not bits:
        bits.append("contributor observation")
    title = str(contributor.get("title") or "").strip()
    if not title:
        title = f"{domain.replace('_', ' ').title()}: {bits[0]}"
    category = str(contributor.get("category") or alert.get("primary_category") or "other")
    return {
        "id": str(contributor.get("id") or f"contributor:{alert['id']}:{index}"),
        "dataset": alert.get("dataset", ""),
        "source": source,
        "source_name": source_name(source),
        "external_id": str(contributor.get("id") or ""),
        "category": category,
        "category_label": _category_label(category),
        "title": title[:300],
        "summary": (
            f"{domain.replace('_', ' ').title()} contributor from {source_name(source)}: "
            + "; ".join(bits)
            + ". Contributor observation, not confirmation."
        )[:900],
        "lat": lat,
        "lon": lon,
        "observed_at": to_iso(observed),
        "ingested_at": alert.get("created_at") or to_iso(now),
        "freshness_seconds": freshness_seconds(observed, now),
        "confidence_tier": "unconfirmed",
        "url": str(contributor.get("url") or SOURCE_BY_ID.get(source, {}).get("url", "")),
        "location_name": str(contributor.get("station_id") or alert.get("location_name") or ""),
        "location_precision": "point" if lat is not None and lon is not None else "aoi",
        "scope": "local",
        "contributor": True,
        "raw": contributor,
    }


def load_alerts(dataset: str, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM alerts WHERE dataset = ? ORDER BY score DESC, window_end DESC",
            (dataset,),
        ).fetchall()
    alerts = []
    for row in rows:
        alert = _alert_from_row(row)
        with closing(_connect()) as conn:
            event_rows = []
            if alert["event_ids"]:
                placeholders = ",".join("?" for _ in alert["event_ids"])
                event_rows = conn.execute(
                    f"SELECT * FROM events WHERE dataset = ? AND id IN ({placeholders})",
                    (dataset, *alert["event_ids"]),
                ).fetchall()
        events = [_event_from_row(event_row, now) for event_row in event_rows]
        seen_ids = {event["id"] for event in events}
        for index, contributor in enumerate(alert.get("contributors") or []):
            item = _contributor_evidence(contributor, alert, now, index)
            if item is None or item["id"] in seen_ids:
                continue
            seen_ids.add(item["id"])
            events.append(item)
        events.sort(key=lambda item: item["observed_at"], reverse=True)
        alert["events"] = events
        alert["source_names"] = [source_name(source_id) for source_id in alert["sources"]]
        alerts.append(alert)
    return alerts


def replace_dynamic_regions(
    dataset: str,
    regions: list[dict[str, Any]],
    now: datetime | None = None,
) -> None:
    """Replace the active automatic-region set for a dataset."""
    now = now or utcnow()
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM dynamic_regions WHERE dataset = ?", (dataset,))
        for region in regions:
            conn.execute(
                """
                INSERT OR REPLACE INTO dynamic_regions (
                    dataset, region_id, score, name, aoi_name, kind,
                    center_lat, center_lon, bbox_json, polygon_json, places_json,
                    question, intent, local_gaps_json, categories_json, sources_json,
                    event_ids_json, metrics_json, exposure_json, rationale_json,
                    window_start, window_end, created_at, updated_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    region["id"],
                    int(region.get("score", 0)),
                    region["name"],
                    region.get("aoi_name") or region["name"],
                    region.get("kind", "dynamic"),
                    float(region["center"]["lat"]),
                    float(region["center"]["lon"]),
                    json.dumps(region.get("bbox") or {}),
                    json.dumps(region.get("polygon") or []),
                    json.dumps(region.get("places") or []),
                    region.get("question", ""),
                    region.get("intent", ""),
                    json.dumps(region.get("local_gaps") or []),
                    json.dumps(region.get("categories") or []),
                    json.dumps(region.get("sources") or []),
                    json.dumps(region.get("event_ids") or []),
                    json.dumps(region.get("metrics") or {}),
                    json.dumps(region.get("exposure") or {}),
                    json.dumps(region.get("rationale") or []),
                    to_iso(from_iso(region["window_start"])),
                    to_iso(from_iso(region["window_end"])),
                    to_iso(now),
                    to_iso(now),
                    to_iso(from_iso(region["expires_at"])),
                ),
            )
        conn.commit()


def _dynamic_region_from_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    exposure = json.loads(data.get("exposure_json") or "{}")
    if not isinstance(exposure, dict) or not exposure:
        # Backfill rows stored before the area-exposure column existed.
        from .exposure import build_area_exposure

        exposure = build_area_exposure(data["center_lat"], data["center_lon"])
    return {
        "id": data["region_id"],
        "pir_id": None,
        "name": data["name"],
        "kind": data["kind"],
        "enabled": True,
        "priority": data["score"],
        "cost_usd": 0,
        "waveform_free": True,
        "aoi_name": data["aoi_name"],
        "bbox": json.loads(data["bbox_json"] or "{}"),
        "center": {"lat": data["center_lat"], "lon": data["center_lon"]},
        "polygon": json.loads(data["polygon_json"] or "[]"),
        "places": json.loads(data["places_json"] or "[]"),
        "question": data["question"],
        "intent": data["intent"],
        "local_gaps": json.loads(data["local_gaps_json"] or "[]"),
        "score": data["score"],
        "categories": json.loads(data["categories_json"] or "[]"),
        "sources": json.loads(data["sources_json"] or "[]"),
        "event_ids": json.loads(data["event_ids_json"] or "[]"),
        "metrics": json.loads(data["metrics_json"] or "{}"),
        "exposure": exposure,
        "rationale": json.loads(data["rationale_json"] or "[]"),
        "window_start": data["window_start"],
        "window_end": data["window_end"],
        "created_at": data["created_at"],
        "updated_at": data["updated_at"],
        "expires_at": data["expires_at"],
    }


def list_dynamic_regions(
    dataset: str,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM dynamic_regions WHERE dataset = ? ORDER BY score DESC, region_id",
            (dataset,),
        ).fetchall()
    regions: list[dict[str, Any]] = []
    for row in rows:
        region = _dynamic_region_from_row(row)
        try:
            if from_iso(region["expires_at"]) <= now:
                continue
        except (TypeError, ValueError):
            continue
        regions.append(region)
    return regions


def replace_watchlist(
    dataset: str,
    list_id: str,
    entries: list[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Replace one watchlist list for a dataset and return the stored count."""
    now = now or utcnow()
    with closing(_connect()) as conn:
        conn.execute(
            "DELETE FROM watchlist WHERE dataset = ? AND list_id = ?",
            (dataset, list_id),
        )
        count = 0
        for entry in entries:
            entry_id = str(entry.get("entry_id") or "").strip()
            name = " ".join(str(entry.get("name") or "").split())
            if not entry_id or not name:
                continue
            conn.execute(
                """
                INSERT OR REPLACE INTO watchlist (
                    dataset, list_id, entry_id, name, entity_type,
                    program, summary, url, observed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    list_id or str(entry.get("list_id") or "ofac_sdn"),
                    entry_id,
                    name[:300],
                    str(entry.get("entity_type") or ""),
                    str(entry.get("program") or ""),
                    str(entry.get("summary") or ""),
                    str(entry.get("url") or ""),
                    to_iso(now),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_watchlist(
    dataset: str,
    query: str = "",
    limit: int = 100,
    list_id: str | None = None,
) -> list[dict[str, Any]]:
    sql = "SELECT * FROM watchlist WHERE dataset = ?"
    params: list[Any] = [dataset]
    if list_id:
        sql += " AND list_id = ?"
        params.append(list_id)
    q = " ".join(str(query or "").split())
    if q:
        sql += " AND (name LIKE ? OR program LIKE ?)"
        like = f"%{q}%"
        params.extend([like, like])
    sql += " ORDER BY name LIMIT ?"
    params.append(max(1, min(int(limit or 100), 500)))
    with closing(_connect()) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(row) for row in rows]


def count_watchlist(dataset: str, list_id: str | None = None) -> int:
    sql = "SELECT COUNT(*) AS n FROM watchlist WHERE dataset = ?"
    params: list[Any] = [dataset]
    if list_id:
        sql += " AND list_id = ?"
        params.append(list_id)
    with closing(_connect()) as conn:
        row = conn.execute(sql, params).fetchone()
    return int(row["n"] if row else 0)


def prune_events(dataset: str, older_than_days: int = 7, now: datetime | None = None) -> int:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(days=older_than_days))
    with closing(_connect()) as conn:
        cur = conn.execute(
            "DELETE FROM events WHERE dataset = ? AND observed_at < ?",
            (dataset, cutoff),
        )
        conn.commit()
        return cur.rowcount


def add_ingest_run(
    dataset: str,
    source: str,
    started_at: datetime,
    finished_at: datetime,
    status: str,
    fetched: int,
    stored: int,
    message: str,
    fetched_at: datetime | None = None,
    raw_observed_at: datetime | None = None,
) -> None:
    duration_ms = max(0, int((finished_at - started_at).total_seconds() * 1000))
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO ingest_runs (
                dataset, source, started_at, finished_at, status,
                fetched, stored, duration_ms, message, fetched_at, raw_observed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dataset,
                source,
                to_iso(started_at),
                to_iso(finished_at),
                status,
                fetched,
                stored,
                duration_ms,
                message[:500],
                to_iso(fetched_at or finished_at),
                to_iso(raw_observed_at) if raw_observed_at else None,
            ),
        )
        conn.commit()


def latest_runs(dataset: str) -> list[dict[str, Any]]:
    """Return the most recent run for each source, newest first."""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM ingest_runs WHERE dataset = ? ORDER BY id DESC",
            (dataset,),
        ).fetchall()
    seen: set[str] = set()
    runs: list[dict[str, Any]] = []
    for row in rows:
        if row["source"] in seen:
            continue
        seen.add(row["source"])
        data = dict(row)
        catalog = SOURCE_BY_ID.get(row["source"], {})
        data["source_name"] = catalog.get("name", source_name(row["source"]))
        runs.append(data)
    return runs


def run_health_by_source(dataset: str) -> dict[str, dict[str, dict[str, Any]]]:
    """Return the latest successful and failed ingest run for each source."""
    with closing(_connect()) as conn:
        success_rows = conn.execute(
            """
            SELECT r.id, r.source, r.status, r.finished_at, r.message
            FROM ingest_runs r
            JOIN (
                SELECT source, MAX(id) AS max_id
                FROM ingest_runs
                WHERE dataset = ? AND status IN ('ok', 'empty')
                GROUP BY source
            ) latest ON latest.max_id = r.id
            """,
            (dataset,),
        ).fetchall()
        failure_rows = conn.execute(
            """
            SELECT r.id, r.source, r.status, r.finished_at, r.message
            FROM ingest_runs r
            JOIN (
                SELECT source, MAX(id) AS max_id
                FROM ingest_runs
                WHERE dataset = ? AND status NOT IN ('ok', 'empty')
                GROUP BY source
            ) latest ON latest.max_id = r.id
            """,
            (dataset,),
        ).fetchall()
    stats: dict[str, dict[str, dict[str, Any]]] = {}
    for row in success_rows:
        stats.setdefault(row["source"], {})["last_success"] = dict(row)
    for row in failure_rows:
        stats.setdefault(row["source"], {})["last_failure"] = dict(row)
    return stats


def set_meta(key: str, value: str) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        conn.commit()


def get_meta(key: str, default: str | None = None) -> str | None:
    with closing(_connect()) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


# ---------------------------------------------------------------------------
# Part 2: FollowTheMoney-compatible entities, links, claims, snapshots, ACH
# ---------------------------------------------------------------------------

def upsert_entities(dataset: str, entities: Iterable[EntityRecord], now: datetime | None = None) -> int:
    count = 0
    with closing(_connect()) as conn:
        for entity in entities:
            conn.execute(
                """
                INSERT INTO entities (
                    dataset, entity_id, entity_type, name, identifiers_json,
                    source_list_json, observed_at, lat, lon, summary, url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, entity_id) DO UPDATE SET
                    entity_type = excluded.entity_type,
                    name = excluded.name,
                    identifiers_json = excluded.identifiers_json,
                    source_list_json = excluded.source_list_json,
                    observed_at = excluded.observed_at,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    summary = excluded.summary,
                    url = excluded.url
                """,
                (
                    dataset,
                    entity.entity_id,
                    entity.entity_type,
                    entity.name,
                    json.dumps(entity.identifiers, ensure_ascii=False),
                    json.dumps(entity.source_list, ensure_ascii=False),
                    to_iso(entity.observed_at),
                    entity.lat,
                    entity.lon,
                    entity.summary,
                    entity.url,
                ),
            )
            count += 1
        conn.commit()
    return count


def upsert_links(dataset: str, links: Iterable[LinkRecord]) -> int:
    count = 0
    with closing(_connect()) as conn:
        for link in links:
            conn.execute(
                """
                INSERT INTO links (
                    dataset, src_id, dst_id, relation, valid_from, valid_to, url
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, src_id, dst_id, relation) DO UPDATE SET
                    valid_from = excluded.valid_from,
                    valid_to = excluded.valid_to,
                    url = excluded.url
                """,
                (
                    dataset,
                    link.src_id,
                    link.dst_id,
                    link.relation,
                    to_iso(link.valid_from) if link.valid_from else None,
                    to_iso(link.valid_to) if link.valid_to else None,
                    link.url,
                ),
            )
            count += 1
        conn.commit()
    return count


def upsert_snapshots(dataset: str, snapshots: Iterable[SnapshotRecord]) -> int:
    count = 0
    with closing(_connect()) as conn:
        for snapshot in snapshots:
            conn.execute(
                """
                INSERT INTO snapshots (
                    dataset, snapshot_hash, url, captured_at, http_status,
                    content_type, bytes, title, official_status, forgeability, content
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, snapshot_hash) DO UPDATE SET
                    url = excluded.url,
                    captured_at = excluded.captured_at,
                    http_status = excluded.http_status,
                    content_type = excluded.content_type,
                    bytes = excluded.bytes,
                    title = excluded.title,
                    official_status = excluded.official_status,
                    forgeability = excluded.forgeability,
                    content = excluded.content
                """,
                (
                    dataset,
                    snapshot.snapshot_hash,
                    snapshot.url,
                    to_iso(snapshot.captured_at),
                    snapshot.http_status,
                    snapshot.content_type,
                    len(snapshot.content),
                    snapshot.title,
                    snapshot.official_status,
                    snapshot.forgeability,
                    sqlite3.Binary(snapshot.content),
                ),
            )
            count += 1
        conn.commit()
    return count


def upsert_claims(dataset: str, claims: Iterable[ClaimRecord]) -> int:
    count = 0
    with closing(_connect()) as conn:
        for claim in claims:
            conn.execute(
                """
                INSERT INTO claims (
                    dataset, claim_id, entity_id, statement, admiralty_source,
                    admiralty_cred, independent_group_id, snapshot_hash,
                    ach_scores_json, tags_json, observed_at, source_label, url,
                    src_descriptor, summary_statement, permanent_url_or_store,
                    retained_until, archive_hash, bias_note, ai_model_limits_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, claim_id) DO UPDATE SET
                    entity_id = excluded.entity_id,
                    statement = excluded.statement,
                    admiralty_source = excluded.admiralty_source,
                    admiralty_cred = excluded.admiralty_cred,
                    independent_group_id = excluded.independent_group_id,
                    snapshot_hash = excluded.snapshot_hash,
                    ach_scores_json = excluded.ach_scores_json,
                    tags_json = excluded.tags_json,
                    observed_at = excluded.observed_at,
                    source_label = excluded.source_label,
                    url = excluded.url,
                    src_descriptor = excluded.src_descriptor,
                    summary_statement = excluded.summary_statement,
                    permanent_url_or_store = excluded.permanent_url_or_store,
                    retained_until = excluded.retained_until,
                    archive_hash = excluded.archive_hash,
                    bias_note = excluded.bias_note,
                    ai_model_limits_json = excluded.ai_model_limits_json
                """,
                (
                    dataset,
                    claim.claim_id,
                    claim.entity_id,
                    claim.statement,
                    claim.admiralty_source,
                    claim.admiralty_cred,
                    claim.independent_group_id,
                    claim.snapshot_hash,
                    json.dumps(claim.ach_scores),
                    json.dumps(claim.tags),
                    to_iso(claim.observed_at),
                    claim.source_label,
                    claim.url,
                    claim.src_descriptor,
                    claim.summary_statement,
                    claim.permanent_url_or_store,
                    to_iso(claim.retained_until) if claim.retained_until else None,
                    claim.archive_hash,
                    claim.bias_note,
                    json.dumps(claim.ai_model_limits, ensure_ascii=False),
                ),
            )
            count += 1
        conn.commit()
    return count


def upsert_ach_cases(dataset: str, cases: Iterable[dict[str, Any]], now: datetime | None = None) -> int:
    now = now or utcnow()
    count = 0
    with closing(_connect()) as conn:
        for case in cases:
            conn.execute(
                """
                INSERT INTO ach_cases (
                    dataset, case_id, title, question, hypotheses_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, case_id) DO UPDATE SET
                    title = excluded.title,
                    question = excluded.question,
                    hypotheses_json = excluded.hypotheses_json,
                    created_at = excluded.created_at
                """,
                (
                    dataset,
                    case["case_id"],
                    case["title"],
                    case.get("question", ""),
                    json.dumps(case.get("hypotheses", [])),
                    to_iso(now),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_entities(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM entities WHERE dataset = ? ORDER BY entity_type, name",
            (dataset,),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["identifiers"] = json.loads(item.pop("identifiers_json") or "{}")
        item["source_list"] = json.loads(item.pop("source_list_json") or "[]")
        items.append(item)
    return items


def list_links(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM links WHERE dataset = ? ORDER BY relation, src_id, dst_id",
            (dataset,),
        ).fetchall()
    return [dict(row) for row in rows]


def list_claims(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM claims WHERE dataset = ? ORDER BY claim_id",
            (dataset,),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["ach_scores"] = json.loads(item.pop("ach_scores_json") or "{}")
        item["tags"] = json.loads(item.pop("tags_json") or "[]")
        item["ai_model_limits"] = json.loads(item.pop("ai_model_limits_json", None) or "{}")
        items.append(item)
    return items


def list_ach_cases(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM ach_cases WHERE dataset = ? ORDER BY case_id",
            (dataset,),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["hypotheses"] = json.loads(item.pop("hypotheses_json") or "[]")
        items.append(item)
    return items


def _snapshot_from_row(row: sqlite3.Row, include_content: bool = False) -> dict[str, Any]:
    content = bytes(row["content"] or b"")
    text = content.decode("utf-8", errors="replace")
    item = {
        "dataset": row["dataset"],
        "snapshot_hash": row["snapshot_hash"],
        "url": row["url"],
        "captured_at": row["captured_at"],
        "http_status": row["http_status"],
        "content_type": row["content_type"],
        "bytes": row["bytes"],
        "title": row["title"],
        "official_status": row["official_status"],
        "forgeability": row["forgeability"],
        "excerpt": " ".join(text[:320].split()),
        "hash_verified": hashlib.sha256(content).hexdigest() == row["snapshot_hash"],
    }
    if include_content:
        item["content"] = content
    return item


def list_snapshots(dataset: str, include_content: bool = False) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM snapshots WHERE dataset = ? ORDER BY captured_at DESC, snapshot_hash",
            (dataset,),
        ).fetchall()
    return [_snapshot_from_row(row, include_content) for row in rows]


def get_snapshot(dataset: str, snapshot_hash: str, include_content: bool = False) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM snapshots WHERE dataset = ? AND snapshot_hash = ?",
            (dataset, snapshot_hash),
        ).fetchone()
    return _snapshot_from_row(row, include_content) if row else None


def has_tradecraft(dataset: str) -> bool:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT 1 FROM ach_cases WHERE dataset = ? LIMIT 1", (dataset,)
        ).fetchone()
    return row is not None


def set_environment_state(
    dataset: str,
    kind: str,
    observed_at: datetime,
    value: dict[str, Any],
    source: str = "",
    message: str = "",
    fetched_at: datetime | None = None,
) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO environment_state (
                dataset, kind, observed_at, value_json, source, message, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(dataset, kind) DO UPDATE SET
                observed_at = excluded.observed_at,
                value_json = excluded.value_json,
                source = excluded.source,
                message = excluded.message,
                fetched_at = excluded.fetched_at
            """,
            (
                dataset,
                kind,
                to_iso(observed_at),
                json.dumps(value, ensure_ascii=False, default=str),
                source,
                message[:500],
                to_iso(fetched_at) if fetched_at else None,
            ),
        )
        conn.commit()


def get_environment_state(dataset: str, kind: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM environment_state WHERE dataset = ? AND kind = ?",
            (dataset, kind),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["value"] = json.loads(item.pop("value_json") or "{}")
    return item


# ---------------------------------------------------------------------------
# Part 3: vertical records, entity resolution, private runs, timelines, AIS
# ---------------------------------------------------------------------------

def _vertical_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["body"] = json.loads(item.pop("body_json") or "{}")
    return item


def upsert_vertical_items(
    dataset: str,
    items: Iterable[VerticalItemRecord],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    count = 0
    with closing(_connect()) as conn:
        for item in items:
            conn.execute(
                """
                INSERT INTO vertical_items (
                    dataset, source, external_id, item_type, title, summary,
                    published_at, observed_at, url, body_json, fetched_at, schema_version
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, source, external_id) DO UPDATE SET
                    item_type = excluded.item_type,
                    title = excluded.title,
                    summary = excluded.summary,
                    published_at = excluded.published_at,
                    observed_at = excluded.observed_at,
                    url = excluded.url,
                    body_json = excluded.body_json,
                    fetched_at = excluded.fetched_at,
                    schema_version = excluded.schema_version
                """,
                (
                    dataset,
                    item.source,
                    item.external_id,
                    item.item_type,
                    item.title,
                    item.summary,
                    to_iso(item.published_at) if item.published_at else None,
                    to_iso(item.observed_at),
                    item.url,
                    json.dumps(item.body, ensure_ascii=False),
                    to_iso(now),
                    item.schema_version,
                ),
            )
            count += 1
        conn.commit()
    return count


def list_vertical_items(dataset: str, source: str | None = None) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        if source:
            rows = conn.execute(
                "SELECT * FROM vertical_items WHERE dataset = ? AND source = ? "
                "ORDER BY COALESCE(published_at, observed_at) DESC, source, external_id",
                (dataset, source),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM vertical_items WHERE dataset = ? "
                "ORDER BY COALESCE(published_at, observed_at) DESC, source, external_id",
                (dataset,),
            ).fetchall()
    return [_vertical_from_row(row) for row in rows]


def replace_er_profiles(dataset: str, profiles: Iterable[dict[str, Any]], now: datetime | None = None) -> int:
    now = now or utcnow()
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM er_profiles WHERE dataset = ?", (dataset,))
        count = 0
        for profile in profiles:
            conn.execute(
                """
                INSERT INTO er_profiles (
                    dataset, profile_id, entity_id, name, name_translit,
                    identifiers_json, dba, hop_count, source, observed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    profile["profile_id"],
                    profile.get("entity_id"),
                    profile["name"],
                    profile.get("name_translit", ""),
                    json.dumps(profile.get("identifiers") or {}, ensure_ascii=False),
                    profile.get("dba", ""),
                    int(profile.get("hop_count", 0) or 0),
                    profile.get("source", ""),
                    profile.get("observed_at") or to_iso(now),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_er_profiles(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM er_profiles WHERE dataset = ? ORDER BY profile_id", (dataset,)
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["identifiers"] = json.loads(item.pop("identifiers_json") or "{}")
        items.append(item)
    return items


def replace_er_results(
    dataset: str,
    matches: Iterable[dict[str, Any]],
    clusters: Iterable[dict[str, Any]],
) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM er_matches WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM er_clusters WHERE dataset = ?", (dataset,))
        for match in matches:
            conn.execute(
                """
                INSERT INTO er_matches (
                    dataset, match_id, profile_a, profile_b, entity_a, entity_b,
                    match_prob, match_weight, model_version, fields_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    match["match_id"],
                    match["profile_a"],
                    match["profile_b"],
                    match.get("entity_a"),
                    match.get("entity_b"),
                    match["match_prob"],
                    match.get("match_weight", 0.0),
                    match.get("model_version", ""),
                    json.dumps(match.get("fields", []), ensure_ascii=False),
                    match.get("created_at") or to_iso(utcnow()),
                ),
            )
        for cluster in clusters:
            conn.execute(
                """
                INSERT INTO er_clusters (
                    dataset, cluster_id, profile_id, entity_id, match_prob, hop_flag, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    cluster["cluster_id"],
                    cluster["profile_id"],
                    cluster.get("entity_id"),
                    cluster.get("match_prob", 0.0),
                    int(bool(cluster.get("hop_flag"))),
                    cluster.get("created_at") or to_iso(utcnow()),
                ),
            )
        conn.commit()


def list_er_matches(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM er_matches WHERE dataset = ? ORDER BY match_prob DESC, match_id",
            (dataset,),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["fields"] = json.loads(item.pop("fields_json") or "[]")
        items.append(item)
    return items


def list_er_clusters(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM er_clusters WHERE dataset = ? ORDER BY cluster_id, match_prob DESC, profile_id",
            (dataset,),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["hop_flag"] = bool(item.get("hop_flag"))
        items.append(item)
    return items


def replace_ais_tracks(
    dataset: str,
    points: Iterable[dict[str, Any]],
    anomalies: Iterable[dict[str, Any]],
) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM ais_track_points WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM ais_anomalies WHERE dataset = ?", (dataset,))
        for point in points:
            conn.execute(
                """
                INSERT INTO ais_track_points (
                    dataset, track_id, vessel_id, point_seq, observed_at, lat, lon,
                    speed_kn, source, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    point["track_id"],
                    point["vessel_id"],
                    int(point["point_seq"]),
                    point["observed_at"],
                    float(point["lat"]),
                    float(point["lon"]),
                    point.get("speed_kn"),
                    point.get("source", ""),
                    json.dumps(point.get("raw") or {}, ensure_ascii=False),
                ),
            )
        for anomaly in anomalies:
            conn.execute(
                """
                INSERT INTO ais_anomalies (
                    dataset, anomaly_id, track_id, vessel_id, kind, category,
                    from_time, to_time, distance_km, implied_speed_kn, detail, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    anomaly["anomaly_id"],
                    anomaly["track_id"],
                    anomaly["vessel_id"],
                    anomaly["kind"],
                    anomaly["category"],
                    anomaly.get("from_time"),
                    anomaly.get("to_time"),
                    anomaly.get("distance_km"),
                    anomaly.get("implied_speed_kn"),
                    anomaly.get("detail", ""),
                    anomaly["detected_at"],
                ),
            )
        conn.commit()


def list_ais_points(dataset: str, track_id: str | None = None) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        if track_id:
            rows = conn.execute(
                "SELECT * FROM ais_track_points WHERE dataset = ? AND track_id = ? "
                "ORDER BY track_id, point_seq",
                (dataset, track_id),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM ais_track_points WHERE dataset = ? ORDER BY track_id, point_seq",
                (dataset,),
            ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["raw"] = json.loads(item.pop("raw_json") or "{}")
        items.append(item)
    return items


def list_ais_anomalies(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM ais_anomalies WHERE dataset = ? ORDER BY detected_at, anomaly_id",
            (dataset,),
        ).fetchall()
    return [dict(row) for row in rows]


def upsert_entity_timeline(dataset: str, entries: Iterable[dict[str, Any]]) -> int:
    count = 0
    with closing(_connect()) as conn:
        for entry in entries:
            conn.execute(
                """
                INSERT INTO entity_timeline (
                    dataset, entry_id, entity_id, source, event_date, title, url, detail_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, entry_id) DO UPDATE SET
                    entity_id = excluded.entity_id,
                    source = excluded.source,
                    event_date = excluded.event_date,
                    title = excluded.title,
                    url = excluded.url,
                    detail_json = excluded.detail_json
                """,
                (
                    dataset,
                    entry["entry_id"],
                    entry["entity_id"],
                    entry["source"],
                    entry["event_date"],
                    entry["title"],
                    entry.get("url", ""),
                    json.dumps(entry.get("detail") or {}, ensure_ascii=False),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_entity_timeline(dataset: str, entity_id: str | None = None) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        if entity_id:
            rows = conn.execute(
                "SELECT * FROM entity_timeline WHERE dataset = ? AND entity_id = ? "
                "ORDER BY event_date, entry_id",
                (dataset, entity_id),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM entity_timeline WHERE dataset = ? ORDER BY event_date, entry_id",
                (dataset,),
            ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["detail"] = json.loads(item.pop("detail_json") or "{}")
        items.append(item)
    return items


def _analyst_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["related_claims"] = json.loads(item.pop("related_claims_json") or "[]")
    item["evidence"] = json.loads(item.pop("evidence_json") or "[]")
    return item


def upsert_analyst_items(
    dataset: str,
    items: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    count = 0
    with closing(_connect()) as conn:
        for item in items:
            conn.execute(
                """
                INSERT INTO analyst_queue (
                    dataset, item_id, created_at, title, question,
                    related_claims_json, evidence_json, status, feedback,
                    feedback_note, answered_at, pir_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, item_id) DO UPDATE SET
                    title = excluded.title,
                    question = excluded.question,
                    related_claims_json = excluded.related_claims_json,
                    evidence_json = excluded.evidence_json,
                    pir_id = excluded.pir_id
                """,
                (
                    dataset,
                    item["item_id"],
                    item.get("created_at") or to_iso(now),
                    item["title"],
                    item.get("question", ""),
                    json.dumps(item.get("related_claims") or [], ensure_ascii=False),
                    json.dumps(item.get("evidence") or [], ensure_ascii=False),
                    item.get("status", "open"),
                    item.get("feedback"),
                    item.get("feedback_note", ""),
                    item.get("answered_at"),
                    item.get("pir_id", "PIR-01"),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_analyst_items(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM analyst_queue WHERE dataset = ? "
            "ORDER BY CASE status WHEN 'open' THEN 0 ELSE 1 END, created_at, item_id",
            (dataset,),
        ).fetchall()
    return [_analyst_from_row(row) for row in rows]


def get_analyst_item(dataset: str, item_id: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM analyst_queue WHERE dataset = ? AND item_id = ?",
            (dataset, item_id),
        ).fetchone()
    return _analyst_from_row(row) if row else None


def update_analyst_feedback(
    dataset: str,
    item_id: str,
    feedback: str,
    note: str = "",
    now: datetime | None = None,
) -> dict[str, Any] | None:
    now = now or utcnow()
    with closing(_connect()) as conn:
        cursor = conn.execute(
            "UPDATE analyst_queue SET status = 'answered', feedback = ?, "
            "feedback_note = ?, answered_at = ? WHERE dataset = ? AND item_id = ?",
            (feedback, note[:1000], to_iso(now), dataset, item_id),
        )
        conn.commit()
        if cursor.rowcount == 0:
            return None
    return get_analyst_item(dataset, item_id)


def add_quarantine(
    dataset: str,
    source: str,
    kind: str,
    detail: str,
    raw_json: dict[str, Any] | None = None,
    raw_timestamp: str | None = None,
    fetched_at: datetime | None = None,
) -> None:
    fetched_at = fetched_at or utcnow()
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO ops_quarantine (
                dataset, source, kind, detail, raw_json, raw_timestamp, fetched_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                dataset,
                source,
                kind,
                detail[:500],
                json.dumps(raw_json or {}, ensure_ascii=False, default=str)[:4000],
                raw_timestamp,
                to_iso(fetched_at),
            ),
        )
        conn.commit()


def list_quarantine(dataset: str, limit: int = 25) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM ops_quarantine WHERE dataset = ? ORDER BY id DESC LIMIT ?",
            (dataset, max(1, min(limit, 100))),
        ).fetchall()
    items = []
    for row in rows:
        item = dict(row)
        item["raw"] = json.loads(item.pop("raw_json") or "{}")
        items.append(item)
    return items


def cache_get(cache_key: str, now: datetime | None = None) -> dict[str, Any] | None:
    now = now or utcnow()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM http_cache WHERE cache_key = ? AND expires_at > ?",
            (cache_key, to_iso(now)),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["body"] = bytes(item["body"] or b"")
    item["sensitive"] = bool(item["sensitive"])
    return item


def cache_set(
    cache_key: str,
    body: bytes,
    *,
    source: str = "",
    status_code: int | None = None,
    content_type: str = "application/json",
    fetched_at: datetime | None = None,
    expires_at: datetime,
    sensitive: bool = False,
) -> None:
    fetched_at = fetched_at or utcnow()
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO http_cache (
                cache_key, source, status_code, content_type, body,
                fetched_at, expires_at, sensitive
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(cache_key) DO UPDATE SET
                source = excluded.source,
                status_code = excluded.status_code,
                content_type = excluded.content_type,
                body = excluded.body,
                fetched_at = excluded.fetched_at,
                expires_at = excluded.expires_at,
                sensitive = excluded.sensitive
            """,
            (
                cache_key,
                source,
                status_code,
                content_type,
                sqlite3.Binary(body),
                to_iso(fetched_at),
                to_iso(expires_at),
                int(bool(sensitive)),
            ),
        )
        conn.commit()


def cache_stats(now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS rows, COALESCE(SUM(LENGTH(body)), 0) AS bytes, "
            "COALESCE(SUM(CASE WHEN expires_at > ? THEN 1 ELSE 0 END), 0) AS fresh, "
            "COALESCE(SUM(sensitive), 0) AS sensitive FROM http_cache",
            (to_iso(now),),
        ).fetchone()
    return {
        "rows": int(row["rows"]),
        "bytes": int(row["bytes"]),
        "fresh": int(row["fresh"]),
        "sensitive": int(row["sensitive"]),
        "dedupe_note": "Cache keys are HMAC-SHA256 hashes; raw query URLs are not stored.",
    }


# ---------------------------------------------------------------------------
# Part 6: outbound guard state (api_usage_log, ingest_health, guarded cache)
# ---------------------------------------------------------------------------

def api_usage_acquire(
    provider: str,
    requests_per_window: int,
    window_seconds: int,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Consume one token from the persisted fixed-window bucket for a provider."""
    now = now or utcnow()
    window_seconds = max(1, int(window_seconds))
    bucket_ts = int(now.timestamp() // window_seconds) * window_seconds
    window_start = datetime.fromtimestamp(bucket_ts, tz=now.tzinfo or timezone.utc)
    window_key = to_iso(window_start)
    reset_at = to_iso(window_start + timedelta(seconds=window_seconds))
    limit = max(0, int(requests_per_window))
    with closing(_connect()) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            "SELECT * FROM api_usage_log WHERE provider = ? AND window_start = ?",
            (provider, window_key),
        ).fetchone()
        if row is None:
            previous = conn.execute(
                "SELECT last_429_at, circuit_open_until FROM api_usage_log "
                "WHERE provider = ? ORDER BY window_start DESC LIMIT 1",
                (provider,),
            ).fetchone()
            conn.execute(
                "INSERT INTO api_usage_log (provider, window_start, req_count, last_429_at, circuit_open_until) "
                "VALUES (?, ?, 0, ?, ?)",
                (
                    provider,
                    window_key,
                    previous["last_429_at"] if previous else None,
                    previous["circuit_open_until"] if previous else None,
                ),
            )
            current = 0
            last_429_at = previous["last_429_at"] if previous else None
            circuit_open_until = previous["circuit_open_until"] if previous else None
        else:
            current = int(row["req_count"] or 0)
            last_429_at = row["last_429_at"]
            circuit_open_until = row["circuit_open_until"]
        allowed = current < limit
        new_count = current + 1 if allowed else current
        if allowed:
            conn.execute(
                "UPDATE api_usage_log SET req_count = ? WHERE provider = ? AND window_start = ?",
                (new_count, provider, window_key),
            )
        conn.commit()
    return {
        "provider": provider,
        "allowed": allowed,
        "window_start": window_key,
        "req_count": new_count,
        "previous_count": current,
        "requests_per_window": limit,
        "window_seconds": window_seconds,
        "reset_at": reset_at,
        "last_429_at": last_429_at,
        "circuit_open_until": circuit_open_until,
    }


def api_usage_mark_429(provider: str, when: datetime, window_start: str | None = None) -> None:
    with closing(_connect()) as conn:
        if window_start:
            conn.execute(
                "UPDATE api_usage_log SET last_429_at = ? WHERE provider = ? AND window_start = ?",
                (to_iso(when), provider, window_start),
            )
        else:
            conn.execute(
                "UPDATE api_usage_log SET last_429_at = ? WHERE provider = ? AND window_start = "
                "(SELECT MAX(window_start) FROM api_usage_log WHERE provider = ?)",
                (to_iso(when), provider, provider),
            )
        conn.commit()


def api_usage_set_circuit(provider: str, until: datetime, window_start: str | None = None) -> None:
    with closing(_connect()) as conn:
        if window_start:
            conn.execute(
                "UPDATE api_usage_log SET circuit_open_until = ? WHERE provider = ? AND window_start = ?",
                (to_iso(until), provider, window_start),
            )
        else:
            conn.execute(
                "UPDATE api_usage_log SET circuit_open_until = ? WHERE provider = ? AND window_start = "
                "(SELECT MAX(window_start) FROM api_usage_log WHERE provider = ?)",
                (to_iso(until), provider, provider),
            )
        conn.commit()


def api_usage_clear_circuit(provider: str) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            "UPDATE api_usage_log SET circuit_open_until = NULL "
            "WHERE provider = ? AND circuit_open_until IS NOT NULL",
            (provider,),
        )
        conn.commit()


def api_usage_latest(provider: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM api_usage_log WHERE provider = ? ORDER BY window_start DESC LIMIT 1",
            (provider,),
        ).fetchone()
    return dict(row) if row else None


def list_api_usage(limit: int = 250) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM api_usage_log ORDER BY window_start DESC, provider LIMIT ?",
            (max(1, min(limit, 1000)),),
        ).fetchall()
    return [dict(row) for row in rows]


def get_ingest_health(provider: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM ingest_health WHERE provider = ?", (provider,)
        ).fetchone()
    return dict(row) if row else None


def update_ingest_health(provider: str, now: datetime | None = None, **fields: Any) -> dict[str, Any]:
    """Merge and persist one provider health row. Only the named fields change."""
    now = now or utcnow()
    current = get_ingest_health(provider) or {
        "provider": provider,
        "status": "unknown",
        "last_status_code": None,
        "last_error": "",
        "last_attempt_at": None,
        "last_network_at": None,
        "last_success_at": None,
        "last_429_at": None,
        "circuit_open_until": None,
        "consecutive_failures": 0,
        "retries": 0,
        "cache_hit": 0,
        "updated_at": to_iso(now),
    }
    for key, value in fields.items():
        if key in {
            "status", "last_status_code", "last_error", "last_attempt_at",
            "last_network_at", "last_success_at", "last_429_at",
            "circuit_open_until", "consecutive_failures", "retries", "cache_hit",
        }:
            if isinstance(value, bool):
                value = int(value)
            elif isinstance(value, datetime):
                value = to_iso(value)
            current[key] = value
    current["last_error"] = str(current.get("last_error") or "")[:500]
    current["provider"] = provider
    current["updated_at"] = to_iso(now)
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO ingest_health (
                provider, status, last_status_code, last_error, last_attempt_at,
                last_network_at, last_success_at, last_429_at, circuit_open_until,
                consecutive_failures, retries, cache_hit, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider) DO UPDATE SET
                status = excluded.status,
                last_status_code = excluded.last_status_code,
                last_error = excluded.last_error,
                last_attempt_at = excluded.last_attempt_at,
                last_network_at = excluded.last_network_at,
                last_success_at = excluded.last_success_at,
                last_429_at = excluded.last_429_at,
                circuit_open_until = excluded.circuit_open_until,
                consecutive_failures = excluded.consecutive_failures,
                retries = excluded.retries,
                cache_hit = excluded.cache_hit,
                updated_at = excluded.updated_at
            """,
            (
                provider,
                current["status"],
                current["last_status_code"],
                current["last_error"],
                current["last_attempt_at"],
                current["last_network_at"],
                current["last_success_at"],
                current["last_429_at"],
                current["circuit_open_until"],
                int(current["consecutive_failures"] or 0),
                int(current["retries"] or 0),
                int(current["cache_hit"] or 0),
                current["updated_at"],
            ),
        )
        conn.commit()
    return current


def list_ingest_health() -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM ingest_health ORDER BY provider"
        ).fetchall()
    return [dict(row) for row in rows]


def guard_cache_get(provider: str, endpoint: str, params_hash: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM http_guard_cache WHERE provider = ? AND endpoint = ? AND params_hash = ?",
            (provider, endpoint, params_hash),
        ).fetchone()
    if not row:
        return None
    item = dict(row)
    item["body"] = bytes(item.get("body") or b"")
    return item


def guard_cache_put(
    provider: str,
    endpoint: str,
    params_hash: str,
    *,
    status_code: int,
    content_type: str,
    etag: str,
    last_modified: str,
    body: bytes,
    fetched_at: datetime,
    checked_at: datetime,
    expires_at: datetime,
) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO http_guard_cache (
                provider, endpoint, params_hash, status_code, content_type,
                etag, last_modified, body, fetched_at, checked_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider, endpoint, params_hash) DO UPDATE SET
                status_code = excluded.status_code,
                content_type = excluded.content_type,
                etag = excluded.etag,
                last_modified = excluded.last_modified,
                body = excluded.body,
                fetched_at = excluded.fetched_at,
                checked_at = excluded.checked_at,
                expires_at = excluded.expires_at
            """,
            (
                provider,
                endpoint,
                params_hash,
                status_code,
                content_type,
                etag,
                last_modified,
                sqlite3.Binary(body),
                to_iso(fetched_at),
                to_iso(checked_at),
                to_iso(expires_at),
            ),
        )
        conn.commit()


def guard_cache_touch(
    provider: str,
    endpoint: str,
    params_hash: str,
    *,
    checked_at: datetime,
    expires_at: datetime,
    etag: str | None = None,
    last_modified: str | None = None,
) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """
            UPDATE http_guard_cache SET
                checked_at = ?, expires_at = ?,
                etag = COALESCE(?, etag),
                last_modified = COALESCE(?, last_modified)
            WHERE provider = ? AND endpoint = ? AND params_hash = ?
            """,
            (
                to_iso(checked_at),
                to_iso(expires_at),
                etag,
                last_modified,
                provider,
                endpoint,
                params_hash,
            ),
        )
        conn.commit()


def guard_cache_stats(now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS entries, COALESCE(SUM(LENGTH(body)), 0) AS bytes, "
            "COALESCE(SUM(CASE WHEN expires_at > ? THEN 1 ELSE 0 END), 0) AS fresh "
            "FROM http_guard_cache",
            (to_iso(now),),
        ).fetchone()
        by_provider = conn.execute(
            "SELECT provider, COUNT(*) AS entries, COALESCE(SUM(LENGTH(body)), 0) AS bytes "
            "FROM http_guard_cache GROUP BY provider"
        ).fetchall()
    return {
        "entries": int(row["entries"]),
        "bytes": int(row["bytes"]),
        "fresh": int(row["fresh"]),
        "stale": int(row["entries"]) - int(row["fresh"]),
        "by_provider": {
            item["provider"]: {"entries": int(item["entries"]), "bytes": int(item["bytes"])}
            for item in by_provider
        },
    }


def guard_state_get(provider: str, endpoint: str, params_hash: str) -> dict[str, Any] | None:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT * FROM http_guard_state WHERE provider = ? AND endpoint = ? AND params_hash = ?",
            (provider, endpoint, params_hash),
        ).fetchone()
    return dict(row) if row else None


def guard_state_mark(
    provider: str,
    endpoint: str,
    params_hash: str,
    *,
    attempted_at: datetime,
    status_code: int | None = None,
    error: str = "",
) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO http_guard_state (
                provider, endpoint, params_hash, last_attempt_at,
                last_status_code, last_error, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(provider, endpoint, params_hash) DO UPDATE SET
                last_attempt_at = excluded.last_attempt_at,
                last_status_code = excluded.last_status_code,
                last_error = excluded.last_error,
                updated_at = excluded.updated_at
            """,
            (
                provider,
                endpoint,
                params_hash,
                to_iso(attempted_at),
                status_code,
                error[:500],
                to_iso(attempted_at),
            ),
        )
        conn.commit()


def prune_snapshots(dataset: str, keep_days: int, now: datetime | None = None) -> int:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(days=max(0, keep_days)))
    with closing(_connect()) as conn:
        cursor = conn.execute(
            "DELETE FROM snapshots WHERE dataset = ? AND captured_at < ?",
            (dataset, cutoff),
        )
        conn.commit()
    return cursor.rowcount


def has_part3(dataset: str) -> bool:
    with closing(_connect()) as conn:
        row = conn.execute(
            "SELECT 1 FROM analyst_queue WHERE dataset = ? LIMIT 1", (dataset,)
        ).fetchone()
    return row is not None


# Part 7: cross-domain physical proxy observations and alerts
def _proxy_observation_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["raw"] = json.loads(item.pop("raw_json") or "{}")
    item["is_anomaly"] = bool(item.get("is_anomaly"))
    item["synthetic"] = bool(item.get("synthetic"))
    return item


def upsert_proxy_observations(
    dataset: str,
    observations: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Log every proxy reading; stable observation_id updates instead of duplicating."""
    now = now or utcnow()
    ingested = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        for obs in observations:
            observation_id = str(obs["observation_id"])
            conn.execute(
                """
                INSERT INTO proxy_observations (
                    dataset, observation_id, module, domain, source, metric, value,
                    unit, lat, lon, observed_at, ingested_at, role, is_anomaly,
                    anomaly_direction, z_score, baseline_mean, baseline_std,
                    baseline_days, baseline_mode, static_threshold, raw_json, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, observation_id) DO UPDATE SET
                    module = excluded.module,
                    domain = excluded.domain,
                    source = excluded.source,
                    metric = excluded.metric,
                    value = excluded.value,
                    unit = excluded.unit,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    observed_at = excluded.observed_at,
                    ingested_at = excluded.ingested_at,
                    role = excluded.role,
                    raw_json = excluded.raw_json,
                    synthetic = excluded.synthetic
                """,
                (
                    dataset,
                    observation_id,
                    str(obs.get("module") or "unknown"),
                    str(obs.get("domain") or "other"),
                    str(obs.get("source") or "unknown"),
                    str(obs["metric"]),
                    float(obs["value"]),
                    str(obs.get("unit") or ""),
                    float(obs["lat"]) if obs.get("lat") is not None else None,
                    float(obs["lon"]) if obs.get("lon") is not None else None,
                    str(obs["observed_at"]),
                    ingested,
                    str(obs.get("role") or "sensor"),
                    int(bool(obs.get("is_anomaly"))),
                    str(obs.get("anomaly_direction") or ""),
                    float(obs["z_score"]) if obs.get("z_score") is not None else None,
                    float(obs["baseline_mean"]) if obs.get("baseline_mean") is not None else None,
                    float(obs["baseline_std"]) if obs.get("baseline_std") is not None else None,
                    float(obs.get("baseline_days") or 0),
                    str(obs.get("baseline_mode") or "static"),
                    str(obs.get("static_threshold") or ""),
                    json.dumps(obs.get("raw") or {}, ensure_ascii=False, default=str),
                    int(bool(obs.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_proxy_observations(
    dataset: str,
    *,
    since_days: int = 31,
    now: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(days=max(0, since_days)))
    sql = (
        "SELECT * FROM proxy_observations WHERE dataset = ? AND observed_at >= ? "
        "ORDER BY observed_at DESC, observation_id"
    )
    params: list[Any] = [dataset, cutoff]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with closing(_connect()) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_proxy_observation_from_row(row) for row in rows]


def save_proxy_observation_analysis(
    dataset: str,
    observations: Iterable[dict[str, Any]],
) -> int:
    """Persist baseline and anomaly flags computed by the Part 7 engine."""
    count = 0
    with closing(_connect()) as conn:
        for obs in observations:
            conn.execute(
                """
                UPDATE proxy_observations SET
                    is_anomaly = ?, anomaly_direction = ?, z_score = ?,
                    baseline_mean = ?, baseline_std = ?, baseline_days = ?,
                    baseline_mode = ?, static_threshold = ?
                WHERE dataset = ? AND observation_id = ?
                """,
                (
                    int(bool(obs.get("is_anomaly"))),
                    str(obs.get("anomaly_direction") or ""),
                    float(obs["z_score"]) if obs.get("z_score") is not None else None,
                    float(obs["baseline_mean"]) if obs.get("baseline_mean") is not None else None,
                    float(obs["baseline_std"]) if obs.get("baseline_std") is not None else None,
                    float(obs.get("baseline_days") or 0),
                    str(obs.get("baseline_mode") or "static"),
                    str(obs.get("static_threshold") or ""),
                    dataset,
                    str(obs["observation_id"]),
                ),
            )
            count += 1
        conn.commit()
    return count


def delete_proxy_dataset(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM proxy_observations WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM proxy_alerts WHERE dataset = ?", (dataset,))
        if dataset == "demo":
            conn.execute("DELETE FROM meta WHERE key = 'part7_demo_seeded_at'")
        conn.commit()


def _proxy_alert_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["proxy_sources"] = json.loads(item.pop("proxy_sources_json") or "[]")
    item["domains"] = json.loads(item.pop("domains_json") or "[]")
    item["disconfirmation_check"] = json.loads(
        item.pop("disconfirmation_check_json") or "{}"
    )
    item["synthetic"] = bool(item.get("synthetic"))
    return item


def replace_proxy_alerts(
    dataset: str,
    alerts: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    created = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM proxy_alerts WHERE dataset = ?", (dataset,))
        for alert in alerts:
            conn.execute(
                """
                INSERT OR REPLACE INTO proxy_alerts (
                    dataset, alert_id, timestamp, lat, lon, proxy_sources_json,
                    domains_json, confidence_score, disconfirmation_check_json,
                    summary, status, anchor_observation_id, z_score, created_at, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    str(alert["alert_id"]),
                    str(alert["timestamp"]),
                    float(alert["lat"]) if alert.get("lat") is not None else None,
                    float(alert["lon"]) if alert.get("lon") is not None else None,
                    json.dumps(alert.get("proxy_sources") or [], ensure_ascii=False),
                    json.dumps(alert.get("domains") or [], ensure_ascii=False),
                    int(alert.get("confidence_score") or 0),
                    json.dumps(
                        alert.get("disconfirmation_check") or {},
                        ensure_ascii=False,
                        default=str,
                    ),
                    str(alert.get("summary") or ""),
                    str(alert.get("status") or "suppressed"),
                    str(alert.get("anchor_observation_id") or ""),
                    float(alert["z_score"]) if alert.get("z_score") is not None else None,
                    created,
                    int(bool(alert.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_proxy_alerts(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM proxy_alerts WHERE dataset = ? "
            "ORDER BY CASE status WHEN 'promoted' THEN 0 ELSE 1 END, "
            "confidence_score DESC, timestamp DESC",
            (dataset,),
        ).fetchall()
    return [_proxy_alert_from_row(row) for row in rows]


def _radar_observation_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["raw"] = json.loads(item.pop("raw_json") or "{}")
    item["weather_events"] = json.loads(item.pop("weather_events_json") or "[]")
    item["synthetic"] = bool(item.get("synthetic"))
    item["flagged_gates"] = int(item.get("flagged_gates") or 0)
    return item


def upsert_radar_observations(
    dataset: str,
    observations: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Log radar scans, NWS weather context, and synthetic demo signals."""
    now = now or utcnow()
    ingested = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        for obs in observations:
            observation_id = str(obs["observation_id"])
            conn.execute(
                """
                INSERT INTO radar_observations (
                    dataset, observation_id, kind, station_id, station_name, lat, lon,
                    station_lat, station_lon, observed_at, ingested_at, cc_value,
                    reflectivity_dbz, flagged_gates, weather_status,
                    weather_events_json, raw_json, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, observation_id) DO UPDATE SET
                    kind = excluded.kind,
                    station_id = excluded.station_id,
                    station_name = excluded.station_name,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    station_lat = excluded.station_lat,
                    station_lon = excluded.station_lon,
                    observed_at = excluded.observed_at,
                    ingested_at = excluded.ingested_at,
                    cc_value = excluded.cc_value,
                    reflectivity_dbz = excluded.reflectivity_dbz,
                    flagged_gates = excluded.flagged_gates,
                    weather_status = excluded.weather_status,
                    weather_events_json = excluded.weather_events_json,
                    raw_json = excluded.raw_json,
                    synthetic = excluded.synthetic
                """,
                (
                    dataset,
                    observation_id,
                    str(obs.get("kind") or "radar"),
                    str(obs.get("station_id") or "unknown"),
                    str(obs.get("station_name") or ""),
                    float(obs["lat"]) if obs.get("lat") is not None else None,
                    float(obs["lon"]) if obs.get("lon") is not None else None,
                    float(obs["station_lat"]) if obs.get("station_lat") is not None else None,
                    float(obs["station_lon"]) if obs.get("station_lon") is not None else None,
                    str(obs["observed_at"]),
                    ingested,
                    float(obs["cc_value"]) if obs.get("cc_value") is not None else None,
                    float(obs["reflectivity_dbz"]) if obs.get("reflectivity_dbz") is not None else None,
                    int(obs.get("flagged_gates") or 0),
                    str(obs.get("weather_status") or ""),
                    json.dumps(obs.get("weather_events") or [], ensure_ascii=False),
                    json.dumps(obs.get("raw") or {}, ensure_ascii=False, default=str),
                    int(bool(obs.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_radar_observations(
    dataset: str,
    *,
    since_hours: int = 24,
    now: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(hours=max(0, since_hours)))
    sql = (
        "SELECT * FROM radar_observations WHERE dataset = ? AND observed_at >= ? "
        "ORDER BY observed_at DESC, observation_id"
    )
    params: list[Any] = [dataset, cutoff]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with closing(_connect()) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_radar_observation_from_row(row) for row in rows]


def delete_radar_dataset(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM radar_observations WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM radar_alerts WHERE dataset = ?", (dataset,))
        if dataset == "demo":
            conn.execute("DELETE FROM meta WHERE key = 'part8_demo_seeded_at'")
        conn.commit()


def _radar_alert_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["corroborated_sources"] = json.loads(
        item.pop("corroborated_sources_json") or "[]"
    )
    item["domains"] = json.loads(item.pop("domains_json") or "[]")
    item["disconfirmation_check"] = json.loads(
        item.pop("disconfirmation_check_json") or "{}"
    )
    item["synthetic"] = bool(item.get("synthetic"))
    return item


def replace_radar_alerts(
    dataset: str,
    alerts: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    created = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM radar_alerts WHERE dataset = ?", (dataset,))
        for alert in alerts:
            conn.execute(
                """
                INSERT OR REPLACE INTO radar_alerts (
                    dataset, alert_id, timestamp, station_id, lat, lon, cc_value,
                    reflectivity_dbz, corroborated_sources_json, domains_json,
                    confidence_score, disconfirmation_check_json, summary, status,
                    anchor_observation_id, created_at, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    str(alert["alert_id"]),
                    str(alert["timestamp"]),
                    str(alert.get("station_id") or ""),
                    float(alert["lat"]) if alert.get("lat") is not None else None,
                    float(alert["lon"]) if alert.get("lon") is not None else None,
                    float(alert["cc_value"]) if alert.get("cc_value") is not None else None,
                    float(alert["reflectivity_dbz"])
                    if alert.get("reflectivity_dbz") is not None
                    else None,
                    json.dumps(alert.get("corroborated_sources") or [], ensure_ascii=False),
                    json.dumps(alert.get("domains") or [], ensure_ascii=False),
                    int(alert.get("confidence_score") or 0),
                    json.dumps(
                        alert.get("disconfirmation_check") or {},
                        ensure_ascii=False,
                        default=str,
                    ),
                    str(alert.get("summary") or ""),
                    str(alert.get("status") or "suppressed"),
                    str(alert.get("anchor_observation_id") or ""),
                    created,
                    int(bool(alert.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_radar_alerts(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM radar_alerts WHERE dataset = ? "
            "ORDER BY CASE status WHEN 'promoted' THEN 0 ELSE 1 END, "
            "confidence_score DESC, timestamp DESC",
            (dataset,),
        ).fetchall()
    return [_radar_alert_from_row(row) for row in rows]


def _context_observation_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["raw"] = json.loads(item.pop("raw_json") or "{}")
    item["synthetic"] = bool(item.get("synthetic"))
    if item.get("value") is not None:
        item["value"] = float(item["value"])
    return item


def upsert_context_observations(
    dataset: str,
    observations: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    """Log Part 9 context readings (outage, notices, lightning, passes, air quality)."""
    now = now or utcnow()
    ingested = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        for obs in observations:
            observation_id = str(obs["observation_id"])
            conn.execute(
                """
                INSERT INTO context_observations (
                    dataset, observation_id, kind, source, domain, metric, value, unit,
                    lat, lon, location_id, location_name, observed_at, ingested_at,
                    title, summary, raw_json, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(dataset, observation_id) DO UPDATE SET
                    kind = excluded.kind,
                    source = excluded.source,
                    domain = excluded.domain,
                    metric = excluded.metric,
                    value = excluded.value,
                    unit = excluded.unit,
                    lat = excluded.lat,
                    lon = excluded.lon,
                    location_id = excluded.location_id,
                    location_name = excluded.location_name,
                    observed_at = excluded.observed_at,
                    ingested_at = excluded.ingested_at,
                    title = excluded.title,
                    summary = excluded.summary,
                    raw_json = excluded.raw_json,
                    synthetic = excluded.synthetic
                """,
                (
                    dataset,
                    observation_id,
                    str(obs.get("kind") or "context"),
                    str(obs.get("source") or ""),
                    str(obs.get("domain") or ""),
                    str(obs.get("metric") or ""),
                    float(obs["value"]) if obs.get("value") is not None else None,
                    str(obs.get("unit") or ""),
                    float(obs["lat"]) if obs.get("lat") is not None else None,
                    float(obs["lon"]) if obs.get("lon") is not None else None,
                    str(obs.get("location_id") or ""),
                    str(obs.get("location_name") or ""),
                    str(obs["observed_at"]),
                    ingested,
                    str(obs.get("title") or ""),
                    str(obs.get("summary") or ""),
                    json.dumps(obs.get("raw") or {}, ensure_ascii=False, default=str),
                    int(bool(obs.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_context_observations(
    dataset: str,
    *,
    since_hours: int = 24,
    now: datetime | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(hours=max(0, since_hours)))
    sql = (
        "SELECT * FROM context_observations WHERE dataset = ? AND observed_at >= ? "
        "ORDER BY observed_at DESC, observation_id"
    )
    params: list[Any] = [dataset, cutoff]
    if limit is not None:
        sql += " LIMIT ?"
        params.append(int(limit))
    with closing(_connect()) as conn:
        rows = conn.execute(sql, tuple(params)).fetchall()
    return [_context_observation_from_row(row) for row in rows]


def prune_context_observations(
    dataset: str,
    *,
    older_than_days: int = 35,
    now: datetime | None = None,
) -> None:
    now = now or utcnow()
    cutoff = to_iso(now - timedelta(days=max(1, older_than_days)))
    with closing(_connect()) as conn:
        conn.execute(
            "DELETE FROM context_observations WHERE dataset = ? AND observed_at < ?",
            (dataset, cutoff),
        )
        conn.commit()


def delete_context_dataset(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM context_observations WHERE dataset = ?", (dataset,))
        conn.execute("DELETE FROM context_alerts WHERE dataset = ?", (dataset,))
        if dataset == "demo":
            conn.execute("DELETE FROM meta WHERE key = 'part9_demo_seeded_at'")
        conn.commit()


def _context_alert_from_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["trigger_sources"] = json.loads(item.pop("trigger_sources_json") or "[]")
    item["domains"] = json.loads(item.pop("domains_json") or "[]")
    item["suppressed_by"] = json.loads(item.pop("suppressed_by_json") or "[]")
    item["disconfirmation_check"] = json.loads(
        item.pop("disconfirmation_check_json") or "{}"
    )
    item["synthetic"] = bool(item.get("synthetic"))
    return item


def replace_context_alerts(
    dataset: str,
    alerts: Iterable[dict[str, Any]],
    now: datetime | None = None,
) -> int:
    now = now or utcnow()
    created = to_iso(now)
    count = 0
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM context_alerts WHERE dataset = ?", (dataset,))
        for alert in alerts:
            conn.execute(
                """
                INSERT OR REPLACE INTO context_alerts (
                    dataset, alert_id, timestamp, lat, lon, trigger_sources_json,
                    domains_json, suppressed_by_json, coverage_status, confidence_score,
                    notice_status, disconfirmation_check_json, summary, status,
                    anchor_observation_id, created_at, synthetic
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    dataset,
                    str(alert["alert_id"]),
                    str(alert["timestamp"]),
                    float(alert["lat"]) if alert.get("lat") is not None else None,
                    float(alert["lon"]) if alert.get("lon") is not None else None,
                    json.dumps(alert.get("trigger_sources") or [], ensure_ascii=False),
                    json.dumps(alert.get("domains") or [], ensure_ascii=False),
                    json.dumps(alert.get("suppressed_by") or [], ensure_ascii=False),
                    str(alert.get("coverage_status") or "unknown"),
                    int(alert.get("confidence_score") or 0),
                    str(alert.get("notice_status") or "unannounced"),
                    json.dumps(
                        alert.get("disconfirmation_check") or {},
                        ensure_ascii=False,
                        default=str,
                    ),
                    str(alert.get("summary") or ""),
                    str(alert.get("status") or "suppressed"),
                    str(alert.get("anchor_observation_id") or ""),
                    created,
                    int(bool(alert.get("synthetic"))),
                ),
            )
            count += 1
        conn.commit()
    return count


def list_context_alerts(dataset: str) -> list[dict[str, Any]]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT * FROM context_alerts WHERE dataset = ? "
            "ORDER BY CASE status WHEN 'promoted' THEN 0 ELSE 1 END, "
            "confidence_score DESC, timestamp DESC",
            (dataset,),
        ).fetchall()
    return [_context_alert_from_row(row) for row in rows]


def set_alert_feedback(
    dataset: str,
    alert_id: str,
    verdict: str,
    note: str = "",
) -> dict[str, Any]:
    """Persist analyst triage feedback ('useful', 'false_positive', or 'gap') for an alert."""
    cleaned_verdict = str(verdict or "").strip().lower()
    if cleaned_verdict not in {"useful", "false_positive", "gap"}:
        raise ValueError("verdict must be one of: useful, false_positive, gap")
    now_iso = to_iso(utcnow())
    cleaned_note = str(note or "").strip()[:1000]
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO alert_feedback (dataset, alert_id, verdict, note, updated_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(dataset, alert_id) DO UPDATE SET
                verdict = excluded.verdict,
                note = excluded.note,
                updated_at = excluded.updated_at
            """,
            (dataset, str(alert_id), cleaned_verdict, cleaned_note, now_iso),
        )
        conn.commit()
    return {
        "dataset": dataset,
        "alert_id": str(alert_id),
        "verdict": cleaned_verdict,
        "note": cleaned_note,
        "updated_at": now_iso,
    }


def list_alert_feedback(dataset: str) -> dict[str, dict[str, Any]]:
    """Return saved live/demo alert triage verdicts keyed by alert_id."""
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT alert_id, verdict, note, updated_at FROM alert_feedback "
            "WHERE dataset = ? ORDER BY updated_at DESC",
            (dataset,),
        ).fetchall()
    return {
        str(row["alert_id"]): {
            "alert_id": str(row["alert_id"]),
            "verdict": str(row["verdict"]),
            "note": str(row["note"]),
            "updated_at": str(row["updated_at"]),
        }
        for row in rows
    }
