"""Build the static area-exposure reference extract.

The app never polls these datasets at request time. This script downloads the
public source files, keeps a small documented subset, and writes a compressed
JSON file under backend/data for offline use.

Sources:
- Natural Earth 10m ports, airports, and populated places (public domain).
- WRI Global Power Plant Database (CC BY 4.0).
- Wikidata hospital-class items with coordinates (CC0).

Run from the repository root:
    python scripts/build_exposure_reference.py
"""

from __future__ import annotations

import csv
import gzip
import io
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "backend" / "data" / "exposure_reference.json.gz"
VERSION = "2026-12-30"
RADIUS_KM = 50.0
MAX_ITEMS = 3
USER_AGENT = (
    "LatticeIntelStaticReference/1.0 "
    "(https://github.com/drhunter605/lattice-intel)"
)
NATURAL_EARTH = "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/"
WRI_POWER = (
    "https://raw.githubusercontent.com/wri/global-power-plant-database/master/"
    "output_database/global_power_plant_database.csv"
)
WIKIDATA_QUERY = (
    "SELECT ?item ?itemLabel ?coord ?countryLabel WHERE { "
    "?item wdt:P31/wdt:P279* wd:Q16917 . "
    "?item wdt:P625 ?coord . "
    "OPTIONAL { ?item wdt:P17 ?country . } "
    'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,fr,es,ar,ru,zh". } '
    "}"
)
WIKIDATA_SPARQL = "https://query.wikidata.org/sparql"

CAVEATS = [
    "Static reference data only. These lists are not live telemetry and are not complete registries.",
    "Distances are straight-line from the automatic-region center. They ignore roads, terrain, and borders.",
    "Ports, airports, power plants, and hospitals show proximity only. They do not show operating status, capacity, damage, ownership, or current activity.",
    "Population is the sum of static city population estimates within 50 km. It excludes towns under 50,000 and rural areas, and it is not a current census count.",
    "A missing entry means no match in this static extract. It is unknown coverage, not zero.",
]

SOURCES = [
    {
        "layer": "ports",
        "name": "Natural Earth 10m ports",
        "url": "https://www.naturalearthdata.com/",
        "license": "Public domain",
        "filter": "All port points in ne_10m_ports.",
    },
    {
        "layer": "airports",
        "name": "Natural Earth 10m airports",
        "url": "https://www.naturalearthdata.com/",
        "license": "Public domain",
        "filter": "Major, mid-size, and military airport points; spaceports excluded.",
    },
    {
        "layer": "power_plants",
        "name": "WRI Global Power Plant Database",
        "url": "https://github.com/wri/global-power-plant-database",
        "license": "CC BY 4.0; cite World Resources Institute",
        "filter": "Plants with capacity >= 100 MW and valid coordinates.",
    },
    {
        "layer": "hospitals",
        "name": "Wikidata hospital-class items",
        "url": "https://www.wikidata.org/",
        "license": "CC0",
        "filter": "Items classified under hospital (Q16917) with coordinates and a label; unique item per hospital.",
    },
    {
        "layer": "places",
        "name": "Natural Earth 10m populated places",
        "url": "https://www.naturalearthdata.com/",
        "license": "Public domain",
        "filter": "Populated places with POP_MAX >= 50,000.",
    },
]


def fetch_text(url: str, accept: str | None = None) -> str:
    headers = {"User-Agent": USER_AGENT}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(request, timeout=120) as response:
        return response.read().decode("utf-8-sig")


def _coord(lon: object, lat: object) -> tuple[float, float] | None:
    try:
        lon_f = float(lon)
        lat_f = float(lat)
    except (TypeError, ValueError):
        return None
    if not (-180.0 <= lon_f <= 180.0 and -90.0 <= lat_f <= 90.0):
        return None
    return round(lat_f, 4), round(lon_f, 4)


def natural_earth_features(filename: str) -> list[dict]:
    url = urllib.parse.urljoin(NATURAL_EARTH, filename)
    return json.loads(fetch_text(url)).get("features", [])


def build_ports() -> list[dict]:
    items = []
    for feature in natural_earth_features("ne_10m_ports.geojson"):
        props = feature.get("properties", {})
        coords = feature.get("geometry", {}).get("coordinates") or []
        point = _coord(coords[0] if len(coords) >= 2 else None, coords[1] if len(coords) >= 2 else None)
        name = " ".join(str(props.get("name") or "").split())
        if not name or not point:
            continue
        items.append({"name": name, "lat": point[0], "lon": point[1]})
    return sorted(items, key=lambda item: (item["name"], item["lat"], item["lon"]))


def build_airports() -> list[dict]:
    items = []
    for feature in natural_earth_features("ne_10m_airports.geojson"):
        props = feature.get("properties", {})
        coords = feature.get("geometry", {}).get("coordinates") or []
        point = _coord(coords[0] if len(coords) >= 2 else None, coords[1] if len(coords) >= 2 else None)
        name = " ".join(str(props.get("name") or "").split())
        kind = str(props.get("type") or "").strip()
        if not name or not point or kind == "spaceport":
            continue
        code = str(props.get("iata_code") or props.get("abbrev") or "").strip().upper()
        items.append(
            {
                "name": name,
                "type": kind or "airport",
                "iata_code": code,
                "lat": point[0],
                "lon": point[1],
            }
        )
    return sorted(items, key=lambda item: (item["name"], item["lat"], item["lon"]))


def build_power_plants() -> list[dict]:
    text = fetch_text(WRI_POWER)
    items = []
    for row in csv.DictReader(io.StringIO(text)):
        point = _coord(row.get("longitude"), row.get("latitude"))
        name = " ".join(str(row.get("name") or "").split())
        if not name or not point:
            continue
        try:
            capacity = float(row.get("capacity_mw") or 0)
        except (TypeError, ValueError):
            continue
        if capacity < 100.0:
            continue
        items.append(
            {
                "name": name,
                "country": " ".join(str(row.get("country_long") or row.get("country") or "").split()),
                "capacity_mw": round(capacity, 1),
                "fuel": " ".join(str(row.get("primary_fuel") or "").split()),
                "lat": point[0],
                "lon": point[1],
            }
        )
    return sorted(items, key=lambda item: (item["name"], item["country"], item["lat"], item["lon"]))


def build_hospitals() -> list[dict]:
    params = urllib.parse.urlencode({"query": WIKIDATA_QUERY})
    text = fetch_text(f"{WIKIDATA_SPARQL}?{params}", accept="text/csv")
    coordinate_re = re.compile(r"^Point\(\s*(-?\d+(?:\.\d+)?)\s+(-?\d+(?:\.\d+)?)\s*\)$")
    by_item: dict[str, dict] = {}
    for row in csv.DictReader(io.StringIO(text)):
        item = str(row.get("item") or "").strip()
        name = " ".join(str(row.get("itemLabel") or "").split())
        match = coordinate_re.match(str(row.get("coord") or "").strip())
        if not item or not name or not match or re.fullmatch(r"Q\d+", name):
            continue
        point = _coord(match.group(1), match.group(2))
        if not point or item in by_item:
            continue
        by_item[item] = {
            "name": name,
            "country": " ".join(str(row.get("countryLabel") or "").split()),
            "lat": point[0],
            "lon": point[1],
        }
    return sorted(
        by_item.values(),
        key=lambda item: (item["name"], item["country"], item["lat"], item["lon"]),
    )


def build_places() -> list[dict]:
    items = []
    for feature in natural_earth_features("ne_10m_populated_places.geojson"):
        props = feature.get("properties", {})
        point = _coord(props.get("LONGITUDE"), props.get("LATITUDE"))
        try:
            population = int(float(props.get("POP_MAX") or 0))
        except (TypeError, ValueError):
            continue
        name = " ".join(str(props.get("NAME_EN") or props.get("NAME") or "").split())
        if not name or not point or population < 50000:
            continue
        items.append(
            {
                "name": name,
                "country": " ".join(str(props.get("ADM0NAME") or "").split()),
                "population": population,
                "lat": point[0],
                "lon": point[1],
            }
        )
    return sorted(items, key=lambda item: (item["name"], item["country"], item["lat"], item["lon"]))


def main() -> None:
    layers = {
        "ports": build_ports(),
        "airports": build_airports(),
        "power_plants": build_power_plants(),
        "hospitals": build_hospitals(),
        "places": build_places(),
    }
    payload = {
        "version": VERSION,
        "radius_km": RADIUS_KM,
        "max_items": MAX_ITEMS,
        "sources": SOURCES,
        "caveats": CAVEATS,
        "layers": layers,
    }
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    print(f"wrote {OUT} ({OUT.stat().st_size:,} bytes compressed, {len(raw):,} bytes raw)")
    for name, rows in layers.items():
        print(f"  {name}: {len(rows):,}")


if __name__ == "__main__":
    main()
