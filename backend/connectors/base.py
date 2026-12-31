"""Shared connector result type."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from ..models import NormalizedEvent


@dataclass
class ConnectorResult:
    status: Literal["ok", "empty", "skipped", "error"]
    message: str = ""
    events: list[NormalizedEvent] = field(default_factory=list)
    fetched: int = 0
    # Structured values for non-event feeds, such as the latest SWPC Kp.
    data: dict[str, Any] = field(default_factory=dict)


def guard_pause_reason(response: Any) -> str:
    """Short label when the local rate guard refused a request on purpose."""
    error = str(getattr(response, "error", "") or "")
    if error == "circuit_open":
        until = getattr(response, "circuit_open_until", None)
        if until:
            return f"paused by local rate guard (circuit open until {until})"
        return "paused by local rate guard"
    if error == "cadence_not_due":
        return "skipped: provider cadence not due yet"
    if error == "token_bucket_exhausted":
        return "skipped: local request budget exhausted"
    return ""


def describe_guard_failure(endpoint_id: str, response: Any) -> tuple[str, bool]:
    """Return (label, stop) for a failed request in a multi-endpoint connector."""
    status = int(getattr(response, "status_code", 0) or 0)
    error = str(getattr(response, "error", "") or "")
    if status == 503 and guard_pause_reason(response):
        return f"{endpoint_id}: {guard_pause_reason(response)}", error == "circuit_open"
    if error == "circuit_open":
        return f"{endpoint_id}: HTTP {status} (local circuit opened)", True
    return f"{endpoint_id}: HTTP {status}", False
