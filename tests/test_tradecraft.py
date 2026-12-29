import copy
from datetime import datetime, timedelta, timezone

from backend.db import list_claims, list_entities, list_links
from backend.normalize import to_iso
from backend.seed import seed_demo_if_needed
from backend.tradecraft import (
    admiralty_labels,
    build_tradecraft_payload,
    compute_ach,
    compute_gate,
    evaluate_shadow_fleet,
    evaluate_space_trigger,
    space_weather_summary,
)

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def test_admiralty_labels_cover_source_and_information_scales():
    labels = admiralty_labels("B", 2)
    assert labels == {
        "admiralty_source_label": "Usually reliable",
        "admiralty_cred_label": "Probably true",
    }


def test_gate_counts_independent_groups_not_syndicated_copies():
    claims = [
        {"claim_id": "a", "independent_group_id": "grp-1"},
        {"claim_id": "b", "independent_group_id": "grp-1"},
        {"claim_id": "c", "independent_group_id": "grp-2"},
    ]
    gate = compute_gate(claims)
    assert gate["claims"] == 3
    assert gate["independent_groups"] == 2
    assert gate["duplicate_claims"] == 1
    assert gate["passes"] is True
    assert compute_gate(claims[:2])["passes"] is False


def test_ach_ranks_fewest_inconsistent_claims_first():
    hypotheses = [
        {"id": "H1", "label": "One", "text": "First hypothesis"},
        {"id": "H2", "label": "Two", "text": "Second hypothesis"},
        {"id": "H3", "label": "Three", "text": "Third hypothesis"},
    ]
    claims = [
        {"claim_id": "c1", "ach_scores": {"H1": "consistent", "H2": "inconsistent", "H3": "consistent"}},
        {"claim_id": "c2", "ach_scores": {"H1": "consistent", "H2": "inconsistent", "H3": "n/a"}},
        {"claim_id": "c3", "ach_scores": {"H1": "consistent", "H2": "consistent", "H3": "inconsistent"}},
    ]
    ach = compute_ach(hypotheses, claims)
    assert ach["ranking"] == ["H1", "H3", "H2"]
    by_id = {result["id"]: result for result in ach["results"]}
    assert by_id["H1"]["rank"] == 1
    assert by_id["H1"]["consistent_count"] == 3
    assert by_id["H1"]["inconsistent_count"] == 0
    assert by_id["H3"]["rank"] == 2
    assert by_id["H2"]["rank"] == 3
    assert "judgement" in ach["method"]


def test_space_weather_filter_storm_quiet_stale_and_unknown():
    quiet = space_weather_summary(
        {"observed_at": to_iso(NOW - timedelta(minutes=5)), "value": {"kp": 2.0}}, NOW
    )
    assert quiet["status"] == "quiet"
    assert quiet["kp"] == 2.0
    assert quiet["freshness_seconds"] == 300
    assert quiet["suppress_outage_cues"] is False

    storm = space_weather_summary(
        {"observed_at": to_iso(NOW - timedelta(minutes=5)), "value": {"kp": 6.0}}, NOW
    )
    assert storm["status"] == "storm"
    assert storm["storm"] is True
    assert storm["suppress_outage_cues"] is True
    trigger = evaluate_space_trigger(storm)
    assert trigger["filter_active"] is True
    assert trigger["suppressed_cues"] == ["gnss_jamming", "outage"]
    assert "suppressed" in trigger["message"].lower()

    stale = space_weather_summary(
        {"observed_at": to_iso(NOW - timedelta(hours=2)), "value": {"kp": 7.0}}, NOW
    )
    assert stale["status"] == "stale"
    assert stale["stale"] is True
    assert stale["storm"] is False
    assert stale["suppress_outage_cues"] is False

    unknown = space_weather_summary(None, NOW)
    assert unknown["status"] == "unknown"
    assert unknown["kp"] is None
    assert unknown["suppress_outage_cues"] is False


def test_demo_tradecraft_case_is_synthetic_and_meets_shadow_fleet_trigger(isolated_db):
    seed_demo_if_needed(force=True)
    payload = build_tradecraft_payload("demo")
    assert payload["synthetic"] is True
    assert payload["dataset_label"] == "Synthetic demo"
    assert len(payload["entities"]) == 5
    assert len(payload["links"]) == 4
    assert len(payload["claims"]) == 6
    assert len(payload["snapshots"]) == 6
    assert payload["case"] is not None
    assert payload["case"]["case_id"] == "case-demo-shadowfleet"

    # Gate and ACH
    gate = payload["gate"]
    assert gate["passes"] is True
    assert gate["claims"] == 6
    assert gate["independent_groups"] == 5
    assert gate["duplicate_claims"] == 1
    assert payload["case"]["ach"]["ranking"] == ["H1", "H3", "H2"]
    lead = next(result for result in payload["case"]["ach"]["results"] if result["id"] == "H1")
    assert lead["consistent_count"] == 5
    assert lead["inconsistent_count"] == 0
    assert lead["na_count"] == 1

    # Snapshot integrity and Admiralty fields survive enrichment.
    assert all(snapshot["hash_verified"] for snapshot in payload["snapshots"])
    assert all(snapshot["freshness_seconds"] is not None for snapshot in payload["snapshots"])
    first = next(claim for claim in payload["claims"] if claim["claim_id"] == "clm-demo-01")
    assert first["source_label"] == "Synthetic AIS baseline"
    assert first["admiralty_source_label"] == "Usually reliable"
    assert first["admiralty_cred_label"] == "Probably true"
    assert len(first["snapshot_hash"]) == 64
    assert first["snapshot_verified"] is True

    # Triggers
    triggers = {trigger["id"]: trigger for trigger in payload["triggers"]}
    shadow = triggers["shadow-fleet"]
    assert shadow["triggered"] is True
    assert shadow["status"] == "triggered"
    assert shadow["entity_id"] == "vessel:demo-sable"
    assert shadow["owner_entity_id"] == "company:demo-tideway"
    assert len(shadow["behavior_groups"]) == 3
    assert shadow["independent_groups"] == 5
    assert len(shadow["evidence_claim_ids"]) == 6
    assert "not proof of intent" in shadow["message"]

    assert payload["space_weather"]["kp"] == 2.0
    assert payload["space_weather"]["synthetic"] is True
    assert payload["space_weather"]["status"] == "quiet"
    assert triggers["space-ew-filter"]["status"] == "quiet"
    assert triggers["space-ew-filter"]["filter_active"] is False

    assert triggers["ground-route"]["queued"] is True
    assert triggers["ground-route"]["status"] == "queued_inputs_missing"
    assert "Copernicus DEM" in triggers["ground-route"]["missing_inputs"]
    assert triggers["masint-ach-queue"]["status"] == "reference_only_inputs_missing"
    assert triggers["masint-ach-queue"]["queued"] is False

    # Every multi-INT source is either wired or explicitly reference-only.
    statuses = {source["status"] for source in payload["sources"]}
    assert statuses == {"wired", "reference"}
    assert payload["gaps"]


def test_live_tradecraft_is_empty_and_honest(isolated_db):
    seed_demo_if_needed(force=True)
    payload = build_tradecraft_payload("live")
    assert payload["synthetic"] is False
    assert payload["case"] is None
    assert payload["claims"] == []
    assert payload["entities"] == []
    triggers = {trigger["id"]: trigger for trigger in payload["triggers"]}
    assert triggers["shadow-fleet"]["status"] == "no-data"
    assert triggers["shadow-fleet"]["triggered"] is False
    assert payload["space_weather"]["status"] == "unknown"
    assert any("No live tradecraft records" in gap for gap in payload["gaps"])


def test_shadow_fleet_trigger_rejects_single_group_or_missing_sanctions(isolated_db):
    seed_demo_if_needed(force=True)
    entities = list_entities("demo")
    links = list_links("demo")
    claims = list_claims("demo")

    syndicated_only = copy.deepcopy(claims)
    for claim in syndicated_only:
        claim["independent_group_id"] = "grp-one"
    held = evaluate_shadow_fleet(entities, links, syndicated_only)
    assert held["triggered"] is False
    assert held["status"] == "unconfirmed"
    assert "unconfirmed" in held["message"]
    assert any("two independent behavior groups" in item for item in held["missing"])
    assert held["behavior_groups"] == ["grp-one"]

    links_without_sanctions = [link for link in links if link["relation"] != "SANCTIONED_BY"]
    claims_without_sanctions = [claim for claim in claims if "sanctions_match" not in claim["tags"]]
    partial = evaluate_shadow_fleet(entities, links_without_sanctions, claims_without_sanctions)
    assert partial["triggered"] is False
    assert partial["status"] == "partial"
    assert partial["sanctions_match"] is False
    assert any("sanctions" in item for item in partial["missing"])


def test_live_snapshot_only_dataset_has_honest_gap_without_case(isolated_db):
    from backend.snapshots import capture_snapshot

    capture_snapshot("live", url="https://example.test/live-capture", text="Live snapshot only.")
    payload = build_tradecraft_payload("live")
    assert payload["case"] is None
    assert payload["claims"] == []
    assert len(payload["snapshots"]) == 1
    assert all("content" not in snap for snap in payload["snapshots"])
    assert any("Captured snapshots are shown" in gap for gap in payload["gaps"])
