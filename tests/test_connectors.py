from datetime import datetime, timedelta, timezone

from backend.connectors.firms import (
    FIRMS_KEYLESS_CSV_URL,
    fetch_firms,
    normalize_firms_csv,
)
from backend.connectors.gdelt import normalize_gdelt_articles
from backend.connectors.ioda import normalize_ioda_payload
from backend.connectors.usgs import normalize_usgs_geojson

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def test_firms_csv_clusters_close_hotspots_and_keeps_caveat():
    csv_text = "\n".join(
        [
            "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight",
            "26.57,56.38,330,1,1,2026-12-29,1100,N,VIIRS,n,2.0,290,12.5,D",
            "26.58,56.39,335,1,1,2026-12-29,1105,N,VIIRS,n,2.0,290,14.0,D",
            "25.00,56.00,330,1,1,2026-12-29,1000,N,VIIRS,l,2.0,290,3.0,D",
        ]
    )
    events = normalize_firms_csv(csv_text, NOW)
    assert len(events) == 2
    clustered = next(event for event in events if event.raw["hotspots"] == 2)
    assert clustered.category == "thermal"
    assert clustered.source == "firms_viirs"
    assert clustered.location_precision == "point"
    assert clustered.raw["max_frp_mw"] == 14.0
    assert clustered.observed_at == datetime(2026, 12, 29, 11, 5, tzinfo=UTC)
    assert "never treated as a strike indication" in clustered.summary
    assert "shallow" not in clustered.summary.lower()


def test_firms_without_key_uses_keyless_global_csv(monkeypatch):
    monkeypatch.setattr("backend.connectors.firms.FIRMS_MAP_KEY", "")
    csv_text = "\n".join(
        [
            "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,confidence,version,bright_ti5,frp,daynight",
            "26.57,56.38,330,1,1,2026-12-29,1100,N20,nominal,2.0NRT,290,12.5,D",
            "26.58,56.39,335,1,1,2026-12-29,1105,N20,nominal,2.0NRT,290,14.0,D",
            "40.00,40.00,330,1,1,2026-12-29,1000,N20,nominal,2.0NRT,290,3.0,D",
        ]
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

    client = FakeClient()
    result = fetch_firms(client, NOW)
    assert result.status == "ok"
    assert result.fetched == 1
    assert result.events[0].category == "thermal"
    assert result.events[0].raw["hotspots"] == 2
    assert "keyless" in result.message
    assert len(client.calls) == 1
    assert client.calls[0][0] == "firms_viirs"
    assert client.calls[0][1] == FIRMS_KEYLESS_CSV_URL
    assert client.calls[0][3] == 6 * 3600


def test_usgs_geojson_normalization():
    payload = {
        "features": [
            {
                "id": "us_test_1",
                "properties": {
                    "mag": 3.1,
                    "magType": "ml",
                    "place": "test place",
                    "time": int((NOW - timedelta(minutes=30)).timestamp() * 1000),
                    "url": "https://example.test/event",
                    "title": "M 3.1 - test place",
                },
                "geometry": {"type": "Point", "coordinates": [56.31, 26.66, 18.0]},
            },
            {"id": "broken", "properties": {}, "geometry": None},
        ]
    }
    events = normalize_usgs_geojson(payload, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "usgs_quake"
    assert event.category == "seismic"
    assert event.external_id == "us_test_1"
    assert event.lat == 26.66 and event.lon == 56.31
    assert event.raw["depth_km"] == 18.0
    assert "not a strike indicator" in event.summary
    assert event.location_precision == "point"


def test_gdelt_articles_dedupe_urls_and_stay_aoi_scoped():
    payload = {
        "articles": [
            {
                "url": "https://example.test/a",
                "title": "First wire item",
                "seendate": "20261229T110000Z",
                "domain": "example.test",
                "language": "English",
                "sourcecountry": "United States",
            },
            {
                "url": "https://example.test/a",
                "title": "Duplicate URL",
                "seendate": "20261229T111000Z",
                "domain": "example.test",
            },
            {
                "url": "https://example.test/b",
                "title": "Second wire item",
                "seendate": "20261229T100000Z",
                "domain": "example.test",
            },
            {
                "url": "https://example.test/old",
                "title": "Stale wire item",
                "seendate": "20261227T100000Z",
                "domain": "example.test",
            },
            {"url": "javascript:alert(1)", "title": "Bad URL", "seendate": "20261229T100000Z"},
        ]
    }
    events = normalize_gdelt_articles(payload, NOW)
    assert len(events) == 2
    assert all(event.source == "gdelt_doc" and event.category == "news" for event in events)
    assert all(event.location_precision == "aoi" and event.lat is None for event in events)
    assert "count once for tiering" in events[0].summary
    assert events[0].observed_at == datetime(2026, 12, 29, 11, 0, tzinfo=UTC)


def test_ioda_keeps_country_scope_and_drops_children_and_stale_events():
    payloads = {
        "IRN": {
            "data": [
                {
                    "location": "country/IRN",
                    "location_name": "Iran",
                    "start": int((NOW - timedelta(hours=1)).timestamp()),
                    "duration": 1800,
                    "datasource": "bgp",
                    "method": "median",
                    "score": 1420.0,
                },
                {
                    "location": "geoasn/123-IRN",
                    "location_name": "Example ASN",
                    "start": int((NOW - timedelta(hours=1)).timestamp()),
                    "duration": 1800,
                    "datasource": "bgp",
                    "score": 1420.0,
                },
                {
                    "location": "country/IRN",
                    "location_name": "Iran",
                    "start": int((NOW - timedelta(hours=30)).timestamp()),
                    "duration": 1800,
                    "datasource": "ping-slash24",
                    "score": 10.0,
                },
            ]
        }
    }
    events = normalize_ioda_payload(payloads, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "ioda" and event.category == "outage"
    assert event.location_precision == "aoi" and event.lat is None
    assert "Iran" in event.title
    assert event.raw["datasource"] == "bgp"
    assert event.raw["country_code"] == "IRN"
