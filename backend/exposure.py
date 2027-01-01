"""Static area-exposure card for automatic regions.

The reference extract lives in ``backend/data/exposure_reference.json.gz`` and
is built offline by ``scripts/build_exposure_reference.py``. It is reference
data only: distances, population, and nearby facilities are not live telemetry,
operating status, or damage assessments.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from math import ceil, cos, floor, radians
from pathlib import Path
from typing import Any

from .normalize import haversine_km

REFERENCE_PATH = Path(__file__).with_name("data") / "exposure_reference.json.gz"
DEFAULT_RADIUS_KM = 50.0
DEFAULT_MAX_ITEMS = 3
MAX_RADIUS_KM = 500.0
MAX_ITEMS_LIMIT = 10


@lru_cache(maxsize=1)
def _load_reference() -> dict[str, Any]:
    with gzip.open(REFERENCE_PATH, "rt", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict) or not isinstance(data.get("layers"), dict):
        raise ValueError("Area exposure reference file is invalid.")
    return data


@lru_cache(maxsize=1)
def _load_layer_grids() -> dict[str, dict[tuple[int, int], list[dict[str, Any]]]]:
    """Pre-index static reference layers into 1x1-degree spatial cells for fast lookups."""
    reference = _load_reference()
    grids: dict[str, dict[tuple[int, int], list[dict[str, Any]]]] = {}
    for layer_name, rows in (reference.get("layers") or {}).items():
        if not isinstance(rows, list):
            continue
        grid: dict[tuple[int, int], list[dict[str, Any]]] = {}
        for row in rows:
            row_lat = row.get("lat")
            row_lon = row.get("lon")
            if row_lat is None or row_lon is None:
                continue
            key = (floor(float(row_lat)), floor(float(row_lon)))
            grid.setdefault(key, []).append(row)
        grids[layer_name] = grid
    return grids


def exposure_reference_info() -> dict[str, Any]:
    """Return source, version, count, and caveat metadata without point rows."""
    reference = _load_reference()
    return {
        "version": reference.get("version", ""),
        "radius_km": float(reference.get("radius_km") or DEFAULT_RADIUS_KM),
        "max_items": int(reference.get("max_items") or DEFAULT_MAX_ITEMS),
        "sources": list(reference.get("sources") or []),
        "caveats": list(reference.get("caveats") or []),
        "counts": {
            name: len(rows) if isinstance(rows, list) else 0
            for name, rows in (reference.get("layers") or {}).items()
        },
    }


def _source_note(sources: list[dict[str, Any]]) -> str:
    parts = []
    for item in sources:
        name = str(item.get("name") or "").strip()
        license_name = str(item.get("license") or "").strip()
        if name:
            parts.append(f"{name} ({license_name})" if license_name else name)
    return "Static reference: " + "; ".join(parts) + "." if parts else "Static reference data."


def _nearby_from_grid(
    lat: float,
    lon: float,
    layer_name: str,
    rows: list[dict[str, Any]],
    radius_km: float,
) -> list[tuple[float, dict[str, Any]]]:
    """Query pre-indexed 1x1-degree cells when available, falling back to linear scan."""
    grid = _load_layer_grids().get(layer_name)
    if grid is None:
        return _nearby(lat, lon, rows, radius_km)
    lat_margin = radius_km / 110.574 + 0.02
    cos_lat = max(0.01, abs(cos(radians(lat))))
    lon_margin = min(180.0, radius_km / (111.320 * cos_lat) + 0.02)
    min_lat_cell = max(-90, floor(lat - lat_margin))
    max_lat_cell = min(89, floor(lat + lat_margin))
    hits: list[tuple[float, dict[str, Any]]] = []
    if lon_margin >= 179.0:
        lon_cells = range(-180, 180)
    else:
        raw_min = floor(lon - lon_margin)
        raw_max = ceil(lon + lon_margin)
        lon_cells = [((c + 180) % 360) - 180 for c in range(raw_min, raw_max)]
    seen_lon: set[int] = set()
    unique_lon_cells: list[int] = []
    for c in lon_cells:
        if c not in seen_lon:
            seen_lon.add(c)
            unique_lon_cells.append(c)
    for lat_cell in range(min_lat_cell, max_lat_cell + 1):
        for lon_cell in unique_lon_cells:
            bucket = grid.get((lat_cell, lon_cell))
            if not bucket:
                continue
            for row in bucket:
                row_lat = float(row["lat"])
                row_lon = float(row["lon"])
                if abs(row_lat - lat) > lat_margin:
                    continue
                lon_delta = abs(row_lon - lon)
                if lon_delta > 180.0:
                    lon_delta = 360.0 - lon_delta
                if lon_delta > lon_margin:
                    continue
                distance = haversine_km(lat, lon, row_lat, row_lon)
                if distance <= radius_km:
                    hits.append((distance, row))
    hits.sort(key=lambda pair: (pair[0], str(pair[1].get("name") or "")))
    return hits


def _nearby(
    lat: float,
    lon: float,
    rows: list[dict[str, Any]],
    radius_km: float,
) -> list[tuple[float, dict[str, Any]]]:
    """Return rows inside the straight-line radius, nearest first."""
    lat_margin = radius_km / 110.574 + 0.02
    cos_lat = max(0.01, abs(cos(radians(lat))))
    lon_margin = min(180.0, radius_km / (111.320 * cos_lat) + 0.02)
    hits: list[tuple[float, dict[str, Any]]] = []
    for row in rows:
        row_lat = row.get("lat")
        row_lon = row.get("lon")
        if row_lat is None or row_lon is None:
            continue
        if abs(float(row_lat) - lat) > lat_margin:
            continue
        lon_delta = abs(float(row_lon) - lon)
        if lon_delta > 180.0:
            lon_delta = 360.0 - lon_delta
        if lon_delta > lon_margin:
            continue
        distance = haversine_km(lat, lon, float(row_lat), float(row_lon))
        if distance <= radius_km:
            hits.append((distance, row))
    hits.sort(key=lambda pair: (pair[0], str(pair[1].get("name") or "")))
    return hits


def _item(row: dict[str, Any], distance: float, fields: tuple[str, ...]) -> dict[str, Any]:
    item: dict[str, Any] = {"name": row.get("name", "")}
    for field in fields:
        if field in row:
            item[field] = row[field]
    item["distance_km"] = round(float(distance), 1)
    item["lat"] = row.get("lat")
    item["lon"] = row.get("lon")
    return item


def _layer(
    lat: float,
    lon: float,
    layer_name: str,
    rows: list[dict[str, Any]],
    radius_km: float,
    max_items: int,
    fields: tuple[str, ...],
) -> dict[str, Any]:
    hits = _nearby_from_grid(lat, lon, layer_name, rows, radius_km)
    return {
        "total": len(hits),
        "items": [
            _item(row, distance, fields)
            for distance, row in hits[:max_items]
        ],
    }


def build_area_exposure(
    lat: float,
    lon: float,
    *,
    radius_km: float = DEFAULT_RADIUS_KM,
    max_items: int = DEFAULT_MAX_ITEMS,
) -> dict[str, Any]:
    """Build a static proximity card around one automatic-region center."""
    reference = _load_reference()
    layers = reference["layers"]
    radius_km = min(MAX_RADIUS_KM, max(1.0, float(radius_km)))
    max_items = min(MAX_ITEMS_LIMIT, max(1, int(max_items)))
    lat_f = float(lat)
    lon_f = float(lon)
    if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
        raise ValueError("lat/lon out of range for area exposure")

    ports = _layer(lat_f, lon_f, "ports", layers.get("ports") or [], radius_km, max_items, ())
    airports = _layer(
        lat_f, lon_f, "airports", layers.get("airports") or [], radius_km, max_items,
        ("type", "iata_code"),
    )
    power_plants = _layer(
        lat_f, lon_f, "power_plants", layers.get("power_plants") or [], radius_km, max_items,
        ("country", "fuel", "capacity_mw"),
    )
    hospitals = _layer(
        lat_f, lon_f, "hospitals", layers.get("hospitals") or [], radius_km, max_items,
        ("country",),
    )
    place_hits = _nearby_from_grid(lat_f, lon_f, "places", layers.get("places") or [], radius_km)
    total_population = sum(int(row.get("population") or 0) for _, row in place_hits)
    # Show the largest places in the radius so the population estimate is traceable.
    largest_places = sorted(
        place_hits,
        key=lambda pair: (-int(pair[1].get("population") or 0), pair[0], str(pair[1].get("name") or "")),
    )[:max_items]
    population_places = []
    for distance, row in largest_places:
        place = _item(row, distance, ("country", "population"))
        population_places.append(place)
    sources = list(reference.get("sources") or [])
    caveats = list(reference.get("caveats") or [])
    return {
        "kind": "static_reference",
        "reference_date": reference.get("version", ""),
        "radius_km": round(radius_km, 1),
        "center": {"lat": round(lat_f, 4), "lon": round(lon_f, 4)},
        "ports": ports,
        "airports": airports,
        "power_plants": power_plants,
        "hospitals": hospitals,
        "population": {
            "radius_km": round(radius_km, 1),
            "estimate": total_population,
            "places_count": len(place_hits),
            "places": population_places,
        },
        "caveats": caveats,
        "source_note": _source_note(sources),
    }
