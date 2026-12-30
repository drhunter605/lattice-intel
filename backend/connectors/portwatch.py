"""IMF PortWatch daily chokepoint transits (keyless ArcGIS, global context only).

Daily chokepoint counts are date-only observations from the public IMF PortWatch
ArcGIS service. Chokepoint coordinates come from the same public PortWatch
chokepoints table, stored here as a static reference. Events are global
maritime context with a 7-day window. They never enter the tension score and
are not incident attribution.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
PORTWATCH_DAILY_URL = (
    "https://services9.arcgis.com/weJ1QsnbMYJlCHdG/arcgis/rest/services/"
    "Daily_Chokepoints_Data/FeatureServer/0/query"
)
PORTWATCH_SITE_URL = "https://portwatch.imf.org/"
PORTWATCH_CACHE_SECONDS = 6 * 3600
PORTWATCH_LOOKBACK_HOURS = 168
PORTWATCH_PROVIDER = "portwatch"

# Static coordinates and names from the public IMF PortWatch chokepoints table.
PORTWATCH_CHOKEPOINTS: dict[str, tuple[float, float, str]] = {
    "chokepoint1": (30.59335, 32.43688, "Suez Canal"),
    "chokepoint2": (9.12051, -79.76724, "Panama Canal"),
    "chokepoint3": (41.16928, 29.09150, "Bosporus Strait"),
    "chokepoint4": (12.78860, 43.34954, "Bab el-Mandeb Strait"),
    "chokepoint5": (1.51695, 102.66511, "Malacca Strait"),
    "chokepoint6": (26.29685, 56.85985, "Strait of Hormuz"),
    "chokepoint7": (-34.92729, 20.88274, "Cape of Good Hope"),
    "chokepoint8": (35.94227, -5.75490, "Gibraltar Strait"),
    "chokepoint9": (51.03022, 1.50584, "Dover Strait"),
    "chokepoint10": (55.50784, 12.85079, "Oresund Strait"),
    "chokepoint11": (24.72351, 119.83136, "Taiwan Strait"),
    "chokepoint12": (34.13077, 129.20921, "Korea Strait"),
    "chokepoint13": (41.32804, 140.35327, "Tsugaru Strait"),
    "chokepoint14": (20.48889, 121.35230, "Luzon Strait"),
    "chokepoint15": (-8.41915, 115.80143, "Lombok Strait"),
    "chokepoint16": (-8.39854, 125.09098, "Ombai Strait"),
    "chokepoint17": (38.37304, 120.90005, "Bohai Strait"),
    "chokepoint18": (-9.86253, 142.24753, "Torres Strait"),
    "chokepoint19": (-5.96684, 105.77522, "Sunda Strait"),
    "chokepoint20": (0.35228, 119.25707, "Makassar Strait"),
    "chokepoint21": (-52.64034, -69.59483, "Magellan Strait"),
    "chokepoint22": (21.81525, -85.64728, "Yucatan Channel"),
    "chokepoint23": (19.98619, -73.69754, "Windward Passage"),
    "chokepoint24": (18.44874, -67.71135, "Mona Passage"),
    "chokepoint25": (7.41361, 117.11462, "Balabac Strait"),
    "chokepoint26": (65.96649, -165.54983, "Bering Strait"),
    "chokepoint27": (12.46832, 120.40343, "Mindoro Strait"),
    "chokepoint28": (45.26676, 36.54390, "Kerch Strait"),
}


def _attrs(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        return []
    features = payload.get("features")
    if not isinstance(features, list):
        return []
    rows = []
    for feature in features:
        if isinstance(feature, dict) and isinstance(feature.get("attributes"), dict):
            rows.append(feature["attributes"])
    return rows


def _date_only(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if len(text) < 10:
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        return None


def normalize_portwatch_daily(
    daily_payload: Any,
    now: datetime | None = None,
    limit: int = 40,
) -> list[NormalizedEvent]:
    """Turn daily chokepoint count rows into global maritime context points."""
    now = now or utcnow()
    events: list[NormalizedEvent] = []
    for row in _attrs(daily_payload):
        port_id = str(row.get("portid") or "").strip()
        reference = PORTWATCH_CHOKEPOINTS.get(port_id)
        if reference is None:
            continue
        observed_at = _date_only(row.get("date"))
        if observed_at is None:
            continue
        if observed_at > now + timedelta(hours=24):
            continue
        if now - observed_at > timedelta(hours=PORTWATCH_LOOKBACK_HOURS):
            continue
        lat, lon, ref_name = reference
        name = str(row.get("portname") or ref_name).strip()
        date_text = observed_at.strftime("%Y-%m-%d")
        n_total = row.get("n_total")
        n_container = row.get("n_container")
        n_tanker = row.get("n_tanker")
        n_dry_bulk = row.get("n_dry_bulk")
        n_general_cargo = row.get("n_general_cargo")
        n_roro = row.get("n_roro")
        capacity = row.get("capacity")
        bits = []
        if n_total is not None:
            bits.append(f"{n_total} total transits")
        if n_container is not None:
            bits.append(f"{n_container} container")
        if n_tanker is not None:
            bits.append(f"{n_tanker} tanker")
        if n_dry_bulk is not None:
            bits.append(f"{n_dry_bulk} dry bulk")
        if n_general_cargo is not None:
            bits.append(f"{n_general_cargo} general cargo")
        if n_roro is not None:
            bits.append(f"{n_roro} ro-ro")
        if capacity is not None:
            bits.append(f"capacity {capacity}")
        detail = ", ".join(bits) if bits else "daily transit count"
        title = f"PortWatch: {name} daily transits {n_total if n_total is not None else 'n/a'}"
        summary = (
            f"IMF PortWatch daily chokepoint count for {date_text} (date-only, UTC): {detail}. "
            "Context only; a transit count is not an incident, blockage, or strike attribution."
        )
        events.append(
            NormalizedEvent(
                source="portwatch",
                external_id=f"portwatch:{port_id}:{date_text}",
                category="maritime",
                title=title[:300],
                summary=summary[:900],
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=PORTWATCH_SITE_URL,
                location_name=name[:160],
                location_precision="point",
                scope="global",
                raw={
                    "context_type": "portwatch_chokepoint_daily",
                    "context_lookback_hours": PORTWATCH_LOOKBACK_HOURS,
                    "date": date_text,
                    "date_only": True,
                    "portid": port_id,
                    "portname": name,
                    "n_total": n_total,
                    "n_container": n_container,
                    "n_tanker": n_tanker,
                    "n_dry_bulk": n_dry_bulk,
                    "n_general_cargo": n_general_cargo,
                    "n_roro": n_roro,
                    "capacity": capacity,
                    "chokepoint_coords_reference": (
                        "Static IMF PortWatch chokepoints table; reference only."
                    ),
                    "source_feed": "IMF PortWatch Daily Chokepoints",
                    "note": "Daily date-only maritime context; not an incident attribution.",
                },
            )
        )
    events.sort(key=lambda item: (item.observed_at, item.title), reverse=True)
    return events[:limit]


def _guard_payload(
    client: HttpClient,
    params: dict[str, Any],
    label: str,
) -> tuple[Any | None, str | None]:
    try:
        response = client.fetch_with_guard(
            PORTWATCH_PROVIDER, PORTWATCH_DAILY_URL, params, PORTWATCH_CACHE_SECONDS
        )
    except Exception as exc:
        return None, f"{label} request failed: {type(exc).__name__}: {str(exc)[:180]}"
    if response.status_code == 304:
        return None, None
    if response.status_code >= 400:
        return None, f"{label} returned HTTP {response.status_code}."
    try:
        payload = response.json()
    except ValueError:
        return None, f"{label} returned a non-JSON body."
    if isinstance(payload, dict) and payload.get("error"):
        error = payload["error"]
        message = error.get("message") if isinstance(error, dict) else str(error)
        return None, f"{label} ArcGIS error: {str(message)[:180]}"
    return payload, None


def fetch_portwatch(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    stats_payload, error = _guard_payload(
        client,
        {
            "f": "json",
            "where": "1=1",
            "outStatistics": json.dumps(
                [
                    {
                        "statisticType": "max",
                        "onStatisticField": "date",
                        "outStatisticFieldName": "max_date",
                    }
                ]
            ),
        },
        "PortWatch latest date",
    )
    if error:
        return ConnectorResult(status="error", message=error)
    max_rows = _attrs(stats_payload)
    max_date = str(max_rows[0].get("max_date") or "").strip() if max_rows else ""
    if not max_date:
        return ConnectorResult(status="empty", message="PortWatch returned no daily chokepoint date.")
    daily_payload, error = _guard_payload(
        client,
        {
            "f": "json",
            "where": f"date = '{max_date[:10]}'",
            "outFields": (
                "date,portid,portname,n_total,n_container,n_tanker,n_dry_bulk,"
                "n_general_cargo,n_roro,capacity"
            ),
            "returnGeometry": "false",
            "resultRecordCount": "60",
        },
        "PortWatch daily chokepoints",
    )
    if error:
        return ConnectorResult(status="error", message=error)
    events = normalize_portwatch_daily(daily_payload, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message=(
                f"PortWatch latest chokepoint date {max_date[:10]} has no rows inside "
                f"the {PORTWATCH_LOOKBACK_HOURS} h context window."
            ),
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} PortWatch daily chokepoint count(s) for {max_date[:10]} "
            "(date-only, UTC); context only, never an incident attribution."
        ),
        events=events,
        fetched=len(events),
        data={
            "kind": "maritime_context",
            "source": "portwatch",
            "count": len(events),
            "latest_date": max_date[:10],
            "snapshot": True,
        },
    )
