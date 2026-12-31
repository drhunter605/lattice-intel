"""NOAA SWPC D-RAP HF absorption connector (keyless RF/ionospheric context).

Parses the public D-Region Absorption Prediction text product
(services.swpc.noaa.gov/text/drap_global_frequencies.txt). The grid gives the
highest HF frequency (MHz) affected by 1 dB absorption in each 2 deg x 4 deg
cell. D-RAP is a model prediction driven by GOES X-ray and proton flux; it is
logged as Part 9 RF context (domain rf), not as jamming or outage evidence.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

UTC = timezone.utc
DRAP_PROVIDER = "noaa_drap"
DRAP_URL = "https://services.swpc.noaa.gov/text/drap_global_frequencies.txt"
DRAP_SITE_URL = "https://www.swpc.noaa.gov/products/d-region-absorption-predictions-d-rap"
DRAP_CACHE_SECONDS = 1800
DRAP_STALE_AFTER_SECONDS = 3 * 3600
DRAP_ACTIVE_FREQ_MHZ = 5.0

_VALID_RE = re.compile(r"Product Valid At\s*:\s*(\d{4}-\d{2}-\d{2} \d{2}:\d{2})")
_FIELD_RE = re.compile(r"^\s*#\s+([A-Za-z0-9 \-]+?)\s*:\s*(.*)$")
_ROW_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*\|\s*(.+)$")


def _header_fields(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in text.splitlines():
        match = _FIELD_RE.match(line)
        if match:
            fields[match.group(1).strip().lower()] = match.group(2).strip()
    return fields


def _parse_grid(text: str) -> tuple[list[float], dict[float, list[float]]]:
    lons: list[float] = []
    grid: dict[float, list[float]] = {}
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or set(stripped) == {"-"}:
            continue
        row = _ROW_RE.match(line)
        if row:
            try:
                values = [float(token) for token in row.group(2).split()]
            except ValueError:
                continue
            if values:
                grid[float(row.group(1))] = values
            continue
        if not lons and "|" not in stripped:
            try:
                tokens = [float(token) for token in stripped.split()]
            except ValueError:
                continue
            if len(tokens) >= 10:
                lons = tokens
    return lons, grid


def _aoi_center() -> tuple[float, float]:
    bbox = PIR["bbox"]
    lat = (float(bbox["south"]) + float(bbox["north"])) / 2.0
    lon = (float(bbox["west"]) + float(bbox["east"])) / 2.0
    return lat, lon


def normalize_drap_text(
    text: str,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Turn a D-RAP tabular product into one Part 9 RF context observation."""
    now = now or utcnow()
    if not isinstance(text, str) or not text.strip():
        return []
    valid_match = _VALID_RE.search(text)
    if valid_match is None:
        return []
    try:
        valid_at = datetime.strptime(valid_match.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
    except ValueError:
        return []
    if valid_at > now + timedelta(minutes=15):
        return []
    if (now - valid_at).total_seconds() > DRAP_STALE_AFTER_SECONDS:
        return []
    lons, grid = _parse_grid(text)
    if not lons or not grid:
        return []
    fields = _header_fields(text)
    aoi_lat, aoi_lon = _aoi_center()
    grid_lat = min(grid, key=lambda lat: abs(lat - aoi_lat))
    grid_lon = min(lons, key=lambda lon: abs(lon - aoi_lon))
    lon_index = lons.index(grid_lon)
    row = grid[grid_lat]
    if lon_index >= len(row):
        return []
    aoi_freq = float(row[lon_index])
    global_max = 0.0
    global_max_lat = grid_lat
    global_max_lon = grid_lon
    affected_cells = 0
    for lat, values in grid.items():
        for index, value in enumerate(values):
            if value >= DRAP_ACTIVE_FREQ_MHZ:
                affected_cells += 1
            if value > global_max:
                global_max = float(value)
                global_max_lat = float(lat)
                global_max_lon = float(lons[index]) if index < len(lons) else grid_lon
    xray_message = fields.get("x-ray message", "")
    xray_warning = fields.get("x-ray warning", "")
    proton_message = fields.get("proton message", "")
    proton_warning = fields.get("proton warning", "")
    recovery = fields.get("estimated recovery time", "")
    return [
        {
            "observation_id": f"part9:drap:{valid_at:%Y%m%dT%H%M}",
            "kind": "drap_hf_absorption",
            "source": "noaa_drap",
            "domain": "rf",
            "metric": "drap_1db_freq_mhz",
            "value": aoi_freq,
            "unit": "MHz",
            "lat": grid_lat,
            "lon": grid_lon,
            "location_id": "AOI_HORMUZ",
            "location_name": (
                f"D-RAP grid cell {grid_lat:g}N {grid_lon:g}E (AOI proxy)"
            ),
            "observed_at": to_iso(valid_at),
            "title": (
                f"NOAA D-RAP: HF absorption up to {aoi_freq:g} MHz at 1 dB near the "
                f"Strait of Hormuz (valid {valid_at:%d %b %H:%M} UTC)"
            ),
            "summary": (
                f"NOAA SWPC D-RAP model predicts the highest HF frequency affected by "
                f"1 dB absorption in the grid cell near the Strait of Hormuz "
                f"({grid_lat:g}N, {grid_lon:g}E): {aoi_freq:g} MHz. Global grid maximum: "
                f"{global_max:g} MHz. X-ray message: {xray_message or 'none'}. "
                f"Proton message: {proton_message or 'none'}. Estimated recovery: "
                f"{recovery or 'none'}. This is a model prediction driven by GOES X-ray "
                "and proton flux, not a measurement of jamming or an outage cause."
            ),
            "raw": {
                "valid_at": to_iso(valid_at),
                "xray_message": xray_message,
                "xray_warning": xray_warning,
                "proton_message": proton_message,
                "proton_warning": proton_warning,
                "recovery_time": recovery,
                "aoi_grid_lat": grid_lat,
                "aoi_grid_lon": grid_lon,
                "aoi_freq_mhz": aoi_freq,
                "global_max_freq_mhz": global_max,
                "global_max_grid_lat": global_max_lat,
                "global_max_grid_lon": global_max_lon,
                "cells_at_or_above_5mhz": affected_cells,
                "source_role": "model_prediction",
                "source_feed": "NOAA SWPC D-RAP global frequencies (tabular text)",
                "source_url": DRAP_SITE_URL,
                "synthetic": False,
            },
            "synthetic": False,
        }
    ]


def fetch_noaa_drap(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard(DRAP_PROVIDER, DRAP_URL, {}, DRAP_CACHE_SECONDS)
    except Exception as exc:
        return ConnectorResult(
            status="error",
            message=f"D-RAP request failed: {type(exc).__name__}: {str(exc)[:180]}",
        )
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="D-RAP not modified (cache hit).")
    if response.status_code >= 400:
        return ConnectorResult(
            status="error", message=f"D-RAP returned HTTP {response.status_code}."
        )
    text = getattr(response, "text", "")
    if not isinstance(text, str) or not text.strip():
        return ConnectorResult(status="error", message="D-RAP returned an empty body.")
    if _VALID_RE.search(text) is None:
        return ConnectorResult(
            status="error", message="D-RAP returned text without a product valid time."
        )
    observations = normalize_drap_text(text, now)
    if not observations:
        return ConnectorResult(
            status="empty", message="D-RAP returned no fresh usable grid."
        )
    observation = observations[0]
    return ConnectorResult(
        status="ok",
        message=(
            f"D-RAP HF absorption model logged as RF context: "
            f"{observation['value']:g} MHz at 1 dB near the AOI (model prediction; "
            "not jamming or an outage cause)."
        ),
        fetched=1,
        data={
            "kind": "context",
            "source": "noaa_drap",
            "count": 1,
            "observations": observations,
        },
    )
