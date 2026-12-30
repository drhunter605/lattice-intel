"""EMSC Seismic Portal event connector (Part 7, keyless, public events only)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
EMSC_ENDPOINT = "https://www.seismicportal.eu/fdsnws/event/1/query"
EMSC_URL = "https://www.seismicportal.eu/"


def _parse_time(value: Any) -> datetime | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)


def normalize_emsc_geojson(
    payload: dict[str, Any],
    now: datetime | None = None,
) -> list[NormalizedEvent]:
    """Normalize EMSC FDSN GeoJSON event summaries. No waveforms or station data."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"] + 2)
    events: list[NormalizedEvent] = []
    for feature in payload.get("features") or []:
        try:
            props = feature["properties"]
            coords = feature["geometry"]["coordinates"]
            lon = float(coords[0])
            lat = float(coords[1])
            observed_at = _parse_time(props.get("time"))
            if observed_at is None:
                continue
            mag = float(props.get("mag"))
            raw_depth = props.get("depth", coords[2] if len(coords) > 2 else None)
            depth = float(raw_depth) if raw_depth is not None else None
            if depth is not None and depth < 0:
                depth = abs(depth)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=15):
            continue
        region = str(props.get("flynn_region") or PIR["aoi_name"])
        mag_type = str(props.get("magtype") or "M")
        event_id = str(props.get("unid") or props.get("source_id") or feature.get("id") or "")
        if not event_id:
            continue
        depth_text = f"{depth:.0f} km depth" if depth is not None else "unknown depth"
        events.append(
            NormalizedEvent(
                source="emsc_quake",
                external_id=f"emsc:{event_id}",
                category="seismic",
                title=f"M {mag:.1f} earthquake — {region}",
                summary=(
                    f"EMSC event summary: magnitude {mag:.1f} {mag_type} at {depth_text} near "
                    f"{region} (catalog {props.get('source_catalog') or 'EMSC'}). Event summary "
                    "only; no waveform data is collected."
                ),
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=(
                    "https://www.seismicportal.eu/eventdetails.html?unid="
                    f"{event_id}"
                    if event_id
                    else EMSC_URL
                ),
                location_name=region,
                location_precision="point",
                raw={
                    "magnitude": mag,
                    "mag_type": mag_type,
                    "depth_km": depth,
                    "region": region,
                    "event_id": event_id,
                    "source_id": props.get("source_id"),
                    "source_catalog": props.get("source_catalog"),
                    "auth": props.get("auth"),
                    "evtype": props.get("evtype"),
                },
            )
        )
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def fetch_emsc(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    bbox = PIR["bbox"]
    start = now - timedelta(hours=PIR["lookback_hours"])
    params = {
        "format": "json",
        "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"),
        "endtime": now.strftime("%Y-%m-%dT%H:%M:%S"),
        "minlatitude": bbox["south"],
        "maxlatitude": bbox["north"],
        "minlongitude": bbox["west"],
        "maxlongitude": bbox["east"],
        "minmagnitude": 2.5,
        "limit": 50,
    }
    response = client.fetch_with_guard("emsc_quake", EMSC_ENDPOINT, params, 1800)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:180]
        return ConnectorResult(
            status="error",
            message=f"EMSC returned HTTP {response.status_code}: {detail}",
        )
    if response.status_code == 204 or not (response.text or "").strip():
        return ConnectorResult(
            status="empty",
            message="EMSC returned no M>=2.5 events inside the AOI lookback (HTTP 204 empty body).",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="EMSC returned a non-JSON body.")
    if not isinstance(payload, dict):
        return ConnectorResult(status="error", message="EMSC returned an unexpected payload.")
    events = normalize_emsc_geojson(payload, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message="EMSC returned no M>=2.5 events inside the AOI lookback.",
        )
    return ConnectorResult(
        status="ok",
        message=f"{len(events)} EMSC event summary(ies) at or above M2.5 in the AOI.",
        events=events,
        fetched=len(events),
    )
