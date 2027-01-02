from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.config import SOURCE_BY_ID
from backend.connectors.adsb_lol import fetch_adsb_lol_flights
from backend.connectors.base import ConnectorResult
from backend.connectors.eonet import normalize_eonet_events
from backend.connectors.gdacs import normalize_gdacs_rss
from backend.connectors.ofac import normalize_ofac_sdn_csv
from backend.db import (
    count_watchlist,
    get_event_rows,
    list_watchlist,
    replace_watchlist,
    upsert_events,
)
from backend.dynamic_regions import build_dynamic_regions
from backend.main import app
from backend.models import NormalizedEvent
from backend.part6_config import PROVIDER_CONFIGS, validate_policy
from backend.unified import unify_part_alerts

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
GLOBAL_LAT, GLOBAL_LON = 22.0, -79.5


def test_gdacs_rss_marks_natural_hazard_context_only():
    xml_text = """<?xml version="1.0" encoding="utf-8"?>
    <rss xmlns:gdacs="http://www.gdacs.org" xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#">
      <channel>
        <item>
          <title>Green earthquake in Test Region</title>
          <description>An earthquake occurred in Test Region.</description>
          <link>http://www.gdacs.org/report.aspx?eventtype=EQ&amp;eventid=42</link>
          <pubDate>Wed, 30 Dec 2026 11:00:00 GMT</pubDate>
          <guid>EQ42</guid>
          <geo:Point><geo:lat>22.1</geo:lat><geo:long>-79.5</geo:long></geo:Point>
          <gdacs:fromdate>Wed, 30 Dec 2026 10:30:00 GMT</gdacs:fromdate>
          <gdacs:eventtype>EQ</gdacs:eventtype>
          <gdacs:alertlevel>Green</gdacs:alertlevel>
        </item>
        <item>
          <title>Old item</title>
          <link>http://www.gdacs.org/old</link>
          <guid>OLD1</guid>
          <geo:Point><geo:lat>10</geo:lat><geo:long>10</geo:long></geo:Point>
          <gdacs:fromdate>Mon, 28 Dec 2026 10:30:00 GMT</gdacs:fromdate>
          <gdacs:eventtype>FL</gdacs:eventtype>
        </item>
      </channel>
    </rss>"""
    events = normalize_gdacs_rss(xml_text, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "gdacs_rss"
    assert event.category == "other"
    assert event.scope == "global"
    assert event.location_precision == "point"
    assert event.lat == 22.1 and event.lon == -79.5
    assert event.raw["natural_hazard"] is True
    assert event.raw["hazard_type"] == "Earthquake"
    assert "never" in event.summary.lower() or "not a strike" in event.summary.lower()
    assert event.url.startswith("https://")

    missing_time = xml_text.replace(
        "<gdacs:fromdate>Wed, 30 Dec 2026 10:30:00 GMT</gdacs:fromdate>", ""
    ).replace("<pubDate>Wed, 30 Dec 2026 11:00:00 GMT</pubDate>", "")
    assert normalize_gdacs_rss(missing_time, NOW) == []


def test_eonet_keeps_recent_point_natural_context_and_drops_polygon():
    payload = {
        "events": [
            {
                "id": "EONET_1",
                "title": "Test Wildfire",
                "link": "https://example.test/eonet/1",
                "categories": [{"id": "wildfires", "title": "Wildfires"}],
                "geometry": [
                    {
                        "date": "2026-12-30T10:00:00Z",
                        "type": "Point",
                        "coordinates": [-79.5, 22.1],
                        "magnitudeValue": 400,
                        "magnitudeUnit": "acres",
                    }
                ],
            },
            {
                "id": "EONET_2",
                "title": "Old Fire",
                "categories": [{"id": "wildfires", "title": "Wildfires"}],
                "geometry": [
                    {"date": "2026-12-20T10:00:00Z", "type": "Point", "coordinates": [10, 10]}
                ],
            },
            {
                "id": "EONET_3",
                "title": "Polygon Storm",
                "categories": [{"id": "severeStorms", "title": "Severe Storms"}],
                "geometry": [
                    {
                        "date": "2026-12-30T09:00:00Z",
                        "type": "Polygon",
                        "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]],
                    }
                ],
            },
        ]
    }
    events = normalize_eonet_events(payload, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "nasa_eonet"
    assert event.category == "other"
    assert event.scope == "global"
    assert event.raw["natural_hazard"] is True
    assert event.raw["hazard_type"] == "Wildfires"
    assert event.lat == 22.1 and event.lon == -79.5


def test_adsb_lol_uses_guard_and_flags_military_contact(monkeypatch):
    monkeypatch.setattr("backend.connectors.adsb_lol.ZONE_REQUEST_SPACING_SECONDS", 0)

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {
                "ac": [
                    {
                        "hex": "abc123",
                        "flight": "RCH999",
                        "t": "C17",
                        "lat": 26.6,
                        "lon": 56.4,
                        "seen_pos": 5,
                        "alt_baro": 30000,
                        "gs": 400,
                        "squawk": "1234",
                    },
                    {"hex": "def456", "flight": "TEST1", "lat": 26.5, "lon": 56.3, "seen_pos": 5},
                ]
            }

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse()

    client = FakeClient()
    result = fetch_adsb_lol_flights(client, NOW)
    assert result.status == "ok"
    assert len(client.calls) == 7
    assert all(call[0] == "adsb_lol_live" for call in client.calls)
    assert all(call[3] == 1800 for call in client.calls)
    assert result.fetched >= 14
    assert result.events
    assert all(event.source == "adsb_lol_live" for event in result.events)
    assert any("RCH999" in event.title for event in result.events)
    assert "ODbL" in result.message
    assert result.data["license"] == "ODbL 1.0"


def test_ofac_sdn_fetch_stores_and_searches_watchlist(isolated_db):
    csv_text = (
        '1,"TEST ENTITY",-0- ,"TESTPROG",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0-\n'
        '2,"TEST PERSON",individual,"PROG2",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0-\n'
        '3,"OTHER SHIPPING",vessel,"PROG3",-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0- ,-0-\n'
    )

    class FakeResponse:
        status_code = 200
        text = csv_text

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse()

    from backend.connectors.ofac import fetch_ofac_sdn

    client = FakeClient()
    result = fetch_ofac_sdn(client, NOW)
    assert client.calls[0][0] == "ofac_sdn"
    assert client.calls[0][3] == 24 * 3600
    assert result.status == "ok"
    assert result.fetched == 3
    entries = normalize_ofac_sdn_csv(csv_text)
    by_name = {entry["name"]: entry for entry in entries}
    assert by_name["TEST PERSON"]["entity_type"] == "Person"
    assert by_name["OTHER SHIPPING"]["entity_type"] == "Vessel"
    stored = replace_watchlist("live", "ofac_sdn", entries, NOW)
    assert stored == 3
    assert count_watchlist("live") == 3
    assert [row["name"] for row in list_watchlist("live", "TEST")] == ["TEST ENTITY", "TEST PERSON"]

    class CachedResponse(FakeResponse):
        cache_hit = True

    class CachedClient(FakeClient):
        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return CachedResponse()

    cached = fetch_ofac_sdn(CachedClient(), NOW)
    assert cached.status == "ok"
    assert cached.data["cached"] is True
    assert "entries" not in cached.data
    assert "cache" in cached.message.lower()


def _core_event(source, external_id, category, lat, lon, minutes_ago, *, place="TEST REGION", raw=None):
    return NormalizedEvent(
        source=source,
        external_id=external_id,
        category=category,
        title=f"{source} test event",
        lat=lat,
        lon=lon,
        observed_at=NOW - timedelta(minutes=minutes_ago),
        location_precision="point",
        location_name=place,
        scope="global",
        raw=raw or {},
    )


def test_dynamic_region_merges_same_place_and_attaches_natural_context(isolated_db):
    events = [
        _core_event(
            "firms_viirs", "firms:west", "thermal", 35.0, 23.5, 40,
            place="Crete", raw={"hotspots": 20, "max_frp_mw": 30.0},
        ),
        _core_event(
            "usgs_quake", "usgs:west", "seismic", 35.05, 23.55, 35,
            place="Crete", raw={"magnitude": 3.4, "place": "Crete"},
        ),
        _core_event(
            "firms_viirs", "firms:east", "thermal", 35.3, 26.5, 30,
            place="Crete", raw={"hotspots": 20, "max_frp_mw": 30.0},
        ),
        _core_event(
            "usgs_quake", "usgs:east", "seismic", 35.35, 26.55, 25,
            place="Crete", raw={"magnitude": 3.5, "place": "Crete"},
        ),
        # Natural hazard context near the merged region.
        NormalizedEvent(
            source="gdacs_rss",
            external_id="gdacs:fire-1",
            category="other",
            title="GDACS Wildfire: Crete",
            summary="Natural hazard context only.",
            lat=35.1,
            lon=24.0,
            observed_at=NOW - timedelta(minutes=20),
            location_precision="point",
            location_name="GDACS wildfire event",
            scope="global",
            raw={"natural_hazard": True, "hazard_type": "Wildfire"},
        ),
    ]
    upsert_events("live", events, NOW)
    regions = build_dynamic_regions(get_event_rows("live"), NOW)
    assert len(regions) == 1
    region = regions[0]
    assert region["metrics"]["event_count"] == 4
    assert region["metrics"]["context_events"] == 1
    assert region["metrics"]["natural_hazard_context"] is True
    assert region["metrics"]["hazard_labels"] == ["Wildfire"]
    assert len(region["event_ids"]) == 5
    assert "gdacs_rss" in region["sources"]
    assert any("Natural hazard context: Wildfire" in line for line in region["rationale"])


def test_unified_part_alert_conversion_maps_sources_and_programs():
    part7 = [
        {
            "alert_id": "p7_1",
            "confidence_score": 80,
            "domains": ["seismic", "pressure"],
            "proxy_sources": ["usgs_quake", "open_meteo_pressure"],
            "lat": 26.6,
            "lon": 56.3,
            "summary": "Seismic and pressure proxy aligned.",
            "timestamp": "2026-12-30T11:30:00Z",
            "contributors": [
                {
                    "id": "obs:1",
                    "kind": "proxy_observation",
                    "source": "usgs_quake",
                    "domain": "seismic",
                    "metric": "earthquake_magnitude",
                    "value": 4.2,
                    "unit": "Mw",
                    "observed_at": "2026-12-30T11:20:00Z",
                    "lat": 26.58,
                    "lon": 56.31,
                }
            ],
            "disconfirmation_check": {"checks": [{"label": "Weather front", "detail": "Clear."}]},
        }
    ]
    part8 = [
        {
            "alert_id": "p8_1",
            "confidence_score": 88,
            "domains": ["radar", "thermal"],
            "corroborated_sources": ["nexrad_level2", "firms_viirs"],
            "station_id": "KVBX",
            "lat": 34.84,
            "lon": -120.45,
            "summary": "Radar return aligned with thermal.",
            "timestamp": "2026-12-30T11:20:00Z",
        }
    ]
    part9 = [
        {
            "alert_id": "ctx-1",
            "confidence_score": 84,
            "domains": ["air_quality", "lightning"],
            "trigger_sources": ["airnow", "lightning_potential"],
            "location_name": "KVBX",
            "lat": 34.84,
            "lon": -120.45,
            "summary": "Air quality and lightning aligned.",
            "timestamp": "2026-12-30T11:10:00Z",
        }
    ]
    alerts = unify_part_alerts(part7, part8, part9, now=NOW)
    assert len(alerts) == 3
    assert len({alert["id"] for alert in alerts}) == 3
    assert all(alert["tier"] == "multi-source" for alert in alerts)
    by_program = {alert["score_breakdown"]["program"]: alert for alert in alerts}
    assert set(by_program) == {"part7", "part8", "part9"}
    assert by_program["part7"]["sources"] == ["baro_pressure", "usgs_quake"]
    assert by_program["part7"]["region_id"] == "hormuz"
    assert "Earthquake" in by_program["part7"]["rationale"][0] or "Seismic" in by_program["part7"]["rationale"][0]
    assert by_program["part8"]["region_id"] == "us_calibration"
    assert by_program["part9"]["sources"] == ["airnow", "open_meteo_lightning"]
    assert by_program["part7"]["contributors"][0]["category"] == "seismic"


def test_live_ingest_unifies_promoted_part7_alert_into_overview_and_brief(isolated_db, monkeypatch):
    now = datetime.now(UTC)

    def fake_firms(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 local thermal cluster",
            events=[
                NormalizedEvent(
                    source="firms_viirs",
                    external_id="firms:local",
                    category="thermal",
                    title="Local thermal cluster",
                    lat=26.57,
                    lon=56.38,
                    observed_at=now - timedelta(minutes=15),
                    url="https://example.test/firms",
                    location_precision="point",
                    scope="local",
                    raw={"hotspots": 4, "max_frp_mw": 20.0},
                )
            ],
        )

    monkeypatch.setattr("backend.ingest.CONNECTORS", [("firms_viirs", fake_firms)])
    monkeypatch.setattr(
        "backend.ingest.run_part7_analysis",
        lambda dataset, now: {
            "promoted_alerts": [
                {
                    "alert_id": "p7_test",
                    "confidence_score": 81,
                    "domains": ["seismic", "pressure"],
                    "proxy_sources": ["usgs_quake", "open_meteo_pressure"],
                    "lat": 26.6,
                    "lon": 56.3,
                    "summary": "Merged pipeline test cue.",
                    "timestamp": now.isoformat().replace("+00:00", "Z"),
                    "contributors": [
                        {
                            "id": "obs:p7-test",
                            "kind": "proxy_observation",
                            "source": "usgs_quake",
                            "domain": "seismic",
                            "metric": "earthquake_magnitude",
                            "value": 3.8,
                            "unit": "Mw",
                            "observed_at": now.isoformat().replace("+00:00", "Z"),
                            "lat": 26.58,
                            "lon": 56.31,
                        }
                    ],
                }
            ],
            "suppressed_alerts": [],
        },
    )
    monkeypatch.setattr(
        "backend.ingest.run_part8_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    monkeypatch.setattr(
        "backend.ingest.run_part9_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    with TestClient(app) as client:
        response = client.post("/api/ingest")
        assert response.status_code == 200
        payload = response.json()
        assert payload["summary"]["proxy_alerts"] == 1
        overview = payload["overview"]
        unified = [a for a in overview["alerts"] if a["id"].startswith("ALT-PART7-")]
        assert len(unified) == 1
        assert unified[0]["score_breakdown"]["program"] == "part7"
        assert unified[0]["region_id"] == "hormuz"
        assert len(unified[0]["contributors"]) == 1
        assert len(unified[0]["events"]) == 1
        evidence = unified[0]["events"][0]
        assert evidence["contributor"] is True
        assert evidence["source"] == "usgs_quake"
        assert evidence["category"] == "seismic"
        assert "earthquake_magnitude" in evidence["title"]
        assert any(a["title"].startswith("Part 7 proxy cue") for a in overview["alerts"])
        brief = client.get("/api/brief?mode=live").json()
        assert "Merged pipeline test cue." in brief["markdown"]


def test_new_feeds_are_in_catalog_and_have_valid_guard_policies():
    for source_id in (
        "baro_pressure",
        "swpc_dst",
        "gdacs_rss",
        "nasa_eonet",
        "adsb_lol_live",
        "ofac_sdn",
    ):
        assert source_id in SOURCE_BY_ID
        assert SOURCE_BY_ID[source_id]["status"] == "wired"
    for provider in ("adsb_lol_live", "gdacs_rss", "nasa_eonet"):
        ok, detail = validate_policy(PROVIDER_CONFIGS[provider])
        assert ok, detail
