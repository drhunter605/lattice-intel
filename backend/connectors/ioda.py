"""Georgia Tech IODA v2 outage-events connector (keyless)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..config import PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

UTC = timezone.utc
IODA_ENDPOINT = "https://api.ioda.inetintel.cc.gatech.edu/v2/outages/events"
IODA_URL = "https://ioda.inetintel.cc.gatech.edu/"
# Countries that touch the PIR AOI. Country-scoped signals have no point geometry.
AOI_COUNTRIES = {
    "IRN": "Iran",
    "ARE": "United Arab Emirates",
    "OMN": "Oman",
}


def normalize_ioda_payload(
    payloads: dict[str, dict[str, Any]],
    now: datetime | None = None,
) -> list[NormalizedEvent]:
    """Normalize IODA events for one or more country entity codes."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"])
    events: list[NormalizedEvent] = []
    seen: set[str] = set()
    for country_code, payload in payloads.items():
        country_name = AOI_COUNTRIES.get(country_code, country_code)
        for item in payload.get("data") or []:
            try:
                location = str(item["location"])
                start_ts = int(item["start"])
                datasource = str(item.get("datasource") or "unknown")
                observed_at = datetime.fromtimestamp(start_ts, tz=UTC)
                duration = int(item.get("duration") or 0)
                score = float(item.get("score") or 0)
            except (KeyError, TypeError, ValueError):
                continue
            # Keep the country-level event once; the API also returns geoasn children.
            if not location.startswith("country/"):
                continue
            if observed_at < lookback_start or observed_at > now + timedelta(minutes=5):
                continue
            method = str(item.get("method") or "median")
            external_id = f"ioda:{location}:{datasource}:{start_ts}:{method}"
            if external_id in seen:
                continue
            seen.add(external_id)
            location_name = str(item.get("location_name") or country_name)
            duration_min = duration / 60 if duration else 0
            events.append(
                NormalizedEvent(
                    source="ioda",
                    external_id=external_id,
                    category="outage",
                    title=f"IODA outage signal — {location_name}",
                    summary=(
                        f"IODA {datasource} anomaly over {location_name}: score {score:.0f}, "
                        f"reported duration {duration_min:.0f} min, method {method}. "
                        "An outage proxy signal, not a confirmed cause; country scope has no "
                        "point geometry."
                    ),
                    lat=None,
                    lon=None,
                    observed_at=observed_at,
                    url=IODA_URL,
                    location_name=location_name,
                    location_precision="aoi",
                    raw={
                        "country_code": country_code,
                        "location": location,
                        "location_name": location_name,
                        "datasource": datasource,
                        "status": item.get("status"),
                        "score": score,
                        "duration_seconds": duration,
                        "method": method,
                        "start": start_ts,
                    },
                )
            )
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def build_ioda_context_observations(
    events: list[NormalizedEvent],
    codes: list[str],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build Part 9 availability-index readings from IODA events."""
    now = now or utcnow()
    bbox = PIR["bbox"]
    lat = (float(bbox["south"]) + float(bbox["north"])) / 2.0
    lon = (float(bbox["west"]) + float(bbox["east"])) / 2.0
    observations: list[dict[str, Any]] = []
    for code in codes:
        country_name = AOI_COUNTRIES.get(code, code)
        country_events = [
            event for event in events
            if str((event.raw or {}).get("country_code") or "") == code
        ]
        scores = [float((event.raw or {}).get("score") or 0.0) for event in country_events]
        max_score = max(scores) if scores else 0.0
        # Event count is a proxy: no reported event = full availability index (1.0).
        value = 0.25 if country_events else 1.0
        observations.append(
            {
                "observation_id": f"part9:ioda:{code}:{now.strftime('%Y%m%dT%H')}",
                "kind": "outage",
                "source": "ioda",
                "domain": "outage",
                "metric": "ioda_availability_index",
                "value": value,
                "unit": "index 0-1",
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "location_id": code,
                "location_name": country_name,
                "observed_at": to_iso(now),
                "title": f"IODA availability proxy — {country_name}",
                "summary": (
                    f"IODA country-level outage summary for {country_name}: "
                    + (
                        f"{len(country_events)} reported event(s), max score {max_score:.0f}. "
                        if country_events
                        else "no reported outage event in the AOI lookback. "
                    )
                    + "Country scope has no point geometry; the AOI center is a labelled proxy point."
                ),
                "raw": {
                    "country_code": code,
                    "location_name": country_name,
                    "event_count": len(country_events),
                    "max_score": max_score,
                    "event_ids": [event.external_id for event in country_events[:10]],
                    "country_scope": True,
                    "proxy_point": "AOI center",
                    "note": "Country-level outage proxy; not a point fix.",
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_ioda(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    since = now - timedelta(hours=PIR["lookback_hours"])
    payloads: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for code in AOI_COUNTRIES:
        params = {
            "from": int(since.timestamp()),
            "until": int(now.timestamp()),
            "entityType": "country",
            "entityCode": code,
            "limit": 20,
        }
        try:
            response = client.fetch_with_guard("ioda", IODA_ENDPOINT, params, 1800)
            response.raise_for_status()
            payloads[code] = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            errors.append(f"{code}: {exc}")
    if errors and not payloads:
        return ConnectorResult(status="error", message="IODA request failed: " + "; ".join(errors))
    events = normalize_ioda_payload(payloads, now)
    context_rows = build_ioda_context_observations(events, list(payloads), now)
    data = {"kind": "context", "observations": context_rows}
    if not events:
        suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
        return ConnectorResult(
            status="empty",
            message=(
                "IODA reported no country-level outage event starting inside the AOI "
                f"lookback.{suffix}"
            ),
            fetched=len(context_rows),
            data=data,
        )
    suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} AOI-scoped outage signal(s) from IODA.{suffix}"
        ),
        events=events,
        fetched=len(events),
        data=data,
    )
