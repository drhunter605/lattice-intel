"""Stage 1 region tests: pack shapes, tier fields, and geometry validation."""

from __future__ import annotations

from copy import deepcopy

import pytest

from backend.config import PIR, SCORE_WEIGHTS, TECTONIC_SEISMIC_WEIGHT
from backend.regions import (
    DEFAULT_CATEGORY_WEIGHTS,
    GLOBAL_WATCH_REGION_ID,
    KNOWN_FEEDS,
    PRIMARY_REGION_ID,
    REGIONS,
    US_ONLY_FEEDS,
    bbox_contains_polygon,
    get_region,
    point_in_bbox,
    point_in_polygon,
    region_as_legacy_pir,
    region_id_for_point,
    validate_region,
    validate_region_errors,
)


EXPECTED_IDS = {
    "hormuz",
    "red_sea_bab_el_mandeb",
    "black_sea",
    "taiwan_strait",
    "korean_peninsula",
    "us_calibration",
    "global_watch",
}
HOT_ZONE_IDS = EXPECTED_IDS - {"us_calibration", "global_watch"}
CANDIDATE_HOT_ZONE_IDS = HOT_ZONE_IDS - {"hormuz"}


def test_regions_endpoint_exposes_pack_shapes(isolated_db):
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        response = client.get("/api/regions")
    assert response.status_code == 200
    payload = response.json()
    assert payload["primary_region_id"] == PRIMARY_REGION_ID
    assert {region["id"] for region in payload["regions"]} == EXPECTED_IDS
    hormuz = next(region for region in payload["regions"] if region["id"] == "hormuz")
    assert hormuz["aoi_name"] == "Strait of Hormuz corridor"
    assert len(hormuz["polygon"]) >= 4
    assert "feed_bindings" not in hormuz
    assert "tier_policy" not in hormuz
    assert "alert_policy" not in hormuz


def test_region_ids_kinds_and_flags_are_unique_and_honest():
    by_id = {region["id"]: region for region in REGIONS}
    assert set(by_id) == EXPECTED_IDS
    assert len(REGIONS) == len(by_id) == 7
    assert all(isinstance(region["enabled"], bool) for region in REGIONS)
    assert all(region["cost_usd"] == 0 for region in REGIONS)
    assert all(region["waveform_free"] is True for region in REGIONS)
    assert {region["kind"] for region in REGIONS} == {
        "hot_zone",
        "calibration",
        "global_watch",
    }
    assert {region["id"] for region in REGIONS if region["kind"] == "hot_zone"} == (
        HOT_ZONE_IDS
    )
    assert by_id["us_calibration"]["kind"] == "calibration"
    assert by_id["global_watch"]["kind"] == "global_watch"


def test_all_pack_shapes_and_geometry_are_valid():
    for region in REGIONS:
        validate_region(region)
    for region_id in EXPECTED_IDS:
        pack = get_region(region_id)
        assert validate_region_errors(pack) == []
        if pack["kind"] == "global_watch":
            assert pack["bbox"] is None
            assert pack["polygon"] == []
            assert pack["center"] is None
            assert pack["places"] == []
            continue
        bbox = pack["bbox"]
        polygon = pack["polygon"]
        assert polygon[0] == polygon[-1], region_id
        assert bbox_contains_polygon(bbox, polygon), region_id
        assert point_in_bbox(pack["center"]["lat"], pack["center"]["lon"], bbox), region_id
        assert pack["places"], region_id
        assert pack["monitored_points"], region_id
        assert all(
            -90 <= place["lat"] <= 90 and -180 <= place["lon"] <= 180
            for place in pack["places"]
        )


def test_tier_fields_match_the_plan():
    for region in REGIONS:
        policy = region["tier_policy"]
        assert policy["min_dwell_days"] == 7
        assert policy["quiet_timer_days"] == {"2_to_1": 7, "1_to_0": 5}
        assert policy["upgrade"]["0_to_1"] == {"score": 60.0, "days": 2}
        assert policy["upgrade"]["1_to_2"]["score"] == 70.0
        assert policy["upgrade"]["1_to_2"]["days"] == 3
        assert policy["upgrade"]["1_to_2"]["requires_analyst"] is True
        assert policy["upgrade"]["1_to_2"]["baseline_days"] == 14
        assert policy["upgrade"]["fast_upgrade"] == {"score": 80.0, "min_domains": 2}
        assert policy["downgrade"]["2_to_1"] == {"score": 40.0, "days": 7}
        assert policy["downgrade"]["1_to_0"] == {"score": 35.0, "days": 5}
        assert policy["coverage_hold"] is True
        assert policy["tier2_requires_analyst"] is True
        assert region["alert_policy"]["min_baseline_days"] == 14
        assert region["alert_policy"]["sigma_threshold"] == 2.5

    assert get_region("hormuz")["initial_tier"] == 2
    assert get_region("us_calibration")["initial_tier"] == 2
    assert get_region("us_calibration")["tier_policy"]["auto_tiered"] is False
    assert get_region("global_watch")["initial_tier"] is None
    assert get_region("global_watch")["tier_policy"]["auto_tiered"] is False
    for region_id in CANDIDATE_HOT_ZONE_IDS:
        pack = get_region(region_id)
        assert pack["initial_tier"] == 0
        assert pack["tier_policy"]["auto_tiered"] is True


def test_feed_bindings_and_terms_follow_us_only_limits():
    for region in REGIONS:
        bindings = set(region["feed_bindings"])
        assert bindings
        assert bindings <= KNOWN_FEEDS
        assert len(bindings) == len(region["feed_bindings"])
        if region["kind"] == "hot_zone":
            assert region["gdelt_terms"]
            assert region["ioda_countries"]
            assert region["seismic_weight"] in {8, 12}
            assert "seismic" in region["weak_categories"]

    us_feeds = set(get_region("us_calibration")["feed_bindings"])
    assert US_ONLY_FEEDS <= us_feeds
    for region_id in CANDIDATE_HOT_ZONE_IDS:
        feeds = set(get_region(region_id)["feed_bindings"])
        assert not (feeds & US_ONLY_FEEDS), region_id
    hormuz_feeds = set(get_region("hormuz")["feed_bindings"])
    assert not (hormuz_feeds & US_ONLY_FEEDS)
    assert "nga_msi" in hormuz_feeds


def test_validation_rejects_bad_geometry_and_missing_fields():
    good = get_region("hormuz")

    missing_polygon = deepcopy(good)
    missing_polygon["polygon"] = []
    with pytest.raises(ValueError, match="polygon"):
        validate_region(missing_polygon)

    open_polygon = deepcopy(good)
    open_polygon["polygon"] = good["polygon"][:-1]
    with pytest.raises(ValueError, match="closed"):
        validate_region(open_polygon)

    bad_bbox = deepcopy(good)
    bad_bbox["bbox"] = {"west": 59.0, "south": 24.0, "east": 54.0, "north": 28.0}
    with pytest.raises(ValueError, match="bbox"):
        validate_region(bad_bbox)

    empty_places = deepcopy(good)
    empty_places["places"] = []
    with pytest.raises(ValueError, match="places"):
        validate_region(empty_places)

    missing_tier_policy = deepcopy(good)
    missing_tier_policy["tier_policy"] = {}
    with pytest.raises(ValueError, match="tier_policy"):
        validate_region(missing_tier_policy)

    unknown_feed = deepcopy(good)
    unknown_feed["feed_bindings"] = ["firms_viirs", "not_a_feed"]
    with pytest.raises(ValueError, match="feed_bindings"):
        validate_region(unknown_feed)

    with pytest.raises(KeyError):
        get_region("not_a_region")


def test_hormuz_keeps_the_legacy_pir_01_contract():
    assert PRIMARY_REGION_ID == "hormuz"
    pack = get_region("hormuz")
    assert pack["id"] == "hormuz"
    assert pack["pir_id"] == "PIR-01"
    assert PIR["id"] == "PIR-01"
    assert PIR["name"] == "Hormuz maritime disruption"
    assert PIR["question"] == pack["question"]
    assert PIR["intent"] == pack["intent"]
    assert PIR["aoi_name"] == "Strait of Hormuz corridor"
    assert PIR["bbox"] == {"west": 54.0, "south": 24.0, "east": 59.0, "north": 28.0}
    assert PIR["polygon"] == pack["polygon"]
    assert PIR["lookback_hours"] == 24
    assert PIR["window_hours"] == 6
    assert PIR["radius_km"] == 50
    assert PIR["tectonic_zone"] is True
    assert PIR["places"] == pack["places"]
    assert SCORE_WEIGHTS == DEFAULT_CATEGORY_WEIGHTS
    assert TECTONIC_SEISMIC_WEIGHT == 8
    assert region_as_legacy_pir(pack)["id"] == "PIR-01"
    assert get_region("hormuz")["id"] == "hormuz"


def test_region_id_for_point_matches_packs_and_leaves_unmatched_open():
    assert GLOBAL_WATCH_REGION_ID == "global_watch"
    hormuz = get_region("hormuz")
    us_pack = get_region("us_calibration")
    assert point_in_polygon(hormuz["center"]["lat"], hormuz["center"]["lon"], hormuz["polygon"])
    assert region_id_for_point(hormuz["center"]["lat"], hormuz["center"]["lon"]) == "hormuz"
    assert region_id_for_point(us_pack["center"]["lat"], us_pack["center"]["lon"]) == "us_calibration"
    # A point outside every enabled pack has no geometric match.
    assert region_id_for_point(0.0, 0.0) is None
    assert region_id_for_point(None, None) is None
    assert region_id_for_point("bad", 10.0) is None
