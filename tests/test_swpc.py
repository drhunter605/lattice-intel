from datetime import datetime, timedelta, timezone

from backend.connectors.swpc import fetch_swpc_kp, normalize_swpc_kp

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code
        self.text = ""

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, response):
        self.response = response
        self.urls = []
        self.calls = []

    def fetch_with_guard(self, provider, url, params=None, ttl_s=None, **kwargs):
        self.urls.append(url)
        self.calls.append((provider, params, ttl_s))
        return self.response

    def get(self, url):
        self.urls.append(url)
        return self.response


def test_normalize_swpc_uses_newest_row_and_skips_future_rows():
    payload = [
        {"time_tag": "2026-12-29T11:58:00", "kp_index": 2, "estimated_kp": 1.67},
        {"time_tag": "2026-12-29T11:59:00", "kp_index": 3, "estimated_kp": 2.67},
        {"time_tag": "2026-12-29T12:10:00", "kp_index": 7, "estimated_kp": 7.33},
        {"time_tag": "bad-time", "kp_index": 9},
        {"time_tag": "2026-12-29T11:57:00"},
    ]
    latest = normalize_swpc_kp(payload, NOW)
    assert latest is not None
    assert latest["kp"] == 2.67
    assert latest["kp_index"] == 3
    assert latest["observed_at"] == datetime(2026, 12, 29, 11, 59, tzinfo=UTC)
    assert normalize_swpc_kp({"not": "a list"}, NOW) is None


def test_fetch_swpc_returns_storm_state_for_filter():
    payload = [{"time_tag": "2026-12-29T11:59:00", "kp_index": 6, "estimated_kp": 5.67}]
    client = FakeClient(FakeResponse(payload))
    result = fetch_swpc_kp(client, NOW)  # type: ignore[arg-type]
    assert result.status == "ok"
    assert result.events == []
    assert result.data["kp"] == 5.67
    assert result.data["storm"] is True
    assert result.data["threshold"] == 5.0
    assert result.data["observed_at"] == "2026-12-29T11:59:00Z"
    assert "storm" in result.message.lower()
    assert "suppress" in result.message.lower()

    quiet = fetch_swpc_kp(
        FakeClient(FakeResponse([{"time_tag": "2026-12-29T11:59:00", "kp_index": 2, "estimated_kp": 1.67}])),
        NOW,
    )  # type: ignore[arg-type]
    assert quiet.status == "ok"
    assert quiet.data["storm"] is False
    assert "quiet" in quiet.message.lower()

    error = fetch_swpc_kp(FakeClient(FakeResponse({}, status_code=503)), NOW)  # type: ignore[arg-type]
    assert error.status == "error"
    assert "503" in error.message

    empty = fetch_swpc_kp(
        FakeClient(FakeResponse([{"time_tag": "2026-12-29T12:30:00", "kp_index": 2}])), NOW
    )  # type: ignore[arg-type]
    assert empty.status == "empty"
