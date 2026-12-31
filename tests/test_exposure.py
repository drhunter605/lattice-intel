from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.brief import build_brief
from backend.db import (
    get_event_rows,
    list_dynamic_regions,
    replace_dynamic_regions,
    upsert_events,
)
from backend.dynamic_regions import build_dynamic_regions
from backend.exposure import build_area_exposure, exposure_reference_info
from backend.ingest import get_overview
from backend.main import app
from backend.models import NormalizedEvent

UTC = timezone.utc
DUBAI = (25.2048, 55.2708)
GLOBAL_LAT, GLOBAL_LON = 22.0, -79.5


def test_exposure_reference_has_static_sources_and_caveats():
    info = exposure_reference_info()
    assert info["version"]
    assert info["radius_km"] == 50.0
    assert info["max_items"] == 3
    assert info["counts"]["ports"] > 500
    assert info["counts"]["airports"] > 500
    assert info["counts"]["power_plants"] > 1000
    assert info["counts"]["hospitals"] > 5000
    assert info["counts"]["places"] > 1000
    licenses = {source["layer"]: source["license"] for source in info["sources"]}
    assert "Public domain" in licenses["ports"]
    assert "CC BY 4.0" in licenses["power_plants"]
    assert "CC0" in licenses["hospitals"]
    joined = " ".join(info["caveats"]).lower()
    assert "static reference" in joined
    assert "not live telemetry" in joined
    assert "not a current census count" in joined
    assert "unknown coverage, not zero" in joined


def test_area_exposure_lists_nearby_assets_and_population_for_dubai():
    exposure = build_area_exposure(*DUBAI)
    assert exposure["kind"] == "static_reference"
    assert exposure["radius_km"] == 50.0
    assert exposure["reference_date"]
    assert exposure["source_note"].startswith("Static reference:")
    assert "Natural Earth" in exposure["source_note"]
    assert "WRI Global Power Plant Database" in exposure["source_note"]
    assert "CC BY 4.0" in exposure["source_note"]

    for kind in ("ports", "airports", "power_plants", "hospitals"):
        layer = exposure[kind]
        assert layer["total"] >= len(layer["items"]) >= 1
        assert len(layer["items"]) <= 3
        distances = [item["distance_km"] for item in layer["items"]]
        assert distances == sorted(distances)
        assert all(0 <= distance <= 50.0 for distance in distances)
        assert all(item["name"] for item in layer["items"])

    assert any(item["name"] == "Dubai" for item in exposure["ports"]["items"])
    assert any("Dubai" in item["name"] for item in exposure["airports"]["items"])
    assert exposure["power_plants"]["items"][0]["capacity_mw"] >= 100
    assert exposure["power_plants"]["items"][0]["fuel"]
    assert exposure["hospitals"]["items"][0]["country"]

    population = exposure["population"]
    assert population["estimate"] >= 1_000_000
    assert population["places_count"] >= 1
    assert population["places"][0]["population"] == max(
        item["population"] for item in population["places"]
    )
    assert any(item["name"] == "Dubai" for item in population["places"])
    assert exposure["caveats"]


def test_area_exposure_handles_empty_ocean_and_rejects_bad_coordinates():
    empty = build_area_exposure(0.0, -140.0)
    for kind in ("ports", "airports", "power_plants", "hospitals"):
        assert empty[kind] == {"total": 0, "items": []}
    assert empty["population"]["estimate"] == 0
    assert empty["population"]["places_count"] == 0
    assert empty["population"]["places"] == []
    assert empty["caveats"]

    try:
        build_area_exposure(91.0, 0.0)
    except ValueError:
        pass
    else:
        raise AssertionError("out-of-range latitude must fail")


def _event(external_id: str, category: str, lat: float, lon: float, now: datetime) -> NormalizedEvent:
    raw = {"hotspots": 5, "max_frp_mw": 30.0} if category == "thermal" else {"magnitude": 3.2}
    return NormalizedEvent(
        source="firms_viirs" if category == "thermal" else "usgs_quake",
        external_id=external_id,
        category=category,
        title=f"{category} test event",
        lat=lat,
        lon=lon,
        observed_at=now - timedelta(minutes=10),
        location_precision="point",
        location_name="TEST REGION",
        scope="global",
        raw=raw,
    )


def test_dynamic_region_stores_exposure_and_brief_shows_it(isolated_db):
    now = datetime.now(UTC)
    events = [
        _event("firms:exposure", "thermal", GLOBAL_LAT, GLOBAL_LON, now),
        _event("usgs:exposure", "seismic", GLOBAL_LAT + 0.05, GLOBAL_LON, now),
    ]
    upsert_events("live", events, now)
    regions = build_dynamic_regions(get_event_rows("live"), now)
    assert len(regions) == 1
    region = regions[0]
    assert region["exposure"]["kind"] == "static_reference"
    assert region["exposure"]["radius_km"] == 50.0
    assert any("static reference data only" in gap for gap in region["local_gaps"])

    replace_dynamic_regions("live", regions, now)
    stored = list_dynamic_regions("live", now=now)
    assert len(stored) == 1
    assert stored[0]["exposure"] == region["exposure"]

    # Stored rows with no exposure JSON get a fresh static card on read.
    conn = isolated_db._connect()
    try:
        conn.execute("UPDATE dynamic_regions SET exposure_json = '{}' WHERE dataset = 'live'")
        conn.commit()
    finally:
        conn.close()
    backfilled = list_dynamic_regions("live", now=now)
    assert backfilled[0]["exposure"]["kind"] == "static_reference"

    overview = get_overview("live")
    assert overview["dynamic_regions"][0]["exposure"]["reference_date"]
    assert any("Area exposure" in caveat or "area exposure" in caveat for caveat in overview["caveats"])

    brief = build_brief(overview)
    ids = [section["id"] for section in brief["sections"]]
    assert "exposure" in ids
    exposure_section = next(section for section in brief["sections"] if section["id"] == "exposure")
    assert exposure_section["title"] == "Static area exposure for 1 automatic region"
    assert len(exposure_section["regions"]) == 1
    assert exposure_section["regions"][0]["exposure"]["radius_km"] == 50.0
    assert exposure_section["caveats"]
    assert "Ports:" in brief["markdown"]
    assert "Airports:" in brief["markdown"]
    assert "Power plants:" in brief["markdown"]
    assert "Hospitals:" in brief["markdown"]
    assert "Population:" in brief["markdown"]
    assert "static reference" in brief["markdown"].lower()
    assert "not a current census count" in brief["markdown"].lower()
    assert "WRI Global Power Plant Database" in brief["markdown"]

    with TestClient(app) as client:
        regions_payload = client.get("/api/regions").json()
        assert regions_payload["dynamic_regions"][0]["exposure"]["kind"] == "static_reference"
        live_brief = client.get("/api/brief?mode=live").json()
        assert "exposure" in [section["id"] for section in live_brief["sections"]]
        assert "Area exposure" in live_brief["markdown"]
        demo_brief = client.get("/api/brief?mode=demo").json()
        assert "exposure" not in [section["id"] for section in demo_brief["sections"]]
