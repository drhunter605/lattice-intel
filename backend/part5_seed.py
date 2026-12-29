"""Synthetic Part 5 demo cases. Every candidate is labelled 'Synthetic —'.

These cases exercise the join patterns and guardrails. They are not live
records, not claims, and not evidence of wrongdoing.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .normalize import to_iso, utcnow


def _ts(hours_ago: float, now: datetime) -> str:
    return to_iso(now - timedelta(hours=hours_ago))


def _record(
    plane: str,
    source: str,
    source_name: str,
    group: str,
    detail: str,
    now: datetime,
    hours_ago: float = 6.0,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "plane": plane,
        "source": source,
        "source_name": source_name,
        "independent_group_id": group,
        "detail": f"Synthetic — {detail}",
        "observed_at": _ts(hours_ago, now),
        **extra,
    }


def build_demo_join_cases(now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    cases: list[dict[str, Any]] = [
        {
            "case_id": "mosaic-demo-testbed-01",
            "pattern": "testbed",
            "title": "Synthetic — Testbed spectrum, solicitation, and aircraft track",
            "summary": "Synthetic — A short-range spectrum test filing, a range-services solicitation, an FAA registry row, and a community ADS-B track overlap in radius and time.",
            "targets": [
                {"type": "facility", "name": "Synthetic — Test Range T-01", "identifier": "DEMO-FAC-T01"},
                {"type": "spectrum", "name": "Synthetic — 4.4 GHz test band STA", "identifier": "DEMO-CALL-T01"},
                {"type": "aircraft", "name": "Synthetic — Aircraft N-DEMO1", "identifier": "N-DEMO1 / Mode S DEMO01"},
            ],
            "join_keys": ["geo_radius", "date_window", "mode_s_hex", "n_number"],
            "registry_links": ["DEMO01", "N-DEMO1"],
            "planes": [
                _record("bureaucracy", "fcc_els_eas", "FCC ELS / EAS", "syn-fcc-01", "Form 442 STA for a 4.4 GHz test band, <= 6 months, at Test Range T-01.", now, 10),
                _record("bureaucracy", "sam_gov", "SAM.gov Contract Awards API", "syn-sam-01", "Range telemetry services solicitation near Test Range T-01.", now, 9),
                _record("movement", "faa_aircraft_registry", "FAA Aircraft Registry", "syn-faa-01", "FAA registry row maps N-DEMO1 to a demo owner and Mode S DEMO01.", now, 7),
                _record("movement", "adsb_lol", "adsb.lol (Part 4 reference)", "syn-adsb-01", "Community track for Mode S DEMO01 inside the range radius and date window.", now, 1, reference_only=True),
            ],
        },
        {
            "case_id": "mosaic-demo-facility-01",
            "pattern": "facility_output",
            "title": "Synthetic — Facility output vs permit activity",
            "summary": "Synthetic — TEMPO NO2, VNP46A2 radiance, and EIA-930 load rise together at one lat/lon and hour/day while the EPA ECHO permit record stays in compliance.",
            "targets": [
                {"type": "facility", "name": "Synthetic — Facility F-01", "identifier": "DEMO-PERMIT-F01"},
                {"type": "company", "name": "Synthetic — Demo Petrochemical Ltd", "identifier": "DEMO-LEI-F01"},
            ],
            "join_keys": ["lat_lon", "hour_day", "permit_id"],
            "vnp46_quality_flag": 0,
            "planes": [
                _record("physics", "nasa_tempo", "NASA TEMPO", "syn-tempo-01", "Hourly NO2 grid cell over Facility F-01.", now, 4),
                _record("physics", "black_marble", "NASA Black Marble VNP46A2", "syn-bm-01", "Night radiance tile over Facility F-01; Mandatory_Quality_Flag 0 (good).", now, 12),
                _record("physics", "eia_v2", "EIA API v2", "syn-eia-01", "Regional EIA-930 load curve for the same hour/day.", now, 4),
                _record("bureaucracy", "epa_echo", "EPA ECHO REST", "syn-echo-01", "Permit DEMO-PERMIT-F01, compliance status current, no violation date.", now, 30),
            ],
        },
        {
            "case_id": "mosaic-demo-closure-01",
            "pattern": "closure_corridor",
            "title": "Synthetic — Closure corridor, NOTAM, and AIS/SAR dropout",
            "summary": "Synthetic — An NGA MSI warning and an active N/R/C NOTAM share a polygon and valid time with a Part 2 AIS/SAR dropout on a demo vessel.",
            "targets": [
                {"type": "infrastructure", "name": "Synthetic — Corridor C-01", "identifier": "DEMO-CORR-C01"},
                {"type": "vessel", "name": "Synthetic — MV DEMO SPIRIT", "identifier": "DEMO-IMO-C01"},
            ],
            "join_keys": ["polygon", "valid_time"],
            "notam_status": "active",
            "planes": [
                _record("bureaucracy", "nga_msi", "NGA Maritime Safety Information", "syn-nga-01", "MSI warning DEMO-W01 covers polygon C-01 for the valid window. 10 U.S.C. 456/425 disclaimer applies.", now, 5),
                _record("bureaucracy", "faa_nms", "FAA NMS API", "syn-notam-01", "N/R/C NOTAM DEMO-N01 is active over the same polygon and valid time.", now, 5),
                _record("movement", "part3_ais_gate", "Part 3 AIS gate", "syn-ais-01", "AIS dropout (denied) for MV DEMO SPIRIT inside the corridor; not proof of spoofing.", now, 3),
                _record("movement", "part3_sar", "Part 2/3 SAR reference", "syn-sar-01", "Unmatched SAR observation matches the demo vessel window.", now, 2),
            ],
        },
        {
            "case_id": "mosaic-demo-evasion-01",
            "pattern": "evasion_chain",
            "title": "Synthetic — Ownership chain, dark AIS, and SAR match",
            "summary": "Synthetic — Fuzzy-name screening hits, a demo LEI/IMO link, dark AIS, and a SAR match connect a demo vessel and company. BIS 50% rule tracing stays active while the rule is suspended.",
            "targets": [
                {"type": "vessel", "name": "Synthetic — MV DEMO HORIZON", "identifier": "DEMO-IMO-E01"},
                {"type": "company", "name": "Synthetic — Tideway Demo Holdings", "identifier": "DEMO-LEI-E01"},
            ],
            "join_keys": ["fuzzy_name", "lei_imo", "dark_ais_sar"],
            "bis_rule_note": "BIS 50% Affiliates Rule suspended through 2027-01-10 (FR Doc. 2026-22793); ownership graph tracing continues.",
            "planes": [
                _record("ownership", "trade_gov_csl", "Trade.gov Consolidated Screening List", "syn-csl-01", "Fuzzy-name score for Synthetic — Tideway Demo Holdings.", now, 20),
                _record("ownership", "uk_sanctions_list", "UK Sanctions List", "syn-uksl-01", "Fuzzy-name row keyed on Unique ID DEMO-UKSL-01.", now, 20),
                _record("ownership", "part2_ofac_opensanctions", "OFAC / OpenSanctions (Part 2 reference)", "syn-ofac-01", "Synthetic screening row in the demo case, not a real designation.", now, 20, reference_only=True),
                _record("movement", "part3_ais_gate", "Part 3 AIS gate", "syn-dark-ais-01", "Dark AIS gap tags as denied dropout only; not injected motion.", now, 4),
                _record("movement", "part3_sar", "Part 2/3 SAR reference", "syn-sar-e01", "SAR match on demo hull footprint.", now, 3),
            ],
        },
        {
            "case_id": "mosaic-demo-early-01",
            "pattern": "early_build",
            "title": "Synthetic — H3 build changeset, imagery delta, and permit",
            "summary": "Synthetic — An ohsome changeset and a Sentinel-1/2 change on one H3 cell line up with an EPA ECHO permit and a SAM.gov award.",
            "targets": [
                {"type": "infrastructure", "name": "Synthetic — H3 Build Site E-01", "identifier": "DEMO-H3-E01"},
                {"type": "company", "name": "Synthetic — Demo Construction Co", "identifier": "DEMO-LEI-B01"},
            ],
            "join_keys": ["h3_cell", "changeset_ts"],
            "vnp46_quality_flag": 0,
            "planes": [
                _record("physics", "ohsome_v2", "HeiGIT ohsome 2.0", "syn-ohsome-01", "OSM changeset adds a new access road and pad on H3 cell DEMO-H3-CELL.", now, 16),
                _record("physics", "part1_sentinel", "Sentinel-1/2 (Part 1/4 reference)", "syn-sentinel-01", "Imagery delta shows ground clearing on the same H3 cell and changeset window.", now, 12, reference_only=True),
                _record("physics", "black_marble", "NASA Black Marble VNP46A2", "syn-bm-e01", "Radiance increase; Mandatory_Quality_Flag 0 (good).", now, 12),
                _record("bureaucracy", "epa_echo", "EPA ECHO REST", "syn-echo-e01", "Permit record for the build site footprint.", now, 24),
                _record("bureaucracy", "sam_gov", "SAM.gov Contract Awards API", "syn-award-e01", "Contract award for site preparation near the H3 cell.", now, 18),
            ],
        },
        {
            "case_id": "mosaic-demo-testbed-echo-01",
            "pattern": "testbed",
            "title": "Synthetic — Testbed solicitation echo only",
            "summary": "Synthetic — Two procurement records repeat the same solicitation. Echo syndication does not count as a second plane.",
            "targets": [
                {"type": "facility", "name": "Synthetic — Facility T-02", "identifier": "DEMO-FAC-T02"},
            ],
            "join_keys": ["geo_radius", "date_window"],
            "planes": [
                _record("bureaucracy", "sam_gov", "SAM.gov Contract Awards API", "syn-echo-02", "Solicitation record near Facility T-02.", now, 8),
                _record("bureaucracy", "usaspending", "USAspending.gov", "syn-echo-02", "Duplicate record echoing the SAM.gov solicitation.", now, 8, echo_of="sam_gov"),
            ],
        },
        {
            "case_id": "mosaic-demo-facility-sza-01",
            "pattern": "facility_output",
            "title": "Synthetic — Facility output under high solar zenith angle",
            "summary": "Synthetic — Radiance and permit records converge, but the Black Marble quality flag is 2 (solar zenith angle 102-108 degrees).",
            "targets": [
                {"type": "facility", "name": "Synthetic — Facility F-02", "identifier": "DEMO-PERMIT-F02"},
            ],
            "join_keys": ["lat_lon", "hour_day", "permit_id"],
            "vnp46_quality_flag": 2,
            "planes": [
                _record("physics", "black_marble", "NASA Black Marble VNP46A2", "syn-bm-02", "Radiance spike with Mandatory_Quality_Flag 2 (SZA 102-108 deg).", now, 10),
                _record("bureaucracy", "epa_echo", "EPA ECHO REST", "syn-echo-03", "Permit DEMO-PERMIT-F02 is current.", now, 30),
            ],
        },
        {
            "case_id": "mosaic-demo-facility-kp-01",
            "pattern": "facility_output",
            "title": "Synthetic — Facility output during Kp spike",
            "summary": "Synthetic — NO2 and permit records converge while the SWPC Kp index is 6.0, so the mundane-cause filter holds the case.",
            "targets": [
                {"type": "facility", "name": "Synthetic — Facility F-03", "identifier": "DEMO-PERMIT-F03"},
            ],
            "join_keys": ["lat_lon", "hour_day", "permit_id"],
            "kp_index": 6.0,
            "planes": [
                _record("physics", "nasa_tempo", "NASA TEMPO", "syn-tempo-03", "NO2 reading over Facility F-03 during a Kp spike.", now, 4),
                _record("bureaucracy", "epa_echo", "EPA ECHO REST", "syn-echo-04", "Permit DEMO-PERMIT-F03 is current.", now, 30),
            ],
        },
        {
            "case_id": "mosaic-demo-closure-replaced-01",
            "pattern": "closure_corridor",
            "title": "Synthetic — Closure corridor with replaced NOTAM",
            "summary": "Synthetic — An NGA warning and AIS dropout overlap, but the N/R/C NOTAM is replaced.",
            "targets": [
                {"type": "infrastructure", "name": "Synthetic — Corridor C-02", "identifier": "DEMO-CORR-C02"},
            ],
            "join_keys": ["polygon", "valid_time"],
            "notam_status": "replaced",
            "planes": [
                _record("bureaucracy", "nga_msi", "NGA Maritime Safety Information", "syn-nga-02", "MSI warning DEMO-W02 covers polygon C-02.", now, 6),
                _record("bureaucracy", "faa_nms", "FAA NMS API", "syn-notam-02", "NOTAM DEMO-N02 replaced by a later notice.", now, 2),
                _record("movement", "part3_ais_gate", "Part 3 AIS gate", "syn-ais-02", "AIS dropout inside Corridor C-02.", now, 3),
            ],
        },
        {
            "case_id": "mosaic-demo-early-window-01",
            "pattern": "early_build",
            "title": "Synthetic — Build site during maintenance and wind window",
            "summary": "Synthetic — An OSM changeset and a SAM.gov award overlap during a regional maintenance window with high wind.",
            "targets": [
                {"type": "infrastructure", "name": "Synthetic — Build Site E-02", "identifier": "DEMO-H3-E02"},
            ],
            "join_keys": ["h3_cell", "changeset_ts"],
            "maintenance_window": True,
            "regional_wind": True,
            "planes": [
                _record("physics", "ohsome_v2", "HeiGIT ohsome 2.0", "syn-ohsome-02", "OSM changeset on H3 cell DEMO-H3-CELL-02 during a maintenance window.", now, 15),
                _record("bureaucracy", "sam_gov", "SAM.gov Contract Awards API", "syn-award-02", "Award record near the same H3 cell.", now, 20),
            ],
        },
    ]
    for case in cases:
        case["synthetic"] = True
        case["intent_asserted"] = False
        case["provenance_note"] = "Synthetic drill record — draft lead only; no ICS 206-01 claim is stored."
    return cases
