"""NOAA SWPC planetary K-index connector (keyless, 1-minute JSON).

Space weather is a filter, not a cue. Kp >= 5 can disturb GNSS and radio links,
so a storm suppresses GNSS/RIPE-style outage cues before they are flagged.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import KP_STORM_THRESHOLD
from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from ..ops import SWPC_SCHEMA_VERSION, check_swpc_schema
from .base import ConnectorResult

UTC = timezone.utc
SWPC_URL = "https://services.swpc.noaa.gov/json/planetary_k_index_1m.json"


def _parse_time(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def normalize_swpc_kp(payload: Any, now: datetime | None = None) -> dict[str, Any] | None:
    """Return the newest Kp row at or before now (+5 min clock skew)."""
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
        value: float | None = None
        for key in ("estimated_kp", "kp_index"):
            try:
                if row.get(key) is not None:
                    value = float(row[key])
                    break
            except (TypeError, ValueError):
                continue
        if value is None:
            continue
        if latest is None or observed_at > latest["observed_at"]:
            latest = {
                "kp": round(value, 2),
                "kp_index": row.get("kp_index"),
                "estimated_kp": row.get("estimated_kp"),
                "time_tag": row.get("time_tag"),
                "observed_at": observed_at,
                "station": "planetary",
            }
    return latest


def fetch_swpc_kp(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    response = client.fetch_with_guard("swpc_kp", SWPC_URL, None, 1800)
    if response.status_code >= 400:
        detail = " ".join(response.text.split())[:160]
        return ConnectorResult(
            status="error",
            message=f"SWPC returned HTTP {response.status_code} (fetch status): {detail}",
            data={"http_status": response.status_code, "schema_version": SWPC_SCHEMA_VERSION},
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(
            status="error",
            message="SWPC returned a non-JSON body.",
            data={"http_status": response.status_code, "schema_ok": False, "schema_version": SWPC_SCHEMA_VERSION},
        )
    schema = check_swpc_schema(payload)
    latest = normalize_swpc_kp(payload, now)
    if latest is None:
        return ConnectorResult(
            status="empty",
            message="SWPC returned no usable Kp rows.",
            data={
                "http_status": response.status_code,
                "schema_ok": schema["ok"],
                "schema_version": schema["schema_version"],
                "schema_detail": schema["detail"],
            },
        )
    kp = float(latest["kp"])
    storm = kp >= KP_STORM_THRESHOLD
    state = (
        "storm — GNSS and RIPE-style outage cues would be suppressed"
        if storm
        else "quiet — no geomagnetic suppression"
    )
    observed_at = latest["observed_at"]
    return ConnectorResult(
        status="ok",
        message=f"Kp {kp:.2f} at {to_iso(observed_at)} ({state}; threshold {KP_STORM_THRESHOLD:.0f}).",
        fetched=len(payload) if isinstance(payload, list) else 0,
        data={
            "kind": "kp",
            "kp": kp,
            "observed_at": to_iso(observed_at),
            "station": latest["station"],
            "threshold": KP_STORM_THRESHOLD,
            "storm": storm,
            "http_status": response.status_code,
            "schema_ok": schema["ok"],
            "schema_version": schema["schema_version"],
            "schema_detail": schema["detail"],
        },
    )
