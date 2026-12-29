"""Part 3 hub payload: verticals, hard-gap adapters, ER, AIS gate, triggers, ops."""

from __future__ import annotations

import hashlib
from typing import Any

from .adapters import ADAPTERS, connector_stub_payload, hard_gap_payload
from .adversarial import evaluate_deception
from .db import (
    get_analyst_item,
    get_environment_state,
    list_ais_anomalies,
    list_ais_points,
    list_analyst_items,
    list_entity_timeline,
    list_vertical_items,
    update_analyst_feedback,
    upsert_entity_timeline,
)
from .entity_resolution import er_payload, run_entity_resolution, seed_profiles_from_entities
from .normalize import to_iso, utcnow
from .ops import ops_payload
from .part3_config import (
    ER_LINK_THRESHOLD,
    ER_MATCH_THRESHOLD,
    ER_MODEL_VERSION,
    PART3_SOURCES,
    PART3_STANDARD,
    PRIVATE_LAYER_DIR,
    SNAPSHOT_RETENTION_DAYS,
)
from .part3_seed import ensure_conflict_queue
from .provenance import evaluate_claim, summarize_provenance
from .tradecraft import build_tradecraft_payload

FEEDBACK_VALUES = ["useful", "false_positive", "gap"]
BOTTOM_LINE_TAGS = {"cable_proximity", "sanctions_match"}
SOURCE_BY_ID = {source["id"]: source for source in PART3_SOURCES}


def _vr(item: dict[str, Any]) -> str:
    return f"{item['source']}:{item['external_id']}"


def _corridors(items: list[dict[str, Any]]) -> set[str]:
    return {str(item["body"].get("corridor")) for item in items if item["body"].get("corridor")}


def _trigger(
    trigger_id: str,
    name: str,
    domain: str,
    *,
    triggered: bool,
    status: str,
    message: str,
    reasons: list[str],
    evidence: list[dict[str, Any]] | None = None,
    missing: list[str] | None = None,
) -> dict[str, Any]:
    return {
        "id": trigger_id,
        "name": name,
        "domain": domain,
        "status": status,
        "triggered": triggered,
        "message": message,
        "reasons": reasons,
        "missing": missing or [],
        "evidence": evidence or [],
        "evidence_claim_ids": [],
        "not_proof": True,
    }


def evaluate_supply_chain(items: list[dict[str, Any]]) -> dict[str, Any]:
    """USACE LPMS lock outage/queue + USGS WDFN stage anomaly + trade flow."""
    trigger_id, name, domain = "supply-chain-choke", "Supply-chain choke", "supply_chain"
    if not items:
        return _trigger(
            trigger_id, name, domain,
            triggered=False, status="no-data",
            message="No vertical records. The trigger is exercised in Demo mode on synthetic data.",
            reasons=[],
        )
    lock_items = [
        item for item in items
        if item["source"] == "usace_lpms"
        and item["item_type"] == "lock_outage"
        and (
            str(item["body"].get("status", "")).lower() in {"outage", "closed", "closure", "queue_spike"}
            or float(item["body"].get("queue_hours") or 0) >= 8
        )
    ]
    stage_items = [
        item for item in items
        if item["source"] == "usgs_wdfn"
        and (
            abs(float(item["body"].get("stage_anomaly_m") or 0)) >= 1.0
            or abs(float(item["body"].get("z_score") or 0)) >= 3.0
        )
    ]
    flow_items = [
        item for item in items
        if item["source"] in {"un_comtrade", "census_trade", "comtrade"}
        and abs(float(item["body"].get("change_pct") or 0)) >= 20
    ]
    missing = []
    if not lock_items:
        missing.append("USACE LPMS lock outage or queue spike")
    if not stage_items:
        missing.append("USGS WDFN stage anomaly")
    if not flow_items:
        missing.append("Comtrade/Census commodity flow shift")
    shared = _corridors(lock_items) & _corridors(stage_items) & _corridors(flow_items)
    if missing:
        return _trigger(
            trigger_id, name, domain,
            triggered=False, status="partial",
            message="Some supply-chain inputs are present but the corridor is not fully covered.",
            reasons=[f"Missing: {', '.join(missing)}."],
            evidence=[_vr(i) for i in [*lock_items, *stage_items, *flow_items]],
            missing=missing,
        )
    if not shared:
        return _trigger(
            trigger_id, name, domain,
            triggered=False, status="partial",
            message="All three inputs exist but do not name a shared corridor.",
            reasons=["Lock, gauge, and trade records do not share a corridor value."],
            evidence=[_vr(i) for i in [*lock_items, *stage_items, *flow_items]],
            missing=["shared corridor"],
        )
    corridor = sorted(shared)[0]
    evidence = [_vr(i) for i in [*lock_items, *stage_items, *flow_items]]
    lock = lock_items[0]["body"]
    stage = stage_items[0]["body"]
    flow = flow_items[0]["body"]
    return _trigger(
        trigger_id, name, domain,
        triggered=True, status="triggered",
        message=f"Alert corridor exposure for {corridor}: lock outage/queue, river-stage anomaly, and trade shift align.",
        reasons=[
            f"Lock {lock.get('lock_id', '?')} status {lock.get('status', '?')} with queue {lock.get('queue_hours', '?')} h.",
            f"Gauge stage anomaly {stage.get('stage_anomaly_m', '?')} m (z={stage.get('z_score', '?')}).",
            f"Trade flow change {flow.get('change_pct', '?')}% in HS-{flow.get('hs2', '?')}.",
            "Corridor exposure is a cue for human review; it does not assign cause.",
        ],
        evidence=evidence,
    )


def evaluate_cyber_physical(
    items: list[dict[str, Any]],
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Ransomware victim in Energy/Water/Defense + KEV/CVE exposure + IODA dip."""
    trigger_id, name, domain = "cyber-to-physical", "Cyber-to-physical", "cyber_physical"
    events = events or []
    victims = [
        item for item in items
        if item["source"] == "ransomware_live"
        and item["item_type"] == "victim"
        and str(item["body"].get("sector", "")) in {"Energy", "Water", "Defense", "Water Utilities", "Defense Industrial Base"}
    ]
    if not items and not any(event.get("source") == "ioda" for event in events):
        return _trigger(
            trigger_id, name, domain,
            triggered=False, status="no-data",
            message="No vertical records. The trigger is exercised in Demo mode on synthetic data.",
            reasons=[],
        )
    victim_cves = {str(item["body"].get("cve")) for item in victims if item["body"].get("cve")}
    victim_corridors = _corridors(victims)
    exposure_items = [
        item for item in items
        if item["source"] in {"cisa_kev", "nvd_cve"}
        and (
            not victim_cves
            or str(item["body"].get("cve")) in victim_cves
        )
    ]
    ioda_items = [item for item in items if item["source"] == "ioda" and item["item_type"] == "bgp_dip"]
    ioda_events = [event for event in events if event.get("source") == "ioda"]
    missing = []
    if not victims:
        missing.append("ransomware.live victim in Energy/Water/Defense")
    if not exposure_items:
        missing.append("CISA KEV or NVD CVE exposure match")
    if not ioda_items and not ioda_events:
        missing.append("IODA-style outage dip")
    if missing:
        if not victims and not exposure_items and not ioda_items and not ioda_events:
            status = "partial"
        else:
            status = "partial"
        return _trigger(
            trigger_id, name, domain,
            triggered=False, status=status,
            message="Some cyber-to-physical inputs are present but the chain is incomplete.",
            reasons=[f"Missing: {', '.join(missing)}."],
            evidence=[_vr(i) for i in [*victims, *exposure_items, *ioda_items]],
            missing=missing,
        )
    cve = sorted(victim_cves)[0] if victim_cves else ""
    evidence = [_vr(i) for i in [*victims, *exposure_items, *ioda_items]]
    dip_text = (
        f"{len(ioda_items)} IODA vertical dip record(s)"
        if ioda_items
        else f"{len(ioda_events)} IODA event record(s)"
    )
    return _trigger(
        trigger_id, name, domain,
        triggered=True, status="triggered",
        message=f"Elevate to human triage: {victims[0]['body'].get('sector')} victim + CVE exposure + connectivity dip.",
        reasons=[
            f"Ransomware victim in {victims[0]['body'].get('sector')}: {victims[0]['body'].get('victim')}.",
            f"KEV/NVD exposure records for {cve or 'the victim'} ({len(exposure_items)} item(s)).",
            f"{dip_text}.",
            "The chain is a triage cue; attribution and intent require a human analyst.",
        ],
        evidence=evidence,
    )


def _entity_matches_item(entity: dict[str, Any], item: dict[str, Any]) -> bool:
    body = item["body"]
    if entity["entity_id"] in (body.get("entity_ids") or []):
        return True
    refs = {str(ref).strip().upper() for ref in (body.get("entity_refs") or []) if ref}
    identifiers = {str(value).strip().upper() for value in (entity.get("identifiers") or {}).values() if value}
    return bool(refs & identifiers)


def evaluate_regulatory(
    dataset: str,
    items: list[dict[str, Any]],
    entities: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """CourtListener docket + eCFR rule + LegiScan bill touching LEI/CIK entity."""
    trigger_id, name, domain = "regulatory-presignal", "Regulatory pre-signal", "regulatory"
    if not items:
        return (
            _trigger(
                trigger_id, name, domain,
                triggered=False, status="no-data",
                message="No vertical records. The trigger is exercised in Demo mode on synthetic data.",
                reasons=[],
            ),
            [],
        )
    regulatory_items = [item for item in items if item["source"] in {"courtlistener", "ecfr", "legiscan"}]
    timeline: list[dict[str, Any]] = []
    tracked: list[dict[str, Any]] = []
    for entity in entities:
        matched = [item for item in regulatory_items if _entity_matches_item(entity, item)]
        if not matched:
            continue
        by_source = {item["source"] for item in matched}
        tracked.append(
            {
                "entity_id": entity["entity_id"],
                "entity_name": entity["name"],
                "sources": sorted(by_source),
                "item_count": len(matched),
                "identifiers": entity.get("identifiers") or {},
                "complete": {"courtlistener", "ecfr", "legiscan"}.issubset(by_source),
                "evidence": [_vr(item) for item in matched],
            }
        )
        for item in matched:
            digest = hashlib.sha1(f"{item['source']}|{item['external_id']}|{entity['entity_id']}".encode()).hexdigest()[:10]
            published = item.get("published_at") or item.get("observed_at") or ""
            timeline.append(
                {
                    "entry_id": f"tl-{digest}",
                    "entity_id": entity["entity_id"],
                    "source": item["source"],
                    "event_date": str(published)[:10],
                    "title": item["title"],
                    "url": item["url"],
                    "detail": {
                        "item_type": item["item_type"],
                        "external_id": item["external_id"],
                        "standards": PART3_STANDARD,
                        "synthetic": bool(item["body"].get("synthetic")),
                    },
                }
            )
    if timeline:
        upsert_entity_timeline(dataset, timeline)
    complete = [entry for entry in tracked if entry["complete"]]
    missing = []
    source_names = {"courtlistener": "CourtListener docket", "ecfr": "eCFR rule", "legiscan": "LegiScan bill"}
    if not regulatory_items:
        missing.append("regulatory vertical records")
    elif not tracked:
        missing.append("tracked LEI/CIK entity hit")
    elif not complete:
        present = set().union(*(entry["sources"] for entry in tracked))
        missing.extend(label for source, label in source_names.items() if source not in present)
    if complete:
        entity_names = ", ".join(entry["entity_name"] for entry in complete)
        return (
            _trigger(
                trigger_id, name, domain,
                triggered=True, status="triggered",
                message=f"Appended to entity timeline: docket, rule, and bill all touch {entity_names}.",
                reasons=[
                    f"Tracked entity matched docket + rule + bill ({', '.join(sorted(complete[0]['sources']))}).",
                    f"Timeline entries appended: {len(timeline)} (idempotent by entry_id).",
                    "A pending docket, rule, or bill is a pre-signal, not an outcome.",
                ],
                evidence=[ev for entry in complete for ev in entry["evidence"]],
            ),
            timeline,
        )
    return (
        _trigger(
            trigger_id, name, domain,
            triggered=False, status="partial",
            message="Regulatory records exist but no tracked entity has the full docket + rule + bill set.",
            reasons=[f"Missing: {', '.join(missing)}." if missing else "No complete regulatory set."],
            evidence=[_vr(item) for item in regulatory_items if item["source"] in {"courtlistener", "ecfr", "legiscan"}],
            missing=missing,
        ),
        timeline,
    )


def _deception_trigger(claims: list[dict[str, Any]], anomalies: list[dict[str, Any]], links: list[dict[str, Any]], gpsjam_state: dict[str, Any] | None, space_weather: dict[str, Any]) -> dict[str, Any]:
    gate = evaluate_deception(claims, anomalies, links=links, gpsjam_state=gpsjam_state, space_weather=space_weather)
    evidence_claim_ids = [
        claim["claim_id"] for claim in claims
        if "unmatched_sar" in (claim.get("tags") or []) or "sanctions_match" in (claim.get("tags") or [])
    ]
    status = {
        "clear": "clear",
        "interference_affected": "downgraded",
        "dropout_only": "dropout_only",
        "high_priority_review": "high_priority_review",
        "partial": "partial",
    }.get(gate["status"], gate["status"])
    return {
        **gate,
        "domain": "deception",
        "status": status,
        "evidence": [anomaly["anomaly_id"] for anomaly in anomalies] + evidence_claim_ids,
        "evidence_claim_ids": evidence_claim_ids,
        "missing": gate.get("missing", []),
        "kpler_note": gate.get("kpler_note", ""),
    }


def _register_payload() -> dict[str, Any]:
    by_status: dict[str, int] = {}
    by_module: dict[str, dict[str, int]] = {}
    for source in PART3_SOURCES:
        by_status[source["status"]] = by_status.get(source["status"], 0) + 1
        module = by_module.setdefault(source["module"], {})
        module[source["status"]] = module.get(source["status"], 0) + 1
    return {
        "total": len(PART3_SOURCES),
        "by_status": by_status,
        "by_module": by_module,
        "sources": PART3_SOURCES,
        "wired_note": "Only snapshot_sha256 is wired. All other Part 3 sources are stubs, reference-only, empty hooks, or private layer slots.",
    }


def _source_name(source_id: str) -> str:
    return SOURCE_BY_ID.get(source_id, {}).get("name", source_id.replace("_", " "))


def _vertical_payload(items: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        grouped.setdefault(item["source"], []).append(item)
    groups = [
        {
            "source": source,
            "source_name": _source_name(source),
            "register_status": SOURCE_BY_ID.get(source, {}).get("status", "synthetic demo"),
            "count": len(records),
            "items": records,
        }
        for source, records in sorted(grouped.items())
    ]
    return {
        "total": len(items),
        "source_count": len(groups),
        "groups": groups,
        "label_note": "Demo records are synthetic and prefixed 'Synthetic —'. Live vertical records are absent until a real adapter is enabled.",
    }


def get_hub(mode: str = "demo") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    now = utcnow()
    trade = build_tradecraft_payload(mode)
    dataset = mode
    claims = trade["claims"]
    entities = trade["entities"]
    links = trade["links"]
    space_weather = trade["space_weather"]
    gaps = list(trade.get("gaps", []))

    ensure_conflict_queue(dataset, claims, entities, links)
    items = list_vertical_items(dataset)
    queue = list_analyst_items(dataset)
    points = list_ais_points(dataset)
    anomalies = list_ais_anomalies(dataset)
    gpsjam_state = get_environment_state(dataset, "gpsjam")
    deception = _deception_trigger(claims, anomalies, links, gpsjam_state, space_weather)
    supply = evaluate_supply_chain(items)
    cyber = evaluate_cyber_physical(items, trade.get("events", []))
    regulatory, _timeline = evaluate_regulatory(dataset, items, entities)
    triggers = [supply, cyber, regulatory, deception]

    provenance = summarize_provenance(
        claims,
        bottom_line_claim_ids=[claim["claim_id"] for claim in claims if set(claim.get("tags") or []) & BOTTOM_LINE_TAGS],
        now=now,
    )

    er = er_payload(dataset)
    timeline = list_entity_timeline(dataset)
    ops = ops_payload(dataset, now=now)
    register = _register_payload()
    gaps_triggered = sum(1 for trigger in triggers if trigger["triggered"])
    open_queue = sum(1 for item in queue if item.get("status") == "open")

    if mode == "demo":
        gaps.insert(
            0,
            "Part 3 Hub demo is synthetic: vertical items, ER alias profiles, AIS track points/anomalies, gpsjam state, analyst queue, and timeline are illustrative, not real records.",
        )
        gaps.append(
            "External Part 3 sources are not polled in v0.3. Only the built-in snapshot SHA-256 is wired; hard-gap adapters return stub results with no records."
        )
    else:
        gaps.insert(
            0,
            "Live Hub has no Part 3 vertical records, AIS tracks, or ER alias profiles unless a real adapter or private layer is enabled. Stub adapters return no records.",
        )
        gaps.insert(
            1,
            "Only the built-in snapshot SHA-256 check is wired. CourtListener, LegiScan, eCFR, ransomware.live, CISA KEV, NVD, USACE LPMS, USGS WDFN, Comtrade, and FCC ULS are not polled in v0.3.",
        )
        if not queue:
            gaps.insert(2, "Analyst queue is empty: no ambiguous multi-source claims are stored in live mode.")
        gaps.append(
            "Kpler spoofing-before-sanctions figure (36.3% of 2025–2026 sample) is cited from the Part 3 specification and was not independently verified here."
        )
    if not er.get("profile_count"):
        gaps.append("Entity resolution has no stored profiles in this mode. Run POST /api/entity-resolution/run?mode=live to score stored entities, if any.")
    if deception.get("interference", {}).get("expected"):
        gaps.append("AIS deception gate is downgraded to interference_affected because gpsjam or SWPC Kp shows interference.")

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": "Synthetic demo" if mode == "demo" else "Live public feeds",
        "synthetic": mode == "demo",
        "standard": PART3_STANDARD,
        "version_tag": "Pt 3 / v0.3",
        "summary": {
            "vertical_items": len(items),
            "provenance_complete": provenance["claims_complete"],
            "provenance_total": provenance["claims_total"],
            "provenance_pct": provenance["completeness_pct"],
            "er_profiles": er["profile_count"],
            "er_matches": er["match_count"],
            "er_clusters": er["cluster_count"],
            "queue_open": open_queue,
            "queue_total": len(queue),
            "triggers_fired": gaps_triggered,
            "triggers_total": len(triggers),
            "quarantine_count": len(ops["quarantine"]),
            "cache_rows": ops["cache"]["rows"],
            "hard_gaps": len(hard_gap_payload()),
            "register_total": register["total"],
            "register_wired": register["by_status"].get("wired", 0),
            "source_stubs": len(connector_stub_payload()),
        },
        "provenance": provenance,
        "claims": [
            {
                "claim_id": claim["claim_id"],
                "entity_id": claim.get("entity_id"),
                "entity_name": claim.get("entity_name"),
                "entity_type": claim.get("entity_type"),
                "statement": claim.get("statement"),
                "source_label": claim.get("source_label"),
                "admiralty_source": claim.get("admiralty_source"),
                "admiralty_cred": claim.get("admiralty_cred"),
                "admiralty_source_label": claim.get("admiralty_source_label"),
                "admiralty_cred_label": claim.get("admiralty_cred_label"),
                "tags": claim.get("tags") or [],
                "observed_at": claim.get("observed_at"),
                "url": claim.get("url"),
                "snapshot_verified": claim.get("snapshot_verified"),
                "src_descriptor": claim.get("src_descriptor", ""),
                "summary_statement": claim.get("summary_statement", ""),
                "permanent_url_or_store": claim.get("permanent_url_or_store", ""),
                "retained_until": claim.get("retained_until"),
                "archive_hash": claim.get("archive_hash", ""),
                "bias_note": claim.get("bias_note", ""),
                "ai_model_limits": claim.get("ai_model_limits") or {},
                "provenance": next(row for row in provenance["claims"] if row["claim_id"] == claim["claim_id"]),
            }
            for claim in claims
        ],
        "vertical_items": _vertical_payload(items),
        "hard_gaps": hard_gap_payload(),
        "connector_stubs": connector_stub_payload(),
        "register": register,
        "private_layer": {
            "dir": PRIVATE_LAYER_DIR,
            "adapter": next((adapter.describe() for adapter in ADAPTERS if adapter.adapter_id == "friendly_tracks_classified_specs"), {}),
            "rule": "User-supplied CSV/GeoJSON under data/private/ only. Never mixes into public events, feeds, or alerts. Classified weapon specs are refused.",
        },
        "entity_resolution": er,
        "ais": {
            "tracks": _ais_tracks_payload(points, anomalies),
            "anomalies": anomalies,
            "point_count": len(points),
            "track_count": len({point["track_id"] for point in points}),
            "gpsjam": gpsjam_state,
            "legend": {
                "denied": "Dropout / missing data. Not evidence of spoofing.",
                "injected": "Tight loop, teleportation / impossible speed, or displacement.",
            },
        },
        "deception": deception,
        "triggers": triggers,
        "analyst_queue": {
            "items": queue,
            "open": open_queue,
            "total": len(queue),
            "feedback_values": FEEDBACK_VALUES,
            "rule": "Ambiguous conflicts are routed to a human queue. The app never auto-asserts intent. Feedback is explicit: useful | false_positive | gap.",
            "pir": {"id": "PIR-01", "question": "Is a state or proxy actor preparing to disrupt the Strait of Hormuz / Gulf of Oman corridor?"},
        },
        "timeline": timeline,
        "ops": ops,
        "gaps": gaps,
        "caveats": [
            "A stub adapter returns no records. Missing data is an unknown, not a negative finding.",
            "Match probabilities are Fellegi-Sunter estimates with explicit priors; they are not identity proof.",
            "AIS anomalies are tagged denied vs injected. Injected motion is a lead, not proof of deception.",
            "Spoofing preceded sanction designation in 36.3% of Kpler's 2025–2026 sample; treat it as an early lead only.",
            "C2PA is provenance, not proof of truth. Self-signed manifests can be forged.",
        ],
    }


def _ais_tracks_payload(points: list[dict[str, Any]], anomalies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    tracks: dict[str, list[dict[str, Any]]] = {}
    for point in points:
        tracks.setdefault(point["track_id"], []).append(point)
    by_track: dict[str, list[dict[str, Any]]] = {}
    for anomaly in anomalies:
        by_track.setdefault(anomaly["track_id"], []).append(anomaly)
    output = []
    for track_id, track_points in tracks.items():
        ordered = sorted(track_points, key=lambda p: p["point_seq"])
        output.append(
            {
                "track_id": track_id,
                "vessel_id": ordered[0]["vessel_id"],
                "points": [
                    {key: point.get(key) for key in ("point_seq", "observed_at", "lat", "lon", "speed_kn", "source")}
                    for point in ordered
                ],
                "anomalies": [_anomaly_brief(a) for a in by_track.get(track_id, [])],
            }
        )
    return output


def _anomaly_brief(anomaly: dict[str, Any]) -> dict[str, Any]:
    return {
        "anomaly_id": anomaly["anomaly_id"],
        "kind": anomaly["kind"],
        "category": anomaly["category"],
        "from_time": anomaly["from_time"],
        "to_time": anomaly["to_time"],
        "distance_km": anomaly["distance_km"],
        "implied_speed_kn": anomaly["implied_speed_kn"],
        "detail": anomaly["detail"],
    }


def run_er(mode: str, *, rebuild_profiles: bool = False) -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    build_tradecraft_payload(mode)
    if rebuild_profiles or mode == "live":
        seed_profiles_from_entities(mode)
    result = run_entity_resolution(mode)
    return {
        **result,
        "profiles_payload": er_payload(mode)["profiles"],
        "legacy_link_threshold": ER_LINK_THRESHOLD,
        "match_threshold": ER_MATCH_THRESHOLD,
        "model_version": result.get("model_version") or ER_MODEL_VERSION,
        "snapshot_retention_days": SNAPSHOT_RETENTION_DAYS,
        "generated_at": to_iso(utcnow()),
    }


def submit_feedback(mode: str, item_id: str, feedback: str, note: str = "") -> dict[str, Any]:
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    if feedback not in FEEDBACK_VALUES:
        raise ValueError("feedback must be one of: useful, false_positive, gap")
    if get_analyst_item(mode, item_id) is None:
        raise KeyError(item_id)
    updated = update_analyst_feedback(mode, item_id, feedback, note.strip()[:1000])
    if updated is None:
        raise KeyError(item_id)
    return {
        "ok": True,
        "mode": mode,
        "item": updated,
        "queue": list_analyst_items(mode),
        "note": "Feedback is stored with the queue item and shown in the Hub. No intent is auto-asserted.",
    }
