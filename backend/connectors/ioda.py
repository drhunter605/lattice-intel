"""Georgia Tech IODA v2 outage-events connector (keyless)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from ..config import PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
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
    if not events:
        suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
        return ConnectorResult(
            status="empty",
            message=(
                "IODA reported no country-level outage event starting inside the AOI "
                f"lookback.{suffix}"
            ),
        )
    suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} AOI-scoped outage signal(s) from IODA.{suffix}"
        ),
        events=events,
        fetched=len(events),
    )
