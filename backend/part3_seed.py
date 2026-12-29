"""Synthetic Part 3 demo records: vertical items, ER profiles, AIS track, queue.

Everything here is labelled synthetic and lives only in the `demo` dataset.
Live mode starts with no Part 3 records and no invented telemetry.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from .adversarial import detect_anomalies
from .db import (
    add_ingest_run,
    list_analyst_items,
    list_vertical_items,
    replace_ais_tracks,
    replace_er_profiles,
    set_environment_state,
    upsert_analyst_items,
    upsert_entity_timeline,
    upsert_vertical_items,
)
from .entity_resolution import run_entity_resolution
from .models import VerticalItemRecord
from .normalize import to_iso
from .part3_config import PART3_STANDARD

SYNTHETIC_PREFIX = "Synthetic"


def _er_profiles(now: datetime) -> list[dict[str, Any]]:
    observed = to_iso(now - timedelta(minutes=30))
    return [
        {
            "profile_id": "profile:company:demo-tideway:a",
            "entity_id": "company:demo-tideway",
            "name": "Tideway Maritime Holdings Ltd (synthetic)",
            "name_translit": "Tideway Maritime Holdings Ltd",
            "identifiers": {"LEI": "DEMO0000000000000001"},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic LEI-style registry",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:company:demo-tideway:b",
            "entity_id": None,
            "name": "TIDEWAY MARITIME HOLDINGS LIMITED",
            "name_translit": "TIDEWAY MARITIME HOLDINGS LIMITED",
            "identifiers": {"LEI": "DEMO0000000000000001"},
            "dba": "Tideway Demo Shipping",
            "hop_count": 0,
            "source": "Synthetic alternative corporate registry",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:company:demo-tideway:c",
            "entity_id": None,
            "name": "Tideway Maritime Holdings Ltd",
            "name_translit": "Tideway Maritime Holdings Ltd",
            "identifiers": {"LEI": "DEMO0000000000000001"},
            "dba": "Tideway Demo Shipping",
            "hop_count": 1,
            "source": "Synthetic port-authority record (hop via DBA/agent)",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:company:demo-harborline:a",
            "entity_id": None,
            "name": "Harborline Demo Services Ltd (synthetic)",
            "name_translit": "Harborline Demo Services Ltd",
            "identifiers": {"LEI": "DEMO0000000000000009"},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic unrelated company",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:vessel:demo-sable:a",
            "entity_id": "vessel:demo-sable",
            "name": "MV SABLE HORIZON (synthetic)",
            "name_translit": "MV SABLE HORIZON",
            "identifiers": {"IMO": "9990001", "MMSI": "999000001"},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic AIS baseline",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:vessel:demo-sable:b",
            "entity_id": None,
            "name": "M. V. Sable Horizon",
            "name_translit": "M. V. Sable Horizon",
            "identifiers": {"IMO": "9990001", "MMSI": "999000001"},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic secondary ship registry",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:person:demo-vale:a",
            "entity_id": "person:demo-vale",
            "name": "A. R. Vale (synthetic)",
            "name_translit": "A. R. Vale",
            "identifiers": {},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic corporate registry",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:person:demo-vale:b",
            "entity_id": None,
            "name": "\u0410. \u0420. \u0412\u0430\u043b\u0435",
            "name_translit": "\u0410. \u0420. \u0412\u0430\u043b\u0435",
            "identifiers": {},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic Cyrillic-language registry",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:facility:demo-sanctions:a",
            "entity_id": "facility:demo-sanctions",
            "name": "Synthetic sanctions listing (not OFAC)",
            "name_translit": "Synthetic sanctions listing (not OFAC)",
            "identifiers": {},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic sanctions screen",
            "observed_at": observed,
        },
        {
            "profile_id": "profile:domain:demo-tideway:a",
            "entity_id": "domain:demo-tideway",
            "name": "tideway-demo.example",
            "name_translit": "tideway-demo.example",
            "identifiers": {},
            "dba": "",
            "hop_count": 0,
            "source": "Synthetic domain record",
            "observed_at": observed,
        },
    ]


def _vertical_items(now: datetime) -> list[VerticalItemRecord]:
    def ago(minutes: int) -> datetime:
        return now - timedelta(minutes=minutes)

    def item(
        source: str,
        external_id: str,
        item_type: str,
        title: str,
        summary: str,
        minutes_ago: int,
        body: dict[str, Any],
    ) -> VerticalItemRecord:
        published = ago(minutes_ago)
        plain_title = title[len("Synthetic "):] if title.lower().startswith("synthetic ") else title
        return VerticalItemRecord(
            source=source,
            external_id=external_id,
            item_type=item_type,
            title=f"{SYNTHETIC_PREFIX} — {plain_title}",
            summary=summary,
            published_at=published,
            observed_at=published,
            url=f"https://example.test/synthetic/{source}/{external_id}",
            body={"synthetic": True, "demo": True, **body},
            schema_version="vertical-item-v1",
        )

    corridor = "AOI-Corridor-1"
    return [
        item(
            "usace_lpms", "demo-lpms-1", "lock_outage",
            "Lock 7 outage with 14 h queue (demo)",
            "Synthetic lock status: Lock 7 is closed for 9 h and 38 vessels are queued.",
            120,
            {"corridor": corridor, "lock_id": "L7", "status": "outage", "closure_hours": 9, "queue_hours": 14, "vessels_waiting": 38},
        ),
        item(
            "usgs_wdfn", "demo-wdfn-1", "stage_anomaly",
            "Gauge DEMO-G1 stage anomaly (demo)",
            "Synthetic stage is 3.4 m above the seasonal baseline at gauge DEMO-G1.",
            90,
            {"corridor": corridor, "gauge_id": "DEMO-G1", "stage_anomaly_m": 3.4, "z_score": 4.1},
        ),
        item(
            "un_comtrade", "demo-comtrade-1", "trade_flow",
            "Synthetic HS-27 flow shift +38% (demo)",
            "Synthetic corridor commodity flow rose 38% month over month.",
            240,
            {"corridor": corridor, "hs2": "27", "reporter": "DEMO-A", "partner": "DEMO-B", "value_usd": 420000000, "change_pct": 38},
        ),
        item(
            "ransomware_live", "demo-rw-1", "victim",
            "Synthetic energy utility listed by ransomware group (demo)",
            "Synthetic leak-site victim record in the Energy sector, not a real victim or claim.",
            60,
            {"sector": "Energy", "victim": "Synthetic Energy Utility (demo)", "cve": "CVE-2099-0001", "corridor": corridor},
        ),
        item(
            "cisa_kev", "demo-kev-1", "kev",
            "Synthetic KEV entry for CVE-2099-0001 (demo)",
            "Synthetic known-exploited-vulnerability record for the demo CVE.",
            720,
            {"cve": "CVE-2099-0001", "vendor": "DemoGrid", "product": "SCADA Gateway", "known_ransomware_use": True},
        ),
        item(
            "nvd_cve", "demo-nvd-1", "cve",
            "Synthetic NVD CVE-2099-0001 with CPE and CNA blocks (demo)",
            "Synthetic CVSS 9.1 entry that shows both CPE and CNA affected-data parsing.",
            700,
            {
                "cve": "CVE-2099-0001", "cvss": 9.1,
                "cpe": ["cpe:2.3:a:demogrid:scada_gateway:1.0:*:*:*:*:*:*:*"],
                "cna_affected": "DemoGrid SCADA Gateway 1.0",
                "window_days": 120, "within_window": True,
            },
        ),
        item(
            "ioda", "demo-ioda-1", "bgp_dip",
            "Synthetic BGP visibility dip near the grid operator (demo)",
            "Synthetic outage signal: 4 networks show a 25 min BGP visibility dip.",
            50,
            {"region": "AOI-grid", "networks": 4, "duration_minutes": 25, "corridor": corridor},
        ),
        item(
            "courtlistener", "demo-court-1", "docket",
            "Synthetic docket touching Tideway Maritime Holdings (demo)",
            "Synthetic federal-style docket entry that references the tracked LEI.",
            300,
            {"docket_id": "demo-docket-1", "court": "Demo District Court", "entity_refs": ["DEMO0000000000000001"], "entity_ids": ["company:demo-tideway"]},
        ),
        item(
            "ecfr", "demo-ecfr-1", "rule",
            "Synthetic proposed maritime reporting rule (demo)",
            "Synthetic eCFR-style rule change that references the tracked LEI.",
            280,
            {"citation": "10 CFR 999 (demo)", "status": "proposed", "effective_on": to_iso(now + timedelta(days=30)), "entity_refs": ["DEMO0000000000000001"], "entity_ids": ["company:demo-tideway"]},
        ),
        item(
            "legiscan", "demo-legiscan-1", "bill",
            "Synthetic port disclosure bill (demo)",
            "Synthetic state bill that references the tracked LEI.",
            260,
            {"bill_id": "DEMO-BILL-1", "status": "introduced", "entity_refs": ["DEMO0000000000000001"], "entity_ids": ["company:demo-tideway"]},
        ),
        item(
            "fcc_uls", "demo-uls-1", "license",
            "Synthetic FCC ULS licence proxy record (demo)",
            "Synthetic wireless licence record used as a SIGINT/ELINT legal proxy sample.",
            600,
            {"call_sign": "DEMO1", "frequency_mhz": 157.5, "licensee": "Synthetic Maritime Radio (demo)", "location": corridor},
        ),
        item(
            "uspto_odp", "demo-uspto-1", "patent",
            "Synthetic patent filing for a GNSS receiver module (demo)",
            "Synthetic USPTO Open Data Portal record used as a physical TECHINT proxy sample.",
            900,
            {"patent_id": "DEMO-PAT-1", "assignee": "Synthetic Maritime Radio (demo)", "title": "GNSS receiver module"},
        ),
    ]


def _track_points(now: datetime) -> list[dict[str, Any]]:
    def at(minutes_ago: int) -> str:
        return to_iso(now - timedelta(minutes=minutes_ago))

    track_id = "track:demo-sable"
    vessel_id = "vessel:demo-sable"
    raw_points = [
        (300, 25.600, 57.100, 11.0),
        (290, 25.610, 57.110, 11.5),
        (280, 25.620, 57.120, 11.0),
        # 160 min silence and 6.6 km drift: denied dropout.
        (120, 25.630, 57.180, 0.0),
        (115, 25.635, 57.200, 13.0),
        # 5 min jump of ~137 km: injected teleport.
        (110, 26.450, 58.250, 14.0),
        (105, 26.451, 58.251, 13.0),
        (100, 26.452, 58.250, 12.0),
        (95, 26.453, 58.252, 12.5),
    ]
    points = []
    for seq, (minutes_ago, lat, lon, speed) in enumerate(raw_points, start=1):
        points.append(
            {
                "track_id": track_id,
                "vessel_id": vessel_id,
                "point_seq": seq,
                "observed_at": at(minutes_ago),
                "lat": lat,
                "lon": lon,
                "speed_kn": speed,
                "source": "Synthetic AIS track — not live AIS",
                "raw": {"synthetic": True, "demo": True},
            }
        )
    return points


def derive_conflict_items(
    claims: list[dict[str, Any]],
    entities: list[dict[str, Any]],
    links: list[dict[str, Any]],
    *,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Route ambiguous multi-source conflicts to the human ACH queue.

    A conflict exists when one entity has claims from two or more independent
    groups, those claims support two or more hypotheses, and a sanctions or
    behavior signal is present. The queue never asserts intent.
    """
    now = now or datetime.now().astimezone()
    entity_by_id = {entity["entity_id"]: entity for entity in entities}
    by_entity: dict[str, list[dict[str, Any]]] = {}
    for claim in claims:
        by_entity.setdefault(claim.get("entity_id") or "", []).append(claim)
    items: list[dict[str, Any]] = []
    for entity_id, entity_claims in by_entity.items():
        if len(entity_claims) < 2:
            continue
        groups = {claim.get("independent_group_id") for claim in entity_claims if claim.get("independent_group_id")}
        if len(groups) < 2:
            continue
        supported: dict[str, int] = {}
        for claim in entity_claims:
            for hyp_id, state in (claim.get("ach_scores") or {}).items():
                if state == "consistent":
                    supported[hyp_id] = supported.get(hyp_id, 0) + 1
        if len(supported) < 2:
            continue
        claim_ids = sorted(claim["claim_id"] for claim in entity_claims)
        digest = hashlib.sha1(f"{entity_id}|{'|'.join(claim_ids)}".encode()).hexdigest()[:10]
        entity = entity_by_id.get(entity_id, {})
        entity_name = entity.get("name", entity_id)
        alternatives = ", ".join(f"{hyp_id} ({count} consistent)" for hyp_id, count in sorted(supported.items()))
        evidence = [
            {
                "claim_id": claim["claim_id"],
                "entity_id": claim.get("entity_id"),
                "statement": claim.get("statement", ""),
                "source_label": claim.get("source_label", ""),
                "independent_group_id": claim.get("independent_group_id", ""),
                "tags": claim.get("tags") or [],
                "ach_scores": claim.get("ach_scores") or {},
            }
            for claim in sorted(entity_claims, key=lambda c: c["claim_id"])
        ]
        items.append(
            {
                "item_id": f"achq-{digest}",
                "created_at": to_iso(now),
                "title": f"Ambiguous conflict: {entity_name}",
                "question": (
                    f"Claims about {entity_name} support multiple hypotheses ({alternatives}). "
                    "Which explanation fits best after human ACH review? Intent is not asserted."
                ),
                "related_claims": claim_ids,
                "evidence": evidence,
                "status": "open",
                "feedback": None,
                "feedback_note": "",
                "answered_at": None,
                "pir_id": "PIR-01",
            }
        )
    return items


def ensure_conflict_queue(dataset: str, claims: list[dict[str, Any]], entities: list[dict[str, Any]], links: list[dict[str, Any]]) -> int:
    items = derive_conflict_items(claims, entities, links)
    if not items:
        return 0
    return upsert_analyst_items(dataset, items)


def seed_demo_part3(now: datetime) -> dict[str, Any]:
    """Seed all synthetic Part 3 demo records and score ER."""
    profiles = _er_profiles(now)
    replace_er_profiles("demo", profiles, now)
    er = run_entity_resolution("demo")
    items = _vertical_items(now)
    upsert_vertical_items("demo", items, now)
    points = _track_points(now)
    anomalies = detect_anomalies(points)
    replace_ais_tracks("demo", points, anomalies)

    gps_observed = now - timedelta(minutes=5)
    set_environment_state(
        "demo",
        "gpsjam",
        gps_observed,
        {"active": False, "interference_region_active": False, "regions": [], "synthetic": True},
        source="gpsjam_h3_method",
        message="Synthetic inactive gpsjam state for demo — no live H3 interference feed is polled.",
        fetched_at=now,
    )

    # Demo ingest rows so raw vs fetched timestamps and lag are visible in Ops.
    by_source: dict[str, list[VerticalItemRecord]] = {}
    for vertical in items:
        by_source.setdefault(vertical.source, []).append(vertical)
    for source, records in sorted(by_source.items()):
        latest_published = max(record.published_at for record in records if record.published_at)
        add_ingest_run(
            dataset="demo",
            source=source,
            started_at=now,
            finished_at=now,
            status="ok",
            fetched=len(records),
            stored=len(records),
            message=f"{SYNTHETIC_PREFIX} demo vertical record — not a live feed.",
            fetched_at=now,
            raw_observed_at=latest_published,
        )

    from .db import list_claims, list_entities, list_links

    claims = list_claims("demo")
    entities = list_entities("demo")
    links = list_links("demo")
    queue_added = ensure_conflict_queue("demo", claims, entities, links)

    # Seed the regulatory timeline entries as well; the regulatory trigger re-upserts them.
    timeline = []
    for vertical in items:
        if vertical.source not in {"courtlistener", "ecfr", "legiscan"}:
            continue
        for entity_id in vertical.body.get("entity_ids", []):
            digest = hashlib.sha1(f"{vertical.source}|{vertical.external_id}|{entity_id}".encode()).hexdigest()[:10]
            timeline.append(
                {
                    "entry_id": f"tl-{digest}",
                    "entity_id": entity_id,
                    "source": vertical.source,
                    "event_date": to_iso(vertical.published_at or vertical.observed_at)[:10],
                    "title": vertical.title,
                    "url": vertical.url,
                    "detail": {
                        "item_type": vertical.item_type,
                        "external_id": vertical.external_id,
                        "standards": PART3_STANDARD,
                        "synthetic": True,
                    },
                }
            )
    upsert_entity_timeline("demo", timeline)
    return {
        "profiles": len(profiles),
        "er_clusters": er.get("cluster_count", 0),
        "vertical_items": len(list_vertical_items("demo")),
        "ais_points": len(points),
        "ais_anomalies": len(anomalies),
        "queue_items": queue_added,
    }
