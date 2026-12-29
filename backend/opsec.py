"""Query OPSEC helpers: target-lookup routing, cache hashing, export cleanup.

Third-party APIs can log collection interests. Sensitive target lookups are
blocked unless an opt-in proxy is set, and cache keys are HMAC hashes so raw
queries are not stored. ArchiveBox/SingleFile exports strip cookies and tokens.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .db import cache_get, cache_set
from .normalize import utcnow
from .part3_config import OPS_CACHE_SALT, TARGET_LOOKUP_PROXY

SENSITIVE_QUERY_KEYS = {
    "token", "access_token", "api_key", "apikey", "key", "auth", "authorization",
    "session", "sessionid", "cookie", "password", "secret", "sig", "signature",
}
SENSITIVE_HEADER_KEYS = {
    "cookie", "set-cookie", "authorization", "proxy-authorization", "x-api-key",
    "api-key", "x-auth-token", "x-session-token",
}
SENSITIVE_EXPORT_KEYS = {
    "cookie", "cookies", "set-cookie", "authorization", "token", "access_token",
    "refresh_token", "api_key", "apikey", "auth", "password", "secret",
    "session", "sessionid", "headers", "request_headers",
}


class OpsecError(RuntimeError):
    """Raised when a sensitive lookup is requested without an approved route."""


@dataclass(frozen=True)
class OpsecPolicy:
    target_proxy: str = TARGET_LOOKUP_PROXY
    cache_salt: str = OPS_CACHE_SALT

    def route_for_sensitive(self) -> dict[str, Any]:
        if self.target_proxy:
            return {
                "allowed": True,
                "mode": "opt_in_proxy",
                "proxy_configured": True,
                "proxy_display": _redact_url(self.target_proxy),
                "message": "Sensitive target lookup may use the configured opt-in proxy.",
            }
        return {
            "allowed": False,
            "mode": "blocked",
            "proxy_configured": False,
            "proxy_display": "",
            "message": (
                "Sensitive target lookup blocked: set LATTICE_TARGET_PROXY to an "
                "approved egress proxy before sending queries to a third-party API."
            ),
        }

    def require_route(self) -> str:
        route = self.route_for_sensitive()
        if not route["allowed"]:
            raise OpsecError(route["message"])
        return self.target_proxy

    def cache_key(self, method: str, url: str, body: str = "") -> str:
        """Return an HMAC-SHA256 cache key; the raw URL is not stored."""
        normalized = f"{method.upper()}|{url.strip()}|{body}".encode("utf-8")
        return hmac.new(self.cache_salt.encode("utf-8"), normalized, hashlib.sha256).hexdigest()


def _redact_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or "proxy"
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.scheme}://{host}{port}"


def strip_tokens_from_url(url: str) -> str:
    parsed = urlparse(url)
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key.lower() not in SENSITIVE_QUERY_KEYS
    ]
    return urlunparse(parsed._replace(query=urlencode(query)))


def sanitize_export_headers(headers: dict[str, Any] | None) -> dict[str, Any]:
    if not headers:
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in headers.items():
        if str(key).lower() in SENSITIVE_HEADER_KEYS:
            continue
        if str(key).lower() in {"referer", "origin"}:
            cleaned[key] = strip_tokens_from_url(str(value))
            continue
        cleaned[key] = value
    return cleaned


def sanitize_archive_export(value: Any) -> Any:
    """Recursively remove cookies, tokens, and auth headers from an export payload."""
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for key, item in value.items():
            lowered = str(key).lower()
            if lowered in SENSITIVE_EXPORT_KEYS:
                continue
            if lowered == "url" and isinstance(item, str):
                cleaned[key] = strip_tokens_from_url(item)
            else:
                cleaned[key] = sanitize_archive_export(item)
        return cleaned
    if isinstance(value, list):
        return [sanitize_archive_export(item) for item in value]
    if isinstance(value, str):
        return strip_tokens_from_url(value) if value.startswith(("http://", "https://")) else value
    return value


def cached_json_get(
    client: Any,
    url: str,
    *,
    source: str = "",
    ttl_seconds: int = 3600,
    sensitive: bool = False,
    policy: OpsecPolicy | None = None,
    now: Any = None,
) -> dict[str, Any]:
    """GET JSON through a hashed cache and an opt-in sensitive-lookup route.

    Returns {data, cache_hit, fetched_at, sensitive, cache_key}. Sensitive calls
    are refused before network I/O unless an approved proxy is configured.
    """
    policy = policy or OpsecPolicy()
    if sensitive:
        policy.require_route()
    now = now or utcnow()
    key = policy.cache_key("GET", url)
    cached = cache_get(key, now)
    if cached is not None:
        return {
            "data": cached["body"],
            "cache_hit": True,
            "fetched_at": cached["fetched_at"],
            "sensitive": cached["sensitive"],
            "cache_key": key,
            "status_code": cached["status_code"],
        }
    response = client.get(url)
    body = response.content
    from datetime import timedelta

    cache_set(
        key,
        body,
        source=source,
        status_code=getattr(response, "status_code", None),
        content_type=getattr(response, "headers", {}).get("content-type", "application/json"),
        fetched_at=now,
        expires_at=now + timedelta(seconds=max(1, ttl_seconds)),
        sensitive=sensitive,
    )
    return {
        "data": body,
        "cache_hit": False,
        "fetched_at": now.isoformat(),
        "sensitive": sensitive,
        "cache_key": key,
        "status_code": getattr(response, "status_code", None),
    }
