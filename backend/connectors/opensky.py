"""OpenSky Network keyless flight connector (military or diverted contacts).

Polls OpenSky state vectors over the PIR AOI and the four Part 8 radar
station boxes. Only contacts flagged as possible military or showing an
emergency squawk become events. Every request uses the Part 6 guard.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..normalize import utcnow
from ..part8_config import RADAR_STATIONS
from .base import ConnectorResult, describe_guard_failure
from .flights import make_flight_event

UTC = timezone.utc
OPEN_SKY_ENDPOINT = "https://opensky-network.org/api/states/all"
OPEN_SKY_URL = "https://opensky-network.org/"
OPEN_SKY_STATION_BOX_DEG = 1.0
# Live Ukraine/Russia area box: Ukraine, Black Sea, and the Sea of Azov.
LIVE_AREA_ZONES: list[dict[str, Any]] = [
    {
        "id": "ukraine_black_sea",
        "name": "Ukraine and Black Sea",
        "lamin": 41.0,
        "lomin": 27.0,
        "lamax": 51.5,
        "lomax": 42.5,
    },
]


def opensky_zones() -> list[dict[str, Any]]:
    bbox = PIR["bbox"]
    zones: list[dict[str, Any]] = [
        {
            "id": "pir_aoi",
            "name": str(PIR["aoi_name"]),
            "lamin": float(bbox["south"]),
            "lomin": float(bbox["west"]),
            "lamax": float(bbox["north"]),
            "lomax": float(bbox["east"]),
        }
    ]
    for station in RADAR_STATIONS:
        lat = float(station["lat"])
        lon = float(station["lon"])
        zones.append(
            {
                "id": str(station["id"]),
                "name": f"{station['id']} {station['name']}",
                "lamin": lat - OPEN_SKY_STATION_BOX_DEG,
                "lomin": lon - OPEN_SKY_STATION_BOX_DEG,
                "lamax": lat + OPEN_SKY_STATION_BOX_DEG,
                "lomax": lon + OPEN_SKY_STATION_BOX_DEG,
            }
        )
    for zone in LIVE_AREA_ZONES:
        zones.append(dict(zone))
    return zones


def _epoch(value: Any) -> datetime | None:
    try:
        stamp = float(value)
    except (TypeError, ValueError):
        return None
    if stamp <= 0:
        return None
    try:
        return datetime.fromtimestamp(stamp, tz=UTC)
    except (OverflowError, OSError, ValueError):
        return None


def normalize_opensky_states(
    payload: Any,
    zone: dict[str, Any],
    now: datetime | None = None,
) -> tuple[list[Any], int]:
    """Return flagged flight events and the count of scanned states."""
    now = now or utcnow()
    states = payload.get("states") if isinstance(payload, dict) else None
    if not isinstance(states, list):
        return [], 0
    events: list[Any] = []
    scanned = 0
    for state in states:
        if not isinstance(state, (list, tuple)) or len(state) < 15:
            continue
        scanned += 1
        icao24 = str(state[0] or "").strip().lower()
        callsign = str(state[1] or "").strip()
        last_contact = _epoch(state[4]) or _epoch(state[3])
        if last_contact is not None:
            if last_contact > now + timedelta(minutes=10):
                last_contact = now
            if now - last_contact > timedelta(hours=2):
                continue
            observed_at = last_contact
        else:
            observed_at = now
        lon = state[5]
        lat = state[6]
        if lat is None or lon is None:
            continue
        baro_alt = state[7]
        velocity = state[9]
        on_ground = bool(state[8])
        squawk = str(state[14] or "").strip()
        altitude_label = (
            f"{float(baro_alt):.0f} m" if isinstance(baro_alt, (int, float)) else ""
        )
        speed_label = (
            f"{float(velocity):.1f} m/s" if isinstance(velocity, (int, float)) else ""
        )
        event = make_flight_event(
            source="opensky",
            url=OPEN_SKY_URL,
            zone=str(zone.get("name") or zone.get("id") or "OpenSky zone"),
            observed_at=observed_at,
            now=now,
            fresh=max(0, int((now - observed_at).total_seconds())),
            icao24=icao24,
            callsign=callsign,
            aircraft_type="",
            squawk=squawk,
            emergency="",
            db_flags=0,
            lat=float(lat),
            lon=float(lon),
            altitude_label=altitude_label,
            speed_label=speed_label,
            on_ground=on_ground,
            extra={
                "origin_country": state[2],
                "true_track": state[10],
                "vertical_rate": state[11],
                "zone_id": zone.get("id"),
                "bbox": [zone.get("lamin"), zone.get("lomin"), zone.get("lamax"), zone.get("lomax")],
            },
        )
        if event is not None:
            events.append(event)
    return events, scanned


def fetch_opensky_flights(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    events: list[Any] = []
    seen: set[str] = set()
    scanned = 0
    ok_zones = 0
    failures: list[str] = []
    zones = opensky_zones()
    for index, zone in enumerate(zones):
        params = {
            "lamin": round(float(zone["lamin"]), 4),
            "lomin": round(float(zone["lomin"]), 4),
            "lamax": round(float(zone["lamax"]), 4),
            "lomax": round(float(zone["lomax"]), 4),
        }
        try:
            response = client.fetch_with_guard("opensky", OPEN_SKY_ENDPOINT, params, 1800)
        except Exception as exc:
            failures.append(f"{zone['id']}: {type(exc).__name__}: {str(exc)[:100]}")
            continue
        if response.status_code >= 400:
            label, stop = describe_guard_failure(str(zone['id']), response)
            failures.append(label)
            if stop:
                remaining = len(zones) - index - 1
                if remaining:
                    failures.append(f"{remaining} remaining zone(s) skipped")
                break
            continue
        try:
            payload = response.json()
        except ValueError:
            failures.append(f"{zone['id']}: non-JSON body")
            continue
        zone_events, zone_scanned = normalize_opensky_states(payload, zone, now)
        ok_zones += 1
        scanned += zone_scanned
        for event in zone_events:
            if event.external_id in seen:
                continue
            seen.add(event.external_id)
            events.append(event)
    if ok_zones == 0:
        detail = "; ".join(failures)[:260] if failures else "no zone responses"
        return ConnectorResult(
            status="error",
            message=f"OpenSky returned no usable state vectors ({detail}).",
        )
    message = (
        f"OpenSky scanned {scanned} aircraft across {ok_zones} zone(s); "
        f"{len(events)} possible military or emergency contact(s)."
    )
    if failures:
        message += f" Skipped {len(failures)} zone(s): {'; '.join(failures)[:160]}"
    return ConnectorResult(
        status="ok",
        message=message,
        events=events,
        fetched=scanned,
        data={
            "kind": "flight_states",
            "source": "opensky",
            "aircraft_scanned": scanned,
            "flagged": len(events),
            "zones_ok": ok_zones,
            "zone_failures": failures,
        },
    )
