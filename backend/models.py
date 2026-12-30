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
    scope: Literal["local", "global"] = "local"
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


# ---------------------------------------------------------------------------
# Part 2: FollowTheMoney-compatible tradecraft records
# ---------------------------------------------------------------------------
EntityType = Literal["Person", "Company", "Vessel", "Satellite", "Facility", "Wallet", "Domain"]
LinkRelation = Literal["OWNS", "OPERATES", "TRANSFERRED_TO", "SANCTIONED_BY", "CONJUNCTION_WITH", "RESOLVES_TO"]
AdmiraltySource = Literal["A", "B", "C", "D", "E", "F"]
AdmiraltyCred = Literal[1, 2, 3, 4, 5, 6]
AchState = Literal["consistent", "inconsistent", "n/a"]


class EntityRecord(BaseModel):
    entity_id: str
    entity_type: EntityType
    name: str
    identifiers: dict[str, str] = Field(default_factory=dict)
    source_list: list[str] = Field(default_factory=list)
    observed_at: datetime
    lat: float | None = None
    lon: float | None = None
    summary: str = ""
    url: str = ""

    @field_validator("observed_at")
    @classmethod
    def _entity_observed_utc(cls, value: datetime) -> datetime:
        return _as_utc(value)

    @field_validator("lat")
    @classmethod
    def _entity_lat_range(cls, value: float | None) -> float | None:
        if value is not None and not -90 <= value <= 90:
            raise ValueError("latitude out of range")
        return value

    @field_validator("lon")
    @classmethod
    def _entity_lon_range(cls, value: float | None) -> float | None:
        if value is not None and not -180 <= value <= 180:
            raise ValueError("longitude out of range")
        return value


class LinkRecord(BaseModel):
    src_id: str
    dst_id: str
    relation: LinkRelation
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    url: str = ""

    @field_validator("valid_from", "valid_to")
    @classmethod
    def _link_times_utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value) if value is not None else None


class ClaimRecord(BaseModel):
    claim_id: str
    entity_id: str
    statement: str
    admiralty_source: AdmiraltySource
    admiralty_cred: AdmiraltyCred
    independent_group_id: str
    snapshot_hash: str = ""
    ach_scores: dict[str, AchState] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)
    observed_at: datetime
    source_label: str = ""
    url: str = ""
    # Part 3 provenance standard (ICS 206-01 style)
    src_descriptor: str = ""
    summary_statement: str = ""
    permanent_url_or_store: str = ""
    retained_until: datetime | None = None
    archive_hash: str = ""
    bias_note: str = ""
    ai_model_limits: dict[str, Any] = Field(default_factory=dict)

    @field_validator("observed_at", "retained_until")
    @classmethod
    def _claim_observed_utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value) if value is not None else None


class SnapshotRecord(BaseModel):
    snapshot_hash: str
    url: str
    captured_at: datetime
    http_status: int | None = None
    content_type: str = "application/octet-stream"
    content: bytes
    title: str = ""
    official_status: str = "Unassessed"
    forgeability: str = "Not assessed"

    @field_validator("captured_at")
    @classmethod
    def _snapshot_captured_utc(cls, value: datetime) -> datetime:
        return _as_utc(value)


# ---------------------------------------------------------------------------
# Part 3: vertical records and analyst loop
# ---------------------------------------------------------------------------


class VerticalItemRecord(BaseModel):
    source: str
    external_id: str
    item_type: str
    title: str
    summary: str = ""
    published_at: datetime | None = None
    observed_at: datetime
    url: str = ""
    body: dict[str, Any] = Field(default_factory=dict)
    schema_version: str = "v1"

    @field_validator("observed_at", "published_at")
    @classmethod
    def _vertical_times_utc(cls, value: datetime | None) -> datetime | None:
        return _as_utc(value) if value is not None else None

    @field_validator("title")
    @classmethod
    def _vertical_title(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        return cleaned[:300] if cleaned else "Untitled vertical record"
