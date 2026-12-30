"""FAA NAS airport status connector (keyless XML, global air context only).

The FAA publishes active ground delay programs, arrival/departure delays, and
airport closures. Status is real live data; airport coordinates come from a
small static public-domain reference table. Active airport status is context
only and never adds to the tension score or attributes an incident.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
FAA_NAS_URL = "https://nasstatus.faa.gov/api/airport-status-information"
FAA_NAS_SITE_URL = "https://nasstatus.faa.gov/"
FAA_NAS_CACHE_SECONDS = 1800
FAA_NAS_LOOKBACK_HOURS = 48
FAA_NAS_PROVIDER = "faa_nas"

# Static coordinates from the public-domain OurAirports reference; not telemetry.
FAA_AIRPORT_COORDS: dict[str, tuple[float, float]] = {
    "ANC": (61.1790, -149.9926), "ATL": (33.6367, -84.4281),
    "AUS": (30.1975, -97.6620), "BNA": (36.1245, -86.6782),
    "BOS": (42.3620, -71.0079), "BUR": (34.2028, -118.3581),
    "BWI": (39.1754, -76.6683), "CLE": (41.4117, -81.8498),
    "CLT": (35.2140, -80.9431), "CMH": (39.9980, -82.8919),
    "CVG": (39.0488, -84.6678), "DCA": (38.8521, -77.0377),
    "DEN": (39.8600, -104.6738), "DFW": (32.8968, -97.0380),
    "DTW": (42.2138, -83.3538), "EWR": (40.6894, -74.1705),
    "FLL": (26.0726, -80.1527), "HNL": (21.3184, -157.9257),
    "HOU": (29.6453, -95.2768), "IAD": (38.9445, -77.4558),
    "IAH": (29.9844, -95.3414), "IND": (39.7173, -86.2944),
    "JFK": (40.6394, -73.7793), "LAS": (36.0834, -115.1518),
    "LAX": (33.9425, -118.4080), "LGA": (40.7772, -73.8726),
    "MCI": (39.3017, -94.7139), "MCO": (28.4294, -81.3090),
    "MEM": (35.0438, -89.9763), "MIA": (25.7960, -80.2898),
    "MKE": (42.9472, -87.8966), "MSP": (44.8801, -93.2217),
    "MSY": (29.9934, -90.2647), "OAK": (37.7201, -122.2212),
    "ONT": (34.0560, -117.6010), "ORD": (41.9786, -87.9048),
    "PBI": (26.6832, -80.0956), "PDX": (45.5887, -122.5980),
    "PHL": (39.8719, -75.2411), "PHX": (33.4353, -112.0059),
    "PVD": (41.7250, -71.4257), "RDU": (35.8787, -78.7873),
    "SAN": (32.7336, -117.1900), "SAT": (29.5337, -98.4698),
    "SEA": (47.4479, -122.3103), "SFO": (37.6198, -122.3748),
    "SJC": (37.3625, -121.9292), "SLC": (40.7889, -111.9799),
    "SMF": (38.6954, -121.5910), "STL": (38.7487, -90.3700),
    "STT": (18.3373, -64.9734), "TPA": (27.9755, -82.5332),
}


def _text(element: ET.Element | None, tag: str) -> str:
    if element is None:
        return ""
    value = element.findtext(tag)
    return " ".join(str(value or "").split())


def _clean(value: str, limit: int = 240) -> str:
    return " ".join(str(value or "").split())[:limit]


_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4, "May": 5, "Jun": 6,
    "Jul": 7, "Aug": 8, "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}


def _parse_faa_when(value: str, reference: datetime) -> datetime | None:
    """Parse 'Dec 30 at 22:00 UTC.' into a date near the update time."""
    match = re.match(
        r"^([A-Za-z]{3})\s+(\d{1,2})\s+at\s+(\d{1,2}):(\d{2})\s+UTC",
        str(value or "").strip(),
    )
    month = _MONTHS.get(match.group(1).title()) if match else None
    if match is None or month is None:
        return None
    try:
        parsed = datetime(
            reference.year, month, int(match.group(2)),
            int(match.group(3)), int(match.group(4)), tzinfo=UTC,
        )
    except ValueError:
        return None
    if parsed < reference - timedelta(days=180):
        parsed = parsed.replace(year=reference.year + 1)
    elif parsed > reference + timedelta(days=180):
        parsed = parsed.replace(year=reference.year - 1)
    return parsed


def parse_faa_nas(
    xml_text: str,
    now: datetime | None = None,
) -> tuple[list[NormalizedEvent], list[str], datetime | None]:
    """Parse FAA NAS XML into events plus unmapped airport codes."""
    now = now or utcnow()
    text = str(xml_text or "").lstrip("\ufeff").strip()
    if not text:
        return [], [], None
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return [], [], None
    update_text = _text(root, "Update_Time")
    if not update_text:
        return [], [], None
    try:
        observed_at = parsedate_to_datetime(update_text)
        if observed_at.tzinfo is None:
            observed_at = observed_at.replace(tzinfo=UTC)
        observed_at = observed_at.astimezone(UTC)
    except (TypeError, ValueError, IndexError):
        return [], [], None
    if observed_at < now - timedelta(hours=FAA_NAS_LOOKBACK_HOURS):
        return [], [], observed_at
    if observed_at > now + timedelta(minutes=30):
        return [], [], observed_at
    by_airport: dict[str, list[str]] = {}

    def add(code: str, label: str) -> None:
        code = _clean(code, 8).upper()
        if not code:
            return
        by_airport.setdefault(code, []).append(label)

    for block in root.findall("Delay_type"):
        for item in block.findall(".//Ground_Delay"):
            code = _text(item, "ARPT")
            reason = _text(item, "Reason")
            avg = _text(item, "Avg")
            max_delay = _text(item, "Max")
            label = "Ground delay program"
            if reason:
                label += f": {_clean(reason, 100)}"
            if avg or max_delay:
                label += f" (avg {avg or 'n/a'}, max {max_delay or 'n/a'})"
            add(code, label)
        for item in block.findall(".//Delay"):
            code = _text(item, "ARPT")
            reason = _text(item, "Reason")
            ad = item.find("Arrival_Departure")
            direction = _clean(ad.get("Type") if ad is not None else "", 24)
            kind = f"{direction} delay" if direction else "Arrival/departure delay"
            bits = []
            if reason:
                bits.append(_clean(reason, 100))
            if ad is not None:
                low = _text(ad, "Min")
                high = _text(ad, "Max")
                trend = _text(ad, "Trend")
                if low or high:
                    bits.append(f"{low or '?'}-{high or '?'}")
                if trend:
                    bits.append(trend)
            label = kind + (": " + ", ".join(bits) if bits else "")
            add(code, label)
        for item in block.findall(".//Airport"):
            code = _text(item, "ARPT")
            reason = _text(item, "Reason")
            start = _text(item, "Start")
            reopen = _text(item, "Reopen")
            reopen_at = _parse_faa_when(reopen, observed_at)
            if reopen_at is not None and reopen_at < observed_at:
                # The feed can keep expired notices in the closure list.
                continue
            label = "FAA closure/restriction notice"
            if reason:
                label += f": {_clean(reason, 160)}"
            if start or reopen:
                label += f" ({start or 'n/a'} -> {reopen or 'n/a'})"
            add(code, label)

    events: list[NormalizedEvent] = []
    unmapped: list[str] = []
    for code in sorted(by_airport):
        coords = FAA_AIRPORT_COORDS.get(code)
        if coords is None:
            unmapped.append(code)
            continue
        statuses = by_airport[code]
        lat, lon = coords
        title = f"FAA NAS {code}: {_clean(statuses[0], 140)}"
        summary = (
            f"FAA NAS reports for {code}: "
            + "; ".join(_clean(status, 220) for status in statuses)
            + ". Closure/restriction notices can be partial restrictions, and expired notices "
            "are dropped. Airport coordinates come from a static reference, not live telemetry. "
            "Context only; an airport status or restriction notice is not an incident attribution."
        )
        events.append(
            NormalizedEvent(
                source="faa_nas",
                external_id=f"faa_nas:{code}",
                category="air",
                title=title[:300],
                summary=summary[:900],
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=FAA_NAS_SITE_URL,
                location_name=f"{code} airport",
                location_precision="point",
                scope="global",
                raw={
                    "context_type": "faa_nas_airport_status",
                    "context_lookback_hours": FAA_NAS_LOOKBACK_HOURS,
                    "airport_code": code,
                    "statuses": statuses,
                    "update_time": observed_at.isoformat().replace("+00:00", "Z"),
                    "airport_coords_reference": (
                        "Static OurAirports public-domain reference; not live telemetry."
                    ),
                    "source_feed": "FAA Airport Status Information",
                    "note": "Airport status context only; not an incident attribution.",
                },
            )
        )
    events.sort(key=lambda item: (item.title,))
    return events, unmapped, observed_at


def normalize_faa_nas(xml_text: str, now: datetime | None = None) -> list[NormalizedEvent]:
    events, _, _ = parse_faa_nas(xml_text, now)
    return events


def fetch_faa_nas(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard(
            FAA_NAS_PROVIDER, FAA_NAS_URL, None, FAA_NAS_CACHE_SECONDS
        )
    except Exception as exc:
        return ConnectorResult(
            status="error", message=f"FAA NAS request failed: {type(exc).__name__}: {str(exc)[:180]}"
        )
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="FAA NAS status not modified (cache hit).")
    if response.status_code >= 400:
        return ConnectorResult(status="error", message=f"FAA NAS returned HTTP {response.status_code}.")
    events, unmapped, _ = parse_faa_nas(response.text, now)
    if not events:
        if unmapped:
            return ConnectorResult(
                status="empty",
                message=(
                    f"FAA NAS reported active status for {len(unmapped)} unmapped airport code(s) "
                    f"({', '.join(unmapped[:5])}); no coordinates were guessed."
                ),
            )
        return ConnectorResult(
            status="empty",
            message=(
                "FAA NAS reported no active ground delays, airport closure/restriction notices, "
                "or arrival/departure delays."
            ),
        )
    message = (
        f"{len(events)} FAA NAS airport status event(s) stored as air context; "
        "airport coordinates are static reference points."
    )
    if unmapped:
        message += f" {len(unmapped)} unmapped airport code(s) skipped: {', '.join(unmapped[:5])}."
    return ConnectorResult(
        status="ok",
        message=message,
        events=events,
        fetched=len(events),
        data={
            "kind": "air_context",
            "source": "faa_nas",
            "count": len(events),
            "unmapped_airports": unmapped,
            "snapshot": True,
        },
    )
