"""Part 6 payload: rate limits, 30-minute cadence, cache and circuit state."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import INGEST_INTERVAL_SECONDS
from .db import (
    api_usage_latest,
    get_ingest_health,
    guard_cache_stats,
    init_db,
    list_api_usage,
    list_ingest_health,
)
from .normalize import from_iso, to_iso, utcnow
from .part6_config import (
    ACTIVE_REST_PROVIDER_IDS,
    BULK_DAILY_INTERVAL_SECONDS,
    BULK_DELTA_PROVIDER_IDS,
    BULK_DELTA_RULE,
    DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_RETRY_BASE_SECONDS,
    MIN_POLL_INTERVAL_SECONDS,
    PART6_GUARDRAILS,
    PART6_SCHEMA,
    PART6_STANDARD,
    PART6_VERSION,
    PROVIDER_CONFIGS,
    PROVIDERS,
    REQUIRED_ACTIVE_REST_RULES,
    REQUIRED_BULK_DELTA_RULES,
    validate_policy,
)


def _cadence_label(interval_seconds: int) -> str:
    if interval_seconds >= 7 * 24 * 3600:
        return "weekly bulk"
    if interval_seconds >= 24 * 3600:
        return "daily bulk"
    return f"{max(1, interval_seconds // 60)} min"


def _circuit_is_open(value: str | None, now: datetime) -> bool:
    if not value:
        return False
    try:
        return from_iso(value) > now
    except (TypeError, ValueError):
        return False


def provider_rows(now: datetime | None = None) -> list[dict[str, Any]]:
    """Merge static policy, persisted health, latest usage and cache counts."""
    now = now or utcnow()
    cache = guard_cache_stats(now)
    rows: list[dict[str, Any]] = []
    for policy in PROVIDERS:
        provider = str(policy["provider"])
        valid, detail = validate_policy(policy)
        health = get_ingest_health(provider)
        usage = api_usage_latest(provider)
        cache_entry = cache["by_provider"].get(provider, {"entries": 0, "bytes": 0})
        row = dict(policy)
        row.update(
            {
                "valid": valid,
                "validation": detail,
                "cadence_label": _cadence_label(int(policy["interval_seconds"])),
                "circuit_open_now": _circuit_is_open(
                    (health or {}).get("circuit_open_until")
                    or (usage or {}).get("circuit_open_until"),
                    now,
                ),
                "health": health,
                "usage": usage,
                "cache_entries": int(cache_entry.get("entries") or 0),
                "cache_bytes": int(cache_entry.get("bytes") or 0),
            }
        )
        rows.append(row)
    return rows


def get_part6(mode: str = "demo", *, now: datetime | None = None) -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    init_db()
    now = now or utcnow()
    rows = provider_rows(now)
    usage_log = list_api_usage()
    health = list_ingest_health()
    cache = guard_cache_stats(now)
    valid_rows = [row for row in rows if row["valid"] is True]
    invalid_rows = [row for row in rows if row["valid"] is not True]
    open_rows = [row for row in rows if row["circuit_open_now"]]
    effective_scheduler = max(MIN_POLL_INTERVAL_SECONDS, int(INGEST_INTERVAL_SECONDS))

    providers_by_id = {row["provider"]: row for row in rows}
    active_rule_rows = [
        {
            "name": name,
            "provider": provider,
            "interval_seconds": int(providers_by_id[provider]["interval_seconds"]),
            "mode": providers_by_id[provider]["mode"],
            "rule_group": providers_by_id[provider]["rule_group"],
        }
        for name, provider in REQUIRED_ACTIVE_REST_RULES.items()
    ]
    bulk_rule_rows = [
        {
            "name": name,
            "provider": provider,
            "interval_seconds": int(providers_by_id[provider]["interval_seconds"]),
            "mode": providers_by_id[provider]["mode"],
            "rule_group": providers_by_id[provider]["rule_group"],
        }
        for name, provider in REQUIRED_BULK_DELTA_RULES.items()
    ]

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Part 6 is a control-plane view. It shows guard configuration and local "
            "counters; rendering it does not poll any provider."
        )
    if not health:
        gaps.append(
            "No provider network attempts have been recorded yet. Start the scheduler "
            "or press Collect live to exercise the guard; providers without a valid "
            "rate-limit entry are refused before any network call."
        )
    if open_rows:
        names = ", ".join(str(row["provider"]) for row in open_rows)
        gaps.append(f"Circuit open in cooldown: {names}.")
    if not any(row["bulk_or_delta"] for row in rows):
        gaps.append("No bulk/delta provider is configured.")
    gaps.append(
        "Only NASA FIRMS, USGS, GDELT, IODA and NOAA SWPC are wired in v0.6. "
        "CourtListener, NVD, OpenSky, adsb.fi, URLhaus, EIA, UN Comtrade, Climate TRACE, "
        "PubMed, Semantic Scholar and the bulk feeds are policy rows only; no request is sent."
    )

    summary = {
        "version_tag": PART6_VERSION,
        "providers": len(rows),
        "active_rest_providers": len(ACTIVE_REST_PROVIDER_IDS),
        "bulk_delta_providers": len(BULK_DELTA_PROVIDER_IDS),
        "required_active_rest_rules": len(REQUIRED_ACTIVE_REST_RULES),
        "required_bulk_delta_rules": len(REQUIRED_BULK_DELTA_RULES),
        "poll_interval_seconds": MIN_POLL_INTERVAL_SECONDS,
        "min_poll_interval_seconds": MIN_POLL_INTERVAL_SECONDS,
        "scheduler_default_seconds": int(INGEST_INTERVAL_SECONDS),
        "scheduler_effective_seconds": effective_scheduler,
        "bulk_daily_seconds": BULK_DAILY_INTERVAL_SECONDS,
        "rate_limit_configs_valid": len(valid_rows),
        "missing_rate_limit_configs": len(invalid_rows),
        "fail_closed": True,
        "max_retries": DEFAULT_MAX_RETRIES,
        "retry_base_seconds": DEFAULT_RETRY_BASE_SECONDS,
        "circuit_cooldown_seconds": DEFAULT_CIRCUIT_COOLDOWN_SECONDS,
        "usage_rows": len(usage_log),
        "health_rows": len(health),
        "circuit_open_now": len(open_rows),
        "cache_entries": cache["entries"],
        "cache_fresh": cache["fresh"],
        "cache_bytes": cache["bytes"],
        "requests_logged": sum(int(row.get("req_count") or 0) for row in usage_log),
    }

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "synthetic": False,
        "control_plane": True,
        "version_tag": PART6_VERSION,
        "standard": PART6_STANDARD,
        "summary": summary,
        "cadence": {
            "baseline_seconds": MIN_POLL_INTERVAL_SECONDS,
            "baseline_label": "30 minutes",
            "scheduler_floor_seconds": MIN_POLL_INTERVAL_SECONDS,
            "scheduler_default_seconds": int(INGEST_INTERVAL_SECONDS),
            "scheduler_effective_seconds": effective_scheduler,
            "bulk_daily_seconds": BULK_DAILY_INTERVAL_SECONDS,
            "rest_rule": "Active REST polling runs at 1,800 seconds or greater.",
            "bulk_rule": "Bulk/delta feeds run once daily or weekly; never on the REST loop.",
            "active_rest_provider_ids": ACTIVE_REST_PROVIDER_IDS,
            "bulk_delta_provider_ids": BULK_DELTA_PROVIDER_IDS,
        },
        "guardrails": PART6_GUARDRAILS,
        "provider_rules": {
            "active_rest": active_rule_rows,
            "bulk_delta": bulk_rule_rows,
            "bulk_delta_rule": BULK_DELTA_RULE,
        },
        "providers": rows,
        "usage_log": usage_log,
        "health": health,
        "cache": cache,
        "schema": PART6_SCHEMA,
        "gaps": gaps,
        "caveats": [
            "The guard does not make a source safe to use or grant a licence. It only paces and records outbound calls.",
            "Cache entries store response bodies and ETag/Last-Modified values; provider terms still apply.",
            "A 304 Not Modified reuses the stored payload with zero new body bytes.",
            "A circuit breaker pauses only the failing provider; other providers continue.",
            "Fail closed: a provider without a valid rate-limit entry is refused before any network call.",
        ],
    }
