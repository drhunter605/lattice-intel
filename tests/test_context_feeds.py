from __future__ import annotations

from datetime import datetime, timedelta, timezone

from backend.brief import build_brief
from backend.config import LIVE_CONTEXT_SOURCES, SOURCE_BY_ID
from backend.connectors.base import ConnectorResult
from backend.connectors.faa_nas import fetch_faa_nas, normalize_faa_nas, parse_faa_nas
from backend.connectors.noaa import (
    fetch_noaa_coops,
    fetch_noaa_ndbc,
    normalize_coops_water_level,
    normalize_ndbc_latest,
)
from backend.connectors.norfolk_cad import (
    NORFOLK_DATASET_URL,
    fetch_norfolk_fire_calls,
    normalize_norfolk_fire_calls,
)
from backend.connectors.portwatch import (
    PORTWATCH_DAILY_URL,
    fetch_portwatch,
    normalize_portwatch_daily,
)
from backend.connectors.reliefweb import fetch_reliefweb, normalize_reliefweb_reports
from backend.db import get_event_rows, upsert_events
from backend.dynamic_regions import build_dynamic_regions
from backend.ingest import get_overview, run_live_ingest
from backend.models import NormalizedEvent
from backend.part6_config import PROVIDER_CONFIGS, get_provider_policy, validate_policy

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 23, 10, tzinfo=UTC)
CLUSTER_NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
GLOBAL_LAT, GLOBAL_LON = 22.0, -79.5


class FakeResponse:
    def __init__(self, *, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


def test_portwatch_daily_chokepoints_use_guard_and_7_day_context():
    daily = {
        "features": [
            {
                "attributes": {
                    "date": "2026-12-27",
                    "portid": "chokepoint1",
                    "portname": "Suez Canal",
                    "n_total": 42,
                    "n_container": 10,
                    "n_tanker": 15,
                    "capacity": 90000,
                }
            },
            {
                "attributes": {
                    "date": "2026-12-01",
                    "portid": "chokepoint1",
                    "portname": "Suez Canal",
                    "n_total": 1,
                }
            },
        ]
    }
    events = normalize_portwatch_daily(daily, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "portwatch"
    assert event.category == "maritime"
    assert event.scope == "global"
    assert event.location_precision == "point"
    assert event.lat == 30.59335 and event.lon == 32.43688
    assert event.observed_at == datetime(2026, 12, 27, tzinfo=UTC)
    assert event.raw["context_lookback_hours"] == 168
    assert event.raw["date_only"] is True
    assert "42 total transits" in event.summary

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            if "outStatistics" in params:
                return FakeResponse(
                    payload={"features": [{"attributes": {"max_date": "2026-12-27"}}]}
                )
            return FakeResponse(payload=daily)

    client = FakeClient()
    result = fetch_portwatch(client, NOW)
    assert result.status == "ok"
    assert len(result.events) == 1
    assert len(client.calls) == 2
    assert all(call[0] == "portwatch" and call[3] == 6 * 3600 for call in client.calls)
    assert all(call[1] == PORTWATCH_DAILY_URL for call in client.calls)
    assert "outStatistics" in client.calls[0][2]
    assert client.calls[1][2]["where"] == "date = '2026-12-27'"


def test_reliefweb_is_skipped_without_appname_and_uses_guard_when_configured(monkeypatch):
    monkeypatch.delenv("RELIEFWEB_APPNAME", raising=False)

    class NeverClient:
        def fetch_with_guard(self, *args, **kwargs):
            raise AssertionError("ReliefWeb must not be called without an appname")

    skipped = fetch_reliefweb(NeverClient(), NOW)
    assert skipped.status == "skipped"
    assert "RELIEFWEB_APPNAME" in skipped.message

    payload = {
        "data": [
            {
                "id": "101",
                "fields": {
                    "title": "Flood update for coastal areas",
                    "url": "https://reliefweb.int/report/iran/flood-update",
                    "date": {"created": "2026-12-30T22:00:00+00:00"},
                    "primary_country": {"name": "Iran", "iso3": "IRN"},
                    "source": [{"name": "OCHA"}],
                    "disaster": [{"type": [{"name": "Flood"}]}],
                },
            },
            {
                "id": "102",
                "fields": {
                    "title": "Report with unknown country code",
                    "url": "https://reliefweb.int/report/zzz/report",
                    "date.created": "2026-12-29T00:00:00Z",
                    "primary_country": [{"name": "Unknown", "iso3": "ZZZ"}],
                },
            },
        ]
    }

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(payload=payload)

    monkeypatch.setenv("RELIEFWEB_APPNAME", "lattice-approved-test")
    client = FakeClient()
    result = fetch_reliefweb(client, NOW)
    assert result.status == "ok"
    assert len(result.events) == 2
    assert len(client.calls) == 1
    provider, url, params, ttl_s = client.calls[0]
    assert provider == "reliefweb"
    assert params["appname"] == "lattice-approved-test"
    assert ttl_s == 1800
    by_title = {event.title: event for event in result.events}
    iran = next(event for event in result.events if "Flood update" in event.title)
    assert iran.category == "news"
    assert iran.scope == "global"
    assert iran.location_precision == "aoi"
    assert iran.lat is None and iran.lon is None
    assert iran.location_name == "Iran"
    assert iran.raw["location_level"] == "country"
    assert "no point geometry" in iran.summary.lower()
    unknown = next(event for event in result.events if "unknown country" in event.title)
    assert unknown.location_precision == "aoi"
    assert unknown.lat is None and unknown.lon is None
    assert len(by_title) == 2

    class DeniedClient:
        def fetch_with_guard(self, provider, url, params, ttl_s):
            return FakeResponse(status_code=403)

    denied = fetch_reliefweb(DeniedClient(), NOW)
    assert denied.status == "skipped"
    assert "HTTP 403" in denied.message
    assert "RELIEFWEB_APPNAME" in denied.message


def test_noaa_ndbc_selects_monitored_stations_and_drops_stale_rows():
    text = "\n".join(
        [
            "#STN LAT LON YYYY MM DD hh mm WDIR WSPD GST WVHT DPD APD MWD PRES PTDY ATMP WTMP DEWP VIS TIDE",
            "41025 35.026 -75.380 2026 12 30 22 40 310 4.0 6.0 MM MM MM MM 1020.2 MM MM 23.0 MM MM MM",
            "99999 10.000 20.000 2026 12 30 22 40 310 4.0 6.0 MM MM MM MM 1020.2 MM MM 23.0 MM MM MM",
            "46026 37.750 -122.838 2026 12 20 22 50 240 10.0 13.0 4.5 13 8.0 288 MM MM MM 16.5 MM MM MM",
        ]
    )
    events = normalize_ndbc_latest(text, NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "noaa_ndbc"
    assert event.category == "maritime"
    assert event.scope == "global"
    assert event.location_precision == "point"
    assert event.raw["station_id"] == "41025"
    assert event.raw["wind_mps"] == 4.0
    assert event.raw["pressure_hpa"] == 1020.2
    assert "4 m/s" in event.title

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(text=text)

    client = FakeClient()
    result = fetch_noaa_ndbc(client, NOW)
    assert result.status == "ok" and len(result.events) == 1
    assert client.calls[0][0] == "noaa_ndbc"


def test_noaa_coops_water_level_uses_guard_for_fixed_stations():
    payload = {
        "metadata": {"id": "8638610", "name": "Sewells Point", "lat": "36.9428", "lon": "-76.3286"},
        "data": [{"t": "2026-12-30 23:00", "v": "0.358", "s": "0.010", "f": "1,0,0,0", "q": "p"}],
    }
    events = normalize_coops_water_level(payload, "8638610", NOW)
    assert len(events) == 1
    event = events[0]
    assert event.source == "noaa_coops"
    assert event.category == "maritime"
    assert event.scope == "global"
    assert event.location_precision == "point"
    assert event.lat == 36.9428 and event.lon == -76.3286
    assert event.observed_at == datetime(2026, 12, 30, 23, 0, tzinfo=UTC)
    assert event.raw["value_m"] == 0.358
    assert event.raw["datum"] == "MLLW"

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            station = params["station"]
            return FakeResponse(
                payload={
                    "metadata": {
                        "id": station,
                        "name": f"Station {station}",
                        "lat": "36.9428",
                        "lon": "-76.3286",
                    },
                    "data": [{"t": "2026-12-30 23:00", "v": "0.358", "s": "0.010", "q": "p"}],
                }
            )

    client = FakeClient()
    result = fetch_noaa_coops(client, NOW)
    assert result.status == "ok"
    assert len(result.events) == 3
    assert len(client.calls) == 3
    assert all(call[0] == "noaa_coops" for call in client.calls)


def test_faa_nas_status_uses_static_coordinates_and_skips_unknown_codes():
    xml_text = """<AIRPORT_STATUS_INFORMATION>
      <Update_Time>Wed Dec 30 22:59:52 2026 GMT</Update_Time>
      <Delay_type><Name>Ground Delay Programs</Name><Ground_Delay_List>
        <Ground_Delay><ARPT>SFO</ARPT><Reason>wind</Reason><Avg>1 hour</Avg><Max>2 hours</Max></Ground_Delay>
      </Ground_Delay_List></Delay_type>
      <Delay_type><Name>General Arrival/Departure Delay Info</Name><Arrival_Departure_Delay_List>
        <Delay><ARPT>MIA</ARPT><Reason>TM Initiatives</Reason>
          <Arrival_Departure Type="Departure"><Min>31 minutes</Min><Max>45 minutes</Max><Trend>Increasing</Trend></Arrival_Departure>
        </Delay>
      </Arrival_Departure_Delay_List></Delay_type>
      <Delay_type><Name>Airport Closures</Name><Airport_Closure_List>
        <Airport><ARPT>LAX</ARPT><Reason>!LAX 05/277 LAX AD AP CLSD TO NON SKED TRANSIENT GA</Reason><Start>Dec 30</Start><Reopen>Dec 31 at 22:00 UTC.</Reopen></Airport>
        <Airport><ARPT>HNL</ARPT><Reason>!HNL 11/427 HNL AD AP CLSD TO V-22 VTOL</Reason><Start>Nov 26 at 12:48 UTC.</Start><Reopen>Dec 29 at 18:00 UTC.</Reopen></Airport>
        <Airport><ARPT>ZZZ</ARPT><Reason>test</Reason></Airport>
      </Airport_Closure_List></Delay_type>
    </AIRPORT_STATUS_INFORMATION>"""
    events, unmapped, observed_at = parse_faa_nas(xml_text, NOW)
    assert observed_at == datetime(2026, 12, 30, 22, 59, 52, tzinfo=UTC)
    assert unmapped == ["ZZZ"]
    assert {event.raw["airport_code"] for event in events} == {"SFO", "MIA", "LAX"}
    assert len(normalize_faa_nas(xml_text, NOW)) == 3
    # HNL has a Reopen time before Update_Time, so the expired notice is dropped.
    assert "HNL" not in {event.raw["airport_code"] for event in events}
    sfo = next(event for event in events if event.raw["airport_code"] == "SFO")
    assert sfo.source == "faa_nas"
    assert sfo.category == "air"
    assert sfo.scope == "global"
    assert sfo.location_precision == "point"
    assert sfo.lat == 37.6198 and sfo.lon == -122.3748
    assert "Ground delay program" in sfo.title
    assert "static reference" in sfo.summary.lower()
    assert "status_details" not in sfo.raw
    lax = next(event for event in events if event.raw["airport_code"] == "LAX")
    assert "closure/restriction notice" in lax.title.lower()
    assert "airport closure" not in lax.title.lower()
    assert "partial restrictions" in lax.summary.lower()

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(text=xml_text)

    client = FakeClient()
    result = fetch_faa_nas(client, NOW)
    assert result.status == "ok" and len(result.events) == 3
    assert client.calls[0][0] == "faa_nas"


def test_snapshot_context_clears_old_rows_on_next_poll(isolated_db, monkeypatch):
    now = datetime.now(UTC)
    old = NormalizedEvent(
        source="faa_nas",
        external_id="faa_nas:SFO",
        category="air",
        title="FAA NAS SFO: Ground delay program",
        lat=37.6198,
        lon=-122.3748,
        observed_at=now - timedelta(minutes=5),
        location_precision="point",
        location_name="SFO airport",
        scope="global",
        raw={"context_type": "faa_nas_airport_status", "context_lookback_hours": 48},
    )
    upsert_events("live", [old], now)
    assert any(row["source"] == "faa_nas" for row in get_event_rows("live"))

    def fake_faa(_client, _now):
        return ConnectorResult(
            status="empty",
            message="FAA NAS reported no active status.",
            data={"kind": "air_context", "source": "faa_nas", "snapshot": True},
        )

    monkeypatch.setattr("backend.ingest.CONNECTORS", [("faa_nas", fake_faa)])
    monkeypatch.setattr(
        "backend.ingest.run_part7_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    monkeypatch.setattr(
        "backend.ingest.run_part8_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    monkeypatch.setattr(
        "backend.ingest.run_part9_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    run_live_ingest()
    assert not any(row["source"] == "faa_nas" for row in get_event_rows("live"))


def test_faa_nas_drops_closure_notice_when_reopen_is_expired():
    xml_text = """<AIRPORT_STATUS_INFORMATION>
      <Update_Time>Wed Dec 30 22:59:52 2026 GMT</Update_Time>
      <Delay_type><Name>Airport Closures</Name><Airport_Closure_List>
        <Airport><ARPT>HNL</ARPT><Reason>!HNL 11/427 partial</Reason><Start>Nov 26 at 12:48 UTC.</Start><Reopen>Dec 29 at 18:00 UTC.</Reopen></Airport>
      </Airport_Closure_List></Delay_type>
    </AIRPORT_STATUS_INFORMATION>"""
    events, unmapped, _ = parse_faa_nas(xml_text, NOW)
    assert events == []
    assert unmapped == []


def test_norfolk_fire_rescue_calls_use_guard_and_proxy_point():
    payload = [
        {
            "callreceiveddate": "2026-12-30T00:00:00.000",
            "stationid": "Station 01",
            "medical_emergency": "8",
            "fire_alarm": "1",
            "hazardous_material": "0",
            "total": "12",
        },
        {
            "callreceiveddate": "2026-12-30T00:00:00.000",
            "stationid": "Station 02",
            "medical_emergency": "9",
            "structure_fire": "1",
            "total": "10",
        },
        {
            "callreceiveddate": "2026-12-29T00:00:00.000",
            "stationid": "Station 01",
            "total": "9",
        },
        {
            "callreceiveddate": "2026-12-30T00:00:00.000",
            "stationid": "Station 03",
            "total": "0",
        },
    ]
    events = normalize_norfolk_fire_calls(payload, NOW)
    assert len(events) == 2
    by_station = {event.raw["station_id"]: event for event in events}
    one = by_station["Station 01"]
    assert one.source == "norfolk_cad"
    assert one.category == "other"
    assert one.scope == "global"
    assert one.location_precision == "point"
    assert one.lat == 36.98405 and one.lon == -77.00736
    assert one.observed_at == datetime(2026, 12, 30, tzinfo=UTC)
    assert one.raw["context_lookback_hours"] == 72
    assert one.raw["proxy_point"] is True
    assert one.raw["counts"] == {"fire_alarm": 1, "medical_emergency": 8}
    assert "12 calls" in one.title and "proxy" in one.summary.lower()

    class FakeClient:
        def __init__(self):
            self.calls = []

        def fetch_with_guard(self, provider, url, params, ttl_s):
            self.calls.append((provider, url, params, ttl_s))
            return FakeResponse(payload=payload)

    client = FakeClient()
    result = fetch_norfolk_fire_calls(client, NOW)
    assert result.status == "ok" and len(result.events) == 2
    assert result.data["snapshot"] is True
    provider, url, params, ttl_s = client.calls[0]
    assert provider == "norfolk_socrata" and url == NORFOLK_DATASET_URL and ttl_s == 1800
    assert params["$where"] == "callreceiveddate >= '2026-12-27'"

    class EmptyClient:
        def fetch_with_guard(self, provider, url, params, ttl_s):
            return FakeResponse(payload=[])

    empty = fetch_norfolk_fire_calls(EmptyClient(), NOW)
    assert empty.status == "empty" and empty.data["snapshot"] is True


def test_new_context_feeds_have_policies_and_catalog_rows():
    assert len(PROVIDER_CONFIGS) == 45
    assert validate_policy(get_provider_policy("google_news_rss"))[0]
    assert SOURCE_BY_ID["google_news_rss"]["status"] == "wired"
    assert SOURCE_BY_ID["google_news_rss"]["source_role"] == "context_only"
    for provider in LIVE_CONTEXT_SOURCES:
        assert validate_policy(get_provider_policy(provider))[0]
    for source_id in LIVE_CONTEXT_SOURCES:
        assert SOURCE_BY_ID[source_id]["status"] == "wired"
    assert LIVE_CONTEXT_SOURCES == (
        "firms_viirs", "portwatch", "reliefweb", "noaa_ndbc", "noaa_coops",
        "faa_nas", "norfolk_cad",
    )


def test_every_catalog_source_has_a_source_role():
    from backend.config import SOURCE_CATALOG, SOURCE_ROLE_OPTIONS, SOURCE_BY_ID

    assert len(SOURCE_CATALOG) == len(SOURCE_BY_ID)
    for row in SOURCE_CATALOG:
        assert row["source_role"] in SOURCE_ROLE_OPTIONS
    assert SOURCE_BY_ID["noaa_drap"]["source_role"] == "model_prediction"
    assert SOURCE_BY_ID["open_meteo_lightning"]["source_role"] == "model_prediction"
    assert SOURCE_BY_ID["portwatch"]["source_role"] == "derived_measurement"
    assert SOURCE_BY_ID["ooni"]["source_role"] == "direct_observation"
    for source_id in ("noaa_drap", "ooni"):
        assert SOURCE_BY_ID[source_id]["status"] == "wired"
        assert validate_policy(get_provider_policy(source_id))[0]


def test_slow_daily_context_attaches_to_automatic_region(isolated_db):
    events = [
        NormalizedEvent(
            source="firms_viirs",
            external_id="firms:context-cluster",
            category="thermal",
            title="Global thermal cluster",
            lat=GLOBAL_LAT,
            lon=GLOBAL_LON,
            observed_at=CLUSTER_NOW - timedelta(minutes=30),
            location_precision="point",
            location_name="thermal cluster",
            scope="global",
            raw={"hotspots": 15, "max_frp_mw": 30.0},
        ),
        NormalizedEvent(
            source="portwatch",
            external_id="portwatch:chokepoint1:2026-12-27",
            category="maritime",
            title="PortWatch: Test Strait daily transits 42",
            lat=GLOBAL_LAT + 0.05,
            lon=GLOBAL_LON - 0.05,
            observed_at=CLUSTER_NOW - timedelta(hours=60),
            location_precision="point",
            location_name="Test Strait",
            scope="global",
            raw={
                "context_type": "portwatch_chokepoint_daily",
                "context_lookback_hours": 168,
                "portid": "chokepoint1",
                "n_total": 42,
            },
        ),
    ]
    upsert_events("live", events, CLUSTER_NOW)
    regions = build_dynamic_regions(get_event_rows("live"), CLUSTER_NOW)
    assert len(regions) == 1
    region = regions[0]
    assert region["metrics"]["context_events"] == 1
    assert "portwatch" in region["sources"]
    context_line = next(item for item in region["rationale"] if item.startswith("Local context:"))
    assert "IMF PortWatch 168 h" in context_line
    assert "48 h" not in context_line


def test_live_overview_and_brief_include_context_feed_items(isolated_db):
    now = datetime.now(UTC)
    events = [
        NormalizedEvent(
            source="portwatch",
            external_id="portwatch:test:old",
            category="maritime",
            title="PortWatch: Test Strait daily transits 42",
            lat=26.0,
            lon=56.5,
            observed_at=now - timedelta(hours=60),
            location_precision="point",
            location_name="Test Strait",
            scope="global",
            raw={"context_lookback_hours": 168, "context_type": "portwatch_chokepoint_daily"},
        ),
        NormalizedEvent(
            source="noaa_ndbc",
            external_id="ndbc:41025:test",
            category="maritime",
            title="NDBC station 41025: wind 4 m/s",
            lat=35.026,
            lon=-75.38,
            observed_at=now - timedelta(minutes=20),
            location_precision="point",
            location_name="NDBC station 41025",
            scope="global",
            raw={"context_type": "ndbc_marine_observation"},
        ),
        NormalizedEvent(
            source="reliefweb",
            external_id="reliefweb:test",
            category="news",
            title="ReliefWeb: Test humanitarian report",
            observed_at=now - timedelta(minutes=10),
            location_precision="aoi",
            location_name="Test country",
            scope="global",
            raw={"context_type": "reliefweb_report"},
        ),
        NormalizedEvent(
            source="faa_nas",
            external_id="faa_nas:SFO:test",
            category="air",
            title="FAA NAS SFO: Ground delay program",
            lat=37.6198,
            lon=-122.3748,
            observed_at=now - timedelta(minutes=5),
            location_precision="point",
            location_name="SFO airport",
            scope="global",
            raw={"context_type": "faa_nas_airport_status"},
        ),
        NormalizedEvent(
            source="noaa_coops",
            external_id="coops:8638610:test",
            category="maritime",
            title="NOAA tide gauge Sewells Point: water level 0.358 m",
            lat=36.9428,
            lon=-76.3286,
            observed_at=now - timedelta(minutes=15),
            location_precision="point",
            location_name="Sewells Point tide gauge",
            scope="global",
            raw={"context_type": "coops_water_level"},
        ),
        *[
            NormalizedEvent(
                source="faa_nas",
                external_id=f"faa_nas:LAX:extra-{index}",
                category="air",
                title=f"FAA NAS LAX: Ground delay program {index}",
                lat=33.9425,
                lon=-118.408,
                observed_at=now - timedelta(minutes=index + 1),
                location_precision="point",
                location_name="LAX airport",
                scope="global",
                raw={"context_type": "faa_nas_airport_status"},
            )
            for index in range(8)
        ],
    ]
    upsert_events("live", events, now)
    overview = get_overview("live")
    sources = {event["source"] for event in overview["events"]}
    assert {"portwatch", "noaa_ndbc", "reliefweb", "noaa_coops", "faa_nas"} <= sources
    # The 60-hour-old PortWatch item stays visible as context but not in the 24 h count.
    assert overview["metrics"]["raw_events_24h"] == 12
    brief = build_brief(overview)
    ids = [section["id"] for section in brief["sections"]]
    assert "context" in ids
    context = next(section for section in brief["sections"] if section["id"] == "context")
    assert context["total"] == 13
    assert len(context["events"]) == 8
    assert {event["source"] for event in context["events"]} == {
        "portwatch", "noaa_ndbc", "reliefweb", "noaa_coops", "faa_nas",
    }
    assert "Showing the latest 8 of 13 context item(s)" in brief["markdown"]
    assert "Context feeds" in brief["markdown"]
    assert "IMF PortWatch" in brief["markdown"]
    assert "ReliefWeb" in brief["markdown"]
    assert "FAA NAS" in brief["markdown"]
    assert "NOAA CO-OPS" in brief["markdown"]
    assert "NOAA NDBC" in brief["markdown"]
