"""Shared ADS-B contact classification for the free flight connectors.

The filters flag contacts that look military or show an emergency squawk.
They are heuristics for collection cues, not confirmation of mission or
diversion.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..models import NormalizedEvent

EMERGENCY_SQUAWKS = {"7500", "7600", "7700"}
EMERGENCY_LABELS = {"general", "lifeguard", "minfuel", "nordo", "unlawful", "downed", "reserved"}

# Callsign prefixes used by military transport, tanker, patrol, and range flights.
MILITARY_CALLSIGN_PREFIXES = (
    "RCH", "REACH", "PAT", "NAVY", "ARMY", "USAF", "USMC", "USCG", "COAST",
    "GAF", "MMF", "RRR", "IAM", "PLF", "CFC", "RMAF", "SAF", "BAF", "NAF",
    "HOMER", "JAKE", "PACK", "MAZDA", "TANKER", "BISON", "SHELL", "TEAL",
    "TEXACO", "ARCO", "DOOM", "VIVI", "IRON", "VIPER", "RAPTOR", "HAWK",
    "SPAR", "CONVOY", "GOLD", "TITAN", "BOLT", "STRIK",
)


def clean_callsign(value: Any) -> str:
    return " ".join(str(value or "").upper().split())


def classify_flight(
    *,
    callsign: Any = "",
    squawk: Any = "",
    emergency: Any = "",
    db_flags: Any = 0,
) -> dict[str, Any]:
    """Return military/diverted flags with the reason for each flag."""
    callsign_text = clean_callsign(callsign)
    squawk_text = "".join(ch for ch in str(squawk or "") if ch.isdigit())
    emergency_text = str(emergency or "").strip().lower()
    try:
        flags = int(db_flags or 0)
    except (TypeError, ValueError):
        flags = 0

    military_db = bool(flags & 1)
    matched_prefix = next(
        (prefix for prefix in MILITARY_CALLSIGN_PREFIXES if callsign_text.startswith(prefix)),
        "",
    )
    military_callsign = bool(matched_prefix)
    emergency_state = emergency_text not in {"", "none", "no"}
    diverted = emergency_state or squawk_text in EMERGENCY_SQUAWKS
    reasons: list[str] = []
    if military_db:
        reasons.append("military/government database flag")
    if military_callsign:
        reasons.append(f"military-style callsign prefix {matched_prefix}")
    if emergency_state:
        reasons.append(f"emergency state {emergency_text}")
    if squawk_text in EMERGENCY_SQUAWKS:
        reasons.append(f"emergency squawk {squawk_text}")
    return {
        "military": military_db or military_callsign,
        "diverted": diverted,
        "military_db": military_db,
        "military_callsign": military_callsign,
        "matched_prefix": matched_prefix,
        "emergency_state": emergency_state,
        "reasons": reasons,
    }


def make_flight_event(
    *,
    source: str,
    url: str,
    zone: str,
    observed_at: datetime,
    now: datetime,
    fresh: int,
    icao24: str,
    callsign: str,
    aircraft_type: str = "",
    squawk: str = "",
    emergency: str = "",
    db_flags: int = 0,
    lat: float | None = None,
    lon: float | None = None,
    altitude_label: str = "",
    speed_label: str = "",
    on_ground: bool = False,
    extra: dict[str, Any] | None = None,
) -> NormalizedEvent | None:
    """Build a point event for a military/government or emergency ADS-B contact."""
    if lat is None or lon is None:
        return None
    flags = classify_flight(
        callsign=callsign, squawk=squawk, emergency=emergency, db_flags=db_flags
    )
    if not (flags["military"] or flags["diverted"]):
        return None
    # Parked or taxiing aircraft are not flight cues unless they declare an emergency.
    if on_ground and not flags["diverted"]:
        return None
    hex_id = str(icao24 or "").strip().lower()
    if not hex_id:
        return None
    label = clean_callsign(callsign) or hex_id.upper()
    if flags["military"] and flags["diverted"]:
        title = f"Possible military aircraft {label} with emergency squawk"
    elif flags["military"]:
        title = f"Possible military aircraft {label}"
    else:
        title = f"Emergency-squawk aircraft {label}"
    title = f"{title} — {zone}"
    speed_bits = [
        f"callsign {clean_callsign(callsign) or 'unknown'}",
        f"hex {hex_id}",
        f"type {aircraft_type or 'unknown'}",
        f"squawk {squawk or 'unknown'}",
        f"altitude {altitude_label or 'unknown'}",
        f"speed {speed_label or 'unknown'}",
    ]
    summary = (
        f"ADS-B contact flagged by {', '.join(flags['reasons']) or 'filter'}: "
        + ", ".join(speed_bits)
        + ". This is a collection cue, not confirmation of mission or diversion."
    )
    raw: dict[str, Any] = {
        "military": flags["military"],
        "diverted": flags["diverted"],
        "diversions": 1,
        "callsign": clean_callsign(callsign),
        "icao24": hex_id,
        "aircraft_type": aircraft_type,
        "squawk": str(squawk or ""),
        "emergency": str(emergency or ""),
        "db_flags": int(db_flags or 0),
        "military_db": flags["military_db"],
        "military_callsign": flags["military_callsign"],
        "matched_prefix": flags["matched_prefix"],
        "altitude": altitude_label,
        "speed": speed_label,
        "on_ground": bool(on_ground),
        "zone": zone,
        "heuristic": True,
        "note": "ADS-B contact is a collection cue, not confirmation of mission or diversion.",
    }
    if extra:
        raw.update(extra)
    fresh_seconds = max(0, int(fresh))
    return NormalizedEvent(
        source=source,
        external_id=f"{source}:{hex_id}:{observed_at.strftime('%Y%m%dT%H')}",
        category="air",
        title=title[:300],
        summary=summary[:900],
        lat=float(lat),
        lon=float(lon),
        observed_at=observed_at,
        freshness_seconds=fresh_seconds,
        confidence_tier="unconfirmed",
        url=url,
        location_name=zone,
        location_precision="point",
        raw=raw,
    )
