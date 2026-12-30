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
