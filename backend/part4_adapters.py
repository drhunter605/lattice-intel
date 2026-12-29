"""Part 4 adapter stubs: OSS platforms, free-source slots, and scope boundary.

No class in this module makes a network request. Every fetch returns
`available=False` and an empty `records` list. OSS platforms carry their reuse
rule and schema mapping so a later connector can integrate without rebuilding.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import Any

from .adapters import AdapterInterface, AdapterResult, StubAdapter
from .part4_config import OSS_PLATFORMS, PART4_SOURCES, SCOPE_BOUNDARY


def _env_list(raw: object) -> list[str]:
    if isinstance(raw, list):
        return [str(item).strip() for item in raw if str(item).strip()]
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


class Part4PlatformAdapter(StubAdapter):
    """OSS platform slot. Reuses the native platform; never mimics its graph."""

    def __init__(self, descriptor: dict[str, object]) -> None:
        platform_id = str(descriptor["platform_id"])
        super().__init__(
            {
                "adapter_id": platform_id,
                "name": descriptor["name"],
                "kind": "oss_platform",
                "availability": descriptor.get("availability", "free / self-hosted"),
                "reason": "OSS platform stub. Native integration is described but no connection is enabled in v0.4.",
                "schema_fields": descriptor.get("schema_fields", []),
                "required_env": descriptor.get("required_env", []),
                "source_ids": descriptor.get("source_ids", []),
                "message": (
                    f"{descriptor['name']}: OSS platform stub. "
                    f"{descriptor.get('reuse_rule', '')} "
                    "No platform connection is made and no record is returned."
                ),
            },
            kind="oss_platform",
        )
        self.platform_id = platform_id
        self.version = str(descriptor.get("version", ""))
        self.license = str(descriptor.get("license", ""))
        self.native_integration = str(descriptor.get("native_integration", ""))
        self.reuse_rule = str(descriptor.get("reuse_rule", ""))
        self.schema_mapping = list(descriptor.get("schema_mapping") or [])
        self.spine_targets = list(descriptor.get("spine_targets") or [])
        self.note = str(descriptor.get("note", ""))

    def is_configured(self) -> bool:
        env_names = self.required_env
        return bool(env_names) and all(os.getenv(name) for name in env_names)

    def describe(self) -> dict[str, Any]:
        data = super().describe()
        data.update(
            {
                "platform_id": self.platform_id,
                "version": self.version,
                "license": self.license,
                "native_integration": self.native_integration,
                "reuse_rule": self.reuse_rule,
                "schema_mapping": self.schema_mapping,
                "spine_targets": self.spine_targets,
                "note": self.note,
                "reuse_before_rebuild": True,
            }
        )
        return data

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        configured = self.is_configured()
        env_note = (
            "Required environment variables are present, but the connector stays disabled in v0.4. "
            if configured
            else "Required environment variables are not complete. "
        )
        return AdapterResult(
            adapter_id=self.adapter_id,
            status="stub",
            available=False,
            records=[],
            message=(
                f"{self.name}: OSS platform stub. {env_note}"
                f"{self.reuse_rule} No request is sent; no records are returned."
            ),
            fields=list(self.schema_fields),
            schema_hooks={
                "native_integration": self.native_integration,
                "schema_mapping": self.schema_mapping,
                "spine_targets": self.spine_targets,
            },
            isolation="No live connection. Reuse the native platform; do not rebuild its core graph or index.",
        )


class Part4SourceAdapter(StubAdapter):
    """Part 4 free-source slot. Returns no records and never fakes telemetry."""

    def __init__(self, source: dict[str, str]) -> None:
        source_id = source["id"]
        super().__init__(
            {
                "adapter_id": source_id,
                "name": source["name"],
                "kind": "part4_source",
                "availability": "stub / disabled in v0.4",
                "reason": source.get("note", "Part 4 source stub."),
                "required_env": _env_list(source.get("required_env", "")),
                "source_ids": [source_id],
                "schema_fields": _schema_fields_for(source_id),
                "message": (
                    f"{source['name']}: Part 4 stub ({source['status']}). "
                    f"{source.get('note', '')} No request is made; no records are returned."
                ),
            },
            kind="part4_source",
        )
        self.source_id = source_id
        self.module = source.get("module", "")
        self.register_status = source.get("status", "stub")
        self.access = source.get("access", "")
        self.license = source.get("license", "")
        self.note = source.get("note", "")
        self.spine = source.get("spine", "")

    def is_configured(self) -> bool:
        env_names = self.required_env
        return bool(env_names) and all(os.getenv(name) for name in env_names)

    def describe(self) -> dict[str, Any]:
        data = super().describe()
        data.update(
            {
                "source_id": self.source_id,
                "module": self.module,
                "import_status": self.register_status,
                "access": self.access,
                "license": self.license,
                "note": self.note,
                "spine": self.spine,
            }
        )
        return data

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        result = super().fetch(request)
        if self.register_status == "reference":
            result.message = (
                f"{self.name}: reference row reused from an earlier Part register. "
                f"{self.note} No request is made; no records are returned."
            )
        return result


class ScopeBoundaryAdapter(StubAdapter):
    """Out-of-scope slot. Stub only; never mocks or collects records."""

    def __init__(self, descriptor: dict[str, object]) -> None:
        super().__init__(
            {
                "adapter_id": descriptor["adapter_id"],
                "name": descriptor["name"],
                "kind": "scope_boundary",
                "availability": "out of scope",
                "reason": descriptor["reason"],
                "schema_fields": descriptor.get("schema_fields", []),
                "message": (
                    f"{descriptor['name']}: out of scope. Stub only; do not mock. "
                    f"{descriptor['reason']} No records are collected or simulated."
                ),
            },
            kind="scope_boundary",
        )
        self.examples = str(descriptor.get("examples", ""))
        self.reason = str(descriptor.get("reason", ""))
        self.policy = str(descriptor.get("policy", "stub_only_no_mock"))

    def describe(self) -> dict[str, Any]:
        data = super().describe()
        data.update(
            {
                "out_of_scope": True,
                "examples": self.examples,
                "policy": self.policy,
                "mock_allowed": False,
            }
        )
        return data

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        return AdapterResult(
            adapter_id=self.adapter_id,
            status="stub",
            available=False,
            records=[],
            message=(
                f"{self.name}: out of scope. Stub only; do not mock. "
                f"{self.reason} No records are collected or simulated."
            ),
            fields=list(self.schema_fields),
            schema_hooks={"policy": self.policy, "mock_allowed": False},
            isolation="Out of scope. No vendor call, no substitute telemetry, and no invented records.",
        )


def _schema_fields_for(source_id: str) -> list[str]:
    fields = {
        "misp": ["event_id", "attribute_type", "value", "category", "to_ids", "published_at"],
        "opencti": ["stix_id", "type", "name", "relationship_type", "confidence", "valid_from"],
        "circl": ["feed_id", "ioc_type", "value", "first_seen", "source"],
        "abusech_ioc": ["feed_id", "ioc_type", "value", "threat", "first_seen", "source"],
        "cisa_kev": ["cve_id", "vendor", "product", "date_added", "due_date", "known_ransomware"],
        "otx": ["pulse_id", "indicator", "ioc_type", "actor", "tags", "created"],
        "openaleph": ["doc_id", "collection", "entity_schema", "name", "phone", "tax_id", "source_url"],
        "aleph_pro": ["doc_id", "collection", "entity_schema", "name", "phone", "tax_id", "source_url"],
        "gem_gipt": ["asset_id", "plant_name", "country", "capacity_mw", "fuel", "status"],
        "gem_ownership": ["entity_id", "entity_name", "perm_id", "lei", "owner_id", "ownership_tree"],
        "climate_trace": ["asset_id", "month", "sector", "co2e_tonnes", "method", "confidence"],
        "companies_house_uk": ["company_number", "officer_id", "name", "role", "appointed_on", "psc_statement"],
        "canada_bods": ["registry_id", "entity_name", "beneficial_owner", "ownership_pct", "jurisdiction"],
        "openalex": ["work_id", "title", "authors", "institutions", "year", "doi", "cited_by"],
        "crossref": ["doi", "title", "authors", "publisher", "issued", "type"],
        "semantic_scholar": ["paper_id", "title", "authors", "venue", "year", "doi"],
        "arxiv": ["arxiv_id", "title", "authors", "published", "categories", "abstract"],
        "clinicaltrials_v2": ["nct_id", "title", "sponsor", "status", "phase", "conditions", "locations"],
        "pubmed": ["pmid", "title", "authors", "journal", "pubdate", "doi"],
        "openfda": ["product_ndc", "brand_name", "generic_name", "labeler", "approval_date"],
        "world_bank": ["series_id", "indicator", "country", "year", "value"],
        "hdx_hapi": ["dataset", "location", "indicator", "reference_period", "value"],
        "reliefweb": ["report_id", "title", "country", "disaster_type", "published_at"],
        "shodan_internetdb": ["ip", "ports", "cpes", "vulns", "hostnames", "tags"],
        "greynoise": ["ip", "classification", "noise", "riot", "last_seen"],
        "crtsh": ["cert_id", "issuer_name", "common_name", "name_value", "not_before"],
        "ripestat": ["resource", "prefix", "asns", "country", "rir", "status"],
        "ripe_ris": ["prefix", "asn", "peer_asn", "state", "observed_at", "path"],
        "planetary_computer": ["collection", "stac_id", "bbox", "datetime", "assets", "hls_version"],
        "opensky": ["icao24", "callsign", "lat", "lon", "baro_altitude", "velocity", "heading", "observed_at"],
        "adsb_fi": ["hex", "flight", "lat", "lon", "alt_baro", "gs", "track", "observed_at"],
        "avioadsb": ["icao24", "callsign", "lat", "lon", "altitude", "datalink_type", "observed_at"],
    }
    return fields.get(source_id, ["source_id", "record_id", "observed_at", "payload"])


PLATFORM_ADAPTERS: list[Part4PlatformAdapter] = [
    Part4PlatformAdapter(descriptor) for descriptor in OSS_PLATFORMS
]
SOURCE_ADAPTERS: list[Part4SourceAdapter] = [
    Part4SourceAdapter(source) for source in PART4_SOURCES
]
SCOPE_ADAPTERS: list[ScopeBoundaryAdapter] = [
    ScopeBoundaryAdapter(descriptor) for descriptor in SCOPE_BOUNDARY
]
ADAPTER_BY_ID: dict[str, AdapterInterface] = {
    adapter.adapter_id: adapter
    for adapter in [*PLATFORM_ADAPTERS, *SOURCE_ADAPTERS, *SCOPE_ADAPTERS]
}


def platform_payload() -> list[dict[str, Any]]:
    output = []
    for adapter in PLATFORM_ADAPTERS:
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def source_payload() -> list[dict[str, Any]]:
    output = []
    for adapter in SOURCE_ADAPTERS:
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def scope_boundary_payload() -> list[dict[str, Any]]:
    output = []
    for adapter in SCOPE_ADAPTERS:
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def fetch_adapter(adapter_id: str, request: dict[str, Any] | None = None) -> AdapterResult | None:
    adapter = ADAPTER_BY_ID.get(adapter_id)
    if adapter is None:
        return None
    return adapter.fetch(request)


def no_records_check() -> bool:
    """Guard used by tests and the payload: every stub returns zero records."""
    return all(
        not adapter.fetch().available and not adapter.fetch().records
        for adapter in [*PLATFORM_ADAPTERS, *SOURCE_ADAPTERS, *SCOPE_ADAPTERS]
    )
