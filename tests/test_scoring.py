from datetime import datetime, timedelta, timezone

from backend.models import NormalizedEvent
from backend.regions import get_region
from backend.scoring import build_alerts_from_events

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def event(
    source: str,
    category: str,
    minutes_ago: int,
    *,
    lat: float | None = None,
    lon: float | None = None,
    title: str = "Test signal",
    hotspots: int | None = None,
    external_id: str | None = None,
) -> NormalizedEvent:
    raw = {"hotspots": hotspots} if hotspots is not None else {}
    return NormalizedEvent(
        source=source,
        external_id=external_id or f"{source}:{category}:{minutes_ago}:{lat}:{lon}",
        category=category,  # type: ignore[arg-type]
        title=title,
        summary="test summary",
        lat=lat,
        lon=lon,
        observed_at=NOW - timedelta(minutes=minutes_ago),
        url="https://example.test/source",
        location_precision="point" if lat is not None and lon is not None else "aoi",
        raw=raw,
    )


def build(isolated_db, events):
    isolated_db.upsert_events("test", events, NOW)
    return build_alerts_from_events(isolated_db.get_event_rows("test"), NOW)


def test_thermal_news_and_outage_form_one_multi_source_alert(isolated_db):
    events = [
        event("firms_viirs", "thermal", 60, lat=26.57, lon=56.38, title="VIIRS thermal cluster", hotspots=7),
        event("gdelt_doc", "news", 30, title="Wire item one", external_id="g1"),
        event("gdelt_doc", "news", 45, title="Wire item two", external_id="g2"),
        event("ioda", "outage", 45, title="BGP dip", external_id="o1"),
    ]
    alerts = build(isolated_db, events)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["tier"] == "multi-source"
    # thermal 24 + news 16 + outage 20 + convergence 14 + recency 8 = 82
    assert alert["score"] == 82
    assert alert["score_breakdown"]["base"] == 60
    assert alert["score_breakdown"]["convergence"] == 14
    assert len(alert["event_ids"]) == 4
    assert alert["title"].startswith("Multi-source convergence: thermal anomaly")
    assert "not a strike attribution" in " ".join(alert["rationale"])
    assert "count as one source for tiering" in " ".join(alert["rationale"])


def test_seismic_in_tectonic_aoi_is_weak_and_cannot_make_multi_source(isolated_db):
    alerts = build(
        isolated_db,
        [
            event("firms_viirs", "thermal", 60, lat=26.57, lon=56.38, title="VIIRS thermal cluster"),
            event("usgs_quake", "seismic", 50, lat=26.66, lon=56.31, title="M 3.1 earthquake"),
        ],
    )
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["tier"] == "unconfirmed"
    # thermal 24 + weak seismic 8 + proximity 6 + recency 8 = 46
    assert alert["score"] == 46
    assert alert["score_breakdown"]["category_weights"]["seismic"] == 8
    assert "tectonic" in " ".join(alert["rationale"]).lower()


def test_aoi_scoped_news_and_outage_do_not_form_multi_source_without_anchor(isolated_db):
    alerts = build(
        isolated_db,
        [
            event("gdelt_doc", "news", 20, title="Wire item", external_id="g1"),
            event("ioda", "outage", 30, title="Outage", external_id="o1"),
        ],
    )
    assert len(alerts) == 2
    assert all(alert["tier"] == "unconfirmed" for alert in alerts)
    assert all(alert["lat"] is None and "AOI-scoped" in alert["location_name"] for alert in alerts)
    by_source = {alert["sources"][0]: alert for alert in alerts}
    assert by_source["gdelt_doc"]["score"] == 24  # 16 + recency 8
    assert by_source["ioda"]["score"] == 28  # 20 + recency 8
    assert "wire activity" in by_source["gdelt_doc"]["title"]


def test_aoi_scoped_news_does_not_attach_to_outside_aoi_point_cluster(isolated_db):
    alerts = build(
        isolated_db,
        [
            event("gdelt_doc", "news", 20, title="Hormuz wire item", external_id="g1"),
            event(
                "adsb_fi", "air", 10, lat=34.85, lon=-120.40,
                title="Possible military aircraft — KVBX", external_id="air1",
            ),
        ],
    )
    assert len(alerts) == 2
    assert all(alert["tier"] == "unconfirmed" for alert in alerts)
    by_source = {alert["sources"][0]: alert for alert in alerts}
    assert by_source["gdelt_doc"]["lat"] is None
    assert by_source["adsb_fi"]["lat"] == 34.85
    assert "Hormuz" not in by_source["adsb_fi"]["location_name"]
    assert "Outside PIR AOI" in by_source["adsb_fi"]["location_name"]


def test_repeated_wire_items_count_once_for_score_and_tier(isolated_db):
    alerts = build(
        isolated_db,
        [
            event("firms_viirs", "thermal", 90, lat=26.57, lon=56.38, hotspots=3),
            event("gdelt_doc", "news", 40, title="Wire A", external_id="g1"),
            event("gdelt_doc", "news", 35, title="Wire B", external_id="g2"),
            event("gdelt_doc", "news", 30, title="Wire C", external_id="g3"),
        ],
    )
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["tier"] == "multi-source"
    # thermal 24 + news 16 once + convergence 14 + recency 8 = 62
    assert alert["score"] == 62
    assert len(alert["event_ids"]) == 4
    assert alert["title"].count("wire spike") == 1


def test_spatial_radius_and_time_window_keep_clusters_apart(isolated_db):
    far_events = [
        event("firms_viirs", "thermal", 60, lat=26.57, lon=56.38, external_id="a", hotspots=2),
        event("firms_viirs", "thermal", 60, lat=25.20, lon=55.00, external_id="b", hotspots=2),
    ]
    alerts = build(isolated_db, far_events)
    assert len(alerts) == 2
    assert all(alert["tier"] == "unconfirmed" for alert in alerts)

    isolated_db.delete_dataset("test")
    late_events = [
        event("firms_viirs", "thermal", 7 * 60, lat=26.57, lon=56.38, external_id="old-thermal", hotspots=2),
        event("gdelt_doc", "news", 30, title="Late wire item", external_id="late-news"),
    ]
    alerts = build(isolated_db, late_events)
    # 6.5 h apart: the wire item cannot attach and stays a separate unconfirmed signal.
    assert len(alerts) == 2
    assert all(alert["tier"] == "unconfirmed" for alert in alerts)


def test_stale_events_are_ignored(isolated_db):
    alerts = build(
        isolated_db,
        [event("firms_viirs", "thermal", 25 * 60, lat=26.57, lon=56.38, hotspots=2)],
    )
    assert alerts == []


def test_region_ids_follow_point_geometry_and_aoi_context(isolated_db):
    events = [
        event("firms_viirs", "thermal", 60, lat=26.57, lon=56.38, hotspots=2, external_id="h"),
        event("adsb_fi", "air", 10, lat=34.85, lon=-120.40, title="US aircraft", external_id="us"),
        event("firms_viirs", "thermal", 20, lat=51.50, lon=-0.12, hotspots=1, external_id="global"),
    ]
    alerts = build(isolated_db, events)
    assert len(alerts) == 3
    by_lat = {alert["lat"]: alert for alert in alerts}
    assert by_lat[26.57]["region_id"] == "hormuz"
    assert by_lat[34.85]["region_id"] == "us_calibration"
    assert by_lat[51.50]["region_id"] == "global_watch"

    isolated_db.delete_dataset("test")
    isolated_db.upsert_events(
        "test",
        [event("gdelt_doc", "news", 20, title="Hormuz wire", external_id="g1")],
        NOW,
    )
    hormuz_alerts = build_alerts_from_events(isolated_db.get_event_rows("test"), NOW)
    assert len(hormuz_alerts) == 1
    assert hormuz_alerts[0]["lat"] is None
    assert hormuz_alerts[0]["region_id"] == "hormuz"

    isolated_db.delete_dataset("test")
    isolated_db.upsert_events(
        "test",
        [event("gdelt_doc", "news", 20, title="US wire", external_id="us-wire")],
        NOW,
    )
    us_alerts = build_alerts_from_events(
        isolated_db.get_event_rows("test"), NOW, aoi=get_region("us_calibration")
    )
    assert len(us_alerts) == 1
    assert us_alerts[0]["lat"] is None
    assert us_alerts[0]["region_id"] == "us_calibration"
