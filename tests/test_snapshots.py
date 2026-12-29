import hashlib
from datetime import datetime, timezone

import pytest

from backend.db import get_snapshot, list_snapshots
from backend.snapshots import capture_snapshot, snapshot_content

UTC = timezone.utc
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


def test_text_snapshot_hashes_stores_bytes_and_verifies(isolated_db):
    content = "Official test capture.\nSecond line."
    snapshot = capture_snapshot(
        "live",
        url="https://example.test/capture",
        text=content,
        official_status="Synthetic test — not official",
        forgeability="Low for test",
        now=NOW,
    )
    expected_hash = hashlib.sha256(content.encode("utf-8")).hexdigest()
    assert snapshot["snapshot_hash"] == expected_hash
    assert snapshot["hash_verified"] is True
    assert snapshot["bytes"] == len(content.encode("utf-8"))
    assert snapshot["http_status"] is None
    assert snapshot["content_type"].startswith("text/plain")
    assert snapshot["official_status"] == "Synthetic test — not official"
    assert snapshot["forgeability"] == "Low for test"
    assert snapshot["excerpt"].startswith("Official test capture.")

    stored = get_snapshot("live", expected_hash, include_content=True)
    assert stored is not None
    assert stored["content"] == content.encode("utf-8")
    assert snapshot_content("live", expected_hash) == (content.encode("utf-8"), "text/plain; charset=utf-8")
    assert len(list_snapshots("live")) == 1
    # The API-facing list must not leak raw content.
    assert "content" not in list_snapshots("live")[0]

    # Re-capturing identical bytes updates the same hash row instead of duplicating it.
    capture_snapshot("live", url="https://example.test/capture-2", text=content, now=NOW)
    assert len(list_snapshots("live")) == 1


def test_snapshot_validates_scheme_text_and_private_destinations(isolated_db):
    with pytest.raises(ValueError, match="http"):
        capture_snapshot("live", url="file:///etc/passwd", text="x")
    with pytest.raises(ValueError, match="empty"):
        capture_snapshot("live", url="https://example.test/x", text="")
    # No supplied text: the helper resolves the host and refuses loopback before fetching.
    with pytest.raises(ValueError, match="non-public"):
        capture_snapshot("live", url="http://127.0.0.1:9/private", text=None, now=NOW)
    assert list_snapshots("live") == []


def test_snapshot_redirect_to_private_host_is_refused(isolated_db, monkeypatch):
    real_getaddrinfo = __import__("socket").getaddrinfo

    def fake_getaddrinfo(host, port, *args, **kwargs):
        if host == "public.test":
            return [(2, 1, 6, "", ("93.184.216.34", port))]
        return real_getaddrinfo(host, port, *args, **kwargs)

    monkeypatch.setattr("backend.snapshots.socket.getaddrinfo", fake_getaddrinfo)

    class RedirectClient:
        def __init__(self, **_kwargs):
            self.urls = []

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def get(self, url):
            self.urls.append(url)
            return type(
                "RedirectResponse",
                (),
                {
                    "status_code": 302,
                    "headers": {"location": "http://127.0.0.1:9/secret"},
                    "content": b"",
                },
            )()

    clients = []

    def make_client(**kwargs):
        client = RedirectClient(**kwargs)
        clients.append(client)
        return client

    monkeypatch.setattr("backend.snapshots.httpx.Client", make_client)
    with pytest.raises(ValueError, match="non-public"):
        capture_snapshot("live", url="https://public.test/redirect", text=None, now=NOW)
    assert clients and clients[0].urls == ["https://public.test/redirect"]
    assert list_snapshots("live") == []
