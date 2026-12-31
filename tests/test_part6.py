"""Part 6 tests: 30-minute cadence, cache/ETag, token bucket, retries, circuit, API."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend import __version__
from backend import db
from backend.http_guard import (
    HttpClient,
    RateLimitConfigError,
    canonical_params_hash,
)
from backend.main import app
from backend.part6 import get_part6
from backend.part6_config import (
    ACTIVE_REST_PROVIDER_IDS,
    BULK_DAILY_INTERVAL_SECONDS,
    BULK_DELTA_PROVIDER_IDS,
    MIN_POLL_INTERVAL_SECONDS,
    PROVIDER_CONFIGS,
    REQUIRED_ACTIVE_REST_RULES,
    REQUIRED_BULK_DELTA_RULES,
    get_provider_policy,
    resolve_provider,
    validate_policy,
)
from backend.scheduler import effective_interval

UTC = timezone.utc
START = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self, start: datetime = START):
        self.value = start

    def now(self) -> datetime:
        return self.value

    def advance(self, seconds: float) -> None:
        self.value = self.value + timedelta(seconds=seconds)


class ZeroJitter:
    def uniform(self, low: float, high: float) -> float:
        return 0.0


def make_client(handler, clock: Clock | None = None, *, sleep_fn=None, rng=None) -> HttpClient:
    transport = httpx.MockTransport(handler)
    http_client = httpx.Client(transport=transport)
    return HttpClient(
        http_client,
        now_fn=(clock or Clock()).now,
        sleep_fn=sleep_fn,
        rng=rng or ZeroJitter(),
    )


def test_part6_provider_rules_cover_active_rest_and_bulk_delta():
    assert MIN_POLL_INTERVAL_SECONDS == 1800
    assert effective_interval(300) == 1800
    assert effective_interval(7200) == 7200
    assert __version__ == "0.9.0"

    for label, provider in REQUIRED_ACTIVE_REST_RULES.items():
        policy = PROVIDER_CONFIGS[provider]
        assert policy["interval_seconds"] >= 1800, label
        assert policy["cadence_seconds"] == policy["interval_seconds"]
        assert policy["mode"] == "rest"
        assert policy["bulk_or_delta"] is False
        ok, detail = validate_policy(policy)
        assert ok, (label, detail)

    assert set(REQUIRED_ACTIVE_REST_RULES.values()) <= set(ACTIVE_REST_PROVIDER_IDS)
    for label, provider in REQUIRED_BULK_DELTA_RULES.items():
        policy = PROVIDER_CONFIGS[provider]
        assert policy["interval_seconds"] >= BULK_DAILY_INTERVAL_SECONDS, label
        assert policy["mode"] == "bulk_delta"
        assert policy["bulk_or_delta"] is True
        ok, detail = validate_policy(policy)
        assert ok, (label, detail)

    assert set(REQUIRED_BULK_DELTA_RULES.values()) <= set(BULK_DELTA_PROVIDER_IDS)
    for label, provider in {
        "OFAC SDN": "ofac_sdn",
        "FAA Aircraft Registry": "faa_aircraft_registry",
        "CelesTrak": "celestrak_catalog",
    }.items():
        assert PROVIDER_CONFIGS[provider]["mode"] == "bulk_delta", label

    for policy in PROVIDER_CONFIGS.values():
        assert policy["requests_per_window"] > 0
        assert policy["window_seconds"] > 0
        assert policy["max_retries"] == 5
        assert policy["circuit_cooldown_seconds"] == 1800

    # Aliases resolve to the canonical provider used in api_usage_log.
    assert resolve_provider("nasa_firms") == "firms_viirs"
    assert resolve_provider("GDELT") == "gdelt_doc"
    assert get_provider_policy("opensky_network")["provider"] == "opensky"


def test_fail_closed_refuses_missing_or_invalid_rate_limit_config(isolated_db, monkeypatch):
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, text="should not happen")

    client = make_client(handler)
    with pytest.raises(RateLimitConfigError, match="no rate-limit configuration"):
        client.fetch_with_guard("not_a_configured_provider", "https://example.test/x", None, 1800)
    assert calls == []

    broken = dict(PROVIDER_CONFIGS["firms_viirs"])
    broken["requests_per_window"] = 0
    monkeypatch.setattr("backend.http_guard.get_provider_policy", lambda _provider: broken)
    with pytest.raises(RateLimitConfigError, match="requests_per_window"):
        client.fetch_with_guard("firms_viirs", "https://example.test/y", None, 1800)
    assert calls == []


def test_local_cache_uses_tuple_key_and_etag_304_is_zero_payload_hit(isolated_db):
    clock = Clock()
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304, headers={"ETag": '"v1"'})
        return httpx.Response(
            200,
            content=b"payload-v1",
            headers={
                "ETag": '"v1"',
                "Last-Modified": "Mon, 29 Dec 2026 11:00:00 GMT",
                "Content-Type": "text/plain",
            },
        )

    client = make_client(handler, clock)
    first = client.fetch_with_guard(
        "firms_viirs", "https://example.test/feed", {"b": 2, "a": 1}, 1800
    )
    assert first.status_code == 200
    assert first.cache_hit is False
    assert first.text == "payload-v1"
    assert len(seen) == 1

    # Same key, same clock: TTL fresh hit, no network and no token.
    second = client.fetch_with_guard(
        "firms_viirs", "https://example.test/feed", {"a": 1, "b": 2}, 1800
    )
    assert second.status_code == 200
    assert second.cache_hit is True
    assert second.not_modified is False
    assert second.text == "payload-v1"
    assert len(seen) == 1

    rows = db.list_api_usage()
    assert len(rows) == 1 and rows[0]["req_count"] == 1
    entry = db.guard_cache_get(
        "firms_viirs", "https://example.test/feed", canonical_params_hash({"a": 1, "b": 2})
    )
    assert entry is not None and entry["etag"] == '"v1"'

    # After TTL/cadence, re-check sends conditional headers; 304 reuses cached body.
    clock.advance(1801)
    third = client.fetch_with_guard(
        "firms_viirs", "https://example.test/feed", {"a": 1, "b": 2}, 1800
    )
    assert len(seen) == 2
    assert seen[1].headers.get("if-none-match") == '"v1"'
    assert seen[1].headers.get("if-modified-since") == "Mon, 29 Dec 2026 11:00:00 GMT"
    assert third.status_code == 304
    assert third.cache_hit is True
    assert third.not_modified is True
    assert third.text == "payload-v1"

    health = db.get_ingest_health("firms_viirs")
    assert health["status"] == "not_modified"
    assert health["cache_hit"] == 1
    assert health["last_status_code"] == 304
    usage_rows = db.list_api_usage()
    assert sum(row["req_count"] for row in usage_rows) == 2
    assert db.api_usage_latest("firms_viirs")["req_count"] == 1


def test_cadence_blocks_faster_poll_even_without_a_cache_entry(isolated_db):
    clock = Clock()
    calls: list[httpx.Request] = []
    mode = {"status": 404}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(mode["status"], text="response")

    client = make_client(handler, clock)
    first = client.fetch_with_guard("nist_nvd", "https://example.test/cve", {"id": "CVE-1"}, 1800)
    assert first.status_code == 404
    assert first.error == "http_404"
    assert len(calls) == 1

    second = client.fetch_with_guard("nist_nvd", "https://example.test/cve", {"id": "CVE-1"}, 1800)
    assert second.status_code == 503
    assert second.error == "cadence_not_due"
    assert len(calls) == 1

    clock.advance(1801)
    mode["status"] = 200
    third = client.fetch_with_guard("nist_nvd", "https://example.test/cve", {"id": "CVE-1"}, 1800)
    assert third.status_code == 200
    assert len(calls) == 2


def test_token_bucket_persists_across_client_restarts(isolated_db):
    clock = Clock()
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, text="ok")

    # nist_nvd is configured for 5 requests per 1,800 seconds.
    client = make_client(handler, clock)
    for index in range(5):
        response = client.fetch_with_guard(
            "nist_nvd", "https://example.test/cve", {"id": f"CVE-{index}"}, 1800
        )
        assert response.status_code == 200
    assert len(calls) == 5

    blocked = client.fetch_with_guard(
        "nist_nvd", "https://example.test/cve", {"id": "CVE-over"}, 1800
    )
    assert blocked.status_code == 429
    assert blocked.error == "token_bucket_exhausted"
    assert len(calls) == 5
    usage = db.api_usage_latest("nist_nvd")
    assert usage["req_count"] == 5

    # A fresh client (simulating restart) sees the persisted counter.
    restart = make_client(handler, clock)
    blocked_again = restart.fetch_with_guard(
        "nist_nvd", "https://example.test/cve", {"id": "CVE-after-restart"}, 1800
    )
    assert blocked_again.status_code == 429
    assert blocked_again.error == "token_bucket_exhausted"
    assert len(calls) == 5

    clock.advance(1801)
    allowed = restart.fetch_with_guard(
        "nist_nvd", "https://example.test/cve", {"id": "CVE-next-window"}, 1800
    )
    assert allowed.status_code == 200
    assert len(calls) == 6
    rows = db.list_api_usage()
    assert len(rows) == 2
    assert rows[0]["req_count"] == 1


def test_retry_after_is_honored_and_success_does_not_trip_circuit(isolated_db):
    clock = Clock()
    delays: list[float] = []
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, text="slow down", headers={"Retry-After": "7"})
        return httpx.Response(200, text="recovered")

    client = make_client(handler, clock, sleep_fn=delays.append)
    response = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 1}, 1800)
    assert response.status_code == 200
    assert response.text == "recovered"
    assert response.attempts == 2
    assert response.retry_delays == [7.0]
    assert delays == [7.0]
    assert len(calls) == 2

    health = db.get_ingest_health("eia_v2")
    assert health["status"] == "ok"
    assert health["last_429_at"] is not None
    assert health["circuit_open_until"] is None
    assert health["retries"] == 1
    usage = db.api_usage_latest("eia_v2")
    assert usage["req_count"] == 2
    assert usage["last_429_at"] is not None
    assert usage["circuit_open_until"] is None


def test_long_retry_after_is_capped_and_opens_circuit_without_sleeping(isolated_db):
    clock = Clock()
    delays: list[float] = []
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(429, text="slow down", headers={"Retry-After": "3600"})

    client = make_client(handler, clock, sleep_fn=delays.append)
    response = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 3}, 1800)
    assert response.status_code == 429
    assert response.error == "circuit_open"
    assert response.attempts == 1
    assert response.retry_delays == []
    assert delays == []
    assert len(calls) == 1
    assert response.circuit_open_until is not None
    health = db.get_ingest_health("eia_v2")
    assert health["status"] == "circuit_open"
    assert "wait cap" in (health["last_error"] or "")
    open_until = datetime.fromisoformat(
        str(health["circuit_open_until"]).replace("Z", "+00:00")
    )
    assert open_until == clock.now() + timedelta(seconds=3600)


def test_429_without_retry_after_waits_at_least_five_seconds(isolated_db):
    clock = Clock()
    delays: list[float] = []
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, text="limit")
        return httpx.Response(200, text="ok")

    client = make_client(handler, clock, sleep_fn=delays.append)
    response = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 5}, 1800)
    assert response.status_code == 200
    assert delays == [5.0]


def test_exponential_backoff_jitter_opens_circuit_and_recovers_after_cooldown(isolated_db):
    clock = Clock()
    delays: list[float] = []
    calls: list[httpx.Request] = []
    mode = {"status": 500}

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if mode["status"] == 200:
            return httpx.Response(200, text="recovered")
        return httpx.Response(mode["status"], text="probe failure")

    client = make_client(handler, clock, sleep_fn=delays.append)
    failed = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 2}, 1800)
    assert failed.status_code == 500
    assert failed.error == "circuit_open"
    assert failed.attempts == 6  # initial attempt + 5 retries
    assert len(calls) == 6
    assert delays == [2.0, 4.0, 8.0, 16.0, 32.0]
    assert failed.circuit_open_until is not None

    health = db.get_ingest_health("eia_v2")
    assert health["status"] == "circuit_open"
    assert health["consecutive_failures"] == 1
    assert health["retries"] == 5
    assert health["circuit_open_until"] is not None
    usage = db.api_usage_latest("eia_v2")
    assert usage["req_count"] == 6
    assert usage["circuit_open_until"] is not None

    # Circuit open: pause this provider without a network call.
    blocked = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 2}, 1800)
    assert blocked.status_code == 503
    assert blocked.error == "circuit_open"
    assert len(calls) == 6

    # Other providers are not blocked by this circuit.
    def other_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="other-provider-ok")

    other_client = make_client(other_handler, clock)
    other = other_client.fetch_with_guard("nist_nvd", "https://example.test/nvd", {"id": "CVE-9"}, 1800)
    assert other.status_code == 200
    assert other.text == "other-provider-ok"

    clock.advance(1801)
    mode["status"] = 200
    recovered = client.fetch_with_guard("eia_v2", "https://example.test/eia", {"x": 2}, 1800)
    assert recovered.status_code == 200
    assert recovered.text == "recovered"
    health = db.get_ingest_health("eia_v2")
    assert health["status"] == "ok"
    assert health["circuit_open_until"] is None
    assert health["consecutive_failures"] == 0
    assert db.api_usage_latest("eia_v2")["circuit_open_until"] is None


def test_api_usage_log_schema_and_ingest_health_and_cache_tables(isolated_db):
    with sqlite3.connect(db.DB_PATH) as conn:
        usage_cols = [row[1] for row in conn.execute("PRAGMA table_info(api_usage_log)")]
        health_cols = [row[1] for row in conn.execute("PRAGMA table_info(ingest_health)")]
        cache_cols = [row[1] for row in conn.execute("PRAGMA table_info(http_guard_cache)")]
    assert usage_cols == [
        "provider", "window_start", "req_count", "last_429_at", "circuit_open_until",
    ]
    assert {"provider", "status", "circuit_open_until", "last_attempt_at", "last_success_at"} <= set(health_cols)
    assert {"provider", "endpoint", "params_hash", "etag", "last_modified", "body", "expires_at"} <= set(cache_cols)


def test_connector_files_use_only_the_shared_guard():
    root = Path(__file__).resolve().parents[1] / "backend" / "connectors"
    for path in sorted(root.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "client.get(" not in text, path.name
        assert "requests.get(" not in text, path.name
        assert "httpx.get(" not in text, path.name
        assert "httpx.Client(" not in text, path.name
    for name in ("firms.py", "usgs.py", "gdelt.py", "ioda.py", "swpc.py"):
        text = (root / name).read_text(encoding="utf-8")
        assert "client.fetch_with_guard(" in text, name


def test_swpc_connector_uses_guard_and_cache(isolated_db):
    from backend.connectors.swpc import fetch_swpc_kp

    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            200,
            json=[
                {"time_tag": "2026-12-29T11:59:00", "kp_index": 2, "estimated_kp": 1.67}
            ],
        )

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as raw:
        with HttpClient(raw, now_fn=Clock().now) as client:
            first = fetch_swpc_kp(client, START)
            second = fetch_swpc_kp(client, START)
    assert first.status == "ok"
    assert first.data["kp"] == 1.67
    assert second.status == "ok"
    assert len(calls) == 1  # second call came from the guard cache


def test_part6_api_demo_live_and_version(isolated_db):
    with TestClient(app) as client:
        assert client.get("/api/health").json()["version"] == "0.9.0"
        demo = client.get("/api/part6?mode=demo")
        assert demo.status_code == 200
        data = demo.json()
        assert data["mode"] == "demo"
        assert data["version_tag"] == "v0.6"
        assert data["summary"]["min_poll_interval_seconds"] == 1800
        assert data["summary"]["scheduler_effective_seconds"] >= 1800
        assert data["summary"]["fail_closed"] is True
        assert data["summary"]["missing_rate_limit_configs"] == 0
        assert data["summary"]["active_rest_providers"] == len(ACTIVE_REST_PROVIDER_IDS)
        assert data["summary"]["bulk_delta_providers"] == len(BULK_DELTA_PROVIDER_IDS)
        assert all(row["interval_seconds"] >= 1800 for row in data["providers"])
        assert {row["provider"] for row in data["providers"]} == set(PROVIDER_CONFIGS)
        assert data["schema"]["api_usage_log"] == [
            "provider", "window_start", "req_count", "last_429_at", "circuit_open_until",
        ]
        assert [row["id"] for row in data["guardrails"]] == [
            "uniform_cadence", "local_cache_etag", "token_bucket", "backoff_jitter",
            "circuit_breaker", "bulk_delta_preference", "fail_closed",
        ]
        assert "does not poll any provider" in data["gaps"][0]

        live = client.get("/api/part6?mode=live")
        assert live.status_code == 200
        live_data = live.json()
        assert live_data["mode"] == "live"
        assert live_data["summary"]["fail_closed"] is True
        assert live_data["provider_rules"]["active_rest"]
        assert live_data["provider_rules"]["bulk_delta"]
        assert client.get("/api/part6?mode=invalid").status_code == 422


def test_get_part6_rejects_invalid_mode():
    with pytest.raises(ValueError, match="demo.*live"):
        get_part6("other")
