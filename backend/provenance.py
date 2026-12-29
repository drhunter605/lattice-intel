"""Provenance standard (ICS 206-01 style) for Part 2 claims.

Every claim should state who produced it, what it says in one line, where the
permanent copy lives, how long it is retained, its archive hash, the likely
bias, and the limits of any LLM or CV model involved.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Iterable

from .normalize import from_iso, utcnow
from .part3_config import MIN_RETENTION_DAYS, PART3_STANDARD

PROVENANCE_FIELDS = [
    "src_descriptor",
    "summary_statement",
    "permanent_url_or_store",
    "retained_until",
    "archive_hash",
    "bias_note",
    "ai_model_limits",
]
REQUIRED_TEXT_FIELDS = [
    "src_descriptor",
    "summary_statement",
    "permanent_url_or_store",
    "archive_hash",
    "bias_note",
]
AI_LIMIT_FIELDS = ["model_version", "confidence", "fitness"]
AI_TAGS = {"ai_assisted", "cv_classifier", "llm_assisted", "asr", "ocr"}


def retention_ok(claim: dict[str, Any]) -> bool:
    """True when retained_until is at least one year after observation."""
    retained = claim.get("retained_until")
    if not retained:
        return False
    try:
        until = from_iso(retained)
        observed = from_iso(claim["observed_at"])
    except (TypeError, ValueError, KeyError):
        return False
    return until >= observed + timedelta(days=MIN_RETENTION_DAYS)


def ai_limits_ok(claim: dict[str, Any]) -> bool:
    limits = claim.get("ai_model_limits") or {}
    tags = set(claim.get("tags") or [])
    requires_limits = bool(tags & AI_TAGS) or bool(limits)
    if not requires_limits:
        return True
    if not isinstance(limits, dict):
        return False
    return all(str(limits.get(key, "")).strip() for key in AI_LIMIT_FIELDS)


def evaluate_claim(claim: dict[str, Any], now: datetime | None = None) -> dict[str, Any]:
    missing = [field for field in REQUIRED_TEXT_FIELDS if not str(claim.get(field) or "").strip()]
    retained = str(claim.get("retained_until") or "").strip()
    if not retained:
        missing.append("retained_until")
    retention = retention_ok(claim)
    ai_applicable = bool(set(claim.get("tags") or []) & AI_TAGS) or bool(claim.get("ai_model_limits"))
    ai_ok = ai_limits_ok(claim)
    if ai_applicable and not ai_ok:
        missing.append("ai_model_limits")
    issues: list[str] = []
    if retained and not retention:
        issues.append(
            f"retained_until is shorter than {MIN_RETENTION_DAYS} days after observed_at"
        )
    if ai_applicable and not ai_ok:
        issues.append("ai_model_limits needs model_version, confidence, and fitness")
    archive_hash = str(claim.get("archive_hash") or "").strip()
    snapshot_hash = str(claim.get("snapshot_hash") or "").strip()
    hash_matches_snapshot = bool(archive_hash and snapshot_hash and archive_hash == snapshot_hash)
    now = now or utcnow()
    days_left = None
    if retained:
        try:
            days_left = max(0, (from_iso(retained) - now).days)
        except (TypeError, ValueError):
            days_left = None
    return {
        "claim_id": claim["claim_id"],
        "entity_id": claim.get("entity_id"),
        "complete": not missing and not issues,
        "missing": missing,
        "issues": issues,
        "retention_ok": retention,
        "retention_days_left": days_left,
        "ai_applicable": ai_applicable,
        "ai_limits_ok": ai_ok,
        "hash_matches_snapshot": hash_matches_snapshot,
        "src_descriptor": claim.get("src_descriptor", ""),
        "summary_statement": claim.get("summary_statement", ""),
        "permanent_url_or_store": claim.get("permanent_url_or_store", ""),
        "retained_until": claim.get("retained_until"),
        "archive_hash": archive_hash,
        "bias_note": claim.get("bias_note", ""),
        "ai_model_limits": claim.get("ai_model_limits") or {},
    }


def summarize_provenance(
    claims: Iterable[dict[str, Any]],
    *,
    bottom_line_claim_ids: Iterable[str] = (),
    now: datetime | None = None,
) -> dict[str, Any]:
    claim_list = list(claims)
    bottom_line = set(bottom_line_claim_ids)
    rows = [evaluate_claim(claim, now=now) for claim in claim_list]
    for row in rows:
        row["bottom_line"] = row["claim_id"] in bottom_line
    complete = sum(1 for row in rows if row["complete"])
    bottom_rows = [row for row in rows if row["bottom_line"]]
    bottom_ok = bool(bottom_rows) and all(row["complete"] and row["retention_ok"] for row in bottom_rows)
    return {
        "standard": PART3_STANDARD,
        "fields": list(PROVENANCE_FIELDS),
        "min_retention_days": MIN_RETENTION_DAYS,
        "claims": rows,
        "claims_total": len(rows),
        "claims_complete": complete,
        "all_complete": bool(rows) and complete == len(rows),
        "bottom_line_claim_ids": sorted(bottom_line),
        "bottom_line_retention_ok": bottom_ok,
        "completeness_pct": round((complete / len(rows)) * 100, 1) if rows else 0.0,
        "note": (
            "Provenance fields describe the record, not its truth. A complete claim can "
            "still be wrong. AI/CV limits are required for any classifier-assisted claim."
        ),
    }
