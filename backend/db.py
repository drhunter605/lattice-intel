"""SQLite persistence for normalized events, alerts, and ingest runs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any, Iterable

from .config import DB_PATH, SOURCE_BY_ID, source_name
from .models import NormalizedEvent
from .normalize import freshness_seconds, from_iso, to_iso, utcnow


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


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
                window_start TEXT NOT NULL,
                window_end TEXT NOT NULL,
                created_at TEXT NOT NULL,
                radius_km REAL NOT NULL DEFAULT 50,
                window_hours REAL NOT NULL DEFAULT 6
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_dataset
                ON alerts (dataset, tier, score DESC);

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
                message TEXT NOT NULL DEFAULT ''
            );
            CREATE INDEX IF NOT EXISTS idx_runs_dataset
                ON ingest_runs (dataset, id DESC);

            CREATE TABLE IF NOT EXISTS meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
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
                    location_precision, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    raw_json = excluded.raw_json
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
) -> list[dict[str, Any]]:
    now = now or utcnow()
    since = to_iso(now - timedelta(hours=since_hours))
    with closing(_connect()) as conn:
        rows = conn.execute(
            """
            SELECT * FROM events
            WHERE dataset = ? AND observed_at >= ?
            ORDER BY observed_at DESC
            LIMIT ?
            """,
            (dataset, since, limit),
        ).fetchall()
    return [_event_from_row(row, now) for row in rows]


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
        conn.execute("DELETE FROM ingest_runs WHERE dataset = ?", (dataset,))
        conn.commit()


def delete_alert_rows(dataset: str) -> None:
    with closing(_connect()) as conn:
        conn.execute("DELETE FROM alerts WHERE dataset = ?", (dataset,))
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
                    score_breakdown_json, window_start, window_end, created_at,
                    radius_km, window_hours
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    alert["window_start"],
                    alert["window_end"],
                    to_iso(now),
                    alert.get("radius_km", 50),
                    alert.get("window_hours", 6),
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
    return data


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
        events.sort(key=lambda item: item["observed_at"], reverse=True)
        alert["events"] = events
        alert["source_names"] = [source_name(source_id) for source_id in alert["sources"]]
        alerts.append(alert)
    return alerts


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
) -> None:
    duration_ms = max(0, int((finished_at - started_at).total_seconds() * 1000))
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO ingest_runs (
                dataset, source, started_at, finished_at, status,
                fetched, stored, duration_ms, message
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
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
