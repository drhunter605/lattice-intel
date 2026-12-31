"""GDELT DOC 2.0 article-list connector for open-source narrative signals."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import GDELT_QUERY, PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
GDELT_ENDPOINT = "https://api.gdeltproject.org/api/v2/doc/doc"


def _parse_seendate(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


def normalize_gdelt_articles(
    payload: dict[str, Any],
    now: datetime | None = None,
    limit: int = 40,
) -> list[NormalizedEvent]:
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"] + 2)
    events: list[NormalizedEvent] = []
    seen_urls: set[str] = set()
    for article in (payload.get("articles") or [])[:limit]:
        url = str(article.get("url") or article.get("url_mobile") or "").strip()
        title = str(article.get("title") or "").strip()
        if not url.startswith(("http://", "https://")) or not title or url in seen_urls:
            continue
        observed_at = _parse_seendate(str(article.get("seendate") or ""))
        if observed_at is None:
            continue
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=15):
            continue
        seen_urls.add(url)
        domain = str(article.get("domain") or "unknown domain")
        language = str(article.get("language") or "und")
        country = str(article.get("sourcecountry") or "unknown origin")
        external_id = "gdelt:" + hashlib.sha1(url.encode()).hexdigest()[:16]
        events.append(
            NormalizedEvent(
                source="gdelt_doc",
                external_id=external_id,
                category="news",
                title=title[:300],
                summary=(
                    f"GDELT wire item from {domain} (language: {language}; source country: "
                    f"{country}). One article is not independent confirmation, and multiple "
                    "articles from this feed count once for tiering."
                ),
                lat=None,
                lon=None,
                observed_at=observed_at,
                url=url,
                location_name="AOI-scoped wire signal",
                location_precision="aoi",
                raw={
                    "domain": domain,
                    "language": language,
                    "sourcecountry": country,
                    "seendate": article.get("seendate"),
                    "socialimage": article.get("socialimage"),
                    "query": GDELT_QUERY,
                },
            )
        )
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def fetch_gdelt(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {
        "query": GDELT_QUERY,
        "mode": "artlist",
        "maxrecords": 40,
        "format": "json",
        "timespan": f"{PIR['lookback_hours']}h",
        "sort": "hybridrel",
    }
    # Retry-After, backoff, token bucket and circuit breaker live in the guard.
    response = client.fetch_with_guard("gdelt_doc", GDELT_ENDPOINT, params, 1800)
    if response.status_code == 429:
        return ConnectorResult(
            status="error",
            message=(
                "GDELT rate-limited this IP (HTTP 429). The job backs off, but the shared "
                "egress is still throttled. Retry later or run from another egress."
            ),
        )
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(status="error", message=f"GDELT {pause}.")
        return ConnectorResult(
            status="error",
            message=f"GDELT returned HTTP {response.status_code}: {' '.join(response.text.split())[:180]}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="GDELT returned a non-JSON body.")
    events = normalize_gdelt_articles(payload, now)
    if not events:
        return ConnectorResult(
            status="empty", message="GDELT returned no usable articles inside the lookback."
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} wire item(s). All GDELT items are AOI-scoped and count as one "
            "source for corroboration."
        ),
        events=events,
        fetched=len(events),
    )
