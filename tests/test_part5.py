"""Part 5 tests: mosaic sources, exclusions, join patterns, guardrails, API."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.main import app
from backend.part5 import (
    entity_scope_filter,
    evaluate_case,
    get_part5,
    mundane_cause_filter,
    orthogonal_gate,
)
from backend.part5_adapters import (
    ADAPTER_BY_ID,
    SOURCE_ADAPTERS,
    excluded_payload,
    fetch_adapter,
    no_records_check,
)
from backend.part5_config import (
    ALLOWED_ENTITY_TYPES,
    PAID_OR_MANUAL_ONLY,
    PART5_CHANGES_2026,
    PART5_JOIN_PATTERNS,
    PART5_SOURCES,
)

MODULES = {
    "Hidden Tech / Test Programs",
    "Industrial / Unreported Output",
    "Military Tests / Sea-Air Closures",
    "Sanctions / Shadow Supply Chains",
    "Ground Changes Before News",
    "Tempo Proxies (Stub Only)",
}


def _source(source_id: str) -> dict:
    return next(source for source in PART5_SOURCES if source["id"] == source_id)


def test_part5_register_counts_and_access_facts():
    payload = get_part5("demo")
    register = payload["register"]
    assert register["total"] == 23
    assert register["by_status"] == {"stub": 21, "manual": 1, "reference": 1}
    assert set(register["by_module"]) == MODULES
    assert register["eligible_for_automation"] == 18
    assert payload["summary"]["automated_polling_now"] == 0
    assert payload["summary"]["excluded_from_automation"] == 3
    assert payload["summary"]["source_total"] == 23
    assert all(source["automated_polling"] is False for source in PART5_SOURCES)
    for source in PART5_SOURCES:
        assert all(source.get(field) for field in ("id", "module", "name", "status", "plane", "automation", "access", "license", "note"))
    assert _source("fcc_els_eas")["status"] == "manual"
    assert _source("bis_50pct_rule")["status"] == "reference"

    fcc = _source("fcc_els_eas")
    assert "no official REST API" in fcc["access"]
    assert "avoid paid wrappers" in fcc["access"].lower() or "avoid paid wrappers" in fcc["access"].lower() or "Avoid paid wrappers" in fcc["access"]
    assert "Form 442" in fcc["access"] and "STA <= 6" in fcc["access"]
    assert "TCBs" in fcc["access"] and "test firms" in fcc["access"]
    assert "paid wrapper" in fcc["note"].lower()

    sam = _source("sam_gov")
    assert "2026-02-24" in sam["access"] and "FPDS.gov" in sam["access"]
    assert "ATOM" in sam["access"] and "Contract Awards API" in sam["access"]
    assert "USAspending.gov" in sam["access"]
    assert "Login.gov" in sam["access"]
    assert "USAspending" in _source("usaspending")["name"]

    ted = _source("eu_ted_v3")
    assert "api.ted.europa.eu/v3/notices/search" in ted["access"]
    assert "250/page" in ted["access"]
    assert "ITERATION" in ted["access"] and "15k" in ted["access"]
    assert "classification-cpv" in ted["access"]
    assert "estimated-value-cur-proc" in ted["access"]
    assert "Decision 2011/833/EU" in ted["license"]

    fts = _source("uk_find_a_tender")
    assert "find-tender.service.gov.uk/api/1.0/ocdsReleasePackages" in fts["access"]
    assert "100/page" in fts["access"] and "keyword/CPV" in fts["access"]
    assert "amended IDs" in fts["access"]
    assert "OGL v3.0" in fts["license"]

    tempo = _source("nasa_tempo")
    assert "V04" in tempo["access"] and "~6 hr" in tempo["access"]
    assert "V02 NRT" in tempo["access"] and "2-3 hr" in tempo["access"]
    assert "4.75 km" in tempo["access"] and "0.02" in tempo["access"]
    assert "0.73" in tempo["access"]
    assert "CC BY-SA 3.0 IGO" in _source("sentinel_5p")["license"]

    bm = _source("black_marble")
    assert "VNP46A2" in bm["name"] and "v2.0" in bm["access"] and "Collection 2" in bm["access"]
    assert "BlackMarblePy" in bm["access"] and "no flare saturation" in bm["access"]
    assert "land + water" in bm["access"]
    for flag in ("0=good", "2=SZA 102-108", "3=eclipse", "4=aurora", "5=glint"):
        assert flag in bm["note"]

    assert "EIA-930" in _source("eia_v2")["access"]
    assert "permits" in _source("epa_echo")["access"] and "violations" in _source("epa_echo")["access"]

    nga = _source("nga_msi")
    assert "15-min" in nga["access"] and "json/xml/csv" in nga["access"].lower()
    assert "10 U.S.C. 456/425" in nga["access"]
    assert "frozen at 11/2026" in nga["access"] and "29/1999-11/2026" in nga["access"]
    assert "DNC ended Mar 2026" in nga["access"] and "S-57 ENC" in nga["access"]

    nms = _source("faa_nms")
    assert "No published fee" in nms["access"] and "OAuth 2.0" in nms["access"]
    assert "AIXM 5.1/GeoJSON" in nms["access"]
    assert "5-min overlap" in nms["access"] and "not self-serve" in nms["access"]
    assert "USNS retired Apr 2026" in nms["access"] and "FNS pending" in nms["access"]
    assert "ICAO late 2027/early 2028" in nms["access"]
    assert "OurAirports" in _source("ourairports")["name"] and "public domain" in _source("ourairports")["license"].lower()
    assert "1,000 requests/month" in _source("skylink_free")["access"]
    assert "non-commercial" in _source("skylink_free")["access"].lower()

    csl = _source("trade_gov_csl")
    assert "5 AM ET" in csl["access"] and "fuzzy-name" in csl["access"] and "CSV/TSV/JSON" in csl["access"]
    uksl = _source("uk_sanctions_list")
    assert "sole UK source since 2026-01-28" in uksl["access"]
    assert "OFSI Consolidated List closed" in uksl["access"]
    assert "Unique ID" in uksl["access"]
    bis = _source("bis_50pct_rule")
    assert "2027-01-10" in bis["access"] and "FR Doc. 2026-22793" in bis["access"]
    assert "graph ownership tracing" in bis["note"]

    ohsome = _source("ohsome_v2")
    assert "free API key" in ohsome["access"]
    assert "v1/OSHDB shut down after 2026-11-30" in ohsome["access"]
    assert "ohsome-planet" in ohsome["access"] and "GeoParquet" in ohsome["access"]
    assert "OSM/ODbL" in ohsome["access"] and "Sentinel-1/2" in ohsome["note"] and "VNP46A2" in ohsome["note"]


def test_paid_and_manual_only_sources_are_excluded_and_stubbed():
    assert PAID_OR_MANUAL_ONLY == ["eog_vnf_vbd", "google_popular_times", "strava_heatmap"]
    payload = get_part5("demo")
    excluded = payload["excluded_automation"]
    assert [row["source_id"] for row in excluded] == PAID_OR_MANUAL_ONLY
    for row in excluded:
        assert row["automated_polling"] is False
        assert row["eligible_for_automation"] is False
        assert row["paid_or_manual_only"] is True
        assert row["automation"] == "excluded_paid_or_manual"
        assert row["result"]["status"] == "excluded_stub"
        assert row["result"]["available"] is False
        assert row["result"]["records"] == []
        assert "excluded from automated polling" in row["result"]["message"].lower()
        assert "no records" in row["result"]["message"].lower()
        assert "scrape" in row["result"]["message"].lower()
        assert row["result"]["schema_hooks"]["automated_polling"] is False
        assert row["result"]["schema_hooks"]["paid_or_manual_only"] is True

    eog = _source("eog_vnf_vbd")
    assert "2026-06-01" in eog["access"] and "OpenID/OAuth2" in eog["access"]
    assert "paid subscribers" in eog["access"]
    assert "VNF detections require a subscription" in eog["access"]
    assert "free verified EOG account" in eog["access"]
    assert "45 days" in eog["access"] and "VBD" in eog["access"]
    eog_row = next(row for row in excluded if row["source_id"] == "eog_vnf_vbd")
    assert eog_row["manual_import"] is True
    assert "manual free-account import only" in eog_row["note"]

    google = _source("google_popular_times")
    assert "no Popular Times field" in google["access"]
    assert "Outscraper" in google["access"] and "500 free" in google["access"]
    assert "no scrape" in google["note"].lower() and "no mock" in google["note"].lower()
    strava = _source("strava_heatmap")
    assert "does not expose the heatmap" in strava["access"]
    assert "logged-in only" in strava["access"]
    assert "free account" in strava["access"] and "12-month" in strava["access"]
    assert "SAM.gov sudden-solicitation bursts only" in strava["note"]

    assert no_records_check() is True
    assert all(row["result"]["records"] == [] and row["result"]["available"] is False for row in payload["sources"])
    for adapter in SOURCE_ADAPTERS:
        result = adapter.fetch()
        assert result.available is False
        assert result.records == []
        assert result.status in {"stub", "excluded_stub", "manual_stub"}
    assert payload["summary"]["records_returned"] == 0
    assert payload["summary"]["stub_guard_ok"] is True
    assert fetch_adapter("eog_vnf_vbd").records == []
    assert fetch_adapter("missing") is None
    assert len(ADAPTER_BY_ID) == 23


def test_orthogonal_gate_and_echo_syndication():
    two = orthogonal_gate([
        {"plane": "bureaucracy", "independent_group_id": "g1"},
        {"plane": "movement", "independent_group_id": "g2"},
    ])
    assert two["promoted"] is True
    assert two["planes"] == ["bureaucracy", "movement"]
    assert two["independent_groups"] == ["g1", "g2"]

    one = orthogonal_gate([{"plane": "bureaucracy", "independent_group_id": "g1"}])
    assert one["promoted"] is False and one["plane_count"] == 1

    echo = orthogonal_gate([
        {"plane": "bureaucracy", "independent_group_id": "g1"},
        {"plane": "movement", "independent_group_id": "g2", "echo_of": "g1"},
    ])
    assert echo["promoted"] is False
    assert echo["echo_records_ignored"] == 1
    assert "echo syndication is excluded" in echo["message"].lower() or "only 1 independent" in echo["message"].lower()

    same_group = orthogonal_gate([
        {"plane": "bureaucracy", "independent_group_id": "g1"},
        {"plane": "movement", "independent_group_id": "g1"},
    ])
    assert same_group["promoted"] is False
    assert "only 1 independent group" in same_group["message"]

    unknown = orthogonal_gate([
        {"plane": "made_up", "independent_group_id": "g1"},
        {"plane": "physics", "independent_group_id": "g2"},
    ])
    assert unknown["promoted"] is False and unknown["unknown_planes"] == ["made_up"]


def test_mundane_cause_filter_flags_and_windows():
    clean = mundane_cause_filter({"vnp46_quality_flag": 0, "notam_status": "active"}, global_kp=2.0)
    assert clean["suppressed"] is False and clean["reasons"] == []

    for flag, expected in ((2, "solar zenith angle"), (3, "eclipse"), (4, "aurora"), (5, "glint"), (1, "not good")):
        result = mundane_cause_filter({"vnp46_quality_flag": flag}, global_kp=2.0)
        assert result["suppressed"] is True
        assert any(expected in reason.lower() for reason in result["reasons"])

    kp_global = mundane_cause_filter({}, global_kp=5.0)
    assert kp_global["suppressed"] is True
    assert any("Kp" in reason and "5" in reason for reason in kp_global["reasons"])
    kp_ok = mundane_cause_filter({}, global_kp=4.9)
    assert kp_ok["suppressed"] is False
    kp_override = mundane_cause_filter({"kp_index": 6.0}, global_kp=2.0)
    assert kp_override["suppressed"] is True and kp_override["kp_value"] == 6.0

    for status in ("cancelled", "canceled", "replaced", "REPLACED"):
        result = mundane_cause_filter({"notam_status": status}, global_kp=2.0)
        assert result["suppressed"] is True
        assert any("NOTAM" in reason for reason in result["reasons"])
    assert mundane_cause_filter({"notam_status": "active"}, global_kp=2.0)["suppressed"] is False

    for field in ("maintenance_window", "regional_wind"):
        result = mundane_cause_filter({field: True}, global_kp=2.0)
        assert result["suppressed"] is True
        assert result["checks"]
    both = mundane_cause_filter({"vnp46_quality_flag": 2, "kp_index": 7, "notam_status": "replaced", "maintenance_window": True, "regional_wind": True})
    assert len(both["reasons"]) == 5


def test_entity_scope_allows_entities_and_rejects_private_individuals():
    for entity_type in ALLOWED_ENTITY_TYPES:
        result = entity_scope_filter({"targets": [{"type": entity_type, "name": "Synthetic — Target"}]})
        assert result["ok"] is True
        assert result["rejected_types"] == []
        assert "entity scope only" in result["reason"].lower()

    for bad_type in ("private_individual", "person", "unknown_type"):
        result = entity_scope_filter({"targets": [{"type": bad_type, "name": "Synthetic — Target"}]})
        assert result["ok"] is False
        assert bad_type in result["rejected_types"]
        assert "private-individual" in result["reason"].lower()

    scoped = entity_scope_filter({"targets": [{"type": "facility", "scope": "private_individual"}]})
    assert scoped["ok"] is False
    assert "private-individual" in scoped["reason"].lower()
    mixed = entity_scope_filter({"targets": [{"type": "vessel"}, {"type": "private_individual"}]})
    assert mixed["ok"] is False and mixed["rejected_types"] == ["private_individual"]
    assert entity_scope_filter({})["ok"] is False
    assert entity_scope_filter({})["rejected_types"] == ["no_entity_targets"]

    rejected = evaluate_case({
        "case_id": "x", "pattern": "testbed", "title": "Synthetic — Scope test",
        "targets": [{"type": "private_individual", "name": "Synthetic — Person"}],
        "planes": [
            {"plane": "bureaucracy", "independent_group_id": "g1"},
            {"plane": "movement", "independent_group_id": "g2"},
        ],
    })
    assert rejected["status"] == "scope_rejected"
    assert rejected["promoted"] is False
    assert rejected["review_route"] == "rejected"
    assert rejected["intent_asserted"] is False


def test_demo_join_patterns_and_candidate_outcomes():
    payload = get_part5("demo")
    patterns = payload["join_patterns"]
    assert [row["id"] for row in patterns] == [row["id"] for row in PART5_JOIN_PATTERNS]
    assert len(patterns) == 5
    by_pattern = {row["id"]: row for row in patterns}
    assert by_pattern["testbed"]["join_keys"] == ["geo_radius", "date_window", "mode_s_hex", "n_number"]
    assert by_pattern["facility_output"]["join_keys"] == ["lat_lon", "hour_day", "permit_id"]
    assert by_pattern["closure_corridor"]["join_keys"] == ["polygon", "valid_time"]
    assert by_pattern["evasion_chain"]["join_keys"] == ["fuzzy_name", "lei_imo", "dark_ais_sar"]
    assert by_pattern["early_build"]["join_keys"] == ["h3_cell", "changeset_ts"]
    assert by_pattern["testbed"]["case_count"] == 2
    assert by_pattern["facility_output"]["case_count"] == 3
    assert by_pattern["closure_corridor"]["case_count"] == 2
    assert by_pattern["evasion_chain"]["case_count"] == 1
    assert by_pattern["early_build"]["case_count"] == 2
    assert all(row["promoted_count"] == 1 for row in patterns)

    cases = payload["candidates"]
    assert len(cases) == 10
    assert [case["status"] for case in cases[:5]] == ["promoted"] * 5
    statuses = {case["status"] for case in cases}
    assert statuses == {"promoted", "mundane_cause", "needs_more_planes"}
    assert payload["summary"]["candidates"] == 10
    assert payload["summary"]["promoted"] == 5
    assert payload["summary"]["mundane_suppressed"] == 4
    assert payload["summary"]["needs_more_planes"] == 1
    assert payload["summary"]["scope_rejected"] == 0
    for case in cases:
        assert case["title"].startswith("Synthetic —")
        assert case["synthetic"] is True
        assert case["intent_asserted"] is False
        assert all(p["detail"].startswith("Synthetic —") for p in case["planes"])
        assert case["provenance_note"].startswith("Synthetic drill record")
        assert all(t["type"] in ALLOWED_ENTITY_TYPES for t in case["targets"])
        if case["promoted"]:
            assert case["gate"]["promoted"] is True
            assert case["gate"]["plane_count"] >= 2
            assert case["mundane"]["suppressed"] is False
            assert case["scope"]["ok"] is True
            assert case["status_reasons"]
            assert case["review_route"] == "analyst_review"
    promoted_ids = {case["case_id"] for case in cases if case["promoted"]}
    assert promoted_ids == {
        "mosaic-demo-testbed-01",
        "mosaic-demo-facility-01",
        "mosaic-demo-closure-01",
        "mosaic-demo-evasion-01",
        "mosaic-demo-early-01",
    }
    by_id = {case["case_id"]: case for case in cases}
    sza = by_id["mosaic-demo-facility-sza-01"]
    assert sza["status"] == "mundane_cause"
    assert any("Mandatory_Quality_Flag 2" in reason and "102-108" in reason for reason in sza["suppression_reasons"])
    kp = by_id["mosaic-demo-facility-kp-01"]
    assert kp["status"] == "mundane_cause"
    assert any("Kp 6" in reason for reason in kp["suppression_reasons"])
    notam = by_id["mosaic-demo-closure-replaced-01"]
    assert notam["status"] == "mundane_cause"
    assert any("NOTAM replaced" in reason for reason in notam["suppression_reasons"])
    window = by_id["mosaic-demo-early-window-01"]
    assert window["status"] == "mundane_cause"
    assert any("maintenance" in reason.lower() for reason in window["suppression_reasons"])
    assert any("wind" in reason.lower() for reason in window["suppression_reasons"])
    echo = by_id["mosaic-demo-testbed-echo-01"]
    assert echo["status"] == "needs_more_planes"
    assert echo["gate"]["echo_records_ignored"] == 1
    assert echo["gate"]["plane_count"] == 1
    assert echo["review_route"] == "human_ach_queue"


def test_demo_guardrails_changes_and_spine_payload():
    payload = get_part5("demo")
    guardrails = payload["guardrails"]
    gate = guardrails["orthogonal_gate"]
    assert gate["min_planes"] == 2
    assert "Echo syndication" in gate["rule"]
    assert gate["promoted"] == 5 and gate["held_for_more_planes"] == 1
    mundane = guardrails["mundane_cause_filter"]
    assert mundane["run_before_escalation"] is True
    assert mundane["vnp46_quality_flags"]["0"] == "good"
    assert "102-108" in mundane["vnp46_quality_flags"]["2"]
    assert mundane["vnp46_quality_flags"]["3"] == "eclipse"
    assert mundane["vnp46_quality_flags"]["4"] == "aurora"
    assert mundane["vnp46_quality_flags"]["5"] == "glint"
    assert mundane["kp_threshold"] == 5.0
    assert mundane["kp_state"]["synthetic"] is True
    assert sorted(mundane["notam_suppress_statuses"]) == ["canceled", "cancelled", "replaced"]
    assert mundane["suppressed_in_demo"] == 4
    assert len(mundane["suppression_reasons_in_demo"]) >= 4
    scope = guardrails["entity_scope"]
    assert scope["allowed_types"] == ALLOWED_ENTITY_TYPES
    assert "private-individual" in scope["rule"]
    assert scope["accepted"] == 10 and scope["rejected"] == 0
    cost = guardrails["local_cost"]
    assert cost["data_cost_usd"] == 0
    assert "HDF5" in cost["note"] and "GeoParquet" in cost["note"] and "clip" in cost["note"].lower()

    changes = {row["id"]: row for row in payload["changes_2026"]}
    assert set(changes) == {
        "fpds_to_sam", "ohsome_v1_shutdown", "uk_sanctions_source",
        "bis_50pct_suspended", "eog_and_tempo_exclusions", "faa_nms_and_nga_products",
    }
    assert "2026-02-24" in changes["fpds_to_sam"]["detail"]
    assert "2026-11-30" in changes["ohsome_v1_shutdown"]["detail"]
    assert "2026-01-28" in changes["uk_sanctions_source"]["detail"]
    assert "2027-01-10" in changes["bis_50pct_suspended"]["detail"]
    assert "Outscraper" in changes["eog_and_tempo_exclusions"]["detail"]
    assert "NOTAMS@faa.gov" not in changes["faa_nms_and_nga_products"]["detail"]
    assert "FAA NMS" in changes["faa_nms_and_nga_products"]["title"]

    spine = payload["spine"]
    assert spine["reused_count"] == 6
    items = {item["id"]: item for item in spine["items"]}
    assert list(items) == [
        "entity_resolution", "provenance", "ach_queue", "anti_spoofing", "query_opsec", "space_weather_kp",
    ]
    assert all(item["reused"] is True for item in items.values())
    assert "10 profiles -> 5 matches -> 3 clusters" in items["entity_resolution"]["evidence"]
    assert "6/6 claims complete" in items["provenance"]["evidence"]
    assert "gate: high_priority_review" in items["anti_spoofing"]["evidence"]
    assert "proxy lookup: blocked" in items["query_opsec"]["evidence"]
    assert "Kp 2.0" in items["space_weather_kp"]["evidence"]
    assert "no second provenance schema" in spine["note"]


def test_part5_api_demo_live_and_gaps():
    client = TestClient(app)
    demo_response = client.get("/api/part5?mode=demo")
    assert demo_response.status_code == 200
    demo = demo_response.json()
    assert demo["mode"] == "demo" and demo["synthetic"] is True
    assert demo["version_tag"] == "v0.5"
    assert demo["summary"]["candidates"] == 10
    assert "Part 5 demo cases are synthetic" in demo["gaps"][0]
    assert "EOG VNF/VBD" in demo["gaps"][1]
    assert any("Local cost" in gap for gap in demo["gaps"])
    assert any("LATTICE_TARGET_PROXY" in gap for gap in demo["gaps"])
    assert "A promoted mosaic lead is a review cue" in " ".join(demo["caveats"])
    assert demo["summary"]["stub_guard_ok"] is True
    assert demo["summary"]["records_returned"] == 0

    live_response = client.get("/api/part5?mode=live")
    assert live_response.status_code == 200
    live = live_response.json()
    assert live["mode"] == "live" and live["synthetic"] is False
    assert live["candidates"] == []
    assert live["summary"]["candidates"] == 0
    assert live["summary"]["promoted"] == 0
    assert live["summary"]["mundane_suppressed"] == 0
    assert live["summary"]["needs_more_planes"] == 0
    assert live["summary"]["records_returned"] == 0
    assert live["register"]["total"] == 23
    assert len(live["excluded_automation"]) == 3
    assert "Live Part 5 has no cross-plane records" in live["gaps"][0]
    assert "No join can be promoted" in live["gaps"][1]
    assert "stubs only" in live["gaps"][2]
    assert all(row["result"]["records"] == [] for row in live["sources"])
    assert all(row["automated_polling"] is False for row in live["sources"])
    assert live["spine"]["reused_count"] == 6
    assert client.get("/api/part5?mode=invalid").status_code == 422
    assert client.get("/api/health").json()["version"] == "0.8.0"
    assert client.get("/api/part4?mode=demo").json()["summary"]["register_total"] == 32
