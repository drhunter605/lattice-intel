from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from backend.connectors.base import ConnectorResult
from backend.main import app
from backend.models import NormalizedEvent
from backend.normalize import utcnow

REQUIRED_FIELDS = ("source", "observed_at", "freshness_seconds", "confidence_tier", "url")


@pytest.fixture()
def client(isolated_db):
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_demo_overview_has_one_multi_source_alert_and_required_fields(client):
    response = client.get("/api/overview?mode=demo")
    assert response.status_code == 200
    data = response.json()
    assert data["mode"] == "demo"
    assert data["metrics"]["raw_events_24h"] == 7
    assert data["metrics"]["multi_source_alerts"] == 1
    assert len(data["alerts"]) == 1
    assert len(data["signals"]) == 2

    alert = data["alerts"][0]
    assert alert["tier"] == "multi-source"
    assert alert["score"] == 93
    assert alert["region_id"] == "hormuz"
    assert all(item["region_id"] == "hormuz" for item in data["alerts"] + data["signals"])
    assert len(alert["events"]) == 5
    assert alert["source_names"] == [
        "NASA FIRMS",
        "GDELT DOC 2.0",
        "Georgia Tech IODA",
        "USGS Earthquake Catalog",
    ]
    for event in alert["events"]:
        for field in REQUIRED_FIELDS:
            assert field in event
        assert event["url"].startswith("https://")
        assert event["confidence_tier"] == "unconfirmed"
    assert any("Synthetic demo dataset" in gap for gap in data["data_gaps"])
    assert all(alert["tier"] == "unconfirmed" for alert in data["signals"])


def test_overview_backfills_region_id_for_old_alert_rows(client, isolated_db):
    first = client.get("/api/overview?mode=demo").json()
    assert first["alerts"][0]["region_id"] == "hormuz"
    conn = isolated_db._connect()
    try:
        conn.execute("UPDATE alerts SET region_id = '' WHERE dataset = 'demo'")
        conn.commit()
    finally:
        conn.close()
    second = client.get("/api/overview?mode=demo").json()
    assert all(item["region_id"] == "hormuz" for item in second["alerts"] + second["signals"])


def test_brief_and_markdown_download(client):
    response = client.get("/api/brief?mode=demo")
    assert response.status_code == 200
    brief = response.json()
    assert [section["id"] for section in brief["sections"]] == [
        "bluf",
        "pir",
        "alerts",
        "signals",
        "health",
        "next",
    ]
    assert brief["classification"] == "PUBLIC SOURCES ONLY / SYNTHETIC DEMO DATA"
    assert "Daily Fusion Brief" in brief["markdown"]
    assert "This is a collection cue, not an attribution." in brief["markdown"]
    assert "Synthetic demo dataset" in brief["markdown"]
    assert "**Method.**" in brief["markdown"]
    assert brief["word_count"] < 900

    download = client.get("/api/brief.md?mode=demo")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("text/markdown")
    assert "attachment" in download.headers["content-disposition"]
    assert download.text.startswith("# Daily Fusion Brief")


def test_invalid_mode_is_rejected(client):
    assert client.get("/api/overview?mode=classified").status_code == 422
    assert client.get("/api/brief?mode=other").status_code == 422


def test_live_ingest_normalizes_scores_and_records_data_gaps(client, monkeypatch):
    now = utcnow()

    def fake_firms(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 thermal cluster",
            events=[
                NormalizedEvent(
                    source="firms_viirs",
                    external_id="test:firms",
                    category="thermal",
                    title="Test VIIRS cluster",
                    summary="Possible fire, flare, or industrial heat.",
                    lat=26.57,
                    lon=56.38,
                    observed_at=now - timedelta(minutes=20),
                    url="https://example.test/firms",
                    location_precision="point",
                    raw={"hotspots": 4},
                )
            ],
        )

    def fake_usgs(_client, _now):
        return ConnectorResult(status="empty", message="No earthquakes in lookback.")

    def fake_gdelt(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="1 wire item",
            events=[
                NormalizedEvent(
                    source="gdelt_doc",
                    external_id="test:gdelt",
                    category="news",
                    title="Test wire item",
                    summary="AOI-scoped wire signal.",
                    observed_at=now - timedelta(minutes=10),
                    url="https://example.test/wire",
                    location_precision="aoi",
                )
            ],
        )

    def fake_ioda(_client, _now):
        return ConnectorResult(status="skipped", message="IODA unavailable in test.")

    def fake_swpc(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=2,
            message="Kp 6.00 at test time (storm; threshold 5).",
            data={
                "kind": "kp",
                "kp": 6.0,
                "observed_at": now.isoformat().replace("+00:00", "Z"),
                "station": "planetary",
                "threshold": 5.0,
                "storm": True,
            },
        )

    monkeypatch.setattr(
        "backend.ingest.CONNECTORS",
        [
            ("firms_viirs", fake_firms),
            ("usgs_quake", fake_usgs),
            ("gdelt_doc", fake_gdelt),
            ("ioda", fake_ioda),
            ("swpc_kp", fake_swpc),
        ],
    )
    response = client.post("/api/ingest")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    statuses = {item["source"]: item["status"] for item in payload["summary"]["connectors"]}
    assert statuses == {
        "firms_viirs": "ok",
        "usgs_quake": "empty",
        "gdelt_doc": "ok",
        "ioda": "skipped",
        "swpc_kp": "ok",
    }
    assert payload["summary"]["events_24h"] == 2
    assert payload["summary"]["multi_source_alerts"] == 1

    live = payload["overview"]
    assert live["mode"] == "live"
    assert len(live["alerts"]) == 1
    assert live["alerts"][0]["tier"] == "multi-source"
    assert live["alerts"][0]["region_id"] == "hormuz"
    # thermal 24 + news 16 + convergence 14 + recency 8 = 62 (no proximity: one point)
    assert live["alerts"][0]["score"] == 62
    assert any("Georgia Tech IODA — IODA unavailable in test." in gap for gap in live["data_gaps"])

    brief = client.get("/api/brief?mode=live").json()
    assert "LIVE PUBLIC FEEDS" in brief["classification"]
    assert "Georgia Tech IODA" in brief["markdown"]

    events = client.get("/api/events?mode=live").json()
    assert events["count"] == 2
    assert events["mode"] == "live"

    # The storm Kp reading is stored and activates the space-weather suppression filter.
    live_tradecraft = client.get("/api/tradecraft?mode=live").json()
    assert live_tradecraft["space_weather"]["status"] == "storm"
    assert live_tradecraft["space_weather"]["kp"] == 6.0
    assert live_tradecraft["space_weather"]["synthetic"] is False
    space_trigger = next(t for t in live_tradecraft["triggers"] if t["id"] == "space-ew-filter")
    assert space_trigger["filter_active"] is True
    assert space_trigger["suppressed_cues"] == ["gnss_jamming", "outage"]
    # No keyed maritime/finance tradecraft feeds exist: live case must stay absent.
    assert live_tradecraft["case"] is None
    assert any("No live tradecraft records" in gap for gap in live_tradecraft["gaps"])


def test_live_source_health_includes_success_age_failure_and_stale(client, isolated_db, monkeypatch):
    now = utcnow()
    isolated_db.add_ingest_run(
        "live", "firms_viirs",
        now - timedelta(hours=3, minutes=1), now - timedelta(hours=3),
        "ok", 1, 1, "Old FIRMS success.",
    )
    isolated_db.add_ingest_run(
        "live", "firms_viirs",
        now - timedelta(minutes=50), now - timedelta(minutes=49),
        "error", 0, 0, "FIRMS HTTP 503 service unavailable.",
    )
    isolated_db.add_ingest_run(
        "live", "usgs_quake",
        now - timedelta(minutes=15), now - timedelta(minutes=14),
        "empty", 0, 0, "No earthquakes in lookback.",
    )
    isolated_db.add_ingest_run(
        "live", "gdelt_doc",
        now - timedelta(hours=4, minutes=30), now - timedelta(hours=4, minutes=20),
        "error", 0, 0, "Old GDELT failure.",
    )
    isolated_db.add_ingest_run(
        "live", "gdelt_doc",
        now - timedelta(hours=4, minutes=1), now - timedelta(hours=4),
        "ok", 1, 1, "Old GDELT success.",
    )
    isolated_db.add_ingest_run(
        "live", "nga_msi",
        now - timedelta(minutes=30), now - timedelta(minutes=29),
        "error", 0, 0,
        'NGA MSI returned HTTP 503: <!DOCTYPE html> <html><head>'
        '<style>body{color:red}</style><title>Maint</title></head><body>Down</body></html>',
    )
    monkeypatch.setattr(
        "backend.ingest.CONNECTORS",
        [
            ("firms_viirs", lambda *_: None),
            ("usgs_quake", lambda *_: None),
            ("gdelt_doc", lambda *_: None),
            ("nga_msi", lambda *_: None),
        ],
    )

    live = client.get("/api/overview?mode=live").json()
    sources = {source["id"]: source for source in live["sources"]}

    firms = sources["firms_viirs"]
    assert firms["latest_run"]["status"] == "error"
    assert firms["health"]["last_success_status"] == "ok"
    assert firms["health"]["last_success_at"] is not None
    assert firms["health"]["data_age_seconds"] >= 3 * 3600
    assert firms["health"]["stale"] is True
    assert "No successful poll" in firms["health"]["stale_reason"]
    assert firms["health"]["failure_reason"] == "FIRMS HTTP 503 service unavailable."
    assert firms["health"]["last_failure_status"] == "error"

    usgs = sources["usgs_quake"]
    assert usgs["health"]["last_success_status"] == "empty"
    assert usgs["health"]["data_age_seconds"] >= 14 * 60
    assert usgs["health"]["stale"] is False
    assert usgs["health"]["failure_reason"] == ""

    gdelt = sources["gdelt_doc"]
    assert gdelt["latest_run"]["status"] == "ok"
    assert gdelt["health"]["stale"] is True
    assert gdelt["health"]["data_age_seconds"] >= 4 * 3600
    # An older failure is history, not the current failure reason.
    assert gdelt["health"]["last_failure_status"] == "error"
    assert gdelt["health"]["last_failure_at"] is not None
    assert gdelt["health"]["failure_reason"] == ""

    nga = sources["nga_msi"]
    assert nga["latest_run"]["status"] == "error"
    assert nga["health"]["failure_reason"] == "NGA MSI returned HTTP 503: Maint Down"
    assert "<" not in nga["health"]["failure_reason"]
    assert "color:red" not in nga["health"]["failure_reason"]
    assert nga["health"]["stale"] is False

    unused = sources["emsc_quake"]
    assert unused["health"]["last_success_at"] is None
    assert unused["health"]["data_age_seconds"] is None
    assert unused["health"]["stale"] is False

    gaps = live["data_gaps"]
    assert any("NASA FIRMS" in gap and "HTTP 503" in gap and "Stale" in gap for gap in gaps)
    assert any(gap.startswith("GDELT DOC 2.0 — stale:") for gap in gaps)
    assert not any(gap.startswith("USGS Earthquake Catalog") for gap in gaps)
    nga_gap = next(gap for gap in gaps if gap.startswith("NGA Maritime Safety Information"))
    assert "Maint Down" in nga_gap
    assert "<!DOCTYPE" not in nga_gap and "<html" not in nga_gap
    assert "color:red" not in nga_gap
    stale_firms = next(gap for gap in gaps if gap.startswith("NASA FIRMS"))
    assert "last success" in stale_firms and "Z)" not in stale_firms
    stale_gdelt = next(gap for gap in gaps if gap.startswith("GDELT DOC 2.0"))
    assert "last success" in stale_gdelt and "Z)" not in stale_gdelt

    brief = client.get("/api/brief?mode=live").json()
    health_section = next(section for section in brief["sections"] if section["id"] == "health")
    brief_firms = next(run for run in health_section["runs"] if run["source"] == "firms_viirs")
    assert brief_firms["stale"] is True
    assert brief_firms["data_age_seconds"] is not None
    assert "Last success" in brief["markdown"]
    assert "| NASA FIRMS | error |" in brief["markdown"]
    assert "| stale |" in brief["markdown"]
    assert "| NGA Maritime Safety Information | error |" in brief["markdown"]
    assert "Maint Down" in brief["markdown"]
    assert "<!DOCTYPE" not in brief["markdown"] and "<html" not in brief["markdown"]
    assert "color:red" not in brief["markdown"]


def test_demo_tradecraft_endpoint(client):
    response = client.get("/api/tradecraft?mode=demo")
    assert response.status_code == 200
    data = response.json()
    assert data["synthetic"] is True
    assert data["case"]["case_id"] == "case-demo-shadowfleet"
    assert data["gate"]["passes"] is True
    assert len(data["claims"]) == 6
    assert data["space_weather"]["status"] == "quiet"
    shadow = next(t for t in data["triggers"] if t["id"] == "shadow-fleet")
    assert shadow["triggered"] is True
    assert all("snapshot_hash" in claim and "admiralty_source" in claim for claim in data["claims"])
    assert client.get("/api/tradecraft?mode=bad").status_code == 422


def test_snapshot_api_capture_metadata_and_validation(client):
    payload = {
        "url": "https://example.test/evidence",
        "text": "Captured evidence text for the API test.",
        "official_status": "Synthetic test — not official",
        "forgeability": "Low for test",
    }
    created = client.post("/api/snapshots?mode=live", json=payload)
    assert created.status_code == 201
    snapshot = created.json()
    snapshot_hash = snapshot["snapshot_hash"]
    assert len(snapshot_hash) == 64
    assert snapshot["hash_verified"] is True
    assert snapshot["official_status"] == "Synthetic test — not official"

    meta = client.get(f"/api/snapshots/{snapshot_hash}?mode=live")
    assert meta.status_code == 200
    assert meta.json()["snapshot_hash"] == snapshot_hash
    raw = client.get(f"/api/snapshots/{snapshot_hash}/content?mode=live")
    assert raw.status_code == 200
    assert raw.text == payload["text"]
    assert raw.headers["content-type"].startswith("text/plain")

    # Snapshots are dataset-scoped; the demo dataset must not see the live capture.
    assert client.get(f"/api/snapshots/{snapshot_hash}?mode=demo").status_code == 404
    assert client.get(f"/api/snapshots/{'0' * 64}?mode=live").status_code == 404

    assert client.post("/api/snapshots?mode=live", json={"url": "file:///etc/passwd", "text": "x"}).status_code == 400
    assert client.post("/api/snapshots?mode=live", json={"url": "http://127.0.0.1:9/private"}).status_code == 400
    assert client.post("/api/snapshots?mode=wrong", json=payload).status_code == 422

    # The live tradecraft payload must not expose raw snapshot bytes.
    live = client.get("/api/tradecraft?mode=live").json()
    assert any(item["snapshot_hash"] == snapshot_hash for item in live["snapshots"])
    assert all("content" not in item for item in live["snapshots"])


def test_ingest_rejects_overlapping_run(client, isolated_db):
    import backend.main as main_module

    assert main_module._ingest_lock.acquire(blocking=False)
    try:
        response = client.post("/api/ingest")
    finally:
        main_module._ingest_lock.release()
    assert response.status_code == 409
    assert "already running" in response.json()["detail"]


def test_background_ingest_job_reports_progress_and_finishes(client, isolated_db, monkeypatch):
    import time as _time

    def fake_empty(_client, _now):
        _time.sleep(0.05)
        return ConnectorResult(status="empty", fetched=0, message="No events in test.")

    monkeypatch.setattr(
        "backend.ingest.CONNECTORS",
        [("usgs_quake", fake_empty), ("ioda", fake_empty)],
    )
    monkeypatch.setattr(
        "backend.ingest.run_part7_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    monkeypatch.setattr(
        "backend.ingest.run_part8_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    monkeypatch.setattr(
        "backend.ingest.run_part9_analysis",
        lambda dataset, now: {"promoted_alerts": [], "suppressed_alerts": []},
    )
    started = client.post("/api/ingest/start")
    assert started.status_code == 200
    assert started.json()["job"]["status"] in ("running", "done")
    status = started.json()["job"]
    deadline = _time.time() + 10
    while _time.time() < deadline and status["status"] == "running":
        _time.sleep(0.05)
        status = client.get("/api/ingest/status").json()["job"]
    assert status["status"] == "done"
    assert status["done"] == 2
    assert status["total"] == 2
    assert len(status["summary"]["connectors"]) == 2


def test_optional_password_gate(client, isolated_db, monkeypatch):
    import base64

    monkeypatch.setenv("LATTICE_ACCESS_PASSWORD", "open-sesame")
    # A password alone does not lock the site. The login needs an explicit opt-in.
    assert client.get("/api/overview?mode=live").status_code == 200
    monkeypatch.setenv("LATTICE_REQUIRE_LOGIN", "1")
    assert client.get("/api/overview?mode=live").status_code == 401
    assert client.get("/").status_code == 401
    assert client.get("/api/health").status_code == 200
    good = base64.b64encode(b"lattice:open-sesame").decode("ascii")
    assert client.get(
        "/api/overview?mode=live", headers={"Authorization": f"Basic {good}"}
    ).status_code == 200
    bad = base64.b64encode(b"lattice:wrong").decode("ascii")
    assert client.get(
        "/api/overview?mode=live", headers={"Authorization": f"Basic {bad}"}
    ).status_code == 401
