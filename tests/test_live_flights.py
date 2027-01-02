from datetime import datetime, timezone

from backend.connectors.adsbfi import fetch_adsbfi_flights, normalize_adsbfi_payload
from backend.connectors.emsc import fetch_emsc
from backend.connectors.flights import classify_flight
from backend.connectors.opensky import fetch_opensky_flights, normalize_opensky_states
from backend.part7_config import PROXY_SOURCES as PART7_SOURCES
from backend.part8_config import PROXY_SOURCES as PART8_SOURCES

UTC = timezone.utc
NOW = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)


class FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON")
        return self._payload


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def fetch_with_guard(self, provider, url, params, ttl_s):
        self.calls.append((provider, url, params, ttl_s))
        if len(self.responses) == 1:
            return self.responses[0]
        return self.responses.pop(0)


def opensky_state(icao24, callsign, lon, lat, squawk="1200"):
    state = [0] * 17
    state[0] = icao24
    state[1] = callsign
    state[2] = "United States"
    state[3] = NOW.timestamp()
    state[4] = NOW.timestamp()
    state[5] = lon
    state[6] = lat
    state[7] = 10668.0
    state[8] = False
    state[9] = 240.0
    state[14] = squawk
    return state


def test_classify_flight_flags_military_and_emergency():
    military = classify_flight(callsign="RCH123", squawk="1200", emergency="none", db_flags=0)
    assert military["military"] is True and military["diverted"] is False
    assert military["matched_prefix"] == "RCH"
    db_military = classify_flight(callsign="SHWK424", squawk="1200", db_flags=1)
    assert db_military["military"] is True and db_military["military_db"] is True
    assert "military/government database flag" in db_military["reasons"]
    emergency = classify_flight(callsign="N12345", squawk="7700", emergency="none")
    assert emergency["diverted"] is True and emergency["military"] is False
    civilian = classify_flight(callsign="UAL123", squawk="1200", emergency="none")
    assert civilian["military"] is False and civilian["diverted"] is False


def test_opensky_connector_filters_to_possible_military_or_emergency():
    payload = {
        "time": NOW.timestamp(),
        "states": [
            opensky_state("a00001", "UAL123", 56.4, 26.6),
            opensky_state("ae1111", "RCH123", 56.5, 26.7),
            opensky_state("abc123", "N12345", 56.6, 26.8, squawk="7700"),
        ],
    }
    responses = [FakeResponse(200, payload)] + [FakeResponse(200, {"states": []}) for _ in range(5)]
    client = FakeClient(responses)
    result = fetch_opensky_flights(client, NOW)
    assert result.status == "ok"
    assert result.fetched == 3
    assert len(result.events) == 2
    assert len(client.calls) == 6
    assert all(call[0] == "opensky" and call[3] == 1800 for call in client.calls)
    by_hex = {event.raw["icao24"]: event for event in result.events}
    assert by_hex["ae1111"].category == "air"
    assert by_hex["ae1111"].raw["military"] is True
    assert by_hex["ae1111"].raw["diverted"] is False
    assert by_hex["abc123"].raw["diverted"] is True
    assert by_hex["abc123"].raw["diversions"] == 1
    assert "RCH123" in by_hex["ae1111"].title
    assert by_hex["abc123"].location_precision == "point"
    assert by_hex["abc123"].confidence_tier == "unconfirmed"


def test_adsbfi_connector_uses_db_flag_and_emergency_fields(monkeypatch):
    monkeypatch.setattr("backend.connectors.adsbfi.ZONE_REQUEST_SPACING_SECONDS", 0)
    payload = {
        "now": NOW.timestamp(),
        "aircraft": [
            {
                "hex": "ae2222", "flight": "SHWK424", "t": "C130",
                "lat": 34.85, "lon": -120.4, "alt_baro": 25000, "gs": 300,
                "squawk": "1200", "emergency": "none", "dbFlags": 1, "seen_pos": 20,
            },
            {
                "hex": "abc999", "flight": "N999ZZ", "t": "B738",
                "lat": 34.86, "lon": -120.41, "alt_baro": 12000, "gs": 280,
                "squawk": "7700", "emergency": "general", "seen_pos": 10,
            },
            {
                "hex": "a00002", "flight": "DAL100", "t": "B739",
                "lat": 34.87, "lon": -120.42, "alt_baro": 30000, "gs": 450,
                "squawk": "1200", "emergency": "none", "seen_pos": 5,
            },
        ],
    }
    responses = [FakeResponse(200, payload)] + [
        FakeResponse(200, {"aircraft": []}) for _ in range(6)
    ]
    client = FakeClient(responses)
    result = fetch_adsbfi_flights(client, NOW)
    assert result.status == "ok"
    assert result.fetched == 3
    assert len(result.events) == 2
    assert len(client.calls) == 7
    assert all(call[0] == "adsb_fi" and call[3] == 1800 for call in client.calls)
    assert "lat/26.0000/lon/56.5000/dist/180" in client.calls[0][1]
    assert all("dist/100" in call[1] for call in client.calls[1:5])
    assert "lat/46.4800/lon/30.7200/dist/250" in client.calls[5][1]
    assert "lat/43.8500/lon/34.5000/dist/180" in client.calls[6][1]
    by_hex = {event.raw["icao24"]: event for event in result.events}
    assert by_hex["ae2222"].raw["military_db"] is True
    assert by_hex["ae2222"].raw["military"] is True
    assert by_hex["abc999"].raw["diverted"] is True
    assert by_hex["abc999"].raw["emergency"] == "general"
    assert "Emergency-squawk" in by_hex["abc999"].title
    assert "collection cue" in by_hex["ae2222"].summary.lower()


def test_adsbfi_skips_ground_contacts_unless_emergency():
    payload = {
        "aircraft": [
            {
                "hex": "896302", "flight": "EK0202", "t": "A319",
                "lat": 25.252, "lon": 55.381, "alt_baro": "ground", "gs": 0,
                "squawk": "2000", "emergency": "none", "dbFlags": 1, "seen_pos": 2,
            },
            {
                "hex": "abc777", "flight": "N777ZZ", "t": "C56X",
                "lat": 25.201, "lon": 55.301, "alt_baro": "ground", "gs": 0,
                "squawk": "7700", "emergency": "general", "seen_pos": 2,
            },
            {
                "hex": "896636", "flight": "AUH08", "t": "A320",
                "lat": 24.5, "lon": 55.0, "alt_baro": 3375, "gs": 140,
                "squawk": "2000", "emergency": "none", "dbFlags": 1, "seen_pos": 2,
            },
        ]
    }
    events, scanned = normalize_adsbfi_payload(
        payload, {"id": "pir_aoi", "name": "Strait of Hormuz"}, NOW
    )
    assert scanned == 3
    assert {event.raw["icao24"] for event in events} == {"abc777", "896636"}
    emergency = next(event for event in events if event.raw["icao24"] == "abc777")
    assert emergency.raw["on_ground"] is True
    assert emergency.raw["diverted"] is True
    airborne = next(event for event in events if event.raw["icao24"] == "896636")
    assert airborne.raw["on_ground"] is False
    assert "military/government database flag" in airborne.summary


def test_opensky_skips_ground_contacts_unless_emergency():
    parked = opensky_state("ae3333", "RCH123", 56.4, 26.5)
    parked[8] = True
    emergency = opensky_state("ae4444", "RCH124", 56.4, 26.5, squawk="7700")
    emergency[8] = True
    airborne = opensky_state("ae5555", "RCH125", 56.4, 26.5)
    events, scanned = normalize_opensky_states(
        {"states": [parked, emergency, airborne]},
        {"id": "pir_aoi", "name": "Strait of Hormuz"},
        NOW,
    )
    assert scanned == 3
    assert {event.raw["icao24"] for event in events} == {"ae4444", "ae5555"}
    emergency_event = next(event for event in events if event.raw["icao24"] == "ae4444")
    assert emergency_event.raw["on_ground"] is True
    assert emergency_event.raw["diverted"] is True


def test_flight_normalizers_skip_civilian_payloads():
    events, scanned = normalize_opensky_states(
        {"states": [opensky_state("a00001", "UAL123", 56.4, 26.6)]},
        {"id": "pir_aoi", "name": "Strait of Hormuz"},
        NOW,
    )
    assert scanned == 1 and events == []
    events, scanned = normalize_adsbfi_payload(
        {"aircraft": [{"hex": "a00002", "flight": "DAL100", "lat": 34.8, "lon": -120.4}]},
        {"id": "KVBX", "name": "KVBX Vandenberg"},
        NOW,
    )
    assert scanned == 1 and events == []


class PausedResponse(FakeResponse):
    def __init__(self):
        super().__init__(503, None, text="circuit open")
        self.error = "circuit_open"
        self.circuit_open_until = "2026-12-30T01:30:00Z"


def test_multi_zone_flight_connector_stops_when_guard_pauses_provider():
    client = FakeClient([PausedResponse()])
    result = fetch_opensky_flights(client, NOW)
    assert result.status == "error"
    assert len(client.calls) == 1
    assert "paused by local rate guard" in result.message
    assert "HTTP 503" not in result.message


def test_emsc_204_and_empty_body_are_empty_not_error():
    client = FakeClient([FakeResponse(204, None, text="")])
    result = fetch_emsc(client, NOW)
    assert result.status == "empty"
    assert "204" in result.message
    client = FakeClient([FakeResponse(200, None, text="")])
    result = fetch_emsc(client, NOW)
    assert result.status == "empty"


def test_part7_and_part8_air_sources_are_wired_not_stubs():
    part7 = {row["id"]: row for row in PART7_SOURCES}
    assert part7["opensky"]["status"] == "wired"
    assert part7["adsb_fi"]["status"] == "wired"
    assert part7["igs_ionosphere"]["status"] == "stub"
    assert "30 min" in part7["opensky"]["access"]
    assert "30 min" in part7["adsb_fi"]["access"]
    part8 = {row["id"]: row for row in PART8_SOURCES}
    assert part8["opensky"]["status"] == "wired"
    assert part8["adsb_fi"]["status"] == "wired"
    assert all(row["status"] != "stub" for row in PART8_SOURCES)
