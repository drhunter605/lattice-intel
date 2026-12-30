"""ReliefWeb humanitarian reports connector (free API, approved appname required).

ReliefWeb API v2 requires a pre-approved appname. Without ``RELIEFWEB_APPNAME``
this connector records a clear skipped gap instead of scraping or using
synthetic content. Reports carry country tags, not site coordinates, so all
reports stay country-level AOI context with no point geometry.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
RELIEFWEB_URL = "https://api.reliefweb.int/v2/reports"
RELIEFWEB_SITE_URL = "https://reliefweb.int/updates"
RELIEFWEB_CACHE_SECONDS = 1800
RELIEFWEB_LOOKBACK_HOURS = 168
RELIEFWEB_LIMIT = 30
RELIEFWEB_PROVIDER = "reliefweb"
RELIEFWEB_FIELDS = (
    "title",
    "url",
    "date.created",
    "date.original",
    "primary_country.name",
    "primary_country.iso3",
    "source.name",
    "disaster.type.name",
)

def _get_field(fields: dict[str, Any], dotted: str) -> Any:
    if dotted in fields:
        return fields[dotted]
    current: Any = fields
    for part in dotted.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _names(value: Any) -> list[str]:
    names: list[str] = []
    for item in _as_list(value):
        if isinstance(item, str):
            text = " ".join(item.split())
            if text:
                names.append(text)
        elif isinstance(item, dict):
            for key in ("name", "type", "primary_type"):
                if key in item:
                    names.extend(_names(item[key]))
    return list(dict.fromkeys(names))


def _country(fields: dict[str, Any]) -> tuple[str, str]:
    for key in ("primary_country", "primary_country.name", "country"):
        value = _get_field(fields, key)
        items = [item for item in _as_list(value) if isinstance(item, (dict, str))]
        if not items:
            continue
        chosen = items[0]
        for item in items:
            if isinstance(item, dict) and item.get("primary"):
                chosen = item
                break
        if isinstance(chosen, str):
            return chosen, ""
        name = str(chosen.get("name") or chosen.get("shortname") or "").strip()
        iso3 = str(chosen.get("iso3") or "").strip().upper()
        if not iso3:
            iso3 = str(_get_field(fields, "primary_country.iso3") or "").strip().upper()
        if name or iso3:
            return name, iso3
    return "", ""


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except ValueError:
        return None


def normalize_reliefweb_reports(
    payload: Any,
    now: datetime | None = None,
    limit: int = RELIEFWEB_LIMIT,
) -> list[NormalizedEvent]:
    """Parse ReliefWeb v2 report items into global news context events."""
    now = now or utcnow()
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return []
    events: list[NormalizedEvent] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        fields = item.get("fields") if isinstance(item.get("fields"), dict) else item
        title = str(fields.get("title") or "").strip()
        if not title:
            continue
        report_id = str(item.get("id") or fields.get("id") or "").strip()
        link = str(fields.get("url") or "").strip()
        if not link:
            link = f"{RELIEFWEB_SITE_URL}/{report_id}" if report_id else RELIEFWEB_SITE_URL
        observed_at = None
        for key in ("date.created", "date.original", "date"):
            value = _get_field(fields, key)
            if isinstance(value, dict):
                value = value.get("created") or value.get("original")
            observed_at = _parse_time(value)
            if observed_at is not None:
                break
        if observed_at is None:
            continue
        if observed_at < now - timedelta(hours=RELIEFWEB_LOOKBACK_HOURS):
            continue
        if observed_at > now + timedelta(minutes=30):
            continue
        country_name, iso3 = _country(fields)
        sources = _names(fields.get("source"))
        disasters = _names(fields.get("disaster"))
        source_names = ", ".join(sources[:3]) if sources else "ReliefWeb"
        location_name = country_name or iso3 or "Multiple / unlisted countries"
        disaster_text = f" · disasters: {', '.join(disasters[:4])}" if disasters else ""
        summary = (
            f"ReliefWeb humanitarian report from {source_names} for "
            f"{country_name or iso3 or 'unlisted country'}{disaster_text}. "
            "Country-level only; no point geometry is available for this report. "
            "Context only; a humanitarian report is not a strike or incident attribution."
        )
        unique = report_id or link
        raw: dict[str, Any] = {
            "context_type": "reliefweb_report",
            "context_lookback_hours": RELIEFWEB_LOOKBACK_HOURS,
            "report_id": report_id,
            "country": country_name,
            "country_iso3": iso3,
            "sources": sources,
            "disasters": disasters,
            "location_level": "country",
            "source_feed": "ReliefWeb API v2",
            "note": "Humanitarian context only; country-level AOI with no point geometry.",
        }
        events.append(
            NormalizedEvent(
                source="reliefweb",
                external_id=f"reliefweb:{unique}",
                category="news",
                title=f"ReliefWeb: {title}"[:300],
                summary=summary[:900],
                observed_at=observed_at,
                url=link if link.startswith("https://") else RELIEFWEB_SITE_URL,
                location_name=location_name[:160],
                location_precision="aoi",
                scope="global",
                raw=raw,
            )
        )
        if len(events) >= limit:
            break
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def fetch_reliefweb(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    appname = os.getenv("RELIEFWEB_APPNAME", "").strip()
    if not appname:
        return ConnectorResult(
            status="skipped",
            message=(
                "ReliefWeb API v2 needs an approved appname. Set RELIEFWEB_APPNAME "
                "to enable humanitarian report context; no scraping or synthetic fill is used."
            ),
        )
    params = {
        "appname": appname,
        "limit": str(RELIEFWEB_LIMIT),
        "sort[]": "date:desc",
        "fields[include][]": list(RELIEFWEB_FIELDS),
    }
    try:
        response = client.fetch_with_guard(
            RELIEFWEB_PROVIDER, RELIEFWEB_URL, params, RELIEFWEB_CACHE_SECONDS
        )
    except Exception as exc:
        return ConnectorResult(
            status="error",
            message=f"ReliefWeb request failed: {type(exc).__name__}: {str(exc)[:180]}",
        )
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="ReliefWeb reports not modified (cache hit).")
    if response.status_code == 403:
        return ConnectorResult(
            status="skipped",
            message=(
                "ReliefWeb refused RELIEFWEB_APPNAME (HTTP 403). Request an approved "
                "appname from ReliefWeb and update the environment variable."
            ),
        )
    if response.status_code >= 400:
        return ConnectorResult(
            status="error", message=f"ReliefWeb returned HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="ReliefWeb returned a non-JSON body.")
    events = normalize_reliefweb_reports(payload, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message="ReliefWeb returned no recent report items inside the 7-day context window.",
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} ReliefWeb humanitarian report(s) stored as country-level news context; "
            "no point geometry is inferred."
        ),
        events=events,
        fetched=len(events),
        data={"kind": "humanitarian_context", "source": "reliefweb", "count": len(events)},
    )
