"""Google News RSS connector for Ukraine/Russia war news (keyless)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree

from ..config import PIR
from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult, guard_pause_reason

UTC = timezone.utc
GOOGLE_NEWS_ENDPOINT = "https://news.google.com/rss/search"
GOOGLE_NEWS_URL = "https://news.google.com/"
GOOGLE_NEWS_REGION_ID = "black_sea"
WAR_QUERY = (
    "(Ukraine war OR Russia Ukraine OR Ukraine strike OR Ukraine drone OR Ukraine missile) "
    "when:1d"
)


def _published_at(value: str) -> datetime | None:
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def normalize_google_news_rss(
    xml_text: str,
    now: datetime | None = None,
    limit: int = 40,
) -> list[NormalizedEvent]:
    """Parse Google News RSS items into AOI-scoped war-news events."""
    now = now or utcnow()
    lookback_start = now - timedelta(hours=PIR["lookback_hours"] + 2)
    try:
        root = ElementTree.fromstring(xml_text)
    except ElementTree.ParseError:
        return []
    events: list[NormalizedEvent] = []
    seen_links: set[str] = set()
    for item in root.findall("./channel/item")[:limit]:
        title = " ".join((item.findtext("title") or "").split())
        link = (item.findtext("link") or "").strip()
        raw_date = (item.findtext("pubDate") or "").strip()
        if not title or not link.startswith(("http://", "https://")) or link in seen_links:
            continue
        observed_at = _published_at(raw_date)
        if observed_at is None:
            continue
        if observed_at < lookback_start or observed_at > now + timedelta(minutes=15):
            continue
        seen_links.add(link)
        source_node = item.find("source")
        publisher = " ".join((source_node.text or "").split()) if source_node is not None else ""
        external_id = "gnews:" + hashlib.sha1(link.encode()).hexdigest()[:16]
        events.append(
            NormalizedEvent(
                source="google_news_rss",
                external_id=external_id,
                category="news",
                title=title[:300],
                summary=(
                    f"Google News RSS item from {publisher or 'unknown publisher'} for the "
                    "Ukraine/Russia war query. Aggregated headlines are leads, not independent "
                    "confirmation; multiple items from this feed count once for tiering."
                ),
                lat=None,
                lon=None,
                observed_at=observed_at,
                url=link,
                location_name="Ukraine and Russia war news (region-scoped)",
                location_precision="aoi",
                raw={
                    "region_id": GOOGLE_NEWS_REGION_ID,
                    "publisher": publisher,
                    "published": raw_date,
                    "query": WAR_QUERY,
                    "feed": "Google News RSS",
                },
            )
        )
    events.sort(key=lambda event: event.observed_at, reverse=True)
    return events


def fetch_google_news(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    params = {
        "q": WAR_QUERY,
        "hl": "en-US",
        "gl": "US",
        "ceid": "US:en",
    }
    response = client.fetch_with_guard("google_news_rss", GOOGLE_NEWS_ENDPOINT, params, 1800)
    if response.status_code == 429:
        return ConnectorResult(
            status="error",
            message=(
                "Google News RSS rate-limited this IP (HTTP 429). The job backs off, "
                "but the egress is still throttled. Retry later."
            ),
        )
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(status="error", message=f"Google News RSS {pause}.")
        detail = " ".join(response.text.split())[:180]
        return ConnectorResult(
            status="error",
            message=f"Google News RSS returned HTTP {response.status_code}: {detail}",
        )
    events = normalize_google_news_rss(response.text, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message="Google News RSS returned no usable war-news items inside the lookback.",
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} Ukraine/Russia war-news item(s) from Google News RSS. "
            "One feed counts once for tiering; headlines are not confirmation."
        ),
        events=events,
        fetched=len(events),
        data={
            "kind": "news_rss",
            "source": "google_news_rss",
            "region_id": GOOGLE_NEWS_REGION_ID,
            "feed_items": len(events),
        },
    )
