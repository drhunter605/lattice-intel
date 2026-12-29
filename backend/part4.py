"""Part 4: final free additions and 2026 overrides on the shared Part 3 spine."""

from __future__ import annotations

import copy
from typing import Any

from .part3 import get_hub
from .part3_config import PART3_SOURCES
from .part4_adapters import (
    no_records_check,
    platform_payload,
    scope_boundary_payload,
    source_payload,
)
from .part4_config import (
    PART4_OVERRIDES,
    PART4_SOURCES,
    PART4_STANDARD,
    PART4_VERSION,
    SKIPPED_SOURCES,
)
from .config import SOURCE_CATALOG
from .normalize import to_iso, utcnow


def _register_payload() -> dict[str, Any]:
    by_status: dict[str, int] = {}
    by_module: dict[str, dict[str, int]] = {}
    for source in PART4_SOURCES:
        by_status[source["status"]] = by_status.get(source["status"], 0) + 1
        module = by_module.setdefault(source["module"], {})
        module[source["status"]] = module.get(source["status"], 0) + 1
    return {
        "total": len(PART4_SOURCES),
        "by_status": by_status,
        "by_module": by_module,
        "sources": PART4_SOURCES,
        "wired_note": (
            "No Part 4 external source is live. 30 rows are stubs and 2 are reference rows "
            "reused from Part 2/3. The only wired external check remains the Part 3 built-in "
            "snapshot SHA-256 path."
        ),
    }


def _overrides_payload() -> dict[str, Any]:
    overrides = copy.deepcopy(PART4_OVERRIDES)
    provider_count = sum(len(group.get("providers", [])) for group in overrides.values())  # type: ignore[union-attr]
    return {
        **overrides,
        "groups": len(overrides),
        "provider_count": provider_count,
        "skipped": SKIPPED_SOURCES,
        "skipped_count": len(SKIPPED_SOURCES),
    }


def _override_applied_in_config() -> list[dict[str, Any]]:
    """Read back the Part 1/3 registers to prove the overrides were applied."""
    part1 = {row["id"]: row for row in SOURCE_CATALOG}
    part3 = {row["id"]: row for row in PART3_SOURCES}
    checks = []
    adsb = part1.get("adsb_lol", {})
    checks.append(
        {
            "register": "Part 1 SOURCE_CATALOG",
            "id": "adsb_lol",
            "present": bool(adsb),
            "status": adsb.get("status", ""),
            "updated_note": "O" in str(adsb.get("license", "")) and "2026" in str(adsb.get("note", "")),
        }
    )
    for source_id in ("opensky", "adsb_fi", "avioadsb"):
        row = part1.get(source_id, {})
        checks.append(
            {
                "register": "Part 1 SOURCE_CATALOG",
                "id": source_id,
                "present": bool(row),
                "status": row.get("status", ""),
                "updated_note": "2026" in str(row.get("note", "")),
            }
        )
    uspto = part3.get("uspto_odp", {})
    checks.append(
        {
            "register": "Part 3 PART3_SOURCES",
            "id": "uspto_odp",
            "present": bool(uspto),
            "status": uspto.get("status", ""),
            "updated_note": "PatentsView" in str(uspto.get("note", "")),
        }
    )
    return checks


def _spine_payload(hub: dict[str, Any]) -> dict[str, Any]:
    er = hub.get("entity_resolution", {})
    provenance = hub.get("provenance", {})
    queue = hub.get("analyst_queue", {})
    deception = hub.get("deception", {})
    ais = hub.get("ais", {})
    ops = hub.get("ops", {})
    opsec = ops.get("query_opsec", {})
    cache = ops.get("cache", {})
    opsec_state = "allowed" if opsec.get("allowed") else "blocked"

    items = [
        {
            "id": "entity_resolution",
            "component": "Splink ER",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": (
                f"{er.get('profile_count', 0)} profiles -> {er.get('match_count', 0)} matches -> "
                f"{er.get('cluster_count', 0)} clusters"
            ),
            "detail": er.get("model_version", ""),
            "contributors": ["openaleph", "aleph_pro", "gem_ownership", "companies_house_uk", "canada_bods", "misp", "opencti"],
            "rule": (
                "Part 4 vault and registry rows become FollowTheMoney, PermID, or LEI profiles. "
                "The Part 3 Splink scorer and reversible clusters are unchanged. "
                "Match probabilities are estimates, not identity proof."
            ),
        },
        {
            "id": "provenance",
            "component": "ICS 206-01 provenance",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": (
                f"{provenance.get('claims_complete', 0)}/{provenance.get('claims_total', 0)} "
                f"claims complete ({provenance.get('completeness_pct', 0)}%)"
            ),
            "detail": provenance.get("standard", "ICS 206-01"),
            "contributors": [
                "openalex", "crossref", "semantic_scholar", "arxiv", "clinicaltrials_v2",
                "pubmed", "openfda", "world_bank", "hdx_hapi", "reliefweb",
                "gem_ownership", "climate_trace", "openaleph", "aleph_pro",
            ],
            "rule": (
                "Every Part 4 claim must carry the seven ICS 206-01 fields and at least one year "
                "of retention. AI/CV limits are required when a model touches the claim."
            ),
        },
        {
            "id": "ach_queue",
            "component": "Human ACH queue",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"{queue.get('open', 0)} open / {queue.get('total', 0)} queue items",
            "detail": "feedback: useful | false_positive | gap",
            "contributors": ["misp", "opencti", "openaleph", "aleph_pro", "gem_ownership"],
            "rule": (
                "Ambiguous conflicts between a leak hit, registry row, or IOC and existing claims "
                "go to the human queue. Intent is never auto-asserted."
            ),
        },
        {
            "id": "anti_spoofing",
            "component": "AIS anti-spoofing gate",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": (
                f"gate: {deception.get('status', 'unknown')}; "
                f"{len(ais.get('anomalies', []))} AIS anomalies"
            ),
            "detail": "denied dropout vs injected anomaly; gpsjam + SWPC Kp cross-check",
            "contributors": ["adsb_lol", "opensky", "adsb_fi", "avioadsb", "misp", "opencti"],
            "rule": (
                "ADS-B providers reuse the Part 3 gate. Denied vs injected classification and "
                "interference cross-check stay in one place. No ADS-B connector is live in v0.4, "
                "so no air track is scored."
            ),
        },
        {
            "id": "query_opsec",
            "component": "Query OPSEC + cache",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": (
                f"proxy lookup: {opsec_state}; cache rows: {cache.get('rows', 0)}; "
                f"quarantine rows: {len(ops.get('quarantine', []))}"
            ),
            "detail": "HMAC-SHA256 cache keys; sensitive lookup needs LATTICE_TARGET_PROXY",
            "contributors": ["all Part 4 platform and source slots"],
            "rule": (
                "Part 4 adapters do not add a second HTTP or cache wrapper. Any sensitive lookup "
                "uses the Part 3 OPSEC routing and HMAC cache. Exports still strip cookies and tokens."
            ),
        },
    ]
    return {
        "items": items,
        "reused_count": len(items),
        "note": (
            "Part 4 extends the Part 3 spine. It adds no second ER scorer, provenance schema, "
            "ACH queue, anti-spoofing gate, or query OPSEC wrapper."
        ),
        "hub_summary": hub.get("summary", {}),
        "deception": {
            "status": deception.get("status"),
            "interference": deception.get("interference", {}),
        },
        "query_opsec": opsec,
    }


def get_part4(mode: str = "demo") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    hub = get_hub(mode)
    platforms = platform_payload()
    sources = source_payload()
    scope = scope_boundary_payload()
    register = _register_payload()
    overrides = _overrides_payload()
    overrides["applied_checks"] = _override_applied_in_config()
    spine = _spine_payload(hub)
    configured_platforms = sum(1 for row in platforms if row.get("configured"))
    configured_sources = sum(1 for row in sources if row.get("configured"))
    records_returned = sum(len(row["result"].get("records", [])) for row in [*platforms, *sources, *scope])

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Part 4 adds no synthetic rows. Every Part 4 platform, source, and scope stub returns "
            "zero records. Shared-spine counts come from the synthetic Part 3 demo."
        )
    else:
        gaps.append(
            "No Part 4 OSS platform or free API is connected in v0.4. MISP, OpenCTI, OpenAleph, "
            "Aleph Pro, GEM, Climate TRACE, and every Part 4 source slot are stubs or reference rows."
        )
    gaps.append(
        "Part 4 has 0 new live connectors. Reuse MISP, OpenCTI, OpenAleph, GEM, and Climate TRACE "
        "before a custom rebuild; all are disabled here."
    )
    gaps.append(
        "Free-source access, quotas, and licences are recorded from the Part 4 specification. "
        "Verify current tiers and terms before a connector is enabled."
    )
    if not spine["query_opsec"].get("allowed"):
        gaps.append(
            "Query OPSEC is blocked until LATTICE_TARGET_PROXY is set. No sensitive Part 4 lookup "
            "is permitted."
        )

    return {
        "generated_at": to_iso(utcnow()),
        "mode": mode,
        "dataset_label": "Synthetic demo spine" if mode == "demo" else "Live public feeds spine",
        "synthetic": mode == "demo",
        "standard": PART4_STANDARD,
        "version_tag": PART4_VERSION,
        "summary": {
            "register_total": register["total"],
            "register_stubs": register["by_status"].get("stub", 0),
            "register_reference": register["by_status"].get("reference", 0),
            "register_wired": register["by_status"].get("wired", 0),
            "oss_platforms": len(platforms),
            "override_groups": overrides["groups"],
            "override_providers": overrides["provider_count"],
            "skipped_sources": overrides["skipped_count"],
            "scope_boundary_stubs": len(scope),
            "spine_reused": spine["reused_count"],
            "new_live_connectors": 0,
            "records_returned": records_returned,
            "configured_platform_slots": configured_platforms,
            "configured_source_slots": configured_sources,
            "stub_guard_ok": no_records_check(),
        },
        "oss_platforms": platforms,
        "register": register,
        "sources": sources,
        "overrides": overrides,
        "skipped": SKIPPED_SOURCES,
        "scope_boundary": scope,
        "spine": spine,
        "gaps": gaps,
        "caveats": [
            "A stub adapter returns no records. Missing data is an unknown, not a negative finding.",
            "Part 4 reuses OSS platforms; do not rebuild the core IOC graph, leak index, energy inventory, or emissions estimator.",
            "Structured products from Part 4 keep the Part 3 ICS 206-01 provenance and retention rules.",
            "ADS-B replacements are free-tier slots: adsb.lol, OpenSky Network, adsb.fi, and AvioADSB. None is polled here.",
            "PatentsView is shut down (2026-03-20). USPTO Open Data Portal is the only patent source.",
            "OpenCorporates is skipped because free access is narrow and paid access is costly. Use UK Companies House, Canada BODS, and GLEIF LEI.",
            "Out-of-scope paid feeds, proprietary telemetry, and automated strategic intent stay stubs. No substitute telemetry is mocked.",
        ],
    }
