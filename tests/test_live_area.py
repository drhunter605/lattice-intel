"""Ukraine/Russia live area tests: region pack, feeds, and region-scoped alerts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.connectors.adsbfi import adsbfi_zones
from backend.connectors.baro import BARO_STATIONS
from backend.connectors.google_news import (
    GOOGLE_NEWS_ENDPOINT,
    GOOGLE_NEWS_REGION_ID,
    fetch_google_news,
    normalize_google_news_rss,
)
from backend.connectors.ioda import (
    build_ioda_context_observations,
    fetch_ioda,
    normalize_ioda_payload,
)
from backend.connectors.opensky import opensky_zones
from backend.models import NormalizedEvent
from backend.part9_config import MONITORED_LOCATIONS
from backend.regions import (
    get_region,
    point_in_bbox,
    point_in_polygon,
    region_id_for_point,
)
from backend.scoring import build_alerts_from_events

UTC = timezone.utc
NOW = datetime(2027, 1, 2, 4, 0, tzinfo=UTC)

RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Ukraine war - Google News</title>
<item>
  <title>Strike reported near Kyiv - Test Wire</title>
  <link>https://news.example.test/story-1</link>
  <pubDate>Sat, 02 Jan 2027 03:10:00 GMT</pubDate>
  <source url="https://news.example.test">Test Wire</source>
</item>
<item>
  <title>Drone alert across Ukraine - Other News</title>
  <link>https://news.example.test/story-2</link>
  <pubDate>Fri, 01 Jan 2027 22:30:00 GMT</pubDate>
  <source url="https://other.example.test">Other News</source>
</item>
<item>
  <title>Old story outside the lookback</title>
  <link>https://news.example.test/old</link>
  <pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate>
</item>
</channel></rss>
"""


def test_ukraine_russia_region_pack_covers_targets():
    pack = get_region("black_sea")
    assert pack["name"] == "Ukraine and Russia war zone"
    assert pack["aoi_name"] == "Ukraine, western Russia and Black Sea"
    assert pack["bbox"] == {"west": 22.0, "south": 41.0, "east": 42.5, "north": 60.5}
    assert pack["ioda_countries"] == ["UKR", "RUS"]
    for feed in ("adsb_fi", "opensky", "google_news_rss", "ioda", "baro_pressure"):
        assert feed in pack["feed_bindings"], feed
    for lat, lon in (
        (50.45, 30.52),  # Kyiv
        (46.48, 30.72),  # Odesa
        (49.99, 36.23),  # Kharkiv
        (44.62, 33.52),  # Sevastopol
        (47.24, 39.71),  # Rostov-on-Don
        (55.76, 37.62),  # Moscow
        (59.94, 30.3),  # Saint Petersburg
        (43.85, 34.5),  # Black Sea center
    ):
        assert point_in_polygon(lat, lon, pack["polygon"]), (lat, lon)
        assert point_in_bbox(lat, lon, pack["bbox"]), (lat, lon)
        assert region_id_for_point(lat, lon) == "black_sea", (lat, lon)
    assert region_id_for_point(26.0, 56.5) == "hormuz"
    assert region_id_for_point(51.5, -0.12) is None
    names = {point["name"] for point in pack["monitored_points"]}
    for name in ("Kyiv", "Odesa", "Kharkiv", "Sevastopol", "Rostov-on-Don", "Moscow"):
        assert name in names


def test_live_area_region_endpoint_exposes_updated_pack(isolated_db):
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        payload = client.get("/api/regions").json()
    area = next(row for row in payload["regions"] if row["id"] == "black_sea")
    assert area["name"] == "Ukraine and Russia war zone"
    assert area["bbox"]["north"] == 60.5
    assert len(area["polygon"]) == 15
    assert "feed_bindings" not in area


def test_flight_zones_include_ukraine_and_black_sea():
    adsb = {zone["id"]: zone for zone in adsbfi_zones()}
    assert len(adsbfi_zones()) == 7
    assert adsb["ukraine"]["lat"] == 46.48 and adsb["ukraine"]["lon"] == 30.72
    assert adsb["ukraine"]["dist"] == 250
    assert adsb["black_sea"]["lat"] == 43.85 and adsb["black_sea"]["lon"] == 34.5
    assert adsb["black_sea"]["dist"] == 180

    sky = {zone["id"]: zone for zone in opensky_zones()}
    assert len(opensky_zones()) == 6
    assert sky["ukraine_black_sea"]["lamin"] == 41.0
    assert sky["ukraine_black_sea"]["lamax"] == 51.5
    assert sky["ukraine_black_sea"]["lomin"] == 27.0
    assert sky["ukraine_black_sea"]["lomax"] == 42.5


def test_ukraine_russia_stations_are_configured():
    baro_ids = {station["id"] for station in BARO_STATIONS}
    for station_id in (
        "kyiv", "odesa", "kharkiv", "dnipro", "lviv",
        "sevastopol", "rostov", "moscow", "saint_petersburg",
    ):
        assert station_id in baro_ids, station_id
    monitored_ids = {str(row["id"]) for row in MONITORED_LOCATIONS}
    for location_id in (
        "KYIV", "ODESA", "KHARKIV", "DNIPRO", "LVIV",
        "SEVASTOPOL", "ROSTOV", "MOSCOW", "SAINT_PETERSBURG",
    ):
        assert location_id in monitored_ids, location_id


class FakeResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def fetch_with_guard(self, provider, url, params, ttl_s):
        self.calls.append((provider, url, params, ttl_s))
        return self.response


def test_google_news_rss_normalizes_war_news_with_region_scope(monkeypatch):
    monkeypatch.setattr("backend.connectors.google_news.PIR", {"lookback_hours": 24})
    events = normalize_google_news_rss(RSS_XML, NOW)
    assert len(events) == 2
    assert all(event.source == "google_news_rss" for event in events)
    assert all(event.category == "news" for event in events)
    assert all(event.lat is None and event.lon is None for event in events)
    assert all(event.location_precision == "aoi" for event in events)
    assert all(event.raw["region_id"] == GOOGLE_NEWS_REGION_ID for event in events)
    assert all("Ukraine war" in event.raw["query"] for event in events)
    assert events[0].observed_at > events[1].observed_at
    assert "Test Wire" in events[0].summary
    assert events[0].title.startswith("Strike reported near Kyiv")
    assert "Other News" in events[1].summary

    client = FakeClient(FakeResponse(200, RSS_XML))
    result = fetch_google_news(client, NOW)
    assert result.status == "ok"
    assert len(result.events) == 2
    assert result.data["region_id"] == "black_sea"
    provider, url, params, ttl_s = client.calls[0]
    assert provider == "google_news_rss"
    assert url == GOOGLE_NEWS_ENDPOINT
    assert ttl_s == 1800
    assert "Ukraine war" in params["q"]

    rate_limited = fetch_google_news(FakeClient(FakeResponse(429, "slow down")), NOW)
    assert rate_limited.status == "error" and "429" in rate_limited.message
    empty = fetch_google_news(
        FakeClient(FakeResponse(200, "<rss><channel></channel></rss>")), NOW
    )
    assert empty.status == "empty"


def test_ioda_fetches_ukr_rus_and_marks_region_scope():
    start = int((NOW - timedelta(hours=1)).timestamp())

    class Response:
        status_code = 200

        def __init__(self, payload):
            self._payload = payload
            self.text = ""

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

    class Client:
        def __init__(self):
            self.codes = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            assert provider == "ioda" and ttl_s == 1800
            code = params["entityCode"]
            self.codes.append(code)
            data = []
            if code in {"UKR", "RUS"}:
                data = [
                    {
                        "location": f"country/{code}",
                        "location_name": "Ukraine" if code == "UKR" else "Russia",
                        "start": start,
                        "duration": 1200,
                        "datasource": "bgp",
                        "score": 4,
                        "method": "median",
                    }
                ]
            return Response({"data": data})

    client = Client()
    result = fetch_ioda(client, NOW)
    assert client.codes == ["IRN", "ARE", "OMN", "UKR", "RUS"]
    assert result.status == "ok"
    by_code = {event.raw["country_code"]: event for event in result.events}
    assert set(by_code) == {"UKR", "RUS"}
    assert by_code["UKR"].raw["region_id"] == "black_sea"
    assert by_code["UKR"].location_name == "Ukraine"
    assert by_code["RUS"].raw["region_id"] == "black_sea"
    rows = build_ioda_context_observations(result.events, client.codes, NOW)
    assert len(rows) == 5
    by_loc = {row["location_id"]: row for row in rows}
    assert by_loc["UKR"]["value"] == 0.25
    assert by_loc["UKR"]["lat"] == 50.45 and by_loc["UKR"]["lon"] == 30.52
    assert by_loc["UKR"]["raw"]["region_id"] == "black_sea"
    assert by_loc["IRN"]["raw"]["proxy_point"] == "AOI center"
    assert "region_id" not in by_loc["IRN"]["raw"]


def _event(
    source: str,
    category: str,
    minutes_ago: int,
    *,
    lat: float | None = None,
    lon: float | None = None,
    raw: dict | None = None,
    external_id: str | None = None,
):
    return NormalizedEvent(
        source=source,
        external_id=external_id or f"{source}:{category}:{minutes_ago}:{lat}:{lon}",
        category=category,  # type: ignore[arg-type]
        title=f"{source} test signal",
        summary="test summary",
        lat=lat,
        lon=lon,
        observed_at=NOW - timedelta(minutes=minutes_ago),
        url="https://example.test/source",
        location_precision="point" if lat is not None and lon is not None else "aoi",
        raw=raw or {},
    )


def _build(isolated_db, events):
    isolated_db.upsert_events("test", events, NOW)
    return build_alerts_from_events(isolated_db.get_event_rows("test"), NOW)


def test_region_scoped_news_and_outage_alerts_use_ukraine_area(isolated_db):
    alerts = _build(
        isolated_db,
        [
            _event(
                "google_news_rss", "news", 20,
                raw={"region_id": "black_sea", "publisher": "Test Wire"},
                external_id="gnews:1",
            ),
            _event(
                "ioda", "outage", 30,
                raw={"country_code": "UKR", "region_id": "black_sea"},
                external_id="ioda:ukr",
            ),
            _event(
                "firms_viirs", "thermal", 40,
                lat=26.57, lon=56.38, raw={"hotspots": 3}, external_id="hormuz-thermal",
            ),
        ],
    )
    assert len(alerts) == 3
    by_source = {alert["sources"][0]: alert for alert in alerts if alert["sources"] != ["firms_viirs"]}
    news_alert = by_source["google_news_rss"]
    assert news_alert["region_id"] == "black_sea"
    assert news_alert["lat"] is None
    assert "Ukraine" in news_alert["location_name"]
    assert "Ukraine, western Russia and Black Sea" in news_alert["title"]
    assert news_alert["tier"] == "unconfirmed"
    outage_alert = by_source["ioda"]
    assert outage_alert["region_id"] == "black_sea"
    assert outage_alert["tier"] == "unconfirmed"
    thermal = next(alert for alert in alerts if alert["sources"] == ["firms_viirs"])
    assert thermal["region_id"] == "hormuz"
    assert thermal["tier"] == "unconfirmed"
    assert "news" not in thermal["categories"]


def test_region_scoped_news_attaches_only_to_ukraine_cluster(isolated_db):
    alerts = _build(
        isolated_db,
        [
            _event(
                "adsb_fi", "air", 15,
                lat=50.45, lon=30.52, raw={"icao24": "ae1234"}, external_id="air-ua",
            ),
            _event(
                "google_news_rss", "news", 20,
                raw={"region_id": "black_sea", "publisher": "Test Wire"},
                external_id="gnews-ua",
            ),
            _event(
                "firms_viirs", "thermal", 40,
                lat=26.57, lon=56.38, raw={"hotspots": 3}, external_id="hormuz-thermal",
            ),
        ],
    )
    assert len(alerts) == 2
    air_alert = next(alert for alert in alerts if "adsb_fi" in alert["sources"])
    assert air_alert["tier"] == "multi-source"
    assert air_alert["region_id"] == "black_sea"
    assert set(air_alert["categories"]) == {"air", "news"}
    assert "google_news_rss" in air_alert["sources"]
    thermal = next(alert for alert in alerts if "firms_viirs" in alert["sources"])
    assert thermal["region_id"] == "hormuz"
    assert thermal["tier"] == "unconfirmed"
