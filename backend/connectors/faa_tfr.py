"""FAA Temporary Flight Restrictions connector (keyless WFS GeoJSON).

Part 9 leading-indicator notices. Active TFRs are parsed for TFR, GPS-testing,
rocket-launch, naval live-fire, security and hazard keywords. The 6-hour TTL
cache keeps outbound traffic small.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

TFR_ENDPOINT = "https://tfr.faa.gov/geoserver/TFR/ows"
TFR_URL = "https://tfr.faa.gov/tfr3/?page=list"
TFR_PARAMS = {
    "service": "WFS",
    "version": "1.1.0",
    "request": "GetFeature",
    "typeName": "TFR:V_TFR_LOC",
    "maxFeatures": 300,
    "outputFormat": "application/json",
    "srsname": "EPSG:4326",
}
TFR_CACHE_SECONDS = 6 * 3600

NOTICE_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("ROCKET_LAUNCH", ("ROCKET", "LAUNCH", "SPACEX", "SPACEPORT", "SPACE OPERATION")),
    ("NAVAL_LIVE_FIRE", ("LIVE FIRE", "FIRING", "NAVAL", "GUNNERY", "MISSILE", "EXERCISE")),
    ("GPS_TESTING", ("GPS", "GLOBAL POSITIONING", "JAMMING", "INTERFERENCE")),
    ("TFR_SECURITY", ("SECURITY", "VIP", "PRESIDENT", "DEFENSE", "NATIONAL SPECIAL")),
    ("TFR_AIRSHOW", ("AIR SHOW", "AIRSHOW", "PARACHUTE", "AEROBATIC")),
    ("TFR_HAZARD", ("FIRE", "HAZARD", "SMOKE", "DUST", "UNMANNED", "UAS", "DRONE")),
)


def classify_notice(text: str) -> tuple[str, list[str]]:
    upper = " ".join(str(text or "").upper().split())
    matched: list[str] = []
    primary = "TFR"
    for notice_type, words in NOTICE_KEYWORDS:
        hits = [word for word in words if word in upper]
        if hits:
            if primary == "TFR":
                primary = notice_type
            matched.extend(hits)
    return primary, sorted(set(matched))


def _geometry_centroid(geometry: Any) -> tuple[float | None, float | None]:
    if not isinstance(geometry, dict):
        return None, None
    coords = geometry.get("coordinates")
    points: list[tuple[float, float]] = []

    def collect(value: Any) -> None:
        if isinstance(value, (list, tuple)) and len(value) >= 2 and all(
            isinstance(v, (int, float)) for v in value[:2]
        ):
            points.append((float(value[0]), float(value[1])))
        elif isinstance(value, (list, tuple)):
            for child in value:
                collect(child)

    collect(coords)
    points = [(lon, lat) for lon, lat in points if abs(lat) <= 90 and abs(lon) <= 180]
    if not points:
        return None, None
    lon = sum(p[0] for p in points) / len(points)
    lat = sum(p[1] for p in points) / len(points)
    return lat, lon


def normalize_tfr_payload(payload: Any, now: datetime | None = None) -> list[dict[str, Any]]:
    """Turn FAA TFR WFS features into Part 9 context observations."""
    now = now or utcnow()
    features = payload.get("features") if isinstance(payload, dict) else None
    if not isinstance(features, list):
        return []
    observations: list[dict[str, Any]] = []
    for feature in features:
        if not isinstance(feature, dict):
            continue
        props = feature.get("properties") if isinstance(feature.get("properties"), dict) else {}
        geometry = feature.get("geometry")
        lat, lon = _geometry_centroid(geometry)
        gid = props.get("GID")
        notam_key = str(props.get("NOTAM_KEY") or "").strip()
        title = str(props.get("TITLE") or "Active TFR").strip()
        legal = str(props.get("LEGAL") or "").strip()
        state = str(props.get("STATE") or "").strip()
        state_loc = str(props.get("CNS_LOCATION_ID") or "").strip()
        notice_type, keywords = classify_notice(f"{title} {legal}")
        if notam_key and gid is not None:
            key = f"{notam_key}:{gid}"
        else:
            key = notam_key or (str(gid) if gid is not None else title)
        observation_id = f"part9:faa_tfr:{key}"
        location_name = f"{state} / {state_loc}".strip(" /") or "CONUS TFR"
        observations.append(
            {
                "observation_id": observation_id,
                "kind": "notice",
                "source": "faa_tfr",
                "domain": "notice",
                "metric": "notice_active",
                "value": 1.0,
                "unit": "active",
                "lat": lat,
                "lon": lon,
                "location_id": state_loc or "FAA_TFR",
                "location_name": location_name,
                "observed_at": to_iso(now),
                "title": f"Active TFR — {title}",
                "summary": (
                    f"FAA Temporary Flight Restriction ({notice_type}; legal basis {legal or 'unknown'}) "
                    f"in {location_name}. Notam key {notam_key or 'unknown'}. "
                    "A notice is a scheduled/warned leading indicator, not confirmation of an event."
                ),
                "raw": {
                    "notice_type": notice_type,
                    "keywords": keywords,
                    "title": title,
                    "legal": legal,
                    "state": state,
                    "cns_location_id": state_loc,
                    "notam_key": notam_key,
                    "gid": gid,
                    "geometry_type": geometry.get("type") if isinstance(geometry, dict) else None,
                    "scheduled_warned": True,
                    "source_url": TFR_URL,
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_faa_tfr(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard("faa_tfr", TFR_ENDPOINT, TFR_PARAMS, TFR_CACHE_SECONDS)
    except httpx.HTTPError as exc:
        return ConnectorResult(status="error", message=f"FAA TFR request failed: {type(exc).__name__}: {exc}")
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:160]
        return ConnectorResult(
            status="error",
            message=f"FAA TFR returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="FAA TFR returned a non-JSON body.")
    observations = normalize_tfr_payload(payload, now)
    if not observations:
        return ConnectorResult(status="empty", message="FAA TFR WFS returned no active TFRs.")
    types: dict[str, int] = {}
    for row in observations:
        key = str(row["raw"].get("notice_type") or "TFR")
        types[key] = types.get(key, 0) + 1
    summary = ", ".join(f"{key}={value}" for key, value in sorted(types.items()))
    return ConnectorResult(
        status="ok",
        message=f"{len(observations)} active FAA TFR notice(s): {summary}.",
        fetched=len(observations),
        data={"kind": "context", "observations": observations},
    )
