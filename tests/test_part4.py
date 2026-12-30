"""Part 4 tests: OSS platform reuse, free-source stubs, 2026 overrides, scope, spine."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.config import SOURCE_CATALOG
from backend.main import app
from backend.part3_config import PART3_SOURCES
from backend.part4 import get_part4
from backend.part4_adapters import (
    PLATFORM_ADAPTERS,
    SCOPE_ADAPTERS,
    SOURCE_ADAPTERS,
    fetch_adapter,
    no_records_check,
)
from backend.part4_config import (
    OSS_PLATFORMS,
    PART4_OVERRIDES,
    PART4_SOURCES,
    SCOPE_BOUNDARY,
    SKIPPED_SOURCES,
)

MODULES = {
    "Threat Intel / Platforms",
    "Threat Intel / IOC Feeds",
    "Document / Leak",
    "Global Energy / Industrial",
    "Non-US Corporate / UBO",
    "R&D / TECHINT",
    "Biotech / MEDINT",
    "Macro / Humanitarian",
    "Network Exposure",
    "Cloud EO",
    "Override / Air ADS-B",
}


def test_part4_register_is_stubs_and_reference_only():
    rows = get_part4("demo")["register"]
    assert rows["total"] == 32
    assert rows["by_status"] == {"stub": 30, "reference": 2}
    assert rows["by_status"].get("wired", 0) == 0
    assert set(rows["by_module"]) == MODULES
    assert len(rows["sources"]) == 32
    assert {source["status"] for source in PART4_SOURCES} == {"stub", "reference"}
    assert {source["id"] for source in PART4_SOURCES if source["status"] == "reference"} == {
        "abusech_ioc",
        "cisa_kev",
    }
    for source in PART4_SOURCES:
        assert all(source.get(field) for field in ("id", "module", "name", "status", "access", "license", "note"))
        assert source["module"] in MODULES
    assert "No Part 4 external source is live" in rows["wired_note"]


def test_oss_platforms_reuse_before_rebuild_and_return_no_records():
    payload = get_part4("demo")
    platforms = payload["oss_platforms"]
    assert [p["platform_id"] for p in platforms] == [
        "misp", "opencti", "openaleph", "aleph_pro", "gem", "climate_trace",
    ]
    by_id = {p["platform_id"]: p for p in platforms}
    assert len(OSS_PLATFORMS) == 6
    assert len(PLATFORM_ADAPTERS) == 6
    for platform in platforms:
        assert platform["result"]["status"] == "stub"
        assert platform["result"]["available"] is False
        assert platform["result"]["records"] == []
        assert platform["reuse_before_rebuild"] is True
        assert platform["reuse_rule"]
        assert platform["schema_mapping"]
        assert platform["spine_targets"]
        assert platform["result"]["schema_hooks"]["native_integration"]
        assert "No request" in platform["result"]["message"]
        assert "no records" in platform["result"]["message"].lower()

    misp = by_id["misp"]
    assert "AGPLv3" in misp["license"] and misp["version"] == "v2.5"
    assert "CIRCL" in misp["native_integration"] and "abuse.ch" in misp["native_integration"]
    assert "CISA KEV" in misp["native_integration"] and "OTX" in misp["native_integration"]
    assert "Do not rebuild" in misp["reuse_rule"]

    opencti = by_id["opencti"]
    assert opencti["license"] == "Apache 2.0"
    assert "native MISP connector" in opencti["native_integration"]
    assert "STIX 2.1 GraphQL" in opencti["native_integration"]
    assert "actors, campaigns, and TTPs" in opencti["native_integration"]
    assert "Do not build a custom IOC graph" in opencti["reuse_rule"]

    openaleph = by_id["openaleph"]
    assert "DARC fork" in openaleph["name"] and "FollowTheMoney" in openaleph["native_integration"]
    assert "OCR" in openaleph["native_integration"]
    assert "names, phones, and tax IDs" in openaleph["native_integration"]

    gem = by_id["gem"]
    assert "GIPT Sept 2026" in gem["version"] and "Ownership Tracker Nov 2026" in gem["version"]
    assert "31,000+ assets" in gem["native_integration"]
    assert "27,000+ entities" in gem["native_integration"]
    assert "PermID" in gem["native_integration"] and "LEI" in gem["native_integration"]
    assert "ownership trees" in gem["native_integration"]

    climate = by_id["climate_trace"]
    assert climate["version"] == "v5.14.0"
    assert "901M assets" in climate["native_integration"]
    assert "11,575 power plants" in climate["native_integration"]
    assert "beta api" in climate["availability"].lower()
    assert "low" in climate["availability"].lower()
    assert "filings lag" in climate["native_integration"]


def test_2026_overrides_apply_over_part1_and_part3():
    payload = get_part4("demo")
    overrides = payload["overrides"]
    assert overrides["groups"] == 2
    assert overrides["provider_count"] == 5
    adsb = overrides["adsb"]
    assert adsb["action"] == "replace"
    assert {row["id"] for row in adsb["providers"]} == {"adsb_lol", "opensky", "adsb_fi", "avioadsb"}
    by_id = {row["id"]: row for row in adsb["providers"]}
    assert "500 keyless/day" in by_id["adsb_lol"]["access"]
    assert "1,000 free key/day" in by_id["adsb_lol"]["access"]
    assert "7,200/day with feeder" in by_id["adsb_lol"]["access"]
    assert "ODbL 1.0" in by_id["adsb_lol"]["license"]
    assert "400 anonymous" in by_id["opensky"]["access"]
    assert "4,000 registered" in by_id["opensky"]["access"]
    assert "8,000 feeder" in by_id["opensky"]["access"]
    assert "non-commercial" in by_id["opensky"]["license"].lower()
    assert "1 request/sec" in by_id["adsb_fi"]["access"]
    assert "personal non-commercial" in by_id["adsb_fi"]["access"]
    assert "100 requests/day anonymous" in by_id["avioadsb"]["access"]
    assert "10,000/month contributor" in by_id["avioadsb"]["access"]
    assert all(
        word in by_id["avioadsb"]["access"]
        for word in ("ACARS", "VDL2", "HFDL", "SATCOM", "ADS-C")
    )

    patents = overrides["patents"]
    assert patents["action"] == "replace"
    assert [row["id"] for row in patents["providers"]] == ["uspto_odp"]
    assert "2026-03-20" in patents["removed_reason"]
    assert "only supported patent source" in patents["providers"][0]["access"]

    skipped = {row["id"]: row for row in SKIPPED_SOURCES}
    assert skipped.keys() == {"adsb_exchange", "airplanes_live", "opencorporates", "patentsview"}
    assert "$10/mo" in skipped["adsb_exchange"]["reason"]
    assert "$25/mo" in skipped["airplanes_live"]["reason"]
    assert "2,250" in skipped["opencorporates"]["reason"] and "500 calls/mo" in skipped["opencorporates"]["reason"]
    assert "2026-03-20" in skipped["patentsview"]["reason"]

    assert all(check["present"] and check["updated_note"] for check in overrides["applied_checks"])
    part1 = {row["id"]: row for row in SOURCE_CATALOG}
    assert part1["adsb_lol"]["status"] == "reference"
    assert "2026" in part1["adsb_lol"]["note"]
    assert "ODbL 1.0" in part1["adsb_lol"]["license"]
    assert part1["opensky"]["status"] == "wired"
    assert part1["adsb_fi"]["status"] == "wired"
    assert part1["avioadsb"]["status"] == "reference"
    assert "2026" in part1["avioadsb"]["note"]
    part3 = {row["id"]: row for row in PART3_SOURCES}
    assert part3["uspto_odp"]["status"] == "stub"
    assert "PatentsView" in part3["uspto_odp"]["note"]
    assert "USPTO Open Data Portal only" in part3["uspto_odp"]["note"]
    assert "opencorporates" not in part1
    assert "patentsview" not in part1


def test_scope_boundary_stubs_never_mock_or_collect():
    payload = get_part4("demo")
    scope = payload["scope_boundary"]
    assert [row["adapter_id"] for row in scope] == [
        "paid_commercial_feeds",
        "proprietary_internal_telemetry",
        "automated_strategic_intent",
    ]
    assert len(SCOPE_BOUNDARY) == 3
    for row in scope:
        assert row["out_of_scope"] is True
        assert row["mock_allowed"] is False
        assert row["result"]["status"] == "stub"
        assert row["result"]["available"] is False
        assert row["result"]["records"] == []
        assert "out of scope" in row["result"]["message"].lower()
        assert "do not mock" in row["result"]["message"].lower()
        assert row["result"]["schema_hooks"]["mock_allowed"] is False
    by_id = {row["adapter_id"]: row for row in scope}
    for phrase in ("sub-meter imagery", "dark-web stealer corpora", "shipping manifests"):
        assert phrase in by_id["paid_commercial_feeds"]["examples"]
    assert "human ACH queue" in by_id["automated_strategic_intent"]["reason"]


def test_shared_spine_reuses_part3_without_duplicate_logic():
    payload = get_part4("demo")
    spine = payload["spine"]
    items = {item["id"]: item for item in spine["items"]}
    assert list(items) == ["entity_resolution", "provenance", "ach_queue", "anti_spoofing", "query_opsec"]
    assert spine["reused_count"] == 5
    assert all(item["reused"] is True and item["status"] == "reused" for item in items.values())
    assert "10 profiles -> 5 matches -> 3 clusters" in items["entity_resolution"]["evidence"]
    assert "6/6 claims complete" in items["provenance"]["evidence"]
    assert "1 open / 1 queue items" in items["ach_queue"]["evidence"]
    assert "high_priority_review" in items["anti_spoofing"]["evidence"]
    assert "proxy lookup: blocked" in items["query_opsec"]["evidence"]
    assert "no second ER scorer" in spine["note"]
    assert "Splink" in items["entity_resolution"]["component"]
    assert "ICS 206-01" in items["provenance"]["component"]
    assert "ACH" in items["ach_queue"]["component"]
    assert "No ADS-B connector is live" in items["anti_spoofing"]["rule"]
    assert "LATTICE_TARGET_PROXY" in items["query_opsec"]["detail"]
    assert "openaleph" in items["provenance"]["contributors"]
    assert "openaleph" in items["entity_resolution"]["contributors"]
    assert "openaleph" in items["ach_queue"]["contributors"]


def test_part4_payload_and_api_are_honest_in_demo_and_live():
    client = TestClient(app)
    demo_response = client.get("/api/part4?mode=demo")
    assert demo_response.status_code == 200
    demo = demo_response.json()
    expected_summary = {
        "register_total": 32,
        "register_stubs": 30,
        "register_reference": 2,
        "register_wired": 0,
        "oss_platforms": 6,
        "override_groups": 2,
        "override_providers": 5,
        "skipped_sources": 4,
        "scope_boundary_stubs": 3,
        "spine_reused": 5,
        "new_live_connectors": 0,
        "records_returned": 0,
        "stub_guard_ok": True,
    }
    for key, value in expected_summary.items():
        assert demo["summary"][key] == value, key
    assert isinstance(demo["summary"]["configured_platform_slots"], int)
    assert isinstance(demo["summary"]["configured_source_slots"], int)
    assert demo["version_tag"] == "v0.4"
    assert demo["synthetic"] is True
    assert "Part 4 adds no synthetic rows" in demo["gaps"][0]
    assert "LATTICE_TARGET_PROXY" in " ".join(demo["gaps"])
    assert all(row["result"]["records"] == [] for row in demo["oss_platforms"])
    assert all(row["result"]["records"] == [] for row in demo["sources"])
    assert all(row["result"]["records"] == [] for row in demo["scope_boundary"])
    assert demo["summary"]["stub_guard_ok"] is True
    assert no_records_check() is True

    live_response = client.get("/api/part4?mode=live")
    assert live_response.status_code == 200
    live = live_response.json()
    assert live["mode"] == "live"
    assert live["synthetic"] is False
    assert "No Part 4 OSS platform or free API is connected" in live["gaps"][0]
    assert live["summary"]["new_live_connectors"] == 0
    assert live["summary"]["records_returned"] == 0
    assert live["register"]["total"] == 32
    assert live["spine"]["items"]
    assert live["spine"]["reused_count"] == 5
    assert client.get("/api/part4?mode=invalid").status_code == 422
    assert all(row["result"]["available"] is False for row in live["sources"])
    assert all(adapter.fetch().available is False for adapter in [*PLATFORM_ADAPTERS, *SOURCE_ADAPTERS, *SCOPE_ADAPTERS])
    assert fetch_adapter("misp").records == []
    assert fetch_adapter("not_a_real_adapter") is None


def test_part4_schema_fields_and_env_are_declared_for_every_slot():
    assert len(SOURCE_ADAPTERS) == 32
    assert len(SCOPE_ADAPTERS) == 3
    for adapter in [*PLATFORM_ADAPTERS, *SOURCE_ADAPTERS, *SCOPE_ADAPTERS]:
        row = adapter.describe()
        assert row["adapter_id"]
        assert row["schema_fields"], row["adapter_id"]
        result = adapter.fetch()
        assert result.status == "stub"
        assert result.available is False
        assert result.records == []
        assert result.message
        assert result.fields == list(adapter.schema_fields)
    sources = {source["id"]: source for source in PART4_SOURCES}
    assert "COMPANIES_HOUSE_API_KEY" in sources["companies_house_uk"]["required_env"]
    assert "OGL v3.0" in sources["companies_house_uk"]["access"]
    assert "SEMANTIC_SCHOLAR_API_KEY" in sources["semantic_scholar"]["required_env"]
    assert "429" in sources["semantic_scholar"]["access"]
    assert "480k+ studies" in sources["clinicaltrials_v2"]["access"]
    assert "37M papers" in sources["pubmed"]["access"]
    assert "16,000+ series" in sources["world_bank"]["access"]
    assert "STAC" in sources["planetary_computer"]["name"]
    assert "NASA HLS v2.0" in sources["planetary_computer"]["access"]
    assert "Azure compute paid only if used" in sources["planetary_computer"]["access"]
    assert "passive DNS history" in sources["ripe_ris"]["access"]
    assert "BGP route leaks" in sources["ripe_ris"]["access"]
    assert "Open ports" in sources["shodan_internetdb"]["access"] or "open ports" in sources["shodan_internetdb"]["access"]
    assert "tax IDs" in sources["openaleph"]["access"]


def test_part4_config_keeps_scope_boundary_and_no_mocks():
    payload = get_part4("demo")
    text = str(payload).lower()
    for forbidden in ("classified weapons specification", "stealer logs sample", "mock telemetry"):
        assert forbidden not in text
    assert all(row["result"]["records"] == [] for row in payload["sources"])
    assert payload["summary"]["records_returned"] == 0
    assert PART4_OVERRIDES["adsb"]["removed"] == ["adsb_exchange", "airplanes_live"]
    assert PART4_OVERRIDES["patents"]["removed"] == ["patentsview"]
