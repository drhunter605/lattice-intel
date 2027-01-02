"""adsb.lol keyless live flight connector (military or diverted contacts).

Uses the community point API around the PIR AOI and the four Part 8 radar
stations. Only contacts flagged as possible military or showing an emergency
squawk/state become events. Data is ODbL 1.0 and requests use the Part 6 guard.
"""

from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from ..http_guard import HttpClient
from ..normalize import utcnow
from .adsbfi import adsbfi_zones, normalize_adsbfi_payload
from .base import ConnectorResult, describe_guard_failure

ADSB_LOL_URL = "https://adsb.lol/"
ADSB_LOL_ENDPOINT = "https://api.adsb.lol/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{dist}"
# Space zone requests so bursts do not trigger the provider rate limit.
ZONE_REQUEST_SPACING_SECONDS = 1.1


def normalize_adsb_lol_payload(
    payload: Any,
    zone: dict[str, Any],
    now: datetime | None = None,
) -> tuple[list[Any], int]:
    """Map adsb.lol ``ac`` lists into the shared ADS-B normalizer."""
    aircraft = payload.get("ac") if isinstance(payload, dict) else None
    if not isinstance(aircraft, list):
        return [], 0
    return normalize_adsbfi_payload(
        {"aircraft": aircraft},
        zone,
        now,
        source="adsb_lol_live",
        ourl=ADSB_LOL_URL,
    )


def fetch_adsb_lol_flights(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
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
        endpoint = ADSB_LOL_ENDPOINT.format(
            lat=float(zone["lat"]), lon=float(zone["lon"]), dist=int(zone["dist"])
        )
        try:
            response = client.fetch_with_guard("adsb_lol_live", endpoint, None, 1800)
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
        zone_events, zone_scanned = normalize_adsb_lol_payload(payload, zone, now)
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
            message=f"adsb.lol returned no usable aircraft lists ({detail}).",
        )
    message = (
        f"adsb.lol scanned {scanned} aircraft across {ok_zones} zone(s); "
        f"{len(events)} possible military or emergency contact(s). ODbL 1.0 attribution: adsb.lol."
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
            "source": "adsb_lol_live",
            "aircraft_scanned": scanned,
            "flagged": len(events),
            "zones_ok": ok_zones,
            "zone_failures": failures,
            "license": "ODbL 1.0",
        },
    )
