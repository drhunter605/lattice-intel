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
