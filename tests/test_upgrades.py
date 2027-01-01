"""Tests for physical-event deduplication, grid-indexed exposure, PRAGMAs, and alert feedback."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from backend import db
from backend.exposure import _load_reference, _nearby, _nearby_from_grid, build_area_exposure
from backend.main import app
from backend.scoring import build_alerts_from_events


def _row(
    *,
    event_id: str,
    source: str,
    category: str,
    lat: float,
    lon: float,
    observed_at: datetime,
    raw: dict,
) -> dict:
    import json

    return {
        "id": event_id,
        "source": source,
        "source_name": source,
        "category": category,
        "title": f"{source} event",
        "summary": "",
        "lat": lat,
        "lon": lon,
        "observed_at": observed_at.isoformat(),
        "url": "",
        "location_precision": "point",
        "location_name": "Test Area",
        "scope": "local",
        "raw_json": json.dumps(raw),
    }


def test_sqlite_pragmas_configured():
    db.init_db()
    with db._connect() as conn:
        journal = conn.execute("PRAGMA journal_mode").fetchone()[0].lower()
        sync = conn.execute("PRAGMA synchronous").fetchone()[0]
        busy = conn.execute("PRAGMA busy_timeout").fetchone()[0]
    assert journal == "wal"
    assert sync == 1  # NORMAL
    assert busy >= 5000


def test_seismic_and_air_physical_deduplication():
    now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=timezone.utc)
    rows = [
        _row(
            event_id="ev-usgs-1",
            source="usgs_quake",
            category="seismic",
            lat=26.50,
            lon=56.20,
            observed_at=now - timedelta(seconds=20),
            raw={"mag": 4.2},
        ),
        _row(
            event_id="ev-emsc-1",
            source="emsc_quake",
            category="seismic",
            lat=26.55,
            lon=56.23,
            observed_at=now - timedelta(seconds=55),
            raw={"magnitude": 4.4},
        ),
        _row(
            event_id="ev-os-1",
            source="opensky",
            category="air",
            lat=27.00,
            lon=55.50,
            observed_at=now - timedelta(seconds=10),
            raw={"icao24": "abc123"},
        ),
        _row(
            event_id="ev-fi-1",
            source="adsb_fi",
            category="air",
            lat=27.01,
            lon=55.51,
            observed_at=now - timedelta(seconds=45),
            raw={"hex": "ABC123"},
        ),
    ]
    alerts = build_alerts_from_events(rows, now=now)
    # 2 physical events (1 seismic, 1 air) -> separated by >50 km -> 2 unconfirmed alerts, 1 event each
    assert len(alerts) == 2
    assert all(len(a["event_ids"]) == 1 for a in alerts)
    assert all(any("Collapsed 1 duplicate mirrored report" in r for r in a["rationale"]) for a in alerts)


def test_exposure_grid_matches_linear_scan():
    reference = _load_reference()
    ports = reference["layers"].get("ports") or []
    lat, lon, radius = 26.5, 56.2, 120.0
    expected = _nearby(lat, lon, ports, radius)
    actual = _nearby_from_grid(lat, lon, "ports", ports, radius)
    assert [(round(d, 4), r.get("name")) for d, r in actual] == [
        (round(d, 4), r.get("name")) for d, r in expected
    ]
    card = build_area_exposure(lat, lon, radius_km=radius, max_items=3)
    assert card["kind"] == "static_reference"


def test_alert_feedback_roundtrip_and_validation():
    client = TestClient(app)
    bad = client.post("/api/alerts/ALT-TEST/feedback?mode=live", json={"feedback": "bogus"})
    assert bad.status_code == 422

    saved = client.post(
        "/api/alerts/ALT-TEST/feedback?mode=live",
        json={"feedback": "useful", "note": "Verified on satellite"},
    )
    assert saved.status_code == 200
    body = saved.json()
    assert body["ok"] is True
    assert body["item"]["verdict"] == "useful"

    listing = client.get("/api/alerts/feedback?mode=live")
    assert listing.status_code == 200
    fb = listing.json()["feedback"]
    assert fb["ALT-TEST"]["verdict"] == "useful"
    assert fb["ALT-TEST"]["note"] == "Verified on satellite"
