"""NEXRAD Level II on AWS Open Data connector (Part 8, $0).

Uses unsigned HTTPS S3 REST requests against the Open Data archive bucket
``unidata-nexrad-level2`` (the equivalent of ``--no-sign-request``). The
deprecated ``noaa-nexrad-level2`` bucket is not used. Each poll selects the
latest V06 volume scan for each target station, parses the first bzip2 blocks,
and extracts REF and RHO blocks for the dual-polarization filter.
"""

from __future__ import annotations

import bz2
import math
import re
import struct
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..part8_config import (
    CC_THRESHOLD,
    MIN_REFLECTIVITY_DBZ,
    NEXRAD_ARCHIVE_ENDPOINT,
    NEXRAD_BUCKET,
    NEXRAD_MAX_BLOCKS,
    NEXRAD_MAX_RADIALS,
    POLL_INTERVAL_SECONDS,
    RADAR_STATIONS,
)
from .base import ConnectorResult

UTC = timezone.utc
EARTH_RADIUS_KM = 6371.0
V06_KEY_RE = re.compile(r"^(?P<station>[A-Z0-9]{4})(?P<date>\d{8})_(?P<time>\d{6})_V06$")


def destination_point(
    lat: float,
    lon: float,
    bearing_deg: float,
    distance_km: float,
) -> tuple[float, float]:
    """Great-circle destination from a radar site, azimuth and range."""
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    angular = distance_km / EARTH_RADIUS_KM
    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular)
        + math.cos(lat1) * math.sin(angular) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), ((math.degrees(lon2) + 540.0) % 360.0) - 180.0


def parse_archive_header(content: bytes) -> dict[str, Any] | None:
    """Read the 24-byte Archive II header."""
    if len(content) < 24 or not content.startswith(b"AR2V"):
        return None
    julian_date, time_ms = struct.unpack(">II", content[12:20])
    station = content[20:24].decode("ascii", errors="replace").strip()
    if julian_date <= 0:
        return None
    observed_at = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(
        days=julian_date - 1, milliseconds=time_ms
    )
    return {
        "station": station,
        "observed_at": observed_at,
        "julian_date": julian_date,
        "time_ms": time_ms,
    }


def parse_volume_key(key: str) -> tuple[str, datetime] | None:
    """Parse STATIONYYYYMMDD_HHMMSS_V06 into station and UTC timestamp."""
    basename = key.rsplit("/", 1)[-1]
    match = V06_KEY_RE.match(basename)
    if not match:
        return None
    try:
        stamp = datetime.strptime(
            f"{match.group('date')}_{match.group('time')}", "%Y%m%d_%H%M%S"
        ).replace(tzinfo=UTC)
    except ValueError:
        return None
    return match.group("station"), stamp


def parse_s3_list_keys(content: bytes) -> list[str]:
    """Extract object keys from an S3 ListBucketResult XML document."""
    try:
        root = ET.fromstring(content)
    except ET.ParseError:
        return []
    keys: list[str] = []
    for node in root.iter():
        if not str(node.tag).endswith("Contents"):
            continue
        for child in node:
            if str(child.tag).endswith("Key") and child.text:
                keys.append(child.text.strip())
                break
    return keys


def _latest_hourly_key(client: HttpClient, station_id: str, now: datetime) -> str | None:
    best_key: str | None = None
    best_stamp: datetime | None = None
    seen_prefixes: set[str] = set()
    for delta in (0, 1, 2):
        moment = now - timedelta(hours=delta)
        prefix = (
            f"{moment:%Y/%m/%d}/{station_id}/"
            f"{station_id}{moment:%Y%m%d}_{moment:%H}"
        )
        if prefix in seen_prefixes:
            continue
        seen_prefixes.add(prefix)
        response = client.fetch_with_guard(
            "nexrad_level2",
            NEXRAD_ARCHIVE_ENDPOINT,
            {"list-type": "2", "prefix": prefix, "max-keys": 20},
            POLL_INTERVAL_SECONDS,
        )
        if response.status_code >= 400:
            continue
        for key in parse_s3_list_keys(response.content):
            if "_MDM" in key or not key.endswith("_V06"):
                continue
            parsed = parse_volume_key(key)
            if parsed is None or parsed[0] != station_id:
                continue
            if best_stamp is None or parsed[1] > best_stamp:
                best_key, best_stamp = key, parsed[1]
    return best_key


def _decode_block_values(
    raw: bytes,
    block_start: int,
) -> tuple[list[float | None], float, float] | None:
    """Decode raw gate values for a type-31 data block."""
    if block_start + 28 > len(raw):
        return None
    if raw[block_start : block_start + 1] != b"D":
        return None
    num_gates = struct.unpack(">H", raw[block_start + 8 : block_start + 10])[0]
    first_gate = struct.unpack(">H", raw[block_start + 10 : block_start + 12])[0] * 0.001
    gate_width = struct.unpack(">H", raw[block_start + 12 : block_start + 14])[0] * 0.001
    data_size = raw[block_start + 19]
    scale, offset = struct.unpack(">ff", raw[block_start + 20 : block_start + 28])
    bytes_per_gate = max(1, int(data_size) // 8)
    data_start = block_start + 28
    data_end = data_start + num_gates * bytes_per_gate
    if num_gates <= 0 or data_end > len(raw):
        return None
    if bytes_per_gate == 1:
        raws = raw[data_start:data_end]
    else:
        raws = [
            int.from_bytes(
                raw[data_start + i * bytes_per_gate : data_start + (i + 1) * bytes_per_gate],
                "big",
            )
            for i in range(num_gates)
        ]
    values: list[float | None] = []
    for item in raws:
        if item <= 1:  # 0 = missing, 1 = range folded
            values.append(None)
            continue
        values.append((float(item) - offset) / scale if scale else None)
    return values, first_gate, gate_width


def _parse_type31_radial(raw: bytes, base: int, station: dict[str, Any]) -> dict[str, Any] | None:
    if base + 32 > len(raw):
        return None
    az_angle = struct.unpack(">f", raw[base + 12 : base + 16])[0]
    num_blocks = struct.unpack(">H", raw[base + 30 : base + 32])[0]
    if num_blocks <= 0 or num_blocks > 16:
        return None
    pointers = []
    for index in range(num_blocks):
        pos = base + 32 + index * 4
        if pos + 4 > len(raw):
            return None
        pointers.append(struct.unpack(">I", raw[pos : pos + 4])[0])

    ref_block: tuple[list[float | None], float, float] | None = None
    rho_block: tuple[list[float | None], float, float] | None = None
    for pointer in pointers:
        block_start = base + pointer
        if block_start + 4 > len(raw):
            continue
        name = raw[block_start + 1 : block_start + 4].decode("ascii", errors="replace")
        if name == "REF" and ref_block is None:
            ref_block = _decode_block_values(raw, block_start)
        elif name == "RHO" and rho_block is None:
            rho_block = _decode_block_values(raw, block_start)
    if ref_block is None or rho_block is None:
        return None

    ref_values, ref_first, ref_width = ref_block
    rho_values, rho_first, rho_width = rho_block
    if ref_width <= 0 or rho_width <= 0:
        return None

    site_lat = float(station["lat"])
    site_lon = float(station["lon"])
    gates_checked = 0
    max_ref = None
    flagged: list[dict[str, float]] = []
    for index, ref_value in enumerate(ref_values):
        if ref_value is None:
            continue
        max_ref = ref_value if max_ref is None else max(max_ref, ref_value)
        if ref_value < MIN_REFLECTIVITY_DBZ:
            continue
        range_km = ref_first + index * ref_width
        rho_index = int(round((range_km - rho_first) / rho_width))
        if rho_index < 0 or rho_index >= len(rho_values):
            continue
        gates_checked += 1
        cc = rho_values[rho_index]
        if cc is None or cc < 0.0 or cc > 1.2:
            continue
        if cc < CC_THRESHOLD:
            gate_lat, gate_lon = destination_point(site_lat, site_lon, az_angle, range_km)
            flagged.append(
                {
                    "cc": cc,
                    "ref": ref_value,
                    "lat": gate_lat,
                    "lon": gate_lon,
                }
            )
    return {
        "azimuth": az_angle,
        "gates_checked": gates_checked,
        "max_ref": max_ref,
        "flagged": flagged,
    }


def parse_archive_level2(
    content: bytes,
    station: dict[str, Any],
    *,
    max_blocks: int = NEXRAD_MAX_BLOCKS,
    max_radials: int = NEXRAD_MAX_RADIALS,
) -> dict[str, Any] | None:
    """Parse the first bzip2 blocks of an Archive II volume and score REF/RHO."""
    header = parse_archive_header(content)
    if header is None:
        return None
    pos = 24
    blocks_parsed = 0
    radials_parsed = 0
    gates_checked = 0
    all_flagged: list[dict[str, float]] = []
    max_ref: float | None = None
    while pos + 4 <= len(content) and blocks_parsed < max_blocks and radials_parsed < max_radials:
        size = struct.unpack(">I", content[pos : pos + 4])[0]
        pos += 4
        if size <= 0 or pos + size > len(content):
            break
        try:
            raw = bz2.decompress(content[pos : pos + size])
        except OSError:
            break
        pos += size
        blocks_parsed += 1
        cursor = 0
        while cursor + 28 <= len(raw) and radials_parsed < max_radials:
            size_hw = struct.unpack(">H", raw[cursor + 12 : cursor + 14])[0]
            msg_type = raw[cursor + 15]
            if msg_type == 31:
                msg_size = 12 + 2 * int(size_hw)
            else:
                msg_size = 2432
            if msg_size <= 0 or cursor + msg_size > len(raw):
                break
            if msg_type == 31:
                radial = _parse_type31_radial(raw, cursor + 28, station)
                if radial is not None:
                    radials_parsed += 1
                    gates_checked += int(radial["gates_checked"])
                    if radial["max_ref"] is not None:
                        max_ref = (
                            radial["max_ref"]
                            if max_ref is None
                            else max(max_ref, radial["max_ref"])
                        )
                    all_flagged.extend(radial["flagged"])
            cursor += msg_size
    if blocks_parsed == 0:
        return None
    flagged_gates = len(all_flagged)
    if flagged_gates:
        cc_value = min(item["cc"] for item in all_flagged)
        reflectivity_dbz = max(item["ref"] for item in all_flagged)
        lat = sum(item["lat"] for item in all_flagged) / flagged_gates
        lon = sum(item["lon"] for item in all_flagged) / flagged_gates
    else:
        cc_value = None
        reflectivity_dbz = max_ref
        lat = float(station["lat"])
        lon = float(station["lon"])
    return {
        "station_id": str(station["id"]),
        "station_name": str(station.get("name") or station["id"]),
        "observed_at": header["observed_at"],
        "header_station": header["station"],
        "lat": round(float(lat), 5) if lat is not None else float(station["lat"]),
        "lon": round(float(lon), 5) if lon is not None else float(station["lon"]),
        "station_lat": float(station["lat"]),
        "station_lon": float(station["lon"]),
        "cc_value": round(float(cc_value), 3) if cc_value is not None else None,
        "reflectivity_dbz": (
            round(float(reflectivity_dbz), 2) if reflectivity_dbz is not None else None
        ),
        "max_reflectivity_dbz": round(float(max_ref), 2) if max_ref is not None else None,
        "flagged_gates": flagged_gates,
        "blocks_parsed": blocks_parsed,
        "radials_parsed": radials_parsed,
        "gates_checked": gates_checked,
    }


def fetch_nexrad_level2(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    failures: list[str] = []
    for station in RADAR_STATIONS:
        station_id = str(station["id"])
        try:
            key = _latest_hourly_key(client, station_id, now)
        except Exception as exc:
            failures.append(f"{station_id}: list {type(exc).__name__}: {str(exc)[:100]}")
            continue
        if not key:
            failures.append(f"{station_id}: no recent V06 scan listed")
            continue
        try:
            response = client.fetch_with_guard(
                "nexrad_level2",
                NEXRAD_ARCHIVE_ENDPOINT + key,
                None,
                POLL_INTERVAL_SECONDS,
            )
        except Exception as exc:
            failures.append(f"{station_id}: get {type(exc).__name__}: {str(exc)[:100]}")
            continue
        if response.status_code != 200:
            failures.append(f"{station_id}: HTTP {response.status_code} for {key}")
            continue
        scan = parse_archive_level2(response.content, station)
        if scan is None:
            failures.append(f"{station_id}: unusable Archive II payload")
            continue
        observed_at = scan.pop("observed_at")
        basename = key.rsplit("/", 1)[-1].replace(".", "_")
        observations.append(
            {
                "observation_id": f"nexrad:{station_id}:{basename}",
                "kind": "radar",
                "station_id": station_id,
                "station_name": scan["station_name"],
                "lat": scan["lat"],
                "lon": scan["lon"],
                "station_lat": scan["station_lat"],
                "station_lon": scan["station_lon"],
                "observed_at": to_iso(observed_at),
                "cc_value": scan["cc_value"],
                "reflectivity_dbz": scan["reflectivity_dbz"],
                "flagged_gates": scan["flagged_gates"],
                "weather_status": "",
                "weather_events": [],
                "synthetic": False,
                "raw": {
                    "title": f"NEXRAD Level II {station_id} — {scan['station_name']}",
                    "bucket": NEXRAD_BUCKET,
                    "archive_key": key,
                    "source_url": (
                        "https://registry.opendata.aws/noaa-nexrad/"
                    ),
                    "url": NEXRAD_ARCHIVE_ENDPOINT + key,
                    "header_station": scan["header_station"],
                    "blocks_parsed": scan["blocks_parsed"],
                    "radials_parsed": scan["radials_parsed"],
                    "gates_checked": scan["gates_checked"],
                    "max_reflectivity_dbz": scan["max_reflectivity_dbz"],
                    "cc_threshold": CC_THRESHOLD,
                    "min_reflectivity_dbz": MIN_REFLECTIVITY_DBZ,
                    "unsigned_s3": True,
                },
            }
        )

    if not observations:
        detail = "; ".join(failures)[:200] if failures else "no scans parsed"
        return ConnectorResult(
            status="error",
            message=f"NEXRAD Level II returned no usable scans ({detail}).",
        )
    flagged = sum(1 for obs in observations if obs["flagged_gates"] > 0)
    message = (
        f"{len(observations)} NEXRAD station scan(s) from unsigned AWS Open Data "
        f"bucket {NEXRAD_BUCKET}; {flagged} scan(s) flag low-CC returns."
    )
    if failures:
        message += f" Skipped {len(failures)} station(s): {'; '.join(failures)[:160]}"
    return ConnectorResult(
        status="ok",
        message=message,
        fetched=len(observations),
        data={
            "kind": "radar",
            "observations": observations,
            "bucket": NEXRAD_BUCKET,
            "station_failures": failures,
        },
    )
