"""Operations plumbing: schema drift checks, quarantine, cache, storage caps."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .db import (
    add_quarantine,
    cache_stats,
    latest_runs,
    list_quarantine,
    list_snapshots,
)
from .normalize import from_iso, to_iso, utcnow
from .opsec import OpsecPolicy
from .part3_config import (
    ENABLE_SOCIAL_STUBS,
    ER_MODEL_VERSION,
    OPS_CACHE_TTL_SECONDS,
    PART3_STANDARD,
    SNAPSHOT_RETENTION_DAYS,
)

SCHEMA_VERSIONS = {
    "swpc_kp": {
        "schema_version": "swpc-planetary-kp-v1",
        "required": "JSON list of rows with time_tag and estimated_kp or kp_index",
    },
    "events": {"schema_version": "normalized-event-v1", "required": "five contract fields"},
    "claims": {"schema_version": "claim-v3-ics20601", "required": "Part 2 fields + Part 3 provenance fields"},
    "vertical_items": {"schema_version": "vertical-item-v1", "required": "source, external_id, item_type, observed_at"},
}
SWPC_SCHEMA_VERSION = "swpc-planetary-kp-v1"


def check_swpc_schema(payload: Any) -> dict[str, Any]:
    """Check the SWPC row shape before the normalizer touches it."""
    if not isinstance(payload, list):
        return {
            "ok": False,
            "schema_version": SWPC_SCHEMA_VERSION,
            "detail": "Expected a JSON list of Kp rows.",
        }
    if not payload:
        return {"ok": False, "schema_version": SWPC_SCHEMA_VERSION, "detail": "SWPC list is empty."}
    bad = 0
    for row in payload[:50]:
        if not isinstance(row, dict):
            bad += 1
            continue
        has_tag = bool(row.get("time_tag"))
        has_value = row.get("estimated_kp") is not None or row.get("kp_index") is not None
        if not (has_tag and has_value):
            bad += 1
    if bad:
        return {
            "ok": False,
            "schema_version": SWPC_SCHEMA_VERSION,
            "detail": f"{bad} of the first {min(50, len(payload))} rows lack time_tag or a Kp value.",
        }
    return {
        "ok": True,
        "schema_version": SWPC_SCHEMA_VERSION,
        "detail": "SWPC row shape matches the expected version.",
    }


def record_connector_ops(
    dataset: str,
    source: str,
    *,
    status: str,
    message: str,
    data: dict[str, Any] | None,
    raw_timestamp: str | None,
    fetched_at: datetime,
) -> None:
    """Quarantine silent schema drift and rate limits; do not hide them."""
    data = data or {}
    lowered = message.lower()
    if status == "error" and ("429" in message or "rate limit" in lowered or "too many requests" in lowered):
        add_quarantine(
            dataset,
            source,
            "rate_limit",
            message,
            raw_json={"status": status, "data": data},
            raw_timestamp=raw_timestamp,
            fetched_at=fetched_at,
        )
        return
    if source == "swpc_kp" and status == "ok" and data.get("schema_ok") is False:
        add_quarantine(
            dataset,
            source,
            "schema_drift",
            str(data.get("schema_detail") or "SWPC response shape changed."),
            raw_json={"schema_version": data.get("schema_version"), "data": data},
            raw_timestamp=raw_timestamp,
            fetched_at=fetched_at,
        )
    if status == "error" and data.get("http_status") == 429:
        add_quarantine(
            dataset,
            source,
            "rate_limit",
            message,
            raw_json={"http_status": 429},
            raw_timestamp=raw_timestamp,
            fetched_at=fetched_at,
        )


def _storage_payload(dataset: str, now: datetime) -> dict[str, Any]:
    snapshots = list_snapshots(dataset)
    total_bytes = sum(int(snap.get("bytes") or 0) for snap in snapshots)
    cutoff = now.timestamp() - SNAPSHOT_RETENTION_DAYS * 86400
    prunable = 0
    for snap in snapshots:
        try:
            if from_iso(snap["captured_at"]).timestamp() < cutoff:
                prunable += 1
        except (TypeError, ValueError):
            continue
    return {
        "separation": "Tabular history stays in SQLite tables. Heavy snapshot bytes are isolated in snapshots.content with a retention cap; WARC/raster blobs are not stored.",
        "snapshots_count": len(snapshots),
        "snapshots_bytes": total_bytes,
        "snapshot_retention_days": SNAPSHOT_RETENTION_DAYS,
        "snapshots_prunable": prunable,
        "prune_hint": "Call prune_snapshots(dataset, keep_days) or set SNAPSHOT_RETENTION_DAYS. No automatic deletion runs on read.",
        "events_retention": "Live events older than 7 days are pruned on each live ingest run; alerts are rebuilt from the latest lookback.",
    }


def ops_payload(dataset: str, *, now: datetime | None = None) -> dict[str, Any]:
    now = now or utcnow()
    runs = latest_runs(dataset)
    timestamps = []
    for run in runs:
        raw = run.get("raw_observed_at")
        fetched = run.get("fetched_at") or run.get("finished_at")
        lag = None
        if raw and fetched:
            try:
                lag = max(0, int((from_iso(fetched) - from_iso(raw)).total_seconds()))
            except (TypeError, ValueError):
                lag = None
        timestamps.append(
            {
                "source": run["source"],
                "status": run["status"],
                "raw_observed_at": raw,
                "fetched_at": fetched,
                "lag_seconds": lag,
                "message": run.get("message", ""),
            }
        )
    policy = OpsecPolicy()
    return {
        "schema_versions": SCHEMA_VERSIONS,
        "timestamps": timestamps,
        "quarantine": list_quarantine(dataset, limit=25),
        "cache": {**cache_stats(now), "default_ttl_seconds": OPS_CACHE_TTL_SECONDS},
        "storage": _storage_payload(dataset, now),
        "query_opsec": {
            **policy.route_for_sensitive(),
            "cache_key": "HMAC-SHA256 of method|url|body; raw target URLs are not stored",
            "export_rule": "Strip cookies, tokens, and auth headers from ArchiveBox/SingleFile exports before sharing.",
        },
        "feature_flags": {
            "enable_social_stubs": ENABLE_SOCIAL_STUBS,
            "er_model_version": ER_MODEL_VERSION,
            "provenance_standard": PART3_STANDARD,
        },
        "generated_at": to_iso(now),
    }
