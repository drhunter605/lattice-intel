"""adsb.fi keyless flight connector (military or diverted contacts).

Polls adsb.fi v2 aircraft lists around the PIR AOI and the four Part 8 radar
stations. The adsb.fi military/government database flag, military-style
callsigns, and emergency squawks or states mark a contact. Aircraft on the
ground are ignored unless they declare an emergency. Every request uses the
Part 6 guard at the 30-minute cadence.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..normalize import utcnow
from ..part8_config import RADAR_STATIONS
from .base import ConnectorResult, describe_guard_failure
from .flights import make_flight_event

UTC = timezone.utc
ADSB_FI_URL = "https://adsb.fi/"
ADSB_FI_ENDPOINT = "https://opendata.adsb.fi/api/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{dist}"
ADSB_FI_RADIUS_NM = 100
# The AOI corners are about 180 NM from the AOI center.
ADSB_FI_AOI_RADIUS_NM = 180
# adsb.fi allows 1 public request per second per IP. Failed 429 responses
# count toward a temporary IP restriction, so zone requests are paced.
ZONE_REQUEST_SPACING_SECONDS = 1.1
# Live Ukraine/Russia area zones. Wide circles cover Ukraine and the Black Sea.
LIVE_AREA_ZONES: list[dict[str, Any]] = [
    {
        "id": "ukraine",
        "name": "Ukraine (Odesa / central)",
        "lat": 46.48,
        "lon": 30.72,
        "dist": 250,
    },
    {
        "id": "black_sea",
        "name": "Black Sea",
        "lat": 43.85,
        "lon": 34.5,
        "dist": 180,
    },
]


def adsbfi_zones() -> list[dict[str, Any]]:
    bbox = PIR["bbox"]
    center_lat = (float(bbox["south"]) + float(bbox["north"])) / 2.0
    center_lon = (float(bbox["west"]) + float(bbox["east"])) / 2.0
    zones: list[dict[str, Any]] = [
        {
            "id": "pir_aoi",
            "name": str(PIR["aoi_name"]),
            "lat": round(center_lat, 4),
            "lon": round(center_lon, 4),
            "dist": ADSB_FI_AOI_RADIUS_NM,
        }
    ]
    for station in RADAR_STATIONS:
        zones.append(
            {
                "id": str(station["id"]),
                "name": f"{station['id']} {station['name']}",
                "lat": round(float(station["lat"]), 4),
                "lon": round(float(station["lon"]), 4),
                "dist": ADSB_FI_RADIUS_NM,
            }
        )
    for zone in LIVE_AREA_ZONES:
        zones.append(
            {
                "id": str(zone["id"]),
                "name": str(zone["name"]),
                "lat": round(float(zone["lat"]), 4),
                "lon": round(float(zone["lon"]), 4),
                "dist": int(zone["dist"]),
            }
        )
    return zones


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    try:
        text = str(value).strip()
        if not text or text.lower() in {"ground", "null", "none"}:
            return None
        return float(text)
    except (TypeError, ValueError):
        return None


def normalize_adsbfi_payload(
    payload: Any,
    zone: dict[str, Any],
    now: datetime | None = None,
    *,
    source: str = "adsb_fi",
    ourl: str = ADSB_FI_URL,
) -> tuple[list[Any], int]:
    """Return flagged flight events and the count of scanned aircraft."""
    now = now or utcnow()
    aircraft = payload.get("aircraft") if isinstance(payload, dict) else None
    if not isinstance(aircraft, list):
        return [], 0
    events: list[Any] = []
    scanned = 0
    for item in aircraft:
        if not isinstance(item, dict):
            continue
        scanned += 1
        lat = _number(item.get("lat"))
        lon = _number(item.get("lon"))
        if lat is None or lon is None:
            continue
        seen_pos = _number(item.get("seen_pos"))
        seen = _number(item.get("seen"))
        age = seen_pos if seen_pos is not None else (seen if seen is not None else None)
        if age is not None and age > 3600:
            continue
        observed_at = now - timedelta(seconds=max(0.0, age or 0.0))
        alt_baro_raw = item.get("alt_baro")
        on_ground = str(alt_baro_raw or "").strip().lower() == "ground"
        alt_ft = _number(alt_baro_raw)
        if alt_ft is None:
            alt_ft = _number(item.get("alt_geom"))
        speed_kt = _number(item.get("gs"))
        altitude_label = f"{alt_ft:.0f} ft" if alt_ft is not None else ""
        speed_label = f"{speed_kt:.0f} kt" if speed_kt is not None else ""
        hex_id = str(item.get("hex") or "").strip().lower()
        event = make_flight_event(
            source=source,
            url=(
                f"https://globe.adsb.fi/?icao={hex_id}"
                if source == "adsb_fi" and hex_id
                else (f"{ourl.rstrip('/')}/?icao={hex_id}" if hex_id else ourl)
            ),
            zone=str(zone.get("name") or zone.get("id") or "adsb.fi zone"),
            observed_at=observed_at,
            now=now,
            fresh=max(0, int((now - observed_at).total_seconds())),
            icao24=hex_id,
            callsign=str(item.get("flight") or ""),
            aircraft_type=str(item.get("t") or ""),
            squawk=str(item.get("squawk") or ""),
            emergency=str(item.get("emergency") or ""),
            db_flags=int(_number(item.get("dbFlags")) or 0),
            lat=lat,
            lon=lon,
            altitude_label=altitude_label,
            speed_label=speed_label,
            on_ground=on_ground,
            extra={
                "description": item.get("desc"),
                "registration": item.get("r"),
                "category": item.get("category"),
                "ground_speed_kt": speed_kt,
                "altitude_ft": alt_ft,
                "track": item.get("track"),
                "zone_id": zone.get("id"),
                "radius_nm": zone.get("dist"),
            },
        )
        if event is not None:
            events.append(event)
    return events, scanned


def fetch_adsbfi_flights(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    events: list[Any] = []
    seen: set[str] = set()
    scanned = 0
    ok_zones = 0
    failures: list[str] = []
    zones = adsbfi_zones()
    for index, zone in enumerate(zones):
        if index and ZONE_REQUEST_SPACING_SECONDS > 0:
            time.sleep(ZONE_REQUEST_SPACING_SECONDS)
        endpoint = ADSB_FI_ENDPOINT.format(
            lat=float(zone["lat"]), lon=float(zone["lon"]), dist=int(zone["dist"])
        )
        try:
            response = client.fetch_with_guard("adsb_fi", endpoint, None, 1800)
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
        zone_events, zone_scanned = normalize_adsbfi_payload(payload, zone, now)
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
            message=f"adsb.fi returned no usable aircraft lists ({detail}).",
        )
    message = (
        f"adsb.fi scanned {scanned} aircraft across {ok_zones} zone(s); "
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
            "source": "adsb_fi",
            "aircraft_scanned": scanned,
            "flagged": len(events),
            "zones_ok": ok_zones,
            "zone_failures": failures,
        },
    )
