"""Pydantic models for the single normalized event schema."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class NormalizedEvent(BaseModel):
    """One record shape for every source.

    Required contract fields from the build spec: source, observed_at,
    freshness_seconds, confidence_tier, url. Geometry is optional because
    wire and outage feeds are AOI-scoped, not point sensors.
    """

    source: str
    external_id: str
    category: Literal["thermal", "seismic", "news", "outage", "maritime", "air", "other"]
    title: str
    summary: str = ""
    lat: float | None = None
    lon: float | None = None
    observed_at: datetime
    freshness_seconds: int = 0
    confidence_tier: Literal["unconfirmed", "multi-source"] = "unconfirmed"
    url: str = ""
    location_name: str = ""
    location_precision: Literal["point", "aoi", "unknown"] = "unknown"
    raw: dict[str, Any] = Field(default_factory=dict)

    @field_validator("observed_at")
    @classmethod
    def _observed_utc(cls, value: datetime) -> datetime:
        return _as_utc(value)

    @field_validator("title")
    @classmethod
    def _title_present(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        return cleaned[:300] if cleaned else "Untitled signal"

    @field_validator("lat")
    @classmethod
    def _lat_range(cls, value: float | None) -> float | None:
        if value is not None and not -90 <= value <= 90:
            raise ValueError("latitude out of range")
        return value

    @field_validator("lon")
    @classmethod
    def _lon_range(cls, value: float | None) -> float | None:
        if value is not None and not -180 <= value <= 180:
            raise ValueError("longitude out of range")
        return value

    def with_freshness(self, now: datetime) -> "NormalizedEvent":
        age = max(0, int((_as_utc(now) - _as_utc(self.observed_at)).total_seconds()))
        return self.model_copy(update={"freshness_seconds": age})
