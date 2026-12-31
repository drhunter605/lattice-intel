"""NGA Maritime Safety Information broadcast-warning connector.

Part 9 leading-indicator notices. The public NGA endpoint was unavailable
(HTTP 503) during the build; the connector reports that error and retries at
the guarded cadence. Any warnings returned are parsed for naval live-fire,
GPS, missile/launch and maritime hazard keywords.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult, guard_pause_reason
from .faa_tfr import classify_notice

NGA_MSI_ENDPOINT = "https://msi.nga.mil/api/publications/broadcast-warn"
NGA_MSI_URL = "https://msi.nga.mil/"
NGA_CACHE_SECONDS = 6 * 3600


def _items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "warnings", "broadcastWarnings", "results", "items"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if payload.get("id") or payload.get("reference") or payload.get("title"):
            return [payload]
    return []


def _first(item: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = item.get(key)
        if value not in (None, ""):
            return value
    return None


def _number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if abs(result) != 0 else None


def normalize_nga_msi_payload(payload: Any, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    observations: list[dict[str, Any]] = []
    for index, item in enumerate(_items(payload)):
        status = str(_first(item, "status", "Status", "messageStatus") or "").lower()
        if "cancel" in status or "closed" in status:
            continue
        title = str(_first(item, "title", "Title", "subject", "warning", "name") or "NGA MSI warning")
        body = str(
            _first(item, "text", "summary", "description", "message", "body", "warningType") or ""
        )
        text = f"{title} {body}"
        notice_type, keywords = classify_notice(text)
        if notice_type == "TFR":
            naval_words = ("WARNING", "HAZARD", "MINE", "SUBMARINE", "VESSEL", "MARITIME", "NAV")
            if any(word in text.upper() for word in naval_words):
                notice_type = "MSI_MARITIME_WARNING"
        lat = _number(_first(item, "lat", "latitude", "Latitude"))
        lon = _number(_first(item, "lon", "lng", "longitude", "Longitude"))
        reference = str(
            _first(item, "id", "reference", "referenceNumber", "msgId", "warningId")
            or f"row-{index}"
        )
        area = str(_first(item, "area", "areaName", "navArea", "region", "locality") or "NGA MSI")
        observed_at = now
        issue = _first(item, "issueDate", "issued", "validFrom", "date")
        if isinstance(issue, str) and issue.strip():
            try:
                parsed = datetime.fromisoformat(issue.replace("Z", "+00:00"))
                observed_at = parsed if parsed.tzinfo else parsed.replace(tzinfo=now.tzinfo)
            except ValueError:
                observed_at = now
        observations.append(
            {
                "observation_id": f"part9:nga_msi:{reference}",
                "kind": "notice",
                "source": "nga_msi",
                "domain": "notice",
                "metric": "notice_active",
                "value": 1.0,
                "unit": "active",
                "lat": lat,
                "lon": lon,
                "location_id": area[:60] or "NGA_MSI",
                "location_name": area,
                "observed_at": to_iso(observed_at),
                "title": f"Active MSI warning — {title}",
                "summary": (
                    f"NGA Maritime Safety Information notice ({notice_type}) for {area}. "
                    "A notice is a scheduled/warned leading indicator, not confirmation of an event."
                ),
                "raw": {
                    "notice_type": notice_type,
                    "keywords": keywords,
                    "title": title,
                    "reference": reference,
                    "area": area,
                    "status": status,
                    "scheduled_warned": True,
                    "source_url": NGA_MSI_URL,
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_nga_msi(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard(
            "nga_msi", NGA_MSI_ENDPOINT, {"output": "json"}, NGA_CACHE_SECONDS
        )
    except httpx.HTTPError as exc:
        return ConnectorResult(
            status="error",
            message=f"NGA MSI request failed: {type(exc).__name__}: {exc}",
        )
    if response.status_code >= 400:
        pause = guard_pause_reason(response) if response.status_code == 503 else ""
        if pause:
            return ConnectorResult(status="error", message=f"NGA MSI {pause}.")
        detail = " ".join(response.text.split())[:120]
        return ConnectorResult(
            status="error",
            message=f"NGA MSI returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="NGA MSI returned a non-JSON body.")
    observations = normalize_nga_msi_payload(payload, now)
    if not observations:
        return ConnectorResult(status="empty", message="NGA MSI returned no active broadcast warnings.")
    types: dict[str, int] = {}
    for row in observations:
        key = str(row["raw"].get("notice_type") or "MSI")
        types[key] = types.get(key, 0) + 1
    summary = ", ".join(f"{key}={value}" for key, value in sorted(types.items()))
    return ConnectorResult(
        status="ok",
        message=f"{len(observations)} active NGA MSI warning(s): {summary}.",
        fetched=len(observations),
        data={"kind": "context", "observations": observations},
    )
