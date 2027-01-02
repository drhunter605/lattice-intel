from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend.connectors.base import ConnectorResult
from backend.connectors.emsc import normalize_emsc_geojson
from backend.connectors.firms import (
    FIRMS_KEYLESS_CSV_URL,
    FIRMS_KEYLESS_CSV_URLS,
    fetch_firms,
    normalize_firms_csv,
)
from backend.connectors.usgs import normalize_usgs_geojson
from backend.db import (
    get_event_rows,
    list_dynamic_regions,
    replace_dynamic_regions,
    upsert_events,
)
from backend.dynamic_regions import build_dynamic_alerts, build_dynamic_regions
from backend.main import app
from backend.models import NormalizedEvent
from backend.regions import region_id_for_point

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
GLOBAL_LAT, GLOBAL_LON = 22.0, -79.5


def test_global_firms_clusters_keep_significant_clusters_and_local_pack_events():
    header = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
        "confidence,version,bright_ti5,frp,daynight"
    )
    rows = [
        header,
        f"{GLOBAL_LAT},{GLOBAL_LON},330,1,1,2026-12-29,1000,N20,nominal,2.0NRT,290,8.0,D",
        f"{GLOBAL_LAT + 0.02},{GLOBAL_LON + 0.02},330,1,1,2026-12-29,1005,N20,nominal,2.0NRT,290,9.0,D",
        f"{GLOBAL_LAT - 0.02},{GLOBAL_LON - 0.02},330,1,1,2026-12-29,1010,N20,nominal,2.0NRT,290,7.0,D",
        "40.00,40.00,330,1,1,2026-12-29,1000,N20,nominal,2.0NRT,290,4.0,D",
        "26.57,56.38,330,1,1,2026-12-29,1100,N20,nominal,2.0NRT,290,12.5,D",
        "26.58,56.39,335,1,1,2026-12-29,1105,N20,nominal,2.0NRT,290,14.0,D",
    ]
    csv_text = "\n".join(rows)
    events = normalize_firms_csv(csv_text, NOW, global_mode=True)
    by_scope = {scope: [event for event in events if event.scope == scope] for scope in ("global", "local")}
    assert len(by_scope["global"]) == 1
    assert len(by_scope["local"]) == 1
    global_event = by_scope["global"][0]
    assert global_event.raw["hotspots"] == 3
    assert "bbox" not in global_event.raw
    assert "22.0°N" in global_event.location_name and "79.5°W" in global_event.location_name
    local_event = by_scope["local"][0]
    assert local_event.raw["hotspots"] == 2
    assert local_event.location_name == "AOI point"
    assert "bbox" in local_event.raw
    # Default AOI mode still drops the out-of-AOI rows.
    aoi_events = normalize_firms_csv(csv_text, NOW)
    assert len(aoi_events) == 1 and aoi_events[0].scope == "local"


def test_keyed_firms_also_pulls_global_keyless_cluster(monkeypatch):
    monkeypatch.setattr("backend.connectors.firms.FIRMS_MAP_KEY", "test-key")
    header = (
        "latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,"
        "confidence,version,bright_ti5,frp,daynight"
    )
    local_csv = "\n".join(
        [
            header,
            "26.57,56.38,330,1,1,2026-12-29,1100,N,VIIRS,n,2.0,290,12.5,D",
        ]
    )
    global_csv = "\n".join(
        [
            header,
            f"{GLOBAL_LAT},{GLOBAL_LON},330,1,1,2026-12-29,1000,N20,nominal,2.0NRT,290,8.0,D",
            f"{GLOBAL_LAT + 0.02},{GLOBAL_LON + 0.02},330,1,1,2026-12-29,1005,N20,nominal,2.0NRT,290,9.0,D",
            f"{GLOBAL_LAT - 0.02},{GLOBAL_LON - 0.02},330,1,1,2026-12-29,1010,N20,nominal,2.0NRT,290,7.0,D",
        ]
    )

    class FakeResponse:
        status_code = 200
        text = ""

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, ttl_s))
            response = FakeResponse()
            if url == FIRMS_KEYLESS_CSV_URL:
                response.text = global_csv
            elif url in FIRMS_KEYLESS_CSV_URLS:
                response.text = header
            else:
                response.text = local_csv
            return response

    client = FakeClient()
    result = fetch_firms(client, NOW)
    assert result.status == "ok"
    assert {event.scope for event in result.events} == {"local", "global"}
    assert len(client.calls) == 1 + len(FIRMS_KEYLESS_CSV_URLS)
    assert client.calls[0][2] == 1800
    assert client.calls[1][1] == FIRMS_KEYLESS_CSV_URL
    assert all(call[2] == 6 * 3600 for call in client.calls[1:])


def test_global_seismic_normalizers_mark_scope_outside_static_packs():
    assert region_id_for_point(GLOBAL_LAT, GLOBAL_LON) is None
    usgs = normalize_usgs_geojson(
        {
            "features": [
                {
                    "id": "us_global_1",
                    "properties": {
                        "mag": 3.2,
                        "magType": "ml",
                        "place": "20 km S of test",
                        "time": int((NOW - timedelta(minutes=20)).timestamp() * 1000),
                    },
                    "geometry": {"type": "Point", "coordinates": [GLOBAL_LON, GLOBAL_LAT, 12.0]},
                }
            ]
        },
        NOW,
    )
    assert len(usgs) == 1 and usgs[0].scope == "global"
    emsc = normalize_emsc_geojson(
        {
            "features": [
                {
                    "id": "emsc_global_1",
                    "geometry": {"type": "Point", "coordinates": [GLOBAL_LON, GLOBAL_LAT, 10.0]},
                    "properties": {
                        "unid": "emsc_global_1",
                        "time": "2026-12-29T11:50:00.000Z",
                        "flynn_region": "TEST REGION",
                        "depth": 10.0,
                        "mag": 3.1,
                        "magtype": "mb",
                    },
                }
            ]
        },
        NOW,
    )
    assert len(emsc) == 1 and emsc[0].scope == "global"


def _event(
    source: str,
    external_id: str,
    category: str,
    lat: float,
    lon: float,
    minutes_ago: int,
    *,
    scope: str = "global",
    raw: dict | None = None,
) -> NormalizedEvent:
    return NormalizedEvent(
        source=source,
        external_id=external_id,
        category=category,
        title=f"{source} test event",
        lat=lat,
        lon=lon,
        observed_at=NOW - timedelta(minutes=minutes_ago),
        location_precision="point",
        location_name="TEST REGION",
        scope=scope,
        raw=raw or {},
    )


def test_dynamic_region_needs_tension_and_ignores_local_events(isolated_db):
    weak = [
        _event(
            "firms_viirs", "firms:weak", "thermal", GLOBAL_LAT, GLOBAL_LON, 30,
            raw={"hotspots": 2, "max_frp_mw": 6.0},
        ),
        _event(
            "usgs_quake", "usgs:weak", "seismic", 10.0, 20.0, 20,
            raw={"magnitude": 3.0},
        ),
    ]
    upsert_events("live", weak, NOW)
    assert build_dynamic_regions(get_event_rows("live"), NOW) == []

    local = [
        _event(
            "firms_viirs", "firms:local", "thermal", 26.57, 56.38, 10, scope="local",
            raw={"hotspots": 10, "max_frp_mw": 25.0},
        ),
        _event(
            "usgs_quake", "usgs:local", "seismic", 26.58, 56.39, 9, scope="local",
            raw={"magnitude": 4.5},
        ),
    ]
    upsert_events("live", local, NOW)
    assert build_dynamic_regions(get_event_rows("live"), NOW) == []


def test_dynamic_region_cluster_creates_region_and_alert(isolated_db):
    events = [
        _event(
            "firms_viirs", "firms:cuba-1", "thermal", GLOBAL_LAT, GLOBAL_LON, 30,
            raw={"hotspots": 5, "max_frp_mw": 30.0},
        ),
        _event(
            "usgs_quake", "usgs:cuba-1", "seismic", GLOBAL_LAT + 0.1, GLOBAL_LON - 0.1, 20,
            raw={"magnitude": 3.2, "place": "TEST REGION"},
        ),
        # Same time but far away: stays a separate weak cluster.
        _event(
            "firms_viirs", "firms:far", "thermal", 10.0, 20.0, 25,
            raw={"hotspots": 1, "max_frp_mw": 2.0},
        ),
    ]
    upsert_events("live", events, NOW)
    regions = build_dynamic_regions(get_event_rows("live"), NOW)
    assert len(regions) == 1
    region = regions[0]
    assert region["kind"] == "dynamic"
    assert region["id"].startswith("auto_")
    assert set(region["categories"]) == {"thermal", "seismic"}
    assert region["score"] >= 55
    assert region["polygon"][0] == region["polygon"][-1]
    assert region["bbox"]["south"] <= GLOBAL_LAT <= region["bbox"]["north"]
    assert len(region["event_ids"]) == 2
    alerts = build_dynamic_alerts(regions, NOW)
    assert len(alerts) == 1
    alert = alerts[0]
    assert alert["tier"] == "multi-source"
    assert alert["region_id"] == region["id"]
    assert set(alert["event_ids"]) == set(region["event_ids"])

    replace_dynamic_regions("live", regions, NOW)
    assert len(list_dynamic_regions("live", now=NOW)) == 1
    # Automatic regions expire when their TTL passes.
    assert list_dynamic_regions("live", now=NOW + timedelta(days=2)) == []


def test_dynamic_regions_keep_only_top_scored_combinations(isolated_db):
    coords = [(0.0, 0.0), (10.0, -40.0), (-20.0, 20.0), (30.0, -30.0), (-30.0, 80.0)]
    assert all(region_id_for_point(lat, lon) is None for lat, lon in coords)
    events = []
    for index, (lat, lon) in enumerate(coords):
        events.append(
            _event(
                "firms_viirs", f"firms:top-{index}", "thermal", lat, lon, 30 + index,
                raw={"hotspots": 20, "max_frp_mw": 40.0},
            )
        )
    # Add a second domain to one cluster so it is clearly the top combination.
    events.append(
        _event(
            "usgs_quake", "usgs:top-0", "seismic", 0.05, 0.05, 25,
            raw={"magnitude": 3.5, "place": "TEST REGION"},
        )
    )
    upsert_events("live", events, NOW)
    regions = build_dynamic_regions(get_event_rows("live"), NOW)
    assert len(regions) == 3
    assert regions[0]["score"] == 100
    assert set(regions[0]["categories"]) == {"thermal", "seismic"}
    assert all(regions[0]["score"] >= region["score"] for region in regions)


def test_live_ingest_adds_dynamic_region_to_api(isolated_db, monkeypatch):
    now = datetime.now(UTC)

    def fake_firms(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 global thermal cluster",
            events=[
                _event(
                    "firms_viirs", "firms:api-global", "thermal", GLOBAL_LAT, GLOBAL_LON, 15,
                    raw={"hotspots": 4, "max_frp_mw": 24.0},
                ).model_copy(update={"observed_at": now - timedelta(minutes=15)})
            ],
        )

    def fake_usgs(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 global earthquake",
            events=[
                _event(
                    "usgs_quake", "usgs:api-global", "seismic", GLOBAL_LAT + 0.1, GLOBAL_LON, 10,
                    raw={"magnitude": 3.4, "place": "TEST REGION"},
                ).model_copy(update={"observed_at": now - timedelta(minutes=10)})
            ],
        )

    monkeypatch.setattr(
        "backend.ingest.CONNECTORS",
        [("firms_viirs", fake_firms), ("usgs_quake", fake_usgs)],
    )
    with TestClient(app) as client:
        response = client.post("/api/ingest")
        assert response.status_code == 200
        payload = response.json()
        assert payload["summary"]["dynamic_regions"] == 1
        overview = payload["overview"]
        assert len(overview["dynamic_regions"]) == 1
        region = overview["dynamic_regions"][0]
        assert region["kind"] == "dynamic"
        assert region["id"].startswith("auto_")
        assert len(overview["alerts"]) == 1
        alert = overview["alerts"][0]
        assert alert["region_id"] == region["id"]
        assert alert["tier"] == "multi-source"
        assert {event["scope"] for event in overview["events"]} == {"global"}
        assert len(overview["events"]) == 2
        assert set(overview["category_counts"]) == {"thermal", "seismic"}

        regions = client.get("/api/regions").json()
        assert [item["id"] for item in regions["dynamic_regions"]] == [region["id"]]
        assert {item["id"] for item in regions["regions"]} >= {"hormuz", "global_watch"}

        demo = client.get("/api/overview?mode=demo").json()
        assert demo["dynamic_regions"] == []
