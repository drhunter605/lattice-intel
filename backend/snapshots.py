"""Evidence snapshots: capture bytes, hash them, and keep the capture metadata.

The API lets an analyst capture either a public URL or supplied text. Private,
loopback, link-local, and reserved destinations are refused. Content is capped
at 5 MB and stored with the snapshot so the SHA-256 can be re-verified later.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import socket
from datetime import datetime
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx

from .db import get_snapshot, upsert_snapshots
from .models import SnapshotRecord
from .normalize import utcnow

MAX_SNAPSHOT_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 3
RETRIEVAL_TIMEOUT_SECONDS = 15.0
REDIRECT_STATUSES = {301, 302, 303, 307, 308}
USER_AGENT = "LATTICE-OSINT/0.2 (public-data research prototype)"
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def _validate_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Snapshot URL must be an http(s) URL with a host.")


def _assert_public_host(hostname: str, port: int) -> None:
    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError(f"Could not resolve snapshot host: {hostname}") from exc
    for info in infos:
        raw_ip = str(info[4][0]).split("%", 1)[0]
        address = ipaddress.ip_address(raw_ip)
        if (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_multicast
            or address.is_reserved
            or address.is_unspecified
        ):
            raise ValueError("Snapshot URL points to a non-public address.")


def _extract_title(content: bytes, content_type: str) -> str:
    if "html" not in content_type.lower():
        return ""
    match = _TITLE_RE.search(content[:100_000].decode("utf-8", errors="replace"))
    return " ".join(match.group(1).split())[:200] if match else ""


def _fetch_public(url: str) -> httpx.Response:
    """Fetch a public URL, checking the host again on every redirect hop."""
    _validate_url(url)
    current = url
    redirects = 0
    with httpx.Client(
        timeout=RETRIEVAL_TIMEOUT_SECONDS,
        follow_redirects=False,
        headers={"User-Agent": USER_AGENT},
    ) as client:
        while True:
            parsed = urlparse(current)
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
            _assert_public_host(parsed.hostname or "", port)
            response = client.get(current)
            location = response.headers.get("location")
            if response.status_code in REDIRECT_STATUSES and location:
                redirects += 1
                if redirects > MAX_REDIRECTS:
                    raise ValueError(f"Snapshot URL redirected more than {MAX_REDIRECTS} times.")
                current = urljoin(current, location)
                _validate_url(current)
                continue
            return response


def capture_snapshot(
    dataset: str,
    *,
    url: str,
    text: str | None = None,
    official_status: str = "Unassessed — captured by analyst",
    forgeability: str = "Not assessed",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Capture a URL or supplied text, store the bytes and SHA-256, return metadata."""
    now = now or utcnow()
    _validate_url(url)
    title = ""
    if text is not None:
        content = text.encode("utf-8")
        if len(content) > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot text exceeds the 5 MB limit.")
        if not content:
            raise ValueError("Snapshot text is empty.")
        http_status = None
        content_type = "text/plain; charset=utf-8"
    else:
        response = _fetch_public(url)
        content = response.content
        if len(content) > MAX_SNAPSHOT_BYTES:
            raise ValueError("Snapshot content exceeds the 5 MB limit.")
        http_status = response.status_code
        content_type = response.headers.get("content-type", "application/octet-stream")
        title = _extract_title(content, content_type)
    digest = hashlib.sha256(content).hexdigest()
    record = SnapshotRecord(
        snapshot_hash=digest,
        url=url,
        captured_at=now,
        http_status=http_status,
        content_type=content_type,
        content=content,
        title=title or "Captured snapshot",
        official_status=official_status.strip()[:160] or "Unassessed",
        forgeability=forgeability.strip()[:160] or "Not assessed",
    )
    upsert_snapshots(dataset, [record])
    captured = get_snapshot(dataset, digest)
    assert captured is not None
    return captured


def snapshot_content(dataset: str, snapshot_hash: str) -> tuple[bytes, str] | None:
    """Return stored bytes and content type for a snapshot, or None."""
    snapshot = get_snapshot(dataset, snapshot_hash, include_content=True)
    if snapshot is None:
        return None
    return snapshot["content"], snapshot["content_type"]
