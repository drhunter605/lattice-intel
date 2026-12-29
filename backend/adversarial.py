"""Adversarial AIS anomaly gate and deception cross-check.

Anomalies are tagged separately as `denied` (dropout, missing data) or
`injected` (tight loop, teleportation/impossible speed, displacement). Injected
anomalies are never called spoofing from the track alone. The gate cross-checks
regional GNSS interference (gpsjam + SWPC Kp) and still treats the result as an
early lead, not proof.
"""

from __future__ import annotations

import hashlib
import math
from datetime import datetime
from typing import Any

from .normalize import from_iso, to_iso, utcnow

EARTH_RADIUS_KM = 6371.0
DROPOUT_MINUTES = 120.0
MAX_PLAUSIBLE_KN = 45.0
DISPLACEMENT_KM = 20.0
TELEPORT_KM = 120.0
TIGHT_LOOP_RADIUS_KM = 2.0
KPLER_NOTE = (
    "Spoofing preceded sanction designation in 36.3% of Kpler's 2025–2026 sample "
    "(900+ vessels). Treat it as an early lead, not standalone proof."
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _anomaly_id(kind: str, track_id: str, from_time: str, to_time: str) -> str:
    digest = hashlib.sha1(f"{kind}|{track_id}|{from_time}|{to_time}".encode()).hexdigest()[:10]
    return f"ais-{digest}"


def detect_anomalies(
    points: list[dict[str, Any]],
    *,
    dropout_minutes: float = DROPOUT_MINUTES,
    max_plausible_kn: float = MAX_PLAUSIBLE_KN,
    displacement_km: float = DISPLACEMENT_KM,
    teleport_km: float = TELEPORT_KM,
    tight_loop_radius_km: float = TIGHT_LOOP_RADIUS_KM,
) -> list[dict[str, Any]]:
    """Find denied (dropout) and injected (impossible motion) AIS anomalies."""
    ordered = sorted(points, key=lambda p: (p["track_id"], int(p["point_seq"])))
    anomalies: list[dict[str, Any]] = []
    by_track: dict[str, list[dict[str, Any]]] = {}
    for point in ordered:
        by_track.setdefault(point["track_id"], []).append(point)

    for track_id, track in by_track.items():
        # Dropout: a long silence. This is denied data, not proof of spoofing.
        for prev, cur in zip(track, track[1:]):
            t0, t1 = from_iso(prev["observed_at"]), from_iso(cur["observed_at"])
            gap_min = (t1 - t0).total_seconds() / 60.0
            dist = haversine_km(prev["lat"], prev["lon"], cur["lat"], cur["lon"])
            if gap_min >= dropout_minutes:
                anomalies.append(
                    {
                        "anomaly_id": _anomaly_id("denied_dropout", track_id, prev["observed_at"], cur["observed_at"]),
                        "track_id": track_id,
                        "vessel_id": cur["vessel_id"],
                        "kind": "denied_dropout",
                        "category": "denied",
                        "from_time": prev["observed_at"],
                        "to_time": cur["observed_at"],
                        "distance_km": round(dist, 1),
                        "implied_speed_kn": round(dist / (gap_min / 60.0) / 1.852, 1) if gap_min else None,
                        "detail": f"AIS silent for {gap_min:.0f} min across {dist:.1f} km.",
                        "detected_at": cur["observed_at"],
                    }
                )
                continue
            hours = (t1 - t0).total_seconds() / 3600.0
            if hours <= 0:
                continue
            implied_kn = dist / (hours * 1.852)
            if dist >= teleport_km:
                kind = "injected_teleport"
                detail = f"Position jump of {dist:.1f} km in {gap_min:.1f} min implies {implied_kn:.0f} kn."
            elif dist >= displacement_km and implied_kn > max_plausible_kn:
                kind = "injected_displacement"
                detail = f"Displacement of {dist:.1f} km implies {implied_kn:.0f} kn, above the plausible limit."
            else:
                kind = ""
                detail = ""
            if kind:
                anomalies.append(
                    {
                        "anomaly_id": _anomaly_id(kind, track_id, prev["observed_at"], cur["observed_at"]),
                        "track_id": track_id,
                        "vessel_id": cur["vessel_id"],
                        "kind": kind,
                        "category": "injected",
                        "from_time": prev["observed_at"],
                        "to_time": cur["observed_at"],
                        "distance_km": round(dist, 1),
                        "implied_speed_kn": round(implied_kn, 1),
                        "detail": detail,
                        "detected_at": cur["observed_at"],
                    }
                )

        # Tight loop: at least four points held inside a tiny radius with path length.
        window = 4
        for idx in range(0, max(0, len(track) - window + 1)):
            run = track[idx : idx + window]
            lats = [p["lat"] for p in run]
            lons = [p["lon"] for p in run]
            center_lat = sum(lats) / len(lats)
            center_lon = sum(lons) / len(lons)
            max_radius = max(haversine_km(center_lat, center_lon, p["lat"], p["lon"]) for p in run)
            path = sum(
                haversine_km(a["lat"], a["lon"], b["lat"], b["lon"]) for a, b in zip(run, run[1:])
            )
            if max_radius <= tight_loop_radius_km and path >= tight_loop_radius_km * 2:
                t0, t1 = run[0]["observed_at"], run[-1]["observed_at"]
                anomalies.append(
                    {
                        "anomaly_id": _anomaly_id("injected_tight_loop", track_id, t0, t1),
                        "track_id": track_id,
                        "vessel_id": run[0]["vessel_id"],
                        "kind": "injected_tight_loop",
                        "category": "injected",
                        "from_time": t0,
                        "to_time": t1,
                        "distance_km": round(path, 1),
                        "implied_speed_kn": None,
                        "detail": f"Tight loop: {path:.1f} km of path held within {max_radius:.1f} km radius.",
                        "detected_at": t1,
                    }
                )
                break
    return anomalies


def evaluate_deception(
    claims: list[dict[str, Any]],
    anomalies: list[dict[str, Any]],
    *,
    links: list[dict[str, Any]] | None = None,
    gpsjam_state: dict[str, Any] | None = None,
    space_weather: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cross-check AIS anomalies with GNSS interference and harder evidence."""
    links = links or []
    space_weather = space_weather or {}
    gps_value = (gpsjam_state or {}).get("value") or {}
    gpsjam_active = bool(gps_value.get("active")) or bool(gps_value.get("interference_region_active"))
    kp_storm = bool(space_weather.get("suppress_outage_cues"))
    kp_status = space_weather.get("status", "unknown")
    interference_expected = gpsjam_active or kp_storm

    denied = [item for item in anomalies if item.get("category") == "denied"]
    injected = [item for item in anomalies if item.get("category") == "injected"]
    vessel_ids = {item["vessel_id"] for item in anomalies if item.get("vessel_id")}
    sar_unmatched = any("unmatched_sar" in (claim.get("tags") or []) for claim in claims)
    sanctions_hit = any("sanctions_match" in (claim.get("tags") or []) for claim in claims) or any(
        link.get("relation") == "SANCTIONED_BY"
        and (link.get("src_id") in vessel_ids or link.get("dst_id") in vessel_ids)
        for link in links
    )
    # The demo links sanctions to the owner, not the vessel directly.
    if not sanctions_hit and vessel_ids:
        owner_ids = {
            link["src_id"]
            for link in links
            if link.get("dst_id") in vessel_ids and link.get("relation") in {"OWNS", "OPERATES"}
        }
        sanctions_hit = any(
            link.get("relation") == "SANCTIONED_BY"
            and (link.get("src_id") in owner_ids or link.get("dst_id") in owner_ids)
            for link in links
        )

    reasons = [
        f"gpsjam: {'active' if gpsjam_active else 'not active'}",
        f"SWPC Kp: {kp_status} (storm={kp_storm})",
    ]
    missing: list[str] = []
    if injected:
        reasons.append(f"{len(injected)} injected anomaly signal(s): {', '.join(sorted({a['kind'] for a in injected}))}.")
    if denied:
        reasons.append(f"{len(denied)} denied/dropout gap(s) tagged separately; dropout alone is not deception.")
    if sar_unmatched:
        reasons.append("Unmatched SAR detection is present.")
    else:
        missing.append("unmatched SAR detection")
    if sanctions_hit:
        reasons.append("Sanctions link or claim is present for the vessel or owner.")
    else:
        missing.append("sanctions link or claim")

    if not anomalies:
        status, triggered, classification = "clear", False, "no_anomaly"
        message = "No AIS anomaly is stored for this dataset."
    elif interference_expected:
        status, triggered, classification = "interference_affected", False, "interference_affected"
        message = (
            "AIS anomaly sits inside an active GNSS-interference window (gpsjam or SWPC Kp storm). "
            "Downgrade to interference_affected and recheck when conditions clear."
        )
    elif not injected:
        # Only dropout or unknown anomaly kinds: never call it spoofing.
        status, triggered, classification = "dropout_only", False, "denied_dropout"
        message = "Only denied/dropout anomalies are present. This is missing data, not evidence of deception."
    elif injected and sar_unmatched and sanctions_hit:
        status, triggered, classification = "high_priority_review", True, "suspected_deception_lead"
        message = (
            "Injected AIS motion outside active gpsjam/SWPC interference, plus unmatched SAR and a "
            "sanctions hit. Flag for high-priority human review. This is an early lead, not proof of intent."
        )
    else:
        status, triggered, classification = "partial", False, "insufficient_for_high_review"
        message = "Injected AIS anomaly is outside interference, but the cross-check is incomplete: " + ", ".join(missing) + "."

    return {
        "id": "deception-check",
        "name": "AIS deception cross-check",
        "status": status,
        "triggered": triggered,
        "classification": classification,
        "priority": "high" if status == "high_priority_review" else "normal",
        "anomalies_total": len(anomalies),
        "denied_count": len(denied),
        "injected_count": len(injected),
        "denied_kinds": sorted({item["kind"] for item in denied}),
        "injected_kinds": sorted({item["kind"] for item in injected}),
        "interference": {
            "expected": interference_expected,
            "gpsjam_active": gpsjam_active,
            "kp_storm": kp_storm,
            "kp_status": kp_status,
            "reasons": reasons[:2],
        },
        "sar_unmatched": sar_unmatched,
        "sanctions_hit": sanctions_hit,
        "missing": missing,
        "not_proof": True,
        "kpler_note": KPLER_NOTE,
        "message": message,
        "reasons": reasons,
    }
