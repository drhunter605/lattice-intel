"""Synthetic Part 2 demo case: a shadow-fleet cable-proximity exercise.

Every entity, identifier, sanctions match, claim, and snapshot here is made up
for interface evaluation. None of it is real intelligence or a real designation.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta
from typing import Any

from .config import KP_STORM_THRESHOLD
from .db import (
    add_ingest_run,
    set_environment_state,
    upsert_ach_cases,
    upsert_claims,
    upsert_entities,
    upsert_links,
    upsert_snapshots,
)
from .models import ClaimRecord, EntityRecord, LinkRecord, SnapshotRecord
from .normalize import to_iso
from .part3_seed import seed_demo_part3

DEMO_SYNTHETIC_NOTE = "SYNTHETIC DEMO RECORD — not real intelligence."

HYPOTHESES = [
    {
        "id": "H1",
        "label": "Shadow fleet",
        "text": "A sanctioned owner is using the vessel for an AIS-dark transfer near a cable corridor.",
    },
    {
        "id": "H2",
        "label": "Routine transit",
        "text": "Routine transit with a transient AIS outage and no transfer.",
    },
    {
        "id": "H3",
        "label": "Fishing / fault",
        "text": "Fishing vessel with a failed transponder near the route.",
    },
]


def _build_tradecraft(now: datetime) -> dict[str, Any]:
    def ago(minutes: int) -> datetime:
        return now - timedelta(minutes=minutes)

    def snapshot(
        key: str,
        body: str,
        *,
        title: str,
        minutes_ago: int,
        official_status: str,
        forgeability: str,
    ) -> SnapshotRecord:
        content = f"{DEMO_SYNTHETIC_NOTE}\n{body}\nExercise only. No real vessel, company, or designation.\n".encode(
            "utf-8"
        )
        return SnapshotRecord(
            snapshot_hash=hashlib.sha256(content).hexdigest(),
            url=f"https://example.test/synthetic/{key}",
            captured_at=ago(minutes_ago),
            http_status=200,
            content_type="text/plain; charset=utf-8",
            content=content,
            title=title,
            official_status=official_status,
            forgeability=forgeability,
        )

    snapshots = [
        snapshot(
            "ais-gap",
            "AIS baseline: MV SABLE HORIZON (synthetic IMO 9990001) is silent for 6 h inside the marked cable corridor.",
            title="Synthetic AIS gap record",
            minutes_ago=180,
            official_status="Synthetic — not an official record",
            forgeability="Low for this exercise; hash is pinned at capture. No chain-of-custody claim.",
        ),
        snapshot(
            "wire-copy",
            "Syndicated wire copy repeats the AIS gap report. It adds no new vessel observation.",
            title="Synthetic syndicated wire copy",
            minutes_ago=160,
            official_status="Synthetic wire copy — same independent group as the AIS record",
            forgeability="Moderate — duplicates group AIS-SAR; counts once.",
        ),
        snapshot(
            "sar-detection",
            "SAR detection matches the vessel during the AIS gap, 14 km from the marked cable corridor.",
            title="Synthetic SAR detection record",
            minutes_ago=145,
            official_status="Synthetic sensor record — not official",
            forgeability="Low within this exercise; detection method is illustrative.",
        ),
        snapshot(
            "loitering-sts",
            "Behavior record: 95 min of loitering and a possible ship-to-ship transfer pattern near the corridor.",
            title="Synthetic loitering / STS record",
            minutes_ago=130,
            official_status="Synthetic behavior record — not official",
            forgeability="Low within this exercise.",
        ),
        snapshot(
            "sanctions-match",
            "Screening record: registered owner matches a synthetic sanctions entry created for this exercise. This is NOT a real OFAC designation.",
            title="Synthetic sanctions screening record",
            minutes_ago=105,
            official_status="Synthetic listing — NOT a real OFAC or OpenSanctions record",
            forgeability="Moderate — the match is illustrative, not a legal designation.",
        ),
        snapshot(
            "registry-history",
            "Registry history: no owner or vessel-name change in the 18 months before the AIS gap.",
            title="Synthetic registry extract",
            minutes_ago=410,
            official_status="Synthetic registry extract — not official",
            forgeability="Low within this exercise.",
        ),
    ]
    snap_by_title = {snap.title: snap for snap in snapshots}

    def hash_of(title: str) -> str:
        return snap_by_title[title].snapshot_hash

    def prov(
        snapshot_title: str,
        descriptor: str,
        summary: str,
        bias_note: str,
        ai_limits: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "src_descriptor": f"Synthetic exercise record — {descriptor}. Not a real source.",
            "summary_statement": summary,
            "permanent_url_or_store": f"lattice://snapshots/{hash_of(snapshot_title)}",
            "retained_until": now + timedelta(days=400),
            "archive_hash": hash_of(snapshot_title),
            "bias_note": bias_note,
            "ai_model_limits": ai_limits or {},
        }

    entities = [
        EntityRecord(
            entity_id="vessel:demo-sable",
            entity_type="Vessel",
            name="MV SABLE HORIZON (synthetic)",
            identifiers={"IMO": "9990001", "MMSI": "999000001"},
            source_list=["Synthetic AIS baseline", "Synthetic SAR detection", "Synthetic registry extract"],
            observed_at=ago(135),
            lat=25.62,
            lon=57.18,
            summary="Synthetic vessel for the tradecraft exercise. Not a real ship, IMO, or MMSI.",
            url="https://example.test/synthetic/vessel",
        ),
        EntityRecord(
            entity_id="company:demo-tideway",
            entity_type="Company",
            name="Tideway Maritime Holdings Ltd (synthetic)",
            identifiers={"LEI": "DEMO0000000000000001"},
            source_list=["Synthetic LEI-style registry"],
            observed_at=ago(110),
            summary="Synthetic owner. The LEI is a placeholder, not a GLEIF record.",
            url="https://example.test/synthetic/company",
        ),
        EntityRecord(
            entity_id="person:demo-vale",
            entity_type="Person",
            name="A. R. Vale (synthetic)",
            identifiers={},
            source_list=["Synthetic corporate registry"],
            observed_at=ago(400),
            summary="Synthetic beneficial owner. No real person is represented.",
            url="https://example.test/synthetic/person",
        ),
        EntityRecord(
            entity_id="facility:demo-sanctions",
            entity_type="Facility",
            name="Synthetic sanctions listing (not OFAC)",
            identifiers={},
            source_list=["Synthetic sanctions screen"],
            observed_at=ago(110),
            summary="Placeholder listing authority for the exercise. Not an official designation.",
            url="https://example.test/synthetic/sanctions",
        ),
        EntityRecord(
            entity_id="domain:demo-tideway",
            entity_type="Domain",
            name="tideway-demo.example",
            identifiers={},
            source_list=["Synthetic domain record"],
            observed_at=ago(500),
            summary="Reserved example domain used only as a synthetic company attribute.",
            url="https://example.test/synthetic/domain",
        ),
    ]

    links = [
        LinkRecord(
            src_id="person:demo-vale",
            dst_id="company:demo-tideway",
            relation="OWNS",
            valid_from=now - timedelta(days=720),
            url="https://example.test/synthetic/ownership-person",
        ),
        LinkRecord(
            src_id="company:demo-tideway",
            dst_id="vessel:demo-sable",
            relation="OWNS",
            valid_from=now - timedelta(days=548),
            url="https://example.test/synthetic/ownership-company",
        ),
        LinkRecord(
            src_id="company:demo-tideway",
            dst_id="facility:demo-sanctions",
            relation="SANCTIONED_BY",
            valid_from=now - timedelta(days=30),
            url="https://example.test/synthetic/sanctions",
        ),
        LinkRecord(
            src_id="company:demo-tideway",
            dst_id="domain:demo-tideway",
            relation="OPERATES",
            valid_from=now - timedelta(days=700),
            url="https://example.test/synthetic/domain",
        ),
    ]

    claims = [
        ClaimRecord(
            claim_id="clm-demo-01",
            entity_id="vessel:demo-sable",
            statement="AIS gap of 6 h begins while the vessel is inside the marked cable corridor area.",
            admiralty_source="B",
            admiralty_cred=2,
            independent_group_id="grp-ais-sar",
            snapshot_hash=hash_of("Synthetic AIS gap record"),
            ach_scores={"H1": "consistent", "H2": "inconsistent", "H3": "inconsistent"},
            tags=["ais_dark", "cable_proximity"],
            observed_at=ago(185),
            source_label="Synthetic AIS baseline",
            url="https://example.test/synthetic/ais-gap",
            **prov(
                "Synthetic AIS gap record",
                "AIS baseline",
                "AIS gap of 6 h begins inside the marked cable corridor area.",
                "Synthetic baseline; a gap can be coverage dropout, so it does not prove deception.",
            ),
        ),
        ClaimRecord(
            claim_id="clm-demo-02",
            entity_id="vessel:demo-sable",
            statement="Syndicated wire copy repeats the AIS gap report without new vessel data.",
            admiralty_source="C",
            admiralty_cred=3,
            independent_group_id="grp-ais-sar",
            snapshot_hash=hash_of("Synthetic syndicated wire copy"),
            ach_scores={"H1": "consistent", "H2": "inconsistent", "H3": "inconsistent"},
            tags=["ais_dark", "syndication"],
            observed_at=ago(165),
            source_label="Synthetic wire (syndicated)",
            url="https://example.test/synthetic/wire-copy",
            **prov(
                "Synthetic syndicated wire copy",
                "syndicated wire copy",
                "Wire copy repeats the AIS gap report without new vessel data.",
                "Syndicated copy shares an independent group with claim 01 and counts once.",
            ),
        ),
        ClaimRecord(
            claim_id="clm-demo-03",
            entity_id="vessel:demo-sable",
            statement="SAR detection matches the vessel during the AIS gap, 14 km from the marked cable corridor.",
            admiralty_source="B",
            admiralty_cred=3,
            independent_group_id="grp-sar",
            snapshot_hash=hash_of("Synthetic SAR detection record"),
            ach_scores={"H1": "consistent", "H2": "inconsistent", "H3": "consistent"},
            tags=["sar_detection", "cable_proximity", "unmatched_sar", "ai_assisted"],
            observed_at=ago(150),
            source_label="Synthetic SAR detection",
            url="https://example.test/synthetic/sar-detection",
            **prov(
                "Synthetic SAR detection record",
                "SAR detection with a vessel-matching classifier",
                "SAR detection matches the vessel during the AIS gap, 14 km from the marked cable corridor.",
                "SAR can confuse vessels, decoys, and sea clutter; the vessel match is probabilistic, not identification.",
                {
                    "model_version": "synthetic-sar-matcher-v0 (demo)",
                    "confidence": "0.62 similarity score in this exercise",
                    "fitness": "Illustrative only; not fit for real tasking or targeting.",
                },
            ),
        ),
        ClaimRecord(
            claim_id="clm-demo-04",
            entity_id="vessel:demo-sable",
            statement="Loitering and a possible ship-to-ship transfer pattern for 95 min near the corridor.",
            admiralty_source="B",
            admiralty_cred=2,
            independent_group_id="grp-gfw",
            snapshot_hash=hash_of("Synthetic loitering / STS record"),
            ach_scores={"H1": "consistent", "H2": "inconsistent", "H3": "n/a"},
            tags=["loitering_sts", "cable_proximity"],
            observed_at=ago(135),
            source_label="Synthetic GFW-style behavior record",
            url="https://example.test/synthetic/loitering-sts",
            **prov(
                "Synthetic loitering / STS record",
                "GFW-style vessel behavior record",
                "Loitering and a possible ship-to-ship transfer pattern for 95 min near the corridor.",
                "Loitering also matches fishing, waiting, or engine repair; intent is unproven.",
            ),
        ),
        ClaimRecord(
            claim_id="clm-demo-05",
            entity_id="company:demo-tideway",
            statement="Registered owner matches a synthetic sanctions listing created for this exercise (not a real OFAC record).",
            admiralty_source="B",
            admiralty_cred=2,
            independent_group_id="grp-finint",
            snapshot_hash=hash_of("Synthetic sanctions screening record"),
            ach_scores={"H1": "consistent", "H2": "inconsistent", "H3": "n/a"},
            tags=["sanctions_match"],
            observed_at=ago(110),
            source_label="Synthetic sanctions screen",
            url="https://example.test/synthetic/sanctions-match",
            **prov(
                "Synthetic sanctions screening record",
                "sanctions screening record (not OFAC or OpenSanctions)",
                "Registered owner matches a synthetic exercise listing.",
                "Exercise listing only; not a real designation and not a legal finding.",
            ),
        ),
        ClaimRecord(
            claim_id="clm-demo-06",
            entity_id="vessel:demo-sable",
            statement="Registry history shows no owner or name change in the 18 months before the gap.",
            admiralty_source="B",
            admiralty_cred=2,
            independent_group_id="grp-equasis",
            snapshot_hash=hash_of("Synthetic registry extract"),
            ach_scores={"H1": "n/a", "H2": "consistent", "H3": "consistent"},
            tags=["vessel_history"],
            observed_at=ago(420),
            source_label="Synthetic registry history",
            url="https://example.test/synthetic/registry-history",
            **prov(
                "Synthetic registry extract",
                "registry history extract",
                "Registry history shows no owner or name change in the 18 months before the gap.",
                "Registry updates lag and re-flagging can hide changes; absence of a change is not proof.",
            ),
        ),
    ]

    cases = [
        {
            "case_id": "case-demo-shadowfleet",
            "title": "Shadow-fleet cable proximity — synthetic exercise",
            "question": (
                "Is the sanctioned owner using MV SABLE HORIZON (synthetic) for an "
                "AIS-dark transfer near a submarine cable corridor?"
            ),
            "hypotheses": HYPOTHESES,
        }
    ]
    return {
        "entities": entities,
        "links": links,
        "snapshots": snapshots,
        "claims": claims,
        "cases": cases,
    }


def seed_demo_tradecraft(now: datetime) -> None:
    """Insert the synthetic tradecraft case and its environment state."""
    data = _build_tradecraft(now)
    upsert_entities("demo", data["entities"], now)
    upsert_links("demo", data["links"])
    upsert_snapshots("demo", data["snapshots"])
    upsert_claims("demo", data["claims"])
    upsert_ach_cases("demo", data["cases"], now)
    kp_observed = now - timedelta(minutes=3)
    set_environment_state(
        "demo",
        "kp",
        kp_observed,
        {
            "kind": "kp",
            "kp": 2.0,
            "observed_at": to_iso(kp_observed),
            "station": "synthetic",
            "threshold": KP_STORM_THRESHOLD,
            "storm": False,
        },
        source="swpc_kp",
        message="Synthetic quiet Kp for demo — not a live SWPC value.",
    )
    add_ingest_run(
        dataset="demo",
        source="swpc_kp",
        started_at=now,
        finished_at=now,
        status="ok",
        fetched=1,
        stored=0,
        message="Synthetic demo Kp — not a live SWPC value.",
        fetched_at=now,
        raw_observed_at=kp_observed,
    )
    seed_demo_part3(now)
