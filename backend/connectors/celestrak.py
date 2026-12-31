"""CelesTrak GP orbital-element connector (keyless; Part 9 pass coverage).

Fetches a small fixed set of public imaging, thermal and trace-gas satellites
with a 6-hour TTL cache. Pass windows use a simplified two-body propagation
model over monitored coordinates. The result is coverage context only, not a
precision ephemeris.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part9_config import MONITORED_LOCATIONS, ORBIT_CACHE_SECONDS, SATELLITES
from .base import ConnectorResult, describe_guard_failure

UTC = timezone.utc
CELESTRAK_ENDPOINT = "https://celestrak.org/NORAD/elements/gp.php"
CELESTRAK_URL = "https://celestrak.org/NORAD/elements/"
EARTH_RADIUS_KM = 6378.137
EARTH_MU = 398600.4418
EARTH_ROTATION = 7.2921159e-5
MIN_PASS_ELEVATION_DEG = 10.0
PASS_STEP_SECONDS = 60
PASS_HORIZON_HOURS = 12


def _epoch(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def _gmst_rad(when: datetime) -> float:
    jd = when.timestamp() / 86400.0 + 2440587.5
    t = (jd - 2451545.0) / 36525.0
    deg = (
        280.46061837
        + 360.98564736629 * (jd - 2451545.0)
        + 0.000387933 * t * t
        - t * t * t / 38710000.0
    )
    return math.radians(deg % 360.0)


def _observer_ecef(lat_deg: float, lon_deg: float) -> tuple[float, float, float]:
    lat = math.radians(lat_deg)
    lon = math.radians(lon_deg)
    return (
        EARTH_RADIUS_KM * math.cos(lat) * math.cos(lon),
        EARTH_RADIUS_KM * math.cos(lat) * math.sin(lon),
        EARTH_RADIUS_KM * math.sin(lat),
    )


def _subpoint_ecef(gp: dict[str, Any], when: datetime) -> tuple[float, float, float] | None:
    epoch = _epoch(gp.get("EPOCH"))
    if epoch is None:
        return None
    try:
        mean_motion = float(gp["MEAN_MOTION"])
        eccentricity = float(gp.get("ECCENTRICITY") or 0.0)
        inclination = math.radians(float(gp["INCLINATION"]))
        raan = math.radians(float(gp["RA_OF_ASC_NODE"]))
        argp = math.radians(float(gp["ARG_OF_PERICENTER"]))
        mean_anomaly0 = math.radians(float(gp["MEAN_ANOMALY"]))
    except (KeyError, TypeError, ValueError):
        return None
    if mean_motion <= 0:
        return None
    n = mean_motion * 2.0 * math.pi / 86400.0
    a = (EARTH_MU / (n * n)) ** (1.0 / 3.0)
    dt = (when - epoch).total_seconds()
    mean_anomaly = (mean_anomaly0 + n * dt) % (2.0 * math.pi)
    ecc = mean_anomaly
    for _ in range(8):
        ecc = ecc - (ecc - eccentricity * math.sin(ecc) - mean_anomaly) / (
            1.0 - eccentricity * math.cos(ecc)
        )
    true_anomaly = math.atan2(
        math.sqrt(max(0.0, 1.0 - eccentricity * eccentricity)) * math.sin(ecc),
        math.cos(ecc) - eccentricity,
    )
    radius = a * (1.0 - eccentricity * math.cos(ecc))
    u = true_anomaly + argp
    x = radius * (math.cos(raan) * math.cos(u) - math.sin(raan) * math.sin(u) * math.cos(inclination))
    y = radius * (math.sin(raan) * math.cos(u) + math.cos(raan) * math.sin(u) * math.cos(inclination))
    z = radius * math.sin(u) * math.sin(inclination)
    theta = _gmst_rad(when)
    x_ecef = x * math.cos(theta) + y * math.sin(theta)
    y_ecef = -x * math.sin(theta) + y * math.cos(theta)
    return (x_ecef, y_ecef, z)


def elevation_deg(gp: dict[str, Any], lat: float, lon: float, when: datetime) -> float | None:
    sat = _subpoint_ecef(gp, when)
    if sat is None:
        return None
    ox, oy, oz = _observer_ecef(lat, lon)
    dx, dy, dz = sat[0] - ox, sat[1] - oy, sat[2] - oz
    distance = math.sqrt(dx * dx + dy * dy + dz * dz)
    if distance <= 0:
        return None
    sin_el = (dx * ox + dy * oy + dz * oz) / (distance * EARTH_RADIUS_KM)
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_el))))


def passes_for_location(
    gp: dict[str, Any],
    lat: float,
    lon: float,
    now: datetime,
    *,
    horizon_hours: int = PASS_HORIZON_HOURS,
) -> list[dict[str, Any]]:
    start = now - timedelta(minutes=30)
    end = now + timedelta(hours=horizon_hours)
    step = PASS_STEP_SECONDS
    passes: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    cursor = start
    while cursor <= end:
        elevation = elevation_deg(gp, lat, lon, cursor)
        if elevation is not None and elevation >= MIN_PASS_ELEVATION_DEG:
            if current is None:
                current = {
                    "start": cursor,
                    "end": cursor,
                    "max_elevation_deg": elevation,
                }
            else:
                current["end"] = cursor
                current["max_elevation_deg"] = max(current["max_elevation_deg"], elevation)
        elif current is not None:
            passes.append(current)
            current = None
        cursor += timedelta(seconds=step)
    if current is not None:
        passes.append(current)
    return [
        {
            "start": to_iso(item["start"]),
            "end": to_iso(item["end"]),
            "max_elevation_deg": round(float(item["max_elevation_deg"]), 1),
        }
        for item in passes
        if (item["end"] - item["start"]).total_seconds() >= 60
    ]


def _overlaps(passes: list[dict[str, Any]], when: datetime, tolerance_minutes: int = 30) -> bool:
    target = when.timestamp()
    tolerance = tolerance_minutes * 60
    for item in passes:
        try:
            start = _epoch(item["start"])
            end = _epoch(item["end"])
        except (KeyError, TypeError):
            continue
        if start is None or end is None:
            continue
        if start.timestamp() - tolerance <= target <= end.timestamp() + tolerance:
            return True
    return False


def normalize_celestrak_gp(
    gp: dict[str, Any],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    norad = str(gp.get("NORAD_CAT_ID") or "")
    sat = next((row for row in SATELLITES if str(row["norad_id"]) == norad), None)
    if sat is None:
        return []
    sat_id = str(sat["id"])
    for location in MONITORED_LOCATIONS:
        lat = float(location["lat"])
        lon = float(location["lon"])
        loc_id = str(location["id"])
        passes = passes_for_location(gp, lat, lon, now)
        overhead = _overlaps(passes, now)
        future = []
        for item in passes:
            try:
                end = _epoch(item["end"])
                start = _epoch(item["start"])
            except (KeyError, TypeError):
                continue
            if end is not None and end >= now:
                future.append(item)
        next_pass = future[0] if future else None
        observations.append(
            {
                "observation_id": f"part9:celestrak:{sat_id}:{loc_id}:{now.strftime('%Y%m%dT%H')}",
                "kind": "satellite_pass",
                "source": "celestrak",
                "domain": "space",
                "metric": "satellite_pass",
                "value": 1.0 if overhead else 0.0,
                "unit": "overhead",
                "lat": lat,
                "lon": lon,
                "location_id": loc_id,
                "location_name": str(location["name"]),
                "observed_at": to_iso(now),
                "title": f"{sat['name']} pass coverage — {location['name']}",
                "summary": (
                    f"{sat['name']} ({sat.get('instrument')}) at {location['name']}: "
                    + ("overhead now. " if overhead else "not overhead now. ")
                    + (
                        f"Next pass starts {next_pass['start']} with max elevation "
                        f"{next_pass['max_elevation_deg']} deg. "
                        if next_pass
                        else "No pass above 10 deg in the next 12 hours. "
                    )
                    + "Approximate two-body pass estimate; coverage context only."
                ),
                "raw": {
                    "satellite_id": sat_id,
                    "object_name": gp.get("OBJECT_NAME") or sat["name"],
                    "norad_id": gp.get("NORAD_CAT_ID"),
                    "instrument": sat.get("instrument"),
                    "purpose": sat.get("purpose"),
                    "epoch": gp.get("EPOCH"),
                    "location_id": loc_id,
                    "overhead_now": overhead,
                    "passes": passes,
                    "next_pass": next_pass,
                    "min_elevation_deg": MIN_PASS_ELEVATION_DEG,
                    "horizon_hours": PASS_HORIZON_HOURS,
                    "source_url": CELESTRAK_URL,
                    "note": "Approximate two-body propagation; not a precision ephemeris.",
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_celestrak_passes(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    fetched = 0
    errors: list[str] = []
    satellites = list(SATELLITES)
    for index, satellite in enumerate(satellites):
        params = {"CATNR": str(satellite["norad_id"]), "FORMAT": "json"}
        try:
            response = client.fetch_with_guard(
                "celestrak_gp", CELESTRAK_ENDPOINT, params, ORBIT_CACHE_SECONDS
            )
        except httpx.HTTPError as exc:
            errors.append(f"{satellite['id']}: {type(exc).__name__}")
            continue
        if response.status_code >= 400:
            label, stop = describe_guard_failure(str(satellite['id']), response)
            errors.append(label)
            if stop:
                remaining = len(satellites) - index - 1
                if remaining:
                    errors.append(f"{remaining} remaining satellite(s) skipped")
                break
            continue
        try:
            payload = response.json()
        except ValueError:
            errors.append(f"{satellite['id']}: non-JSON")
            continue
        rows = payload if isinstance(payload, list) else []
        if not rows or not isinstance(rows[0], dict):
            errors.append(f"{satellite['id']}: empty GP")
            continue
        fetched += 1
        observations.extend(normalize_celestrak_gp(rows[0], now))
    if fetched == 0:
        detail = "; ".join(errors)[:260] if errors else "no satellite responses"
        return ConnectorResult(
            status="error",
            message=f"CelesTrak GP returned no usable orbital elements ({detail}).",
        )
    overhead = sum(1 for row in observations if row["raw"].get("overhead_now"))
    message = (
        f"{fetched} CelesTrak satellite GP set(s) fetched; "
        f"{len(observations)} pass-coverage row(s), {overhead} overhead now."
    )
    if errors:
        message += f" Skipped: {'; '.join(errors)[:160]}"
    return ConnectorResult(
        status="ok",
        message=message,
        fetched=fetched,
        data={"kind": "context", "observations": observations},
    )
