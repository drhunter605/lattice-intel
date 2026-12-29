"""Part 5: free mosaic triangulation payload, join evaluator, and guardrails."""

from __future__ import annotations

from typing import Any

from .normalize import to_iso, utcnow
from .part3 import get_hub
from .part5_adapters import excluded_payload, no_records_check, source_payload
from .part5_config import (
    ALLOWED_ENTITY_TYPES,
    FORBIDDEN_ENTITY_TYPES,
    KP_STORM_THRESHOLD,
    NOTAM_SUPPRESS_STATUSES,
    PAID_OR_MANUAL_ONLY,
    PART5_CHANGES_2026,
    PART5_JOIN_PATTERNS,
    PART5_SOURCES,
    PART5_STANDARD,
    PART5_VERSION,
    VNP46_QUALITY_FLAGS,
)
from .part5_seed import build_demo_join_cases
from .tradecraft import get_tradecraft

ORTHOGONAL_PLANES = ["bureaucracy", "physics", "movement", "ownership"]


def orthogonal_gate(planes: list[dict[str, Any]]) -> dict[str, Any]:
    """Promote only when 2+ independent planes converge. Echoes do not count."""
    echo_records = [p for p in planes if p.get("echo_of") or p.get("syndicated")]
    independent = [
        p for p in planes
        if p.get("plane") in ORTHOGONAL_PLANES and not p.get("echo_of") and not p.get("syndicated")
    ]
    independent_planes = sorted({str(p["plane"]) for p in independent})
    unknown_planes = sorted(
        {
            str(p.get("plane"))
            for p in planes
            if p.get("plane") and p.get("plane") not in ORTHOGONAL_PLANES and not (p.get("echo_of") or p.get("syndicated"))
        }
    )
    groups = sorted({str(p.get("independent_group_id")) for p in independent if p.get("independent_group_id")})
    promoted = len(independent_planes) >= 2 and len(groups) >= 2
    if promoted:
        message = (
            f"{len(independent_planes)} independent planes converge "
            f"({', '.join(independent_planes)}) across {len(groups)} independent groups."
        )
    elif len(independent_planes) >= 2:
        message = (
            f"{len(independent_planes)} planes present but only {len(groups)} independent group(s). "
            "Echo syndication and shared sourcing do not satisfy the orthogonal gate."
        )
    else:
        message = (
            f"Only {len(independent_planes)} independent plane(s) present "
            f"({', '.join(independent_planes) or 'none'}). Promotion needs at least 2; "
            "echo syndication is excluded."
        )
    return {
        "promoted": promoted,
        "planes": independent_planes,
        "plane_count": len(independent_planes),
        "independent_groups": groups,
        "group_count": len(groups),
        "independent_records": len(independent),
        "echo_records_ignored": len(echo_records),
        "unknown_planes": unknown_planes,
        "min_planes": 2,
        "message": message,
    }


def mundane_cause_filter(candidate: dict[str, Any], *, global_kp: float | None = None) -> dict[str, Any]:
    """Run before escalation. Any mundane cause suppresses promotion."""
    reasons: list[str] = []
    checks: list[dict[str, Any]] = []

    quality_flag = candidate.get("vnp46_quality_flag")
    if quality_flag is None:
        checks.append({"check": "vnp46_quality_flag", "pass": None, "detail": "not provided"})
    else:
        label = VNP46_QUALITY_FLAGS.get(int(quality_flag), f"unknown flag {quality_flag}")
        good = int(quality_flag) == 0
        checks.append(
            {
                "check": "vnp46_quality_flag",
                "pass": good,
                "detail": f"Mandatory_Quality_Flag {quality_flag} ({label})",
            }
        )
        if not good:
            reasons.append(f"VNP46A2 Mandatory_Quality_Flag {quality_flag} ({label})")

    candidate_kp = candidate.get("kp_index")
    kp_value = candidate_kp if candidate_kp is not None else global_kp
    if kp_value is None:
        checks.append({"check": "swpc_kp", "pass": None, "detail": "no Kp state available"})
    else:
        kp_float = float(kp_value)
        quiet = kp_float < KP_STORM_THRESHOLD
        source = "candidate" if candidate_kp is not None else "Part 2 SWPC Kp"
        checks.append(
            {
                "check": "swpc_kp",
                "pass": quiet,
                "detail": f"Kp {kp_float:g} from {source}; threshold < {KP_STORM_THRESHOLD:g}",
            }
        )
        if not quiet:
            reasons.append(f"NOAA SWPC Kp spike (Kp {kp_float:g} >= {KP_STORM_THRESHOLD:g})")

    notam_status = candidate.get("notam_status")
    if notam_status is None:
        checks.append({"check": "notam_status", "pass": None, "detail": "not provided"})
    else:
        status = str(notam_status).lower()
        not_suppressed = status not in NOTAM_SUPPRESS_STATUSES
        checks.append(
            {
                "check": "notam_status",
                "pass": not_suppressed,
                "detail": f"N/R/C NOTAM status: {status}",
            }
        )
        if not not_suppressed:
            reasons.append(f"N/R/C NOTAM {status}")

    for field, label in (("maintenance_window", "Regional maintenance window"), ("regional_wind", "Regional wind window")):
        if candidate.get(field):
            checks.append({"check": field, "pass": False, "detail": label})
            reasons.append(label)
        else:
            checks.append({"check": field, "pass": None, "detail": "not provided"})

    return {
        "suppressed": bool(reasons),
        "reasons": reasons,
        "checks": checks,
        "quality_flag": quality_flag,
        "kp_value": kp_value,
        "notam_status": notam_status,
    }


def entity_scope_filter(candidate: dict[str, Any]) -> dict[str, Any]:
    """Allow entity targets only. Reject private-individual tracking dossiers."""
    allowed = set(ALLOWED_ENTITY_TYPES)
    forbidden = set(FORBIDDEN_ENTITY_TYPES)
    targets = candidate.get("targets") or []
    rejected: list[str] = []
    candidate_scope = str(candidate.get("scope", "")).lower()
    if candidate_scope in forbidden:
        rejected.append(candidate_scope)
    for target in targets:
        target_type = str(target.get("type", "")).lower()
        target_scope = str(target.get("scope", "")).lower()
        if target_scope in forbidden or target_type in forbidden or target_type not in allowed:
            rejected.append(target_type or target_scope or "unknown")
    if not targets:
        rejected.append("no_entity_targets")
    ok = bool(targets) and not rejected
    reason = (
        "Targets are entity scope only (facility, vessel, aircraft, spectrum, company, infrastructure)."
        if ok
        else "Rejected: entity scope only. Private-individual tracking dossiers are not allowed."
    )
    return {
        "ok": ok,
        "target_count": len(targets),
        "allowed_types": list(ALLOWED_ENTITY_TYPES),
        "forbidden_types": list(FORBIDDEN_ENTITY_TYPES),
        "rejected_types": sorted(set(rejected)),
        "reason": reason,
    }


def evaluate_case(
    candidate: dict[str, Any],
    *,
    global_kp: float | None = None,
    now: Any | None = None,
) -> dict[str, Any]:
    assessed_at = to_iso(now or utcnow())
    scope = entity_scope_filter(candidate)
    gate = orthogonal_gate(list(candidate.get("planes") or []))
    mundane = mundane_cause_filter(candidate, global_kp=global_kp)
    if not scope["ok"]:
        status = "scope_rejected"
        route = "rejected"
        reasons = [scope["reason"]]
    elif not gate["promoted"]:
        status = "needs_more_planes"
        route = "human_ach_queue"
        reasons = [gate["message"]]
    elif mundane["suppressed"]:
        status = "mundane_cause"
        route = "human_ach_queue"
        reasons = list(mundane["reasons"])
    else:
        status = "promoted"
        route = "analyst_review"
        reasons = [gate["message"], "No mundane cause found. Lead is promoted for analyst review only."]
    return {
        **candidate,
        "assessed_at": assessed_at,
        "status": status,
        "promoted": status == "promoted",
        "review_route": route,
        "intent_asserted": False,
        "scope": scope,
        "gate": gate,
        "mundane": mundane,
        "status_reasons": reasons,
        "suppression_reasons": mundane["reasons"] if mundane["suppressed"] else [],
    }


def evaluate_cases(
    cases: list[dict[str, Any]],
    *,
    global_kp: float | None = None,
    now: Any | None = None,
) -> list[dict[str, Any]]:
    evaluated = [evaluate_case(case, global_kp=global_kp, now=now) for case in cases]
    return sorted(evaluated, key=lambda c: (0 if c["status"] == "promoted" else 1, c["case_id"]))


def _register_payload() -> dict[str, Any]:
    by_status: dict[str, int] = {}
    by_module: dict[str, dict[str, int]] = {}
    by_plane: dict[str, int] = {}
    by_automation: dict[str, int] = {}
    for source in PART5_SOURCES:
        status = str(source["status"])
        by_status[status] = by_status.get(status, 0) + 1
        module = by_module.setdefault(str(source["module"]), {})
        module[status] = module.get(status, 0) + 1
        plane = str(source.get("plane", ""))
        by_plane[plane] = by_plane.get(plane, 0) + 1
        automation = str(source.get("automation", ""))
        by_automation[automation] = by_automation.get(automation, 0) + 1
    return {
        "total": len(PART5_SOURCES),
        "by_status": by_status,
        "by_module": by_module,
        "by_plane": by_plane,
        "by_automation": by_automation,
        "eligible_for_automation": sum(1 for s in PART5_SOURCES if s.get("eligible_for_automation")),
        "sources": PART5_SOURCES,
        "wired_note": (
            "No Part 5 source is polled in v0.5. 21 free-source stubs, 1 manual web form "
            "(FCC ELS/EAS), and 1 reference rule watch (BIS) return zero records. "
            "EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling."
        ),
    }


def _patterns_payload(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    output = []
    for pattern in PART5_JOIN_PATTERNS:
        pattern_cases = [case for case in cases if case.get("pattern") == pattern["id"]]
        output.append(
            {
                **pattern,
                "case_count": len(pattern_cases),
                "promoted_count": sum(1 for case in pattern_cases if case.get("promoted")),
                "suppressed_count": sum(1 for case in pattern_cases if case.get("status") == "mundane_cause"),
                "needs_more_planes_count": sum(1 for case in pattern_cases if case.get("status") == "needs_more_planes"),
                "case_ids": [case["case_id"] for case in pattern_cases],
            }
        )
    return output


def _guardrails_payload(
    cases: list[dict[str, Any]],
    tradecraft: dict[str, Any],
    global_kp: float | None,
) -> dict[str, Any]:
    kp_state = tradecraft.get("space_weather", {})
    return {
        "orthogonal_gate": {
            "min_planes": 2,
            "planes": ORTHOGONAL_PLANES,
            "rule": (
                "Promote only when at least 2 independent planes converge. "
                "Echo syndication does not count as a new plane, and independent groups must be distinct."
            ),
            "promoted": sum(1 for c in cases if c["status"] == "promoted"),
            "held_for_more_planes": sum(1 for c in cases if c["status"] == "needs_more_planes"),
        },
        "mundane_cause_filter": {
            "run_before_escalation": True,
            "rule": "Run before escalation. Any mundane cause suppresses promotion and routes the case to human review.",
            "vnp46_quality_flags": {str(key): value for key, value in VNP46_QUALITY_FLAGS.items()},
            "kp_threshold": KP_STORM_THRESHOLD,
            "kp_state": {
                "value": kp_state.get("kp"),
                "status": kp_state.get("status"),
                "storm": kp_state.get("storm"),
                "synthetic": kp_state.get("synthetic"),
                "source": kp_state.get("source", "NOAA SWPC Kp"),
                "supplied_global_kp": global_kp,
            },
            "notam_suppress_statuses": list(NOTAM_SUPPRESS_STATUSES),
            "other_checks": ["regional maintenance window", "regional wind"],
            "suppressed_in_demo": sum(1 for c in cases if c["status"] == "mundane_cause"),
            "suppression_reasons_in_demo": sorted(
                {reason for c in cases for reason in c.get("suppression_reasons", [])}
            ),
        },
        "entity_scope": {
            "allowed_types": list(ALLOWED_ENTITY_TYPES),
            "forbidden_types": list(FORBIDDEN_ENTITY_TYPES),
            "rule": "Entity scope only: facilities, vessels, aircraft, spectrum, companies, and infrastructure. Never private-individual tracking dossiers.",
            "accepted": sum(1 for c in cases if c["scope"]["ok"]),
            "rejected": sum(1 for c in cases if c["status"] == "scope_rejected"),
        },
        "local_cost": {
            "data_cost_usd": 0,
            "note": "Data is $0. Budget disk and bandwidth for HDF5, GeoParquet, and raster caches; clip downloads to AOIs.",
        },
    }


def _spine_payload(hub: dict[str, Any], tradecraft: dict[str, Any]) -> dict[str, Any]:
    er = hub.get("entity_resolution", {})
    provenance = hub.get("provenance", {})
    queue = hub.get("analyst_queue", {})
    deception = hub.get("deception", {})
    ais = hub.get("ais", {})
    ops = hub.get("ops", {})
    opsec = ops.get("query_opsec", {})
    cache = ops.get("cache", {})
    kp = tradecraft.get("space_weather", {})
    opsec_state = "allowed" if opsec.get("allowed") else "blocked"
    items = [
        {
            "id": "entity_resolution",
            "component": "Splink ER",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"{er.get('profile_count', 0)} profiles -> {er.get('match_count', 0)} matches -> {er.get('cluster_count', 0)} clusters",
            "detail": er.get("model_version", ""),
            "contributors": ["faa_aircraft_registry", "faa_nms", "adsb_lol", "trade_gov_csl", "uk_sanctions_list", "gem_ownership", "companies_house_uk"],
            "rule": "Testbed and evasion joins resolve to existing Part 2/3 entities by LEI, IMO, Mode S hex, and N-number. The Part 3 Splink scorer is unchanged; match probabilities are estimates, not identity proof.",
        },
        {
            "id": "provenance",
            "component": "ICS 206-01 provenance",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"{provenance.get('claims_complete', 0)}/{provenance.get('claims_total', 0)} claims complete ({provenance.get('completeness_pct', 0)}%)",
            "detail": provenance.get("standard", "ICS 206-01"),
            "contributors": ["fcc_els_eas", "sam_gov", "eu_ted_v3", "uk_find_a_tender", "nasa_tempo", "black_marble", "eia_v2", "epa_echo", "ohsome_v2"],
            "rule": "Promoted mosaic cases are draft leads only in v0.5. Before a case becomes a claim it must carry the seven ICS 206-01 fields and at least one year of retention.",
        },
        {
            "id": "ach_queue",
            "component": "Human ACH queue",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"{queue.get('open', 0)} open / {queue.get('total', 0)} queue items",
            "detail": "feedback: useful | false_positive | gap",
            "contributors": ["fcc_els_eas", "sam_gov", "eu_ted_v3", "uk_find_a_tender", "nga_msi", "faa_nms"],
            "rule": "Cases held for more planes or suppressed by a mundane cause stay with human review. Intent is never auto-asserted.",
        },
        {
            "id": "anti_spoofing",
            "component": "AIS anti-spoofing gate",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"gate: {deception.get('status', 'unknown')}; {len(ais.get('anomalies', []))} AIS anomalies",
            "detail": "denied dropout vs injected anomaly; Part 2 AIS/SAR references",
            "contributors": ["nga_msi", "faa_nms", "part2_ais", "part3_sar", "part3_ais_gate"],
            "rule": "Closure and evasion cases reuse the Part 3 denied/injected gate and Part 2 AIS/SAR inputs. Part 5 adds no second spoofing classifier; a dropout is not proof of spoofing.",
        },
        {
            "id": "query_opsec",
            "component": "Query OPSEC + cache",
            "owner": "Part 3",
            "status": "reused",
            "reused": True,
            "evidence": f"proxy lookup: {opsec_state}; cache rows: {cache.get('rows', 0)}; quarantine rows: {len(ops.get('quarantine', []))}",
            "detail": "HMAC-SHA256 cache keys; sensitive lookup needs LATTICE_TARGET_PROXY",
            "contributors": ["all Part 5 source slots"],
            "rule": "Part 5 adds no second HTTP or cache wrapper. Any future fetch uses the Part 3 OPSEC routing and HMAC cache. Exports still strip cookies and tokens.",
        },
        {
            "id": "space_weather_kp",
            "component": "SWPC Kp state",
            "owner": "Part 2",
            "status": "reused",
            "reused": True,
            "evidence": f"Kp {kp.get('kp', '—')} · {kp.get('status', 'unknown')} · {'synthetic demo' if kp.get('synthetic') else 'stored live state'}",
            "detail": "NOAA SWPC planetary K index; storm threshold >= 5",
            "contributors": ["swpc_kp", "nasa_tempo", "sentinel_5p", "black_marble"],
            "rule": "Part 2 SWPC Kp supplies the space-weather input to the Part 5 mundane-cause filter. A storm suppressant is a filter, not a finding; quiet Kp confirms nothing.",
        },
    ]
    return {
        "items": items,
        "reused_count": len(items),
        "note": "Part 5 extends the Part 2-4 spine. It adds no second provenance schema, ACH queue, spoofing gate, HTTP client, or OPSEC cache.",
        "hub_summary": hub.get("summary", {}),
        "space_weather": kp,
    }


def get_part5(mode: str = "demo") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    hub = get_hub(mode)
    tradecraft = get_tradecraft(mode)
    kp_state = tradecraft.get("space_weather", {})
    global_kp = kp_state.get("kp")
    raw_cases = build_demo_join_cases() if mode == "demo" else []
    cases = evaluate_cases(raw_cases, global_kp=global_kp)
    sources = source_payload()
    register = _register_payload()
    excluded = excluded_payload()
    patterns = _patterns_payload(cases)
    guardrails = _guardrails_payload(cases, tradecraft, global_kp)
    spine = _spine_payload(hub, tradecraft)
    records_returned = sum(len(row["result"].get("records", [])) for row in sources)

    gaps: list[str] = []
    if mode == "demo":
        gaps.append(
            "Part 5 demo cases are synthetic and prefixed 'Synthetic —'. They exercise join patterns and guardrails only; they are not live records or evidence of wrongdoing."
        )
        gaps.append(
            "No Part 5 source is polled in v0.5. 21 free-source stubs, 1 manual web form (FCC ELS/EAS), and 1 rule watch (BIS) return zero records. EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling."
        )
    else:
        gaps.append(
            "Live Part 5 has no cross-plane records. All 21 free-source stubs, the FCC manual web form slot, and the BIS rule watch return zero records."
        )
        gaps.append(
            "No join can be promoted without at least two independent plane records. No Part 5 source is polled in v0.5."
        )
        gaps.append(
            "EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap stay out of automated polling. They are stubs only and are never scraped, bought, or mocked."
        )
    gaps.append(
        "Local cost: data is $0. Budget disk and bandwidth for HDF5, GeoParquet, and raster caches, and clip downloads to AOIs."
    )
    if not (hub.get("ops", {}).get("query_opsec", {}) or {}).get("allowed"):
        gaps.append(
            "Query OPSEC is blocked until LATTICE_TARGET_PROXY is set. No sensitive Part 5 lookup is permitted."
        )

    summary = {
        "source_total": register["total"],
        "source_stubs": register["by_status"].get("stub", 0),
        "manual_sources": register["by_status"].get("manual", 0),
        "reference_sources": register["by_status"].get("reference", 0),
        "eligible_for_automation": register["eligible_for_automation"],
        "excluded_from_automation": len(PAID_OR_MANUAL_ONLY),
        "automated_polling_now": sum(1 for source in PART5_SOURCES if source.get("automated_polling")),
        "records_returned": records_returned,
        "join_patterns": len(patterns),
        "candidates": len(cases),
        "promoted": sum(1 for case in cases if case["status"] == "promoted"),
        "mundane_suppressed": sum(1 for case in cases if case["status"] == "mundane_cause"),
        "needs_more_planes": sum(1 for case in cases if case["status"] == "needs_more_planes"),
        "scope_rejected": sum(1 for case in cases if case["status"] == "scope_rejected"),
        "spine_reused": spine["reused_count"],
        "stub_guard_ok": no_records_check(),
    }

    return {
        "generated_at": to_iso(utcnow()),
        "mode": mode,
        "dataset_label": "Synthetic demo spine" if mode == "demo" else "Live public feeds spine",
        "synthetic": mode == "demo",
        "standard": PART5_STANDARD,
        "version_tag": PART5_VERSION,
        "summary": summary,
        "sources": sources,
        "register": register,
        "excluded_automation": excluded,
        "join_patterns": patterns,
        "candidates": cases,
        "guardrails": guardrails,
        "changes_2026": PART5_CHANGES_2026,
        "spine": spine,
        "gaps": gaps,
        "caveats": [
            "Two independent planes are required. Echo syndication does not count as a second plane.",
            "Mundane causes are checked before escalation: VNP46A2 Mandatory_Quality_Flag, SWPC Kp spikes, canceled/replaced NOTAMs, regional wind, and maintenance windows.",
            "Entity scope only: facilities, vessels, aircraft, spectrum, companies, and infrastructure. Private-individual tracking dossiers are rejected.",
            "A promoted mosaic lead is a review cue, not proof of intent or wrongdoing. Promotion does not write Part 1 alerts or Part 2 claims in v0.5.",
            "No Part 5 source is polled. 2026 changes, quotas, and licences are recorded from the Part 5 specification and were not independently verified against provider sites.",
            "EOG VNF/VBD, Google Popular Times, and Strava Global Heatmap are excluded from automated polling. Stub only; no scrape, paid lookup, or mock.",
        ],
    }
