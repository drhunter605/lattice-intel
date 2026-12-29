"""Pluggable adapter interfaces for hard gaps, paid feeds, and platform stubs.

No adapter in this module invents telemetry. Every stub returns `available=False`
and an empty `records` list. A missing or paid source stays missing until an
operator supplies credentials, a licence, and a real implementation.
"""

from __future__ import annotations

import csv
import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .part3_config import (
    ARCHIVEBOX_API_KEY,
    ARCHIVEBOX_URL,
    ENABLE_SOCIAL_STUBS,
    HARD_GAP_ADAPTERS,
    PART3_SOURCES,
    PRIVATE_LAYER_DIR,
)

SOURCE_BY_ID = {source["id"]: source for source in PART3_SOURCES}


@dataclass
class AdapterResult:
    adapter_id: str
    status: str
    available: bool = False
    records: list[dict[str, Any]] = field(default_factory=list)
    message: str = ""
    fields: list[str] = field(default_factory=list)
    schema_hooks: dict[str, Any] = field(default_factory=dict)
    isolation: str = ""


class AdapterInterface(ABC):
    """Contract for any Part 3 external or non-free source adapter."""

    adapter_id: str = ""
    name: str = ""
    kind: str = "hard_gap"
    availability: str = "unavailable"
    reason: str = ""
    open_proxies: list[str] = []
    proxy_notes: dict[str, str] = {}
    schema_fields: list[str] = []
    schema_hooks: dict[str, Any] = {}
    isolation: str = ""
    required_env: list[str] = []
    source_ids: list[str] = []

    @property
    def proxy_rows(self) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for proxy_id in self.open_proxies:
            source = SOURCE_BY_ID.get(proxy_id, {})
            rows.append(
                {
                    "id": proxy_id,
                    "name": source.get("name", proxy_id.replace("_", " ")),
                    "status": source.get("status", "reference"),
                    "note": self.proxy_notes.get(proxy_id, source.get("note", "")),
                    "access": source.get("access", ""),
                    "license": source.get("license", ""),
                }
            )
        return rows

    def describe(self) -> dict[str, Any]:
        return {
            "adapter_id": self.adapter_id,
            "name": self.name,
            "kind": self.kind,
            "availability": self.availability,
            "reason": self.reason,
            "open_proxies": self.proxy_rows,
            "schema_fields": list(self.schema_fields),
            "schema_hooks": self.schema_hooks,
            "isolation": self.isolation,
            "required_env": list(self.required_env),
            "source_ids": list(self.source_ids),
            "configured": self.is_configured(),
        }

    def is_configured(self) -> bool:
        return False

    @abstractmethod
    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        """Return data or an explicit unavailable result. Never fabricate records."""

    def normalize(self, raw: Any) -> list[dict[str, Any]]:
        """Stub normalizer. Real adapters override this with source-specific logic."""
        return []

    def health(self) -> dict[str, Any]:
        result = self.fetch()
        return {
            "adapter_id": self.adapter_id,
            "status": result.status,
            "available": result.available,
            "message": result.message,
        }


class StubAdapter(AdapterInterface):
    """Default adapter that is unavailable and returns no records."""

    def __init__(self, descriptor: dict[str, object], *, kind: str = "hard_gap") -> None:
        self.adapter_id = str(descriptor.get("adapter_id", ""))
        self.name = str(descriptor.get("name", self.adapter_id))
        self.kind = str(descriptor.get("kind", kind))
        self.availability = str(descriptor.get("availability", "unavailable"))
        self.reason = str(descriptor.get("reason", "Adapter is not implemented."))
        self.open_proxies = [str(item) for item in descriptor.get("open_proxies", [])]  # type: ignore[union-attr]
        self.proxy_notes = dict(descriptor.get("proxy_notes") or {})  # type: ignore[arg-type]
        self.schema_fields = [str(item) for item in descriptor.get("schema_fields", [])]  # type: ignore[union-attr]
        self.schema_hooks = dict(descriptor.get("schema_hooks") or {})  # type: ignore[arg-type]
        self.isolation = str(descriptor.get("isolation", ""))
        self.required_env = [str(item) for item in descriptor.get("required_env", [])]  # type: ignore[union-attr]
        self.source_ids = [str(item) for item in descriptor.get("source_ids", [])]  # type: ignore[union-attr]
        self._message = str(descriptor.get("message", ""))

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        return AdapterResult(
            adapter_id=self.adapter_id,
            status="stub",
            available=False,
            records=[],
            message=self._message or f"{self.name}: stub only. {self.reason}",
            fields=list(self.schema_fields),
            schema_hooks=self.schema_hooks,
            isolation=self.isolation,
        )


class PaidCaiAdapter(StubAdapter):
    """Paid CAI has empty schema hooks only. It never substitutes open telemetry."""

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        result = super().fetch(request)
        result.message = (
            "Paid CAI hooks are empty. No ad-tech, stealer, credit, or bill-of-lading "
            "records are collected, purchased, or simulated. No substitute telemetry is invented."
        )
        return result


class PrivateLayerAdapter(StubAdapter):
    """User-supplied CSV/GeoJSON layer, isolated from every public feed."""

    def describe(self) -> dict[str, Any]:
        data = super().describe()
        base = Path(PRIVATE_LAYER_DIR)
        data["private_dir"] = str(base)
        data["files"] = sorted(
            p.name for p in base.glob("*") if p.suffix.lower() in {".csv", ".geojson", ".json"}
        ) if base.exists() and base.is_dir() else []
        data["classified_specs"] = "refused"
        return data

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        result = super().fetch(request)
        result.message = (
            "Private layer is isolated. Load a local CSV/GeoJSON file with "
            "load_private_layer(); it never enters public events, feeds, or alerts."
        )
        return result


class ArchiveBoxAdapter(StubAdapter):
    """Optional ArchiveBox capture slot. No capture is sent unless configured."""

    def is_configured(self) -> bool:
        return bool(ARCHIVEBOX_URL and ARCHIVEBOX_API_KEY)

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        configured = self.is_configured()
        message = (
            "ArchiveBox is configured but the capture adapter is disabled in v0.3. "
            "Export must strip cookies and tokens before use."
            if configured
            else "ArchiveBox is not configured. Set ARCHIVEBOX_URL and ARCHIVEBOX_API_KEY later."
        )
        return AdapterResult(
            adapter_id=self.adapter_id,
            status="stub",
            available=False,
            records=[],
            message=message,
            fields=["url", "snapshot_hash", "archive_hash", "capture_modes", "warc_path", "tlsnotary_proof"],
        )


def _platform_stub(source_id: str, name: str, terms_note: str, env: list[str]) -> StubAdapter:
    return StubAdapter(
        {
            "adapter_id": source_id,
            "name": name,
            "kind": "platform_stub",
            "availability": "TOS-dependent / optional",
            "reason": "Optional TOS-compliant connector stub. Disabled by default.",
            "required_env": env,
            "source_ids": [source_id],
            "message": (
                f"{name}: optional connector stub. {terms_note} "
                f"Enable flag: LATTICE_ENABLE_SOCIAL_STUBS=1 (currently {'on' if ENABLE_SOCIAL_STUBS else 'off'}). "
                "No request is made."
            ),
        },
        kind="platform_stub",
    )


def _build_adapters() -> list[AdapterInterface]:
    adapters: list[AdapterInterface] = []
    classes = {
        "paid_cai": PaidCaiAdapter,
        "friendly_tracks_classified_specs": PrivateLayerAdapter,
    }
    source_ids_by_adapter = {
        "clandestine_humint": ["courtlistener", "courtlistener_mcp"],
        "restricted_sigint_elint_fisint": ["fcc_uls", "satnogs_db", "gpsjam_h3_method"],
        "persistent_submeter_imagery_fmv": ["umbra_open", "wyvern_open", "licensed_webcam_commercial"],
        "physical_techint": ["uspto_odp", "cisa_kev", "nvd_cve"],
        "paid_cai": ["paid_cai_hooks"],
        "friendly_tracks_classified_specs": ["private_layer"],
    }
    for descriptor in HARD_GAP_ADAPTERS:
        entry = dict(descriptor)
        entry["kind"] = "hard_gap"
        entry["source_ids"] = source_ids_by_adapter.get(str(entry["adapter_id"]), [])
        cls = classes.get(str(entry["adapter_id"]), StubAdapter)
        adapters.append(cls(entry))

    adapters.extend(
        [
            _platform_stub(
                "bluesky_atproto",
                "Bluesky AT Protocol",
                "Public reads may be keyless; write quotas are 5,000 points/hr and 35,000/day.",
                [],
            ),
            _platform_stub(
                "telegram",
                "Telegram",
                "Verify current tier and access before enabling.",
                ["TELEGRAM_API_ID", "TELEGRAM_API_HASH"],
            ),
            _platform_stub(
                "mastodon",
                "Mastodon",
                "Check instance rules; public APIs differ by instance.",
                ["MASTODON_INSTANCE", "MASTODON_ACCESS_TOKEN"],
            ),
            _platform_stub(
                "discord",
                "Discord",
                "Bot token and permitted server access are required.",
                ["DISCORD_BOT_TOKEN"],
            ),
            _platform_stub(
                "tiktok",
                "TikTok",
                "Research API eligibility is required.",
                ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET"],
            ),
            _platform_stub(
                "x_platform",
                "X",
                "Paid API tier or approved research access is required.",
                ["X_BEARER_TOKEN"],
            ),
            ArchiveBoxAdapter(
                {
                    "adapter_id": "archivebox",
                    "name": "ArchiveBox capture",
                    "availability": "self-hosted / optional",
                    "reason": "External capture server. REST/webhook and WARC storage are not part of this app.",
                    "required_env": ["ARCHIVEBOX_URL", "ARCHIVEBOX_API_KEY"],
                    "source_ids": ["archivebox"],
                },
                kind="capture_stub",
            ),
        ]
    )
    return adapters


ADAPTERS: list[AdapterInterface] = _build_adapters()
ADAPTER_BY_ID = {adapter.adapter_id: adapter for adapter in ADAPTERS}


def hard_gap_payload() -> list[dict[str, Any]]:
    """Describe each hard-gap adapter plus one explicit stub fetch result."""
    output = []
    for adapter in ADAPTERS:
        if adapter.kind != "hard_gap":
            continue
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def connector_stub_payload() -> list[dict[str, Any]]:
    output = []
    for adapter in ADAPTERS:
        if adapter.kind == "hard_gap":
            continue
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def fetch_adapter(adapter_id: str, request: dict[str, Any] | None = None) -> AdapterResult | None:
    adapter = ADAPTER_BY_ID.get(adapter_id)
    if adapter is None:
        return None
    return adapter.fetch(request)


# ---------------------------------------------------------------------------
# Isolated private layer loader (friendly tracks, user-supplied only)
# ---------------------------------------------------------------------------

def load_private_layer(path: str | Path, *, base_dir: str | Path | None = None) -> dict[str, Any]:
    """Load a user CSV or GeoJSON layer from the isolated private directory.

    The loader refuses paths outside the private directory, refuses obvious
    classified-specification markers, and never writes to public event tables.
    """
    base = Path(base_dir if base_dir is not None else PRIVATE_LAYER_DIR).resolve()
    target = Path(path)
    if not target.is_absolute():
        target = base / target
    target = target.resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise ValueError("Private layer must stay inside the isolated private directory.") from exc
    if not target.exists() or not target.is_file():
        raise ValueError("Private layer file not found.")
    suffix = target.suffix.lower()
    if suffix not in {".csv", ".geojson", ".json"}:
        raise ValueError("Private layer must be CSV or GeoJSON.")
    raw = target.read_bytes()
    if len(raw) > 5 * 1024 * 1024:
        raise ValueError("Private layer exceeds the 5 MB prototype cap.")
    text = raw.decode("utf-8-sig")
    samples = [text[:20000].lower()]
    for marker in ("classified weapons specification", "classified weapon spec", "ts//sci", "top secret//"):
        if marker in samples[0]:
            raise ValueError("Classified weapon specifications are refused in private layers.")

    if suffix == ".csv":
        rows = list(csv.DictReader(text.splitlines()))
        if not rows:
            raise ValueError("Private CSV layer has no rows.")
        fields = list(rows[0].keys())
        features = len(rows)
        geometry_field = next((f for f in fields if f.lower() in {"lat", "latitude"}), None)
        if geometry_field is None:
            raise ValueError("Private CSV layer needs a lat/latitude column.")
        preview = [
            {key: row.get(key, "") for key in fields[:8] if key.lower() not in {"token", "cookie", "api_key"}}
            for row in rows[:3]
        ]
    else:
        parsed = json.loads(text)
        if parsed.get("type") != "FeatureCollection" or not isinstance(parsed.get("features"), list):
            raise ValueError("Private GeoJSON layer must be a FeatureCollection.")
        features = len(parsed["features"])
        fields = sorted({key for feature in parsed["features"][:20] for key in (feature.get("properties") or {})})
        preview = [{"type": feature.get("geometry", {}).get("type", "Unknown")} for feature in parsed["features"][:3]]

    return {
        "layer_id": target.stem,
        "file_name": target.name,
        "format": "csv" if suffix == ".csv" else "geojson",
        "features": features,
        "fields": fields,
        "preview": preview,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "isolated": True,
        "source_label": "User-supplied private layer",
        "public_feed_mix": False,
    }
