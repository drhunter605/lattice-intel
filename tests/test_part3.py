"""Part 3 tests: adapters, provenance, OPSEC, ER, AIS gate, triggers, hub API."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.adapters import (
    ADAPTERS,
    connector_stub_payload,
    hard_gap_payload,
    load_private_layer,
)
from backend.adversarial import detect_anomalies, evaluate_deception
from backend.db import (
    add_ingest_run,
    add_quarantine,
    list_entities,
    list_er_clusters,
    list_er_matches,
    list_quarantine,
    prune_snapshots,
    replace_er_profiles,
    upsert_snapshots,
)
from backend.entity_resolution import (
    _score_fallback,
    build_profile,
    normalize_name,
    run_entity_resolution,
)
from backend.models import SnapshotRecord
from backend.normalize import to_iso, utcnow
from backend.opsec import (
    OpsecError,
    OpsecPolicy,
    cached_json_get,
    sanitize_archive_export,
    sanitize_export_headers,
    strip_tokens_from_url,
)
from backend.ops import ops_payload, record_connector_ops
from backend.part3 import evaluate_cyber_physical, evaluate_regulatory, evaluate_supply_chain
from backend.part3_config import ER_EM_MODEL_VERSION, ER_MODEL_VERSION, PART3_SOURCES
from backend.part3_seed import _er_profiles, _vertical_items, _track_points
from backend.provenance import AI_TAGS, evaluate_claim, retention_ok, summarize_provenance
from backend.tradecraft_seed import seed_demo_tradecraft

UTC = timezone.utc


# ---------------------------------------------------------------------------
# Adapters, register, private layer
# ---------------------------------------------------------------------------

def test_hard_gap_adapters_are_stubs_with_no_records():
    gaps = hard_gap_payload()
    assert [gap["adapter_id"] for gap in gaps] == [
        "clandestine_humint",
        "restricted_sigint_elint_fisint",
        "persistent_submeter_imagery_fmv",
        "physical_techint",
        "paid_cai",
        "friendly_tracks_classified_specs",
    ]
    for gap in gaps:
        assert gap["result"]["status"] == "stub"
        assert gap["result"]["available"] is False
        assert gap["result"]["records"] == []
        assert gap["open_proxies"] is not None
    paid = next(gap for gap in gaps if gap["adapter_id"] == "paid_cai")
    assert paid["open_proxies"] == []
    assert paid["schema_hooks"] and all(hook["records"] == [] for hook in paid["schema_hooks"].values())
    assert "no" in paid["result"]["message"].lower()
    assert "telemetry" in paid["result"]["message"].lower()
    private = next(gap for gap in gaps if gap["adapter_id"] == "friendly_tracks_classified_specs")
    assert "isolated" in private["isolation"].lower()
    assert "refused" in private["reason"].lower()
    tech = next(gap for gap in gaps if gap["adapter_id"] == "physical_techint")
    proxy_ids = {proxy["id"] for proxy in tech["open_proxies"]}
    assert {"uspto_odp", "cisa_kev", "nvd_cve"} <= proxy_ids


def test_platform_and_capture_stubs_are_disabled_and_register_is_honest():
    stubs = connector_stub_payload()
    names = {stub["adapter_id"] for stub in stubs}
    assert {"bluesky_atproto", "telegram", "mastodon", "discord", "tiktok", "x_platform", "archivebox"} == names
    for stub in stubs:
        assert stub["result"]["status"] == "stub"
        assert stub["result"]["records"] == []
    assert len(ADAPTERS) == 13

    wired = [source for source in PART3_SOURCES if source["status"] == "wired"]
    assert [source["id"] for source in wired] == ["snapshot_sha256"]
    statuses = {source["status"] for source in PART3_SOURCES}
    assert statuses <= {"wired", "stub", "reference", "hooks", "private"}
    ids = {source["id"] for source in PART3_SOURCES}
    assert "reddit" not in " ".join(ids).lower()
    for source in PART3_SOURCES:
        assert all(source.get(field) for field in ("module", "name", "status", "access", "license", "note"))


def test_private_layer_is_isolated_and_refuses_bad_input(tmp_path):
    base = tmp_path / "private"
    base.mkdir()
    layer = base / "friendly.csv"
    layer.write_text("lat,lon,label\n25.0,57.0,DEMO-FRIEND\n", encoding="utf-8")
    loaded = load_private_layer(layer, base_dir=base)
    assert loaded["isolated"] is True
    assert loaded["public_feed_mix"] is False
    assert loaded["features"] == 1
    assert loaded["sha256"] == hashlib.sha256(layer.read_bytes()).hexdigest()

    outside = tmp_path / "outside.csv"
    outside.write_text("lat,lon\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="isolated private directory"):
        load_private_layer(outside, base_dir=base)

    classified = base / "spec.geojson"
    classified.write_text(
        json.dumps({"type": "FeatureCollection", "features": [], "note": "TOP SECRET// classified weapons specification"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Classified weapon"):
        load_private_layer(classified, base_dir=base)

    bad_ext = base / "note.txt"
    bad_ext.write_text("lat,lon\n1,2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="CSV or GeoJSON"):
        load_private_layer(bad_ext, base_dir=base)

    geojson = base / "friendly.geojson"
    geojson.write_text(
        json.dumps(
            {
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "geometry": {"type": "Point", "coordinates": [57.0, 25.0]},
                        "properties": {"label": "DEMO-FRIEND"},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    loaded_geo = load_private_layer("friendly.geojson", base_dir=base)
    assert loaded_geo["format"] == "geojson"
    assert loaded_geo["features"] == 1


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------

def _claim(**overrides):
    now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    base = {
        "claim_id": "clm-test-01",
        "entity_id": "vessel:test",
        "observed_at": to_iso(now),
        "src_descriptor": "Test source descriptor",
        "summary_statement": "One line summary.",
        "permanent_url_or_store": "lattice://snapshots/abc",
        "retained_until": to_iso(now + timedelta(days=400)),
        "archive_hash": "a" * 64,
        "snapshot_hash": "a" * 64,
        "bias_note": "Test bias note.",
        "ai_model_limits": {},
        "tags": [],
    }
    base.update(overrides)
    return base


def test_provenance_requires_retention_and_ai_limits():
    complete = evaluate_claim(_claim())
    assert complete["complete"] is True
    assert complete["retention_ok"] is True
    assert complete["hash_matches_snapshot"] is True

    short = evaluate_claim(_claim(retained_until=to_iso(datetime(2026, 12, 29, tzinfo=UTC) + timedelta(days=100))))
    assert short["retention_ok"] is False
    assert short["complete"] is False
    assert any("365" in issue for issue in short["issues"])
    assert retention_ok(_claim()) is True

    missing = evaluate_claim(_claim(bias_note="", archive_hash=""))
    assert "bias_note" in missing["missing"] and "archive_hash" in missing["missing"]

    ai_required = evaluate_claim(_claim(tags=["ai_assisted"]))
    assert ai_required["ai_applicable"] is True
    assert ai_required["ai_limits_ok"] is False
    assert "ai_model_limits" in ai_required["missing"]

    ai_ok = evaluate_claim(
        _claim(
            tags=["ai_assisted"],
            ai_model_limits={"model_version": "test-v1", "confidence": "0.7", "fitness": "demo only"},
        )
    )
    assert ai_ok["complete"] is True
    assert ai_ok["ai_model_limits"]["model_version"] == "test-v1"

    summary = summarize_provenance([_claim(claim_id="clm-a"), _claim(claim_id="clm-b", bias_note="")], bottom_line_claim_ids=["clm-a"])
    assert summary["claims_total"] == 2
    assert summary["claims_complete"] == 1
    assert summary["all_complete"] is False
    assert summary["bottom_line_retention_ok"] is True
    assert "AI_TAGS" not in AI_TAGS  # tags set stays plain strings


# ---------------------------------------------------------------------------
# Entity resolution
# ---------------------------------------------------------------------------

def test_normalization_transliteration_and_dba():
    assert normalize_name("Tideway Maritime Holdings Ltd (synthetic)") == "tideway maritime holdings"
    assert normalize_name("TIDEWAY MARITIME HOLDINGS LIMITED") == "tideway maritime holdings"
    assert normalize_name("А. Р. Вале") == normalize_name("A. R. Vale")
    assert normalize_name("M. V. Sable Horizon") == normalize_name("MV SABLE HORIZON (synthetic)")
    profile = build_profile(
        {
            "profile_id": "p1",
            "name": "Test Ltd",
            "dba": "Test DBA LLC",
            "identifiers": {"LEI": "demo-0001", "IMO": "9990001", "OTHER": "x"},
            "hop_count": 2,
        }
    )
    assert profile["id_lei"] == "DEMO0001"
    assert profile["id_imo"] == "9990001"
    assert profile["id_cik"] is None
    assert profile["dba_norm"] == "test dba"
    assert "OTHER" not in profile["identifiers"]


def test_splink_er_clusters_probabilities_hop_flag_and_reversibility(isolated_db):
    now = utcnow()
    profiles = _er_profiles(now)
    replace_er_profiles("demo", profiles, now)
    result = run_entity_resolution("demo")
    assert result["engine"] == "splink-duckdb"
    assert result["model_version"] == ER_MODEL_VERSION
    assert result["profiles"] == 10
    assert result["cluster_count"] == 3
    assert result["destructive_merges"] is False

    matches = {tuple(sorted((m["profile_a"], m["profile_b"]))): m for m in result["matches"]}
    vessel_match = matches[("profile:vessel:demo-sable:a", "profile:vessel:demo-sable:b")]
    assert vessel_match["match_prob"] >= 0.99
    assert {"IMO exact", "MMSI exact"} <= set(vessel_match["fields"])
    person_match = matches[("profile:person:demo-vale:a", "profile:person:demo-vale:b")]
    assert person_match["match_prob"] >= 0.85
    assert any("name exact" in field for field in person_match["fields"])
    dba_match = matches[("profile:company:demo-tideway:b", "profile:company:demo-tideway:c")]
    assert "DBA exact" in dba_match["fields"]
    assert dba_match["match_prob"] >= 0.99

    clusters = result["clusters"]
    assert len({c["cluster_id"] for c in clusters}) == 3
    company_members = [c for c in clusters if c["entity_id"] == "company:demo-tideway"]
    assert len(company_members) == 3
    assert all(c["hop_flag"] is True for c in company_members)
    assert all(c["cluster_id"].startswith("ercl-") for c in clusters)
    # Persisted rows mirror the returned result.
    assert len(list_er_matches("demo")) == len(result["matches"])
    assert len(list_er_clusters("demo")) == len(result["clusters"])
    # Re-running is deterministic: same reversible cluster IDs.
    again = run_entity_resolution("demo")
    assert again["cluster_ids"] == result["cluster_ids"]
    # No entity table rows are created, merged, or rewritten.
    assert list_entities("demo") == []


def test_er_fallback_is_deterministic_without_splink():
    profiles = [build_profile(row) for row in _er_profiles(utcnow())]
    pairs = _score_fallback(profiles)
    ids = {(p["profile_a"], p["profile_b"]) for p in pairs}
    assert ("profile:company:demo-tideway:a", "profile:company:demo-tideway:b") in ids
    assert ("profile:vessel:demo-sable:a", "profile:vessel:demo-sable:b") in ids
    assert all(p["match_prob"] >= 0.5 for p in pairs)
    assert pairs == _score_fallback(profiles)


# ---------------------------------------------------------------------------
# AIS adversarial gate
# ---------------------------------------------------------------------------

def _track(points):
    return [
        {
            "track_id": "track:test",
            "vessel_id": "vessel:test",
            "point_seq": idx,
            "observed_at": to_iso(now),
            "lat": lat,
            "lon": lon,
        }
        for idx, (now, lat, lon) in enumerate(points)
    ]


def test_ais_anomaly_classification_denied_vs_injected():
    t0 = datetime(2026, 12, 29, 0, 0, tzinfo=UTC)
    # Dropout: 150 min gap with a small drift.
    dropout = detect_anomalies(
        _track([(t0, 25.0, 57.0), (t0 + timedelta(minutes=150), 25.02, 57.02)])
    )
    assert [(a["kind"], a["category"]) for a in dropout] == [("denied_dropout", "denied")]

    # Teleport: ~1.2 deg in 5 min.
    teleport = detect_anomalies(
        _track([(t0, 25.0, 57.0), (t0 + timedelta(minutes=5), 26.1, 57.1)])
    )
    assert any(a["kind"] == "injected_teleport" and a["category"] == "injected" for a in teleport)
    assert all(a["implied_speed_kn"] > 45 for a in teleport)

    # Displacement: about 30 km in 10 min (~97 kn).
    displacement = detect_anomalies(
        _track([(t0, 25.0, 57.0), (t0 + timedelta(minutes=10), 25.25, 57.0)])
    )
    assert [(a["kind"], a["category"]) for a in displacement] == [("injected_displacement", "injected")]

    # Tight loop: alternate inside 2 km at ~5 kn; path exceeds 4 km.
    loop_points = [
        (t0 + timedelta(minutes=10 * i), 25.0 + (0.016 if i % 2 else 0.0), 57.0)
        for i in range(4)
    ]
    loop = detect_anomalies(_track(loop_points))
    assert any(a["kind"] == "injected_tight_loop" and a["category"] == "injected" for a in loop)

    demo = detect_anomalies(_track_points(utcnow()))
    kinds = {(a["kind"], a["category"]) for a in demo}
    assert ("denied_dropout", "denied") in kinds
    assert ("injected_teleport", "injected") in kinds


def test_deception_gate_downgrades_under_interference_and_never_asserts_proof():
    now = utcnow()
    anomalies = [
        {
            "anomaly_id": "a1", "track_id": "track:test", "vessel_id": "vessel:test",
            "kind": "injected_teleport", "category": "injected", "from_time": to_iso(now),
            "to_time": to_iso(now), "distance_km": 140.0, "implied_speed_kn": 800.0, "detail": "jump",
        }
    ]
    claims = [{"claim_id": "c1", "tags": ["unmatched_sar"]}, {"claim_id": "c2", "tags": ["sanctions_match"]}]
    quiet = {"status": "quiet", "suppress_outage_cues": False}
    high = evaluate_deception(claims, anomalies, gpsjam_state={"value": {"active": False}}, space_weather=quiet)
    assert high["status"] == "high_priority_review"
    assert high["triggered"] is True
    assert high["not_proof"] is True
    assert "36.3%" in high["kpler_note"]
    assert high["interference"]["expected"] is False

    gps = evaluate_deception(claims, anomalies, gpsjam_state={"value": {"active": True}}, space_weather=quiet)
    assert gps["status"] == "interference_affected"
    assert gps["triggered"] is False

    storm = evaluate_deception(claims, anomalies, gpsjam_state={"value": {"active": False}}, space_weather={"status": "storm", "suppress_outage_cues": True})
    assert storm["status"] == "interference_affected"
    assert storm["triggered"] is False

    denied_only = [dict(anomalies[0], kind="denied_dropout", category="denied")]
    dropout = evaluate_deception(claims, denied_only, gpsjam_state={"value": {"active": False}}, space_weather=quiet)
    assert dropout["status"] == "dropout_only"
    assert dropout["triggered"] is False

    partial = evaluate_deception([{"claim_id": "c1", "tags": ["unmatched_sar"]}], anomalies, gpsjam_state={"value": {"active": False}}, space_weather=quiet)
    assert partial["status"] == "partial"
    assert partial["triggered"] is False
    assert "sanctions link or claim" in partial["missing"]

    clear = evaluate_deception([], [], gpsjam_state={"value": {"active": False}}, space_weather=quiet)
    assert clear["status"] == "clear"
    assert clear["triggered"] is False


# ---------------------------------------------------------------------------
# OPSEC and ops
# ---------------------------------------------------------------------------

class FakeResponse:
    status_code = 200
    headers = {"content-type": "application/json"}

    def __init__(self, body: bytes):
        self.content = body


class FakeClient:
    def __init__(self):
        self.calls = []

    def get(self, url: str):
        self.calls.append(url)
        return FakeResponse(b'{"leads":[]}')


def test_query_opsec_blocks_sensitive_lookup_and_hashes_cache_keys(isolated_db):
    blocked = OpsecPolicy(target_proxy="", cache_salt="test-salt")
    assert blocked.route_for_sensitive()["allowed"] is False
    with pytest.raises(OpsecError):
        blocked.require_route()
    client = FakeClient()
    with pytest.raises(OpsecError):
        cached_json_get(client, "https://api.example.test/search?q=target", sensitive=True, policy=blocked)
    assert client.calls == []  # blocked before any network call

    allowed = OpsecPolicy(target_proxy="http://user:pass@proxy.internal:8080", cache_salt="test-salt")
    route = allowed.route_for_sensitive()
    assert route["allowed"] is True
    assert route["proxy_display"] == "http://proxy.internal:8080"
    assert "user" not in route["proxy_display"] and "pass" not in route["proxy_display"]

    first = cached_json_get(client, "https://api.example.test/search?q=target", sensitive=True, policy=allowed, ttl_seconds=60)
    second = cached_json_get(client, "https://api.example.test/search?q=target", sensitive=True, policy=allowed, ttl_seconds=60)
    assert first["cache_hit"] is False and second["cache_hit"] is True
    assert len(client.calls) == 1
    assert "target" not in first["cache_key"]
    assert len(first["cache_key"]) == 64
    stats = ops_payload("live")["cache"]
    assert stats["rows"] == 1
    assert stats["sensitive"] == 1


def test_export_sanitizers_strip_cookies_tokens_and_auth_headers():
    headers = {
        "Cookie": "session=abc",
        "Set-Cookie": "session=abc",
        "Authorization": "Bearer secret",
        "X-API-Key": "k",
        "User-Agent": "LATTICE",
        "Referer": "https://site.test/page?q=x&token=secret&a=1",
    }
    cleaned = sanitize_export_headers(headers)
    assert set(cleaned) == {"User-Agent", "Referer"}
    assert "secret" not in cleaned["Referer"]
    assert "q=x" in cleaned["Referer"] and "a=1" in cleaned["Referer"]

    export = {
        "url": "https://site.test/a?access_token=secret&view=1",
        "cookies": [{"name": "sid", "value": "secret"}],
        "headers": {"Cookie": "sid=secret", "Authorization": "Bearer secret", "Accept": "text/html"},
        "links": ["https://site.test/b?api_key=secret&x=2"],
        "nested": {"refresh_token": "secret", "keep": "ok"},
    }
    sanitized = sanitize_archive_export(export)
    text = json.dumps(sanitized)
    assert "secret" not in text
    assert "cookies" not in sanitized and "headers" not in sanitized
    assert "refresh_token" not in sanitized["nested"]
    assert sanitized["nested"]["keep"] == "ok"
    assert sanitized["url"] == "https://site.test/a?view=1"
    assert sanitized["links"] == ["https://site.test/b?x=2"]
    assert "token=secret" not in strip_tokens_from_url("https://site.test/?token=secret&keep=1")
    assert "keep=1" in strip_tokens_from_url("https://site.test/?token=secret&keep=1")


def test_ops_quarantines_schema_drift_and_429_and_logs_timestamps(isolated_db):
    now = utcnow()
    record_connector_ops(
        "live", "swpc_kp", status="ok", message="Kp ok",
        data={"schema_ok": False, "schema_version": "swpc-planetary-kp-v1", "schema_detail": "rows missing time_tag"},
        raw_timestamp=None, fetched_at=now,
    )
    record_connector_ops(
        "live", "gdelt_doc", status="error", message="GDELT returned HTTP 429 rate limit",
        data={"http_status": 429}, raw_timestamp=None, fetched_at=now,
    )
    quarantined = list_quarantine("live")
    assert {item["kind"] for item in quarantined} == {"schema_drift", "rate_limit"}
    assert all(item["raw_timestamp"] is None for item in quarantined)

    raw_time = now - timedelta(minutes=12)
    add_ingest_run(
        "live", "swpc_kp", started_at=now, finished_at=now, status="ok", fetched=1, stored=0,
        message="Kp row", fetched_at=now, raw_observed_at=raw_time,
    )
    payload = ops_payload("live", now=now)
    ts = next(row for row in payload["timestamps"] if row["source"] == "swpc_kp")
    assert ts["raw_observed_at"] == to_iso(raw_time)
    assert ts["fetched_at"] == to_iso(now)
    assert ts["lag_seconds"] == 720
    assert payload["quarantine"]
    assert "HMAC-SHA256" in payload["query_opsec"]["cache_key"]
    assert "Strip cookies" in payload["query_opsec"]["export_rule"]
    assert payload["storage"]["snapshot_retention_days"] >= 30


def test_prune_snapshots_honours_retention(isolated_db):
    now = utcnow()
    old = SnapshotRecord(
        snapshot_hash="a" * 64, url="https://example.test/old", captured_at=now - timedelta(days=200),
        content=b"old", title="old",
    )
    new = SnapshotRecord(
        snapshot_hash="b" * 64, url="https://example.test/new", captured_at=now - timedelta(days=2),
        content=b"new", title="new",
    )
    upsert_snapshots("live", [old, new])
    removed = prune_snapshots("live", keep_days=90, now=now)
    assert removed == 1
    payload = ops_payload("live", now=now)
    assert payload["storage"]["snapshots_count"] == 1


# ---------------------------------------------------------------------------
# Trigger unit tests and hub API
# ---------------------------------------------------------------------------

def test_supply_and_cyber_triggers_need_every_link():
    now = utcnow()
    items = [item.model_dump() for item in _vertical_items(now)]
    supply = evaluate_supply_chain(items)
    assert supply["triggered"] is True
    assert "AOI-Corridor-1" in supply["message"]
    partial_supply = evaluate_supply_chain([item for item in items if item["source"] != "usgs_wdfn"])
    assert partial_supply["triggered"] is False
    assert partial_supply["status"] == "partial"
    assert any("USGS WDFN" in missing for missing in partial_supply["missing"])
    assert evaluate_supply_chain([])["status"] == "no-data"

    cyber = evaluate_cyber_physical(items)
    assert cyber["triggered"] is True
    assert any("Energy" in reason for reason in cyber["reasons"])
    partial_cyber = evaluate_cyber_physical([item for item in items if item["source"] != "cisa_kev" and item["source"] != "nvd_cve"])
    assert partial_cyber["triggered"] is False
    assert any("KEV" in missing for missing in partial_cyber["missing"])


def test_regulatory_trigger_requires_all_three_sources_and_appends_timeline(isolated_db):
    now = utcnow()
    seed_demo_tradecraft(now)  # seeds claims/entities + Part 3 demo state into the isolated DB
    entities = list_entities("demo")
    items = [item.model_dump() for item in _vertical_items(now)]
    trigger, timeline = evaluate_regulatory("demo", items, entities)
    assert trigger["triggered"] is True
    assert len(timeline) == 3
    assert {entry["source"] for entry in timeline} == {"courtlistener", "ecfr", "legiscan"}
    assert all(entry["entity_id"] == "company:demo-tideway" for entry in timeline)

    no_bill = [item for item in items if item["source"] != "legiscan"]
    trigger2, timeline2 = evaluate_regulatory("demo", no_bill, entities)
    assert trigger2["triggered"] is False
    assert trigger2["status"] == "partial"
    assert any("LegiScan" in missing for missing in trigger2["missing"])


@pytest.fixture()
def client(isolated_db):
    from backend.main import app

    with TestClient(app) as test_client:
        yield test_client


def test_hub_demo_payload_exercises_all_part3_plumbing(client):
    response = client.get("/api/hub?mode=demo")
    assert response.status_code == 200
    hub = response.json()
    assert hub["synthetic"] is True
    assert hub["standard"] == "ICS 206-01"
    summary = hub["summary"]
    assert summary["vertical_items"] == 12
    assert summary["hard_gaps"] == 6
    assert summary["source_stubs"] == 7
    assert summary["register_wired"] == 1
    assert summary["register_total"] == len(PART3_SOURCES)
    assert summary["provenance_complete"] == summary["provenance_total"] == 6
    assert summary["provenance_pct"] == 100.0
    assert summary["er_profiles"] == 10
    assert summary["er_clusters"] == 3
    assert summary["queue_open"] == 1
    assert summary["triggers_fired"] == 4
    assert all(gap["result"]["status"] == "stub" and gap["result"]["records"] == [] for gap in hub["hard_gaps"])

    prov = hub["provenance"]
    assert prov["all_complete"] is True
    assert prov["bottom_line_retention_ok"] is True
    assert all(row["retention_days_left"] > 300 for row in prov["claims"])
    assert all(row["retention_ok"] for row in prov["claims"])
    claim03 = next(claim for claim in hub["claims"] if claim["claim_id"] == "clm-demo-03")
    assert "unmatched_sar" in claim03["tags"] and "ai_assisted" in claim03["tags"]
    assert claim03["ai_model_limits"]["model_version"]
    assert claim03["ai_model_limits"]["confidence"] and claim03["ai_model_limits"]["fitness"]
    assert claim03["provenance"]["ai_limits_ok"] is True
    for claim in hub["claims"]:
        for field in ("src_descriptor", "summary_statement", "permanent_url_or_store", "retained_until", "archive_hash", "bias_note"):
            assert claim[field], f"{claim['claim_id']} lacks {field}"

    triggers = {trigger["id"]: trigger for trigger in hub["triggers"]}
    assert set(triggers) == {"supply-chain-choke", "cyber-to-physical", "regulatory-presignal", "deception-check"}
    assert all(trigger["triggered"] for trigger in triggers.values())
    assert triggers["deception-check"]["status"] == "high_priority_review"
    assert triggers["deception-check"]["classification"] == "suspected_deception_lead"
    assert triggers["deception-check"]["not_proof"] is True
    assert "36.3%" in triggers["deception-check"]["kpler_note"]
    assert triggers["regulatory-presignal"]["evidence_claim_ids"] == []

    ais = hub["ais"]
    assert ais["point_count"] == 9 and ais["track_count"] == 1
    kinds = {(anomaly["kind"], anomaly["category"]) for anomaly in ais["anomalies"]}
    assert ("denied_dropout", "denied") in kinds
    assert ("injected_teleport", "injected") in kinds
    assert isinstance(ais["gpsjam"]["value"]["active"], bool)
    assert ais["gpsjam"]["value"]["active"] is False

    er = hub["entity_resolution"]
    assert er["model"]["destructive_merges"] is False
    assert er["cluster_count"] == 3
    assert all(group["cluster_id"].startswith("ercl-") for group in er["clusters"])
    company_cluster = next(group for group in er["clusters"] if group["entity_id"] == "company:demo-tideway")
    assert company_cluster["hop_flag"] is True
    assert len(company_cluster["members"]) == 3

    queue = hub["analyst_queue"]
    assert queue["feedback_values"] == ["useful", "false_positive", "gap"]
    assert len(queue["items"]) == 1 and queue["items"][0]["status"] == "open"
    assert "Intent is not asserted" in queue["items"][0]["question"]

    assert hub["vertical_items"]["total"] == 12
    assert all(item["title"].startswith("Synthetic —") for group in hub["vertical_items"]["groups"] for item in group["items"])
    assert hub["timeline"] and {entry["source"] for entry in hub["timeline"]} == {"courtlistener", "ecfr", "legiscan"}
    assert hub["ops"]["storage"]["snapshots_count"] == 6
    assert hub["ops"]["query_opsec"]["allowed"] is False
    assert any("Synthetic" in gap for gap in hub["gaps"])


def test_hub_analyst_feedback_persists_and_validates(client):
    hub = client.get("/api/hub?mode=demo").json()
    item_id = hub["analyst_queue"]["items"][0]["item_id"]

    invalid = client.post(f"/api/analyst/queue/{item_id}/feedback?mode=demo", json={"feedback": "maybe"})
    assert invalid.status_code == 422
    missing = client.post("/api/analyst/queue/does-not-exist/feedback?mode=demo", json={"feedback": "useful"})
    assert missing.status_code == 404

    for value in ("useful", "false_positive", "gap"):
        response = client.post(
            f"/api/analyst/queue/{item_id}/feedback?mode=demo",
            json={"feedback": value, "note": f"Analyst says {value}."},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["item"]["status"] == "answered"
        assert body["item"]["feedback"] == value
        assert body["item"]["feedback_note"] == f"Analyst says {value}."

    again = client.get("/api/hub?mode=demo").json()
    item = again["analyst_queue"]["items"][0]
    assert item["status"] == "answered" and item["feedback"] == "gap"
    assert item["feedback_note"] == "Analyst says gap."
    assert again["summary"]["queue_open"] == 0
    assert "No intent is auto-asserted" in body["note"]


def test_hub_live_is_empty_and_honest_and_er_run_handles_no_profiles(client):
    response = client.get("/api/hub?mode=live")
    assert response.status_code == 200
    hub = response.json()
    assert hub["synthetic"] is False
    s = hub["summary"]
    assert s["vertical_items"] == 0
    assert s["provenance_total"] == 0 and s["provenance_complete"] == 0
    assert s["er_profiles"] == 0 and s["er_clusters"] == 0
    assert s["queue_open"] == 0 and s["queue_total"] == 0
    assert s["triggers_fired"] == 0
    assert s["hard_gaps"] == 6 and s["register_wired"] == 1
    assert all(gap["result"]["records"] == [] for gap in hub["hard_gaps"])
    assert hub["vertical_items"]["total"] == 0 and hub["vertical_items"]["groups"] == []
    assert hub["ais"]["point_count"] == 0 and hub["ais"]["anomalies"] == []
    assert hub["entity_resolution"]["profile_count"] == 0
    assert hub["timeline"] == []
    assert {trigger["id"]: trigger["status"] for trigger in hub["triggers"]} == {
        "supply-chain-choke": "no-data",
        "cyber-to-physical": "no-data",
        "regulatory-presignal": "no-data",
        "deception-check": "clear",
    }
    assert any("Live Hub has no Part 3 vertical records" in gap for gap in hub["gaps"])
    assert any("Only the built-in snapshot SHA-256 check is wired" in gap for gap in hub["gaps"])
    assert any("not independently verified" in gap for gap in hub["gaps"])
    assert hub["ops"]["quarantine"] == []

    er = client.post("/api/entity-resolution/run?mode=live")
    assert er.status_code == 200
    result = er.json()
    assert result["profiles"] == 0
    assert result["cluster_count"] == 0 and result["matches"] == []
    assert result["notes"] == ["No ER profiles are stored for this dataset."]
    assert client.get("/api/hub?mode=bad").status_code == 422
    assert client.post("/api/entity-resolution/run?mode=bad").status_code == 422


def test_hub_live_quarantines_schema_drift_during_ingest(client, monkeypatch):
    from backend.connectors.base import ConnectorResult

    now = utcnow()

    def fake_swpc(_client, _now):
        return ConnectorResult(
            status="ok",
            fetched=1,
            message="Kp 2.00 (quiet).",
            data={
                "kind": "kp", "kp": 2.0, "observed_at": now.isoformat().replace("+00:00", "Z"),
                "station": "planetary", "threshold": 5.0, "storm": False,
                "schema_ok": False, "schema_version": "swpc-planetary-kp-v1",
                "schema_detail": "rows missing time_tag",
            },
        )

    def fake_429(_client, _now):
        return ConnectorResult(status="error", message="GDELT returned HTTP 429 rate limit.", data={"http_status": 429})

    monkeypatch.setattr("backend.ingest.CONNECTORS", [("swpc_kp", fake_swpc), ("gdelt_doc", fake_429)])
    response = client.post("/api/ingest")
    assert response.status_code == 200

    hub = client.get("/api/hub?mode=live").json()
    quarantine = hub["ops"]["quarantine"]
    assert {"schema_drift", "rate_limit"} == {item["kind"] for item in quarantine}
    assert all(item["raw_timestamp"] is None or isinstance(item["raw_timestamp"], str) for item in quarantine)
    ts = {row["source"]: row for row in hub["ops"]["timestamps"]}
    assert ts["swpc_kp"]["raw_observed_at"] and ts["swpc_kp"]["fetched_at"]
    assert ts["swpc_kp"]["lag_seconds"] is not None and ts["swpc_kp"]["lag_seconds"] >= 0
    # Live claim/vertical tables stay empty: ingest only writes wired events + swpc Kp state.
    assert hub["summary"]["vertical_items"] == 0
    assert hub["summary"]["provenance_total"] == 0
