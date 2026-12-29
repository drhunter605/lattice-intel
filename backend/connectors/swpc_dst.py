"""NOAA SWPC Kyoto Dst connector (Part 7, keyless global context)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

UTC = timezone.utc
SWPC_DST_URL = "https://services.swpc.noaa.gov/products/kyoto-dst.json"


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


def normalize_swpc_dst(payload: Any, now: datetime | None = None) -> dict[str, Any] | None:
    """Return the newest Kp/Dst row at or before now (+5 min clock skew)."""
    now = now or utcnow()
    if not isinstance(payload, list):
        return None
    latest: dict[str, Any] | None = None
    for row in payload:
        if not isinstance(row, dict):
            continue
        observed_at = _parse_time(row.get("time_tag"))
        if observed_at is None or observed_at > now + timedelta(minutes=5):
            continue
        try:
            dst = float(row.get("dst"))
        except (TypeError, ValueError):
            continue
        if latest is None or observed_at > latest["observed_at"]:
            latest = {
                "dst": round(dst, 1),
                "time_tag": row.get("time_tag"),
                "observed_at": observed_at,
            }
    return latest


def fetch_swpc_dst(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    # Uses the existing SWPC provider policy: same free provider, second endpoint.
    response = client.fetch_with_guard("swpc_kp", SWPC_DST_URL, None, 1800)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:160]
        return ConnectorResult(
            status="error",
            message=f"SWPC Dst returned HTTP {response.status_code}: {detail}",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="SWPC Dst returned a non-JSON body.")
    latest = normalize_swpc_dst(payload, now)
    if latest is None:
        return ConnectorResult(status="empty", message="SWPC Dst returned no usable rows.")
    observed_at = latest["observed_at"]
    observation = {
        "observation_id": f"swpc_dst:{observed_at.strftime('%Y%m%dT%H%M')}",
        "module": "rf_ionospheric",
        "domain": "rf",
        "source": "swpc_dst",
        "metric": "dst_global",
        "value": float(latest["dst"]),
        "unit": "nT",
        "lat": None,
        "lon": None,
        "observed_at": to_iso(observed_at),
        "role": "context",
        "synthetic": False,
        "raw": {
            "time_tag": latest.get("time_tag"),
            "station": "Kyoto Dst",
            "title": "NOAA SWPC Kyoto Dst",
            "context_only": True,
        },
    }
    return ConnectorResult(
        status="ok",
        message=f"Dst {latest['dst']:.0f} nT at {to_iso(observed_at)}.",
        fetched=len(payload) if isinstance(payload, list) else 0,
        data={"kind": "dst", "dst": latest["dst"], "observed_at": to_iso(observed_at), "observations": [observation]},
    )
