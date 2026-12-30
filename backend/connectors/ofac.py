"""OFAC SDN sanctions list connector (keyless daily bulk CSV).

Loads the public SDN list into the live watchlist for name screening. A name
match is a screening lead, not identity proof or a finding. The list is fetched
through the Part 6 guarded HTTP client under the existing daily bulk policy.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any

from ..http_guard import HttpClient
from .base import ConnectorResult

OFAC_SDN_URL = "https://sanctionslistservice.ofac.treas.gov/api/PublicationPreview/exports/SDN.CSV"
OFAC_CACHE_SECONDS = 24 * 3600
OFAC_MAX_ENTRIES = 30000


def normalize_ofac_sdn_csv(text: str, limit: int = OFAC_MAX_ENTRIES) -> list[dict[str, Any]]:
    """Parse OFAC legacy SDN CSV rows into watchlist entries."""
    cleaned = str(text or "").lstrip("\ufeff")
    if not cleaned.strip():
        return []
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    reader = csv.reader(io.StringIO(cleaned))
    for row in reader:
        if not row or len(row) < 4:
            continue
        ent_num = str(row[0]).strip()
        name = " ".join(str(row[1]).split())
        if not ent_num.isdigit() or not name:
            # Skip a header row or malformed line.
            continue
        if ent_num in seen:
            continue
        seen.add(ent_num)
        raw_type = str(row[2]).strip().lower()
        program = str(row[3]).strip()
        if program in {"-0-", ""}:
            program = ""
        if "individual" in raw_type:
            entity_type = "Person"
        elif "vessel" in raw_type:
            entity_type = "Vessel"
        else:
            entity_type = "Company"
        entries.append(
            {
                "entry_id": f"ofac_sdn:{ent_num}",
                "list_id": "ofac_sdn",
                "name": name[:300],
                "entity_type": entity_type,
                "program": program[:160],
                "summary": (
                    f"OFAC SDN entry {ent_num}"
                    + (f" · program {program}" if program else "")
                    + " · name screening only, not identity proof."
                ),
                "url": f"https://sanctionssearch.ofac.treas.gov/Details.aspx?id={ent_num}",
            }
        )
        if len(entries) >= limit:
            break
    entries.sort(key=lambda item: item["name"].lower())
    return entries


def fetch_ofac_sdn(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    del now  # The list has no per-row timestamp; the connector interface passes now.
    try:
        response = client.fetch_with_guard("ofac_sdn", OFAC_SDN_URL, None, OFAC_CACHE_SECONDS)
    except Exception as exc:
        return ConnectorResult(status="error", message=f"OFAC SDN request failed: {type(exc).__name__}: {str(exc)[:180]}")
    if (
        response.status_code == 304
        or getattr(response, "cache_hit", False)
        or getattr(response, "stale", False)
        or getattr(response, "not_modified", False)
    ):
        return ConnectorResult(
            status="ok",
            message="OFAC SDN served from guard cache; watchlist unchanged.",
            fetched=0,
            data={
                "kind": "watchlist",
                "list_id": "ofac_sdn",
                "cached": True,
                "source": "ofac_sdn",
                "note": "Cached list; watchlist unchanged.",
            },
        )
    if response.status_code >= 400:
        return ConnectorResult(status="error", message=f"OFAC SDN returned HTTP {response.status_code}.")
    entries = normalize_ofac_sdn_csv(response.text)
    if not entries:
        return ConnectorResult(status="empty", message="OFAC SDN CSV returned no usable entries.")
    truncated = len(entries) >= OFAC_MAX_ENTRIES
    message = (
        f"{len(entries)} OFAC SDN watchlist entries loaded for name screening; "
        "a name match is not identity proof."
    )
    if truncated:
        message += f" Truncated at {OFAC_MAX_ENTRIES} entries."
    return ConnectorResult(
        status="ok",
        message=message,
        fetched=len(entries),
        data={
            "kind": "watchlist",
            "list_id": "ofac_sdn",
            "entries": entries,
            "truncated": truncated,
            "source": "ofac_sdn",
            "note": "Name screening only; a name match is not identity proof.",
        },
    )
