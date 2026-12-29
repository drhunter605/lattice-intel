"""Part 2 tradecraft: Admiralty ratings, ACH, independence gate, and triggers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import (
    ACH_REQUIRED_GROUPS,
    ADMIRALTY_CRED,
    ADMIRALTY_SOURCE,
    KP_STALE_SECONDS,
    KP_STORM_THRESHOLD,
    MULTI_INT_SOURCES,
    ACH_STATES,
)
from .db import (
    get_environment_state,
    list_ach_cases,
    list_claims,
    list_entities,
    list_links,
    list_snapshots,
)
from .normalize import freshness_seconds, from_iso, to_iso, utcnow

BEHAVIOR_TAGS = {"ais_dark", "sar_detection", "loitering_sts", "cable_proximity"}
TRANSFER_OR_CABLE_TAGS = {"cable_proximity", "loitering_sts", "sts_transfer"}
ACH_STATE_VALUE = {"consistent": 1, "inconsistent": -1, "n/a": 0}
ACH_METHOD = (
    "Rank hypotheses by fewest inconsistent claims first; ties go to the hypothesis "
    "with more consistent claims. ACH organises judgement; it does not prove a hypothesis."
)


def admiralty_labels(source: str, cred: int) -> dict[str, Any]:
    return {
        "admiralty_source_label": ADMIRALTY_SOURCE.get(source, "Unknown"),
        "admiralty_cred_label": ADMIRALTY_CRED.get(cred, "Unknown"),
    }


def compute_gate(claims: list[dict[str, Any]], required: int = ACH_REQUIRED_GROUPS) -> dict[str, Any]:
    """Gate a set of claims by distinct independent groups, not raw item count."""
    groups = sorted({claim["independent_group_id"] for claim in claims if claim.get("independent_group_id")})
    return {
        "required": required,
        "claims": len(claims),
        "independent_groups": len(groups),
        "duplicate_claims": max(0, len(claims) - len(groups)),
        "groups": groups,
        "passes": len(groups) >= required,
    }


def compute_ach(hypotheses: list[dict[str, Any]], claims: list[dict[str, Any]]) -> dict[str, Any]:
    """Score one ACH matrix. Fewest inconsistent claims ranks first."""
    results: list[dict[str, Any]] = []
    for index, hypothesis in enumerate(hypotheses):
        hyp_id = hypothesis["id"]
        consistent: list[str] = []
        inconsistent: list[str] = []
        not_applicable: list[str] = []
        for claim in claims:
            state = (claim.get("ach_scores") or {}).get(hyp_id, "n/a")
            if state not in ACH_STATES:
                state = "n/a"
            if state == "consistent":
                consistent.append(claim["claim_id"])
            elif state == "inconsistent":
                inconsistent.append(claim["claim_id"])
            else:
                not_applicable.append(claim["claim_id"])
        results.append(
            {
                "id": hyp_id,
                "label": hypothesis.get("label", hyp_id),
                "text": hypothesis.get("text", ""),
                "consistent": consistent,
                "inconsistent": inconsistent,
                "not_applicable": not_applicable,
                "consistent_count": len(consistent),
                "inconsistent_count": len(inconsistent),
                "na_count": len(not_applicable),
                "original_index": index,
            }
        )
    ranked = sorted(
        results,
        key=lambda item: (item["inconsistent_count"], -item["consistent_count"], item["original_index"]),
    )
    for rank, result in enumerate(ranked, start=1):
        result["rank"] = rank
    return {"results": results, "ranking": [item["id"] for item in ranked], "method": ACH_METHOD}


def space_weather_summary(
    state: dict[str, Any] | None,
    now: datetime,
    *,
    synthetic: bool = False,
) -> dict[str, Any]:
    """Summarise stored Kp and decide if the GNSS/RIPE suppression filter applies."""
    base = {
        "kp": None,
        "threshold": KP_STORM_THRESHOLD,
        "storm": False,
        "stale": False,
        "suppress_outage_cues": False,
        "status": "unknown",
        "source": "NOAA SWPC Kp",
        "source_id": "swpc_kp",
        "synthetic": synthetic,
        "observed_at": None,
        "freshness_seconds": None,
        "message": "No Kp observation is stored. Run live collection to populate the space-weather filter.",
    }
    if not state or not state.get("value"):
        return base
    value = state["value"]
    try:
        kp = float(value.get("kp"))
        observed = from_iso(state["observed_at"])
    except (KeyError, TypeError, ValueError):
        return base
    age = freshness_seconds(observed, now)
    stale = age > KP_STALE_SECONDS
    storm = kp >= KP_STORM_THRESHOLD
    if stale:
        status = "stale"
        message = (
            f"Kp {kp:.1f} is older than {KP_STALE_SECONDS // 60} min; the geomagnetic "
            "filter is not applied."
        )
    elif storm:
        status = "storm"
        message = (
            f"Kp {kp:.1f} meets the storm threshold ({KP_STORM_THRESHOLD:.0f}). "
            "GNSS/RIPE-style outage cues are suppressed, not confirmed as jamming."
        )
    else:
        status = "quiet"
        message = (
            f"Kp {kp:.1f} is below the storm threshold ({KP_STORM_THRESHOLD:.0f}); "
            "no geomagnetic suppression applies."
        )
    return {
        **base,
        "kp": round(kp, 2),
        "storm": storm and not stale,
        "stale": stale,
        "suppress_outage_cues": storm and not stale,
        "status": status,
        "observed_at": to_iso(observed),
        "freshness_seconds": age,
        "message": message,
    }


def _no_trigger(trigger_id: str, name: str, message: str, *, status: str = "no-data") -> dict[str, Any]:
    return {
        "id": trigger_id,
        "name": name,
        "status": status,
        "triggered": False,
        "message": message,
        "reasons": [],
        "evidence_claim_ids": [],
    }


def evaluate_shadow_fleet(
    entities: list[dict[str, Any]],
    links: list[dict[str, Any]],
    claims: list[dict[str, Any]],
) -> dict[str, Any]:
    """IMO -> owner -> sanctions + dark/loiter/STS or SAR near cable -> alert.

    The gate counts independent groups, so a syndicated copy of one report
    cannot satisfy the two-group requirement.
    """
    trigger_id = "shadow-fleet"
    name = "Shadow fleet / cable proximity"
    vessels = [entity for entity in entities if entity["entity_type"] == "Vessel"]
    if not vessels or not claims:
        return _no_trigger(
            trigger_id,
            name,
            "No vessel or claim records in this dataset. The trigger is exercised in Demo mode on synthetic data.",
        )

    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    best: dict[str, Any] | None = None
    for vessel in vessels:
        vessel_id = vessel["entity_id"]
        vessel_claims = [claim for claim in claims if claim["entity_id"] == vessel_id]
        owner_links = sorted(
            [
                link
                for link in links
                if link["dst_id"] == vessel_id and link["relation"] in {"OWNS", "OPERATES"}
            ],
            key=lambda link: 0 if link["relation"] == "OWNS" else 1,
        )
        owner_id = owner_links[0]["src_id"] if owner_links else None
        owner = entity_by_id.get(owner_id) if owner_id else None
        owner_claims = [claim for claim in claims if owner_id and claim["entity_id"] == owner_id]
        case_claims = sorted(
            {claim["claim_id"]: claim for claim in [*vessel_claims, *owner_claims]}.values(),
            key=lambda claim: claim["claim_id"],
        )
        behavior_claims = [
            claim for claim in vessel_claims if BEHAVIOR_TAGS.intersection(claim.get("tags") or [])
        ]
        behavior_groups = sorted({claim["independent_group_id"] for claim in behavior_claims})
        context_present = any(
            TRANSFER_OR_CABLE_TAGS.intersection(claim.get("tags") or []) for claim in vessel_claims
        )
        case_gate = compute_gate(case_claims)
        sanctions_link = any(
            link["relation"] == "SANCTIONED_BY"
            and (link["src_id"] in {vessel_id, owner_id} or link["dst_id"] in {vessel_id, owner_id})
            for link in links
        )
        sanctions_claim = any("sanctions_match" in (claim.get("tags") or []) for claim in case_claims)
        sanctions = sanctions_link or sanctions_claim

        reasons: list[str] = []
        missing: list[str] = []
        if len(behavior_groups) < ACH_REQUIRED_GROUPS:
            missing.append("two independent behavior groups (dark AIS, loiter/STS, or SAR)")
            reasons.append(
                f"Only {len(behavior_groups)} independent behavior group(s) support the vessel; "
                f"{ACH_REQUIRED_GROUPS} are required."
            )
        else:
            reasons.append(
                f"{len(behavior_groups)} independent behavior groups support a dark, loitering, or SAR pattern."
            )
        if context_present:
            reasons.append("At least one claim places the behavior in a cable-corridor or transfer context.")
        else:
            missing.append("cable-corridor or transfer context")
            reasons.append("No claim places the behavior near a cable corridor or transfer.")
        if owner:
            reasons.append(f"Owner resolved through {owner_links[0]['relation']}: {owner['name']}.")
        else:
            missing.append("registered owner (OWNS/OPERATES link)")
            reasons.append("No owner is linked to the vessel.")
        if sanctions:
            if sanctions_link and sanctions_claim:
                reasons.append("Sanctions link and claim agree on the owner match.")
            else:
                reasons.append("A sanctions link or claim is present for the vessel or owner.")
        else:
            missing.append("sanctions match (OFAC/OpenSanctions-style)")
            reasons.append("No sanctions link or claim is linked to the vessel or owner.")

        if not case_gate["passes"]:
            status = "unconfirmed"
            triggered = False
            message = (
                f"Shadow-fleet pattern is unconfirmed: {case_gate['independent_groups']} independent "
                f"group(s) from {case_gate['claims']} claim(s); {case_gate['required']} are required."
            )
        elif missing:
            status = "partial"
            triggered = False
            message = (
                f"Shadow-fleet pattern is not triggered. Missing: {', '.join(missing)}."
            )
        else:
            status = "triggered"
            triggered = True
            message = (
                f"Shadow-fleet pattern met for {vessel['name']}: dark/SAR/loiter behavior in "
                f"{len(behavior_groups)} independent groups, owner resolved, and sanctions match. "
                "This is a cue for review, not proof of intent."
            )

        candidate = {
            "id": trigger_id,
            "name": name,
            "status": status,
            "triggered": triggered,
            "entity_id": vessel_id,
            "entity_name": vessel["name"],
            "owner_entity_id": owner_id,
            "owner_name": owner["name"] if owner else None,
            "sanctions_match": sanctions,
            "behavior_groups": behavior_groups,
            "independent_groups": case_gate["independent_groups"],
            "claims": case_gate["claims"],
            "gate": case_gate,
            "evidence_claim_ids": [claim["claim_id"] for claim in case_claims],
            "reasons": reasons,
            "missing": missing,
            "message": message,
        }
        if best is None or (candidate["triggered"], len(candidate["evidence_claim_ids"])) > (
            best["triggered"],
            len(best["evidence_claim_ids"]),
        ):
            best = candidate
    assert best is not None
    return best


def evaluate_space_trigger(space_weather: dict[str, Any]) -> dict[str, Any]:
    status = space_weather["status"]
    kp = space_weather.get("kp")
    if status == "storm":
        message = (
            f"Kp {kp:.1f} storm: GNSS and RIPE Atlas outage cues are suppressed until Kp falls below "
            f"{KP_STORM_THRESHOLD:.0f}. Do not flag jamming from those feeds alone."
        )
    elif status == "quiet":
        message = (
            f"Kp {kp:.1f} quiet: the geomagnetic filter is inactive. GNSS/RIPE cues would be "
            "flagged only if they pass their own independence rule."
        )
    elif status == "stale":
        message = space_weather["message"]
    else:
        message = space_weather["message"]
    return {
        "id": "space-ew-filter",
        "name": "Space weather / EW filter",
        "status": status,
        "triggered": False,
        "filter_active": bool(space_weather.get("suppress_outage_cues")),
        "kp": kp,
        "threshold": KP_STORM_THRESHOLD,
        "suppressed_cues": ["gnss_jamming", "outage"] if space_weather.get("suppress_outage_cues") else [],
        "message": message,
        "reasons": [message],
    }


def evaluate_ground_trigger(events: list[dict[str, Any]]) -> dict[str, Any]:
    thermal = [event for event in events if event["category"] == "thermal"]
    news = [event for event in events if event["category"] == "news"]
    queued = bool(thermal and news)
    missing = ["Copernicus DEM", "ESA WorldCover", "OSM Overpass", "Copernicus/Umbra SAR"]
    if queued:
        message = (
            f"Thermal anomaly ({len(thermal)}) and wire activity ({len(news)}) meet the cue condition. "
            "Route scoring is not available: Copernicus DEM, ESA WorldCover, OSM Overpass, and SAR "
            "connectors are reference-only in v0.2."
        )
        status = "queued_inputs_missing"
    elif thermal or news:
        message = (
            "Only one side of the cue is present. The ground route check needs both a thermal "
            "anomaly and wire activity, plus reference-only terrain inputs."
        )
        status = "partial"
    else:
        message = "No thermal or wire cue in the lookback; the ground route check is not queued."
        status = "clear"
    return {
        "id": "ground-route",
        "name": "Ground route / SAR cue",
        "status": status,
        "triggered": False,
        "queued": queued,
        "inputs": {"thermal_events": len(thermal), "wire_events": len(news)},
        "missing_inputs": missing if queued or status == "partial" else [],
        "message": message,
        "reasons": [message],
    }


def evaluate_masint_trigger(events: list[dict[str, Any]]) -> dict[str, Any]:
    seismic = [event for event in events if event["category"] == "seismic"]
    missing = ["EarthScope Consortium API", "Safecast radiation", "OpenAQ air quality", "fault-history layer"]
    if seismic:
        message = (
            f"{len(seismic)} seismic event(s) are present. ACH queueing needs a Safecast/OpenAQ spike "
            "and a fault-history check; those feeds are reference-only in v0.2."
        )
        status = "reference_only_inputs_missing"
    else:
        message = "No seismic input in the lookback; the MASINT ACH queue is not active."
        status = "clear"
    return {
        "id": "masint-ach-queue",
        "name": "MASINT / seismic ACH queue",
        "status": status,
        "triggered": False,
        "queued": False,
        "inputs": {"seismic_events": len(seismic)},
        "missing_inputs": missing if seismic else [],
        "message": message,
        "reasons": [message],
    }


def build_tradecraft_payload(
    mode: str,
    *,
    now: datetime | None = None,
    overview: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble the tradecraft view from stored Part 2 records."""
    if mode not in {"demo", "live"}:
        raise ValueError("mode must be 'demo' or 'live'")
    now = now or utcnow()
    if overview is None:
        from .ingest import get_overview

        overview = get_overview(mode)
    entities = list_entities(mode)
    links = list_links(mode)
    claims = list_claims(mode)
    snapshots = list_snapshots(mode)
    cases = list_ach_cases(mode)
    synthetic = mode == "demo"

    snapshot_by_hash = {snap["snapshot_hash"]: snap for snap in snapshots}
    enriched_claims: list[dict[str, Any]] = []
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    for claim in claims:
        item = dict(claim)
        item.update(admiralty_labels(claim["admiralty_source"], int(claim["admiralty_cred"])))
        entity = entity_by_id.get(claim["entity_id"])
        item["entity_name"] = entity["name"] if entity else claim["entity_id"]
        item["entity_type"] = entity["entity_type"] if entity else "Unknown"
        snap = snapshot_by_hash.get(claim.get("snapshot_hash", ""))
        item["snapshot_verified"] = bool(snap and snap["hash_verified"])
        enriched_claims.append(item)

    enriched_snapshots = []
    for snap in snapshots:
        item = dict(snap)
        try:
            item["freshness_seconds"] = freshness_seconds(from_iso(snap["captured_at"]), now)
        except (TypeError, ValueError):
            item["freshness_seconds"] = None
        enriched_snapshots.append(item)

    gate = compute_gate(claims)
    enriched_cases: list[dict[str, Any]] = []
    for case in cases:
        ach = compute_ach(case["hypotheses"], claims)
        enriched_cases.append({**case, "ach": ach})

    space_weather = space_weather_summary(
        get_environment_state(mode, "kp"), now, synthetic=synthetic
    )
    triggers = [
        evaluate_shadow_fleet(entities, links, claims),
        evaluate_space_trigger(space_weather),
        evaluate_ground_trigger(overview["events"]),
        evaluate_masint_trigger(overview["events"]),
    ]

    gaps: list[str] = []
    if synthetic:
        gaps.append(
            "Synthetic tradecraft exercise — the vessel, company, identifiers, sanctions match, "
            "claims, and snapshots are illustrative and are not real records."
        )
        gaps.append(
            "The Kp value is synthetic in Demo mode. Global Fishing Watch, Equasis, OpenSanctions, "
            "OFAC, ICIJ, and AIS feeds are not polled; the shadow-fleet trigger runs on synthetic claims."
        )
    else:
        if not claims and not snapshots:
            gaps.append(
                "No live tradecraft records. Global Fishing Watch, Equasis, OpenSanctions/OFAC, ICIJ, "
                "and AIS feeds are reference-only in v0.2; the shadow-fleet trigger is exercised in "
                "Demo mode on synthetic data."
            )
        elif not claims:
            gaps.append(
                "No live claims or entities are stored. Captured snapshots are shown, but claim "
                "ingestion for keyed sources is reference-only in v0.2."
            )
        swpc_run = next((run for run in overview.get("runs", []) if run["source"] == "swpc_kp"), None)
        if swpc_run is None:
            gaps.append("NOAA SWPC Kp — no live run recorded.")
        elif swpc_run["status"] != "ok":
            gaps.append(f"NOAA SWPC Kp — {swpc_run['message']}")
        elif space_weather["status"] == "stale":
            gaps.append(f"NOAA SWPC Kp — {space_weather['message']}")

    return {
        "generated_at": to_iso(now),
        "mode": mode,
        "dataset_label": overview["dataset_label"],
        "synthetic": synthetic,
        "case": enriched_cases[0] if enriched_cases else None,
        "cases": enriched_cases,
        "entities": entities,
        "links": links,
        "claims": enriched_claims,
        "snapshots": enriched_snapshots,
        "gate": gate,
        "ach_method": ACH_METHOD,
        "space_weather": space_weather,
        "triggers": triggers,
        "sources": MULTI_INT_SOURCES,
        "gaps": gaps,
        "admiralty": {"source": ADMIRALTY_SOURCE, "credibility": ADMIRALTY_CRED},
    }


def get_tradecraft(mode: str = "demo") -> dict[str, Any]:
    return build_tradecraft_payload(mode)
