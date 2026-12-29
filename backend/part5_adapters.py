"""Part 5 source stubs. No class here makes a network request or mocks data.

Paid/manual-only slots (EOG, Google Popular Times, Strava Global Heatmap) stay
out of automated polling and return `available=False`, `records=[]`.
"""

from __future__ import annotations

import os
from dataclasses import asdict
from typing import Any

from .adapters import AdapterResult, StubAdapter
from .part5_config import PAID_OR_MANUAL_ONLY, PART5_SOURCES

SCHEMA_FIELDS: dict[str, list[str]] = {
    "fcc_els_eas": ["application_id", "form_type", "call_sign", "frequency", "location", "status", "grant_date"],
    "faa_aircraft_registry": ["n_number", "mode_s_hex", "serial", "manufacturer", "model", "owner"],
    "sam_gov": ["award_id", "solicitation_id", "recipient", "naics", "amount", "posted_date", "place"],
    "usaspending": ["award_id", "recipient", "amount", "naics", "posted_date", "place"],
    "eu_ted_v3": ["notice_id", "publication_number", "classification_cpv", "estimated_value_cur_proc", "buyer", "date"],
    "uk_find_a_tender": ["ocid", "release_id", "title", "classification_cpv", "buyer", "date", "amended"],
    "nasa_tempo": ["grid_cell", "lat", "lon", "hour", "no2_value", "quality_flag", "product_version"],
    "sentinel_5p": ["grid_cell", "lat", "lon", "hour", "no2_value", "quality_flag"],
    "black_marble": ["tile_id", "lat", "lon", "date", "radiance", "mandatory_quality_flag"],
    "eia_v2": ["respondent", "region", "hour", "load_mw", "series_id"],
    "epa_echo": ["permit_id", "facility_name", "lat", "lon", "compliance_status", "violation_date"],
    "nga_msi": ["warning_id", "nav_area", "polygon", "valid_from", "valid_to", "warning_text", "disclaimer"],
    "faa_nms": ["notam_id", "notam_class", "status", "geometry", "valid_from", "valid_to", "delta_sync"],
    "ourairports": ["ident", "name", "lat", "lon", "type", "iso_country"],
    "awc_data_api": ["station", "lat", "lon", "observed_at", "wind_speed", "ceiling", "flight_category"],
    "skylink_free": ["flight_id", "callsign", "lat", "lon", "altitude", "observed_at"],
    "eog_vnf_vbd": ["detection_id", "platform", "lat", "lon", "detected_at", "vessel_or_activity", "source_tier"],
    "trade_gov_csl": ["entity_id", "name", "source_list", "country", "fuzzy_score", "program", "listed_at"],
    "uk_sanctions_list": ["unique_id", "name", "sanctions_list", "regime", "country", "listed_at", "modified_at"],
    "bis_50pct_rule": ["rule_id", "rule_name", "status", "suspended_until", "fr_doc"],
    "ohsome_v2": ["h3_cell", "changeset_id", "changeset_ts", "user", "feature_types", "edit_count", "osm_tags"],
    "google_popular_times": ["place_id", "busyness", "hour", "day"],
    "strava_heatmap": ["tile_id", "activity_type", "date_window", "resolution"],
}


def _env_list(raw: object) -> list[str]:
    return [item.strip() for item in str(raw or "").split(",") if item.strip()]


class Part5SourceAdapter(StubAdapter):
    """Part 5 source slot. Returns no records and never scrapes or fakes data."""

    def __init__(self, source: dict[str, object]) -> None:
        source_id = str(source["id"])
        automation = str(source.get("automation", "free_api_stub"))
        super().__init__(
            {
                "adapter_id": source_id,
                "name": source["name"],
                "kind": "part5_source",
                "availability": "stub / disabled in v0.5",
                "reason": source.get("note", "Part 5 source stub."),
                "required_env": _env_list(source.get("required_env", "")),
                "source_ids": [source_id],
                "schema_fields": SCHEMA_FIELDS.get(source_id, ["source_id", "record_id", "observed_at"]),
                "message": (
                    f"{source['name']}: Part 5 stub ({source['status']}). "
                    f"{source.get('note', '')} No request is made; no records are returned."
                ),
            },
            kind="part5_source",
        )
        self.source_id = source_id
        self.module = str(source.get("module", ""))
        self.register_status = str(source.get("status", "stub"))
        self.plane = str(source.get("plane", ""))
        self.automation = automation
        self.eligible_for_automation = bool(source.get("eligible_for_automation", False))
        self.automated_polling = bool(source.get("automated_polling", False))
        self.manual_import = bool(source.get("manual_import", False))
        self.paid_or_manual_only = bool(source.get("paid_or_manual_only", False))
        self.access = str(source.get("access", ""))
        self.license = str(source.get("license", ""))
        self.note = str(source.get("note", ""))
        self.join_keys = str(source.get("join_keys", ""))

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
                "plane": self.plane,
                "automation": self.automation,
                "eligible_for_automation": self.eligible_for_automation,
                "automated_polling": self.automated_polling,
                "manual_import": self.manual_import,
                "paid_or_manual_only": self.paid_or_manual_only,
                "access": self.access,
                "license": self.license,
                "note": self.note,
                "join_keys": self.join_keys,
            }
        )
        return data

    def fetch(self, request: dict[str, Any] | None = None) -> AdapterResult:
        if self.automation == "excluded_paid_or_manual":
            status = "excluded_stub"
            message = (
                f"{self.name}: excluded from automated polling. Stub only; do not scrape or mock. "
                f"{self.note} No paid lookup is made; no records are returned."
            )
        elif self.automation == "manual_web_form":
            status = "manual_stub"
            message = (
                f"{self.name}: manual web form only. No scraper, no paid wrapper, no automated request. "
                f"{self.note} No records are returned."
            )
        elif self.automation == "rule_watch":
            status = "stub"
            message = (
                f"{self.name}: rule watch only. No feed is polled and no records are returned. "
                f"{self.note}"
            )
        else:
            status = "stub"
            env_note = (
                "Required environment variables are present, but the connector stays disabled in v0.5. "
                if self.is_configured()
                else ""
            )
            message = (
                f"{self.name}: Part 5 free-source stub ({self.automation}). {env_note}"
                f"{self.note} No request is made; no records are returned."
            )
        return AdapterResult(
            adapter_id=self.adapter_id,
            status=status,
            available=False,
            records=[],
            message=message,
            fields=list(self.schema_fields),
            schema_hooks={
                "plane": self.plane,
                "join_keys": self.join_keys,
                "automated_polling": self.automated_polling,
                "eligible_for_automation": self.eligible_for_automation,
                "paid_or_manual_only": self.paid_or_manual_only,
            },
            isolation=(
                "Excluded from automated polling. Stub only; no scrape, paid lookup, or mock."
                if self.automation == "excluded_paid_or_manual"
                else "Stub only. No live request and no invented records."
            ),
        )


SOURCE_ADAPTERS: list[Part5SourceAdapter] = [
    Part5SourceAdapter(source) for source in PART5_SOURCES
]
ADAPTER_BY_ID = {adapter.adapter_id: adapter for adapter in SOURCE_ADAPTERS}


def source_payload() -> list[dict[str, Any]]:
    output = []
    for adapter in SOURCE_ADAPTERS:
        result = adapter.fetch()
        output.append({**adapter.describe(), "result": asdict(result)})
    return output


def excluded_payload() -> list[dict[str, Any]]:
    return [
        row
        for row in source_payload()
        if row["source_id"] in PAID_OR_MANUAL_ONLY
    ]


def fetch_adapter(adapter_id: str, request: dict[str, Any] | None = None) -> AdapterResult | None:
    adapter = ADAPTER_BY_ID.get(adapter_id)
    if adapter is None:
        return None
    return adapter.fetch(request)


def no_records_check() -> bool:
    """Guard used by tests and payload: every stub returns zero records."""
    return all(
        not adapter.fetch().available and not adapter.fetch().records
        for adapter in SOURCE_ADAPTERS
    )
