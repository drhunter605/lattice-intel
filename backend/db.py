"""SQLite persistence for normalized events, alerts, and ingest runs."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from typing import Any, Iterable

from .config import DB_PATH, SOURCE_BY_ID, source_name
from .models import ClaimRecord, EntityRecord, LinkRecord, NormalizedEvent, SnapshotRecord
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
                PRIMARY KEY (dataset, kind)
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
        for table in ("entities", "links", "snapshots", "claims", "ach_cases", "environment_state"):
            conn.execute(f"DELETE FROM {table} WHERE dataset = ?", (dataset,))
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
                    ach_scores_json, tags_json, observed_at, source_label, url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                    url = excluded.url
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
) -> None:
    with closing(_connect()) as conn:
        conn.execute(
            """
            INSERT INTO environment_state (
                dataset, kind, observed_at, value_json, source, message
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(dataset, kind) DO UPDATE SET
                observed_at = excluded.observed_at,
                value_json = excluded.value_json,
                source = excluded.source,
                message = excluded.message
            """,
            (
                dataset,
                kind,
                to_iso(observed_at),
                json.dumps(value, ensure_ascii=False, default=str),
                source,
                message[:500],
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
