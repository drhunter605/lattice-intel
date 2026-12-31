"""Shared outbound HTTP guard for every adapter (Part 6).

Every network request goes through HttpClient.fetch_with_guard(provider, url,
params, ttl_s). The guard enforces:

- provider cadence (30 minutes for REST, daily for bulk/delta)
- SQLite-backed TTL + ETag/Last-Modified cache keyed by
  (provider, endpoint, params_hash)
- persistent fixed-window token bucket in api_usage_log
- Retry-After / exponential backoff with jitter (max 5 retries)
- a 30-minute circuit breaker per provider, logged to ingest_health
- fail-closed refusal when a provider has no valid rate-limit entry
"""

from __future__ import annotations

import hashlib
import json
import os
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable

import httpx

from .config import REQUEST_TIMEOUT_SECONDS
from .db import (
    api_usage_acquire,
    api_usage_clear_circuit,
    api_usage_latest,
    api_usage_mark_429,
    api_usage_set_circuit,
    get_ingest_health,
    guard_cache_get,
    guard_cache_put,
    guard_cache_touch,
    guard_state_get,
    guard_state_mark,
    init_db,
    update_ingest_health,
)
from .normalize import from_iso, to_iso, utcnow
from .part6_config import (
    get_provider_policy,
    resolve_provider,
    validate_policy,
)

USER_AGENT = "LATTICE-OSINT/0.6 (public-data research prototype)"
UTC = timezone.utc
# Never sleep longer than this between retries. A provider can ask for a wait
# of many minutes (for example a shared IP at its hourly cap); fail that feed
# and let the breaker pause it instead of holding the collection open.
MAX_RETRY_WAIT_SECONDS = float(os.getenv("LATTICE_MAX_RETRY_WAIT_SECONDS", "30"))
# When a provider asks for a long wait (for example a daily quota reset), keep
# the circuit open for that wait instead of polling again after 30 minutes.
MAX_CIRCUIT_WAIT_SECONDS = float(os.getenv("LATTICE_MAX_CIRCUIT_WAIT_SECONDS", "86400"))
# A 429 with no Retry-After waits at least this long. GDELT asks for one
# request every 5 seconds.
MIN_429_RETRY_SECONDS = float(os.getenv("LATTICE_MIN_429_RETRY_SECONDS", "5"))


class RateLimitConfigError(RuntimeError):
    """Raised before any network call when a provider fails closed."""


class GuardedHttpError(httpx.HTTPError):
    """HTTP error raised by GuardedResponse.raise_for_status()."""

    def __init__(self, status_code: int, message: str, provider: str = "", url: str = ""):
        self.status_code = status_code
        self.provider = provider
        self.url = url
        super().__init__(message)


@dataclass
class GuardedResponse:
    """Minimal response surface used by existing connectors."""

    provider: str
    url: str
    status_code: int
    content: bytes = b""
    headers: httpx.Headers = field(default_factory=httpx.Headers)
    cache_hit: bool = False
    not_modified: bool = False
    stale: bool = False
    cadence_deferred: bool = False
    attempts: int = 0
    retry_delays: list[float] = field(default_factory=list)
    retry_after: float | None = None
    error: str = ""
    circuit_open_until: str | None = None

    @property
    def text(self) -> str:
        if not self.content:
            return ""
        try:
            return self.content.decode("utf-8")
        except UnicodeDecodeError:
            return self.content.decode("utf-8", errors="replace")

    @property
    def ok(self) -> bool:
        return (200 <= self.status_code < 300) or self.status_code == 304

    def json(self) -> Any:
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        if self.status_code >= 400 or self.status_code == 0:
            detail = self.text.strip()[:240] or self.error or "request failed"
            raise GuardedHttpError(
                self.status_code,
                f"{self.provider}: HTTP {self.status_code}: {detail}",
                provider=self.provider,
                url=self.url,
            )


def canonical_params_hash(params: Any) -> str:
    """Stable SHA-256 of request parameters for the cache tuple."""
    if params is None:
        payload = ""
    elif isinstance(params, dict):
        items = sorted(
            (str(key), "" if value is None else str(value))
            for key, value in params.items()
        )
        payload = json.dumps(items, separators=(",", ":"), ensure_ascii=False)
    else:
        payload = json.dumps(params, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_retry_after(value: Any, now: datetime | None = None) -> float | None:
    """Parse Retry-After seconds or HTTP-date into a non-negative delay."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        seconds = float(text)
        return max(0.0, seconds)
    except ValueError:
        pass
    try:
        parsed = parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        return None
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    now = now or utcnow()
    return max(0.0, (parsed - now).total_seconds())


def _response_bytes(response: Any) -> bytes:
    content = getattr(response, "content", None)
    if isinstance(content, (bytes, bytearray)):
        return bytes(content)
    if isinstance(content, str):
        return content.encode("utf-8")
    text = getattr(response, "text", "")
    if isinstance(text, str):
        return text.encode("utf-8")
    return b""


def _response_headers(response: Any) -> httpx.Headers:
    headers = getattr(response, "headers", None)
    if headers is None:
        return httpx.Headers()
    try:
        return httpx.Headers(headers)
    except (TypeError, ValueError):
        return httpx.Headers({str(k): str(v) for k, v in dict(headers).items()})


def _cached_headers(entry: dict[str, Any]) -> httpx.Headers:
    headers: dict[str, str] = {}
    if entry.get("content_type"):
        headers["content-type"] = str(entry["content_type"])
    if entry.get("etag"):
        headers["etag"] = str(entry["etag"])
    if entry.get("last_modified"):
        headers["last-modified"] = str(entry["last_modified"])
    return httpx.Headers(headers)


def _cached_response(
    entry: dict[str, Any],
    *,
    provider: str,
    url: str,
    status_code: int,
    not_modified: bool = False,
    cadence_deferred: bool = False,
    stale: bool = False,
) -> GuardedResponse:
    return GuardedResponse(
        provider=provider,
        url=url,
        status_code=status_code,
        content=entry.get("body") or b"",
        headers=_cached_headers(entry),
        cache_hit=True,
        not_modified=not_modified,
        stale=stale,
        cadence_deferred=cadence_deferred,
        attempts=0,
        error="",
    )


class HttpClient:
    """Single guarded HTTP wrapper used by every adapter."""

    def __init__(
        self,
        client: httpx.Client | None = None,
        *,
        now_fn: Callable[[], datetime] | None = None,
        sleep_fn: Callable[[float], None] | None = None,
        rng: Any = None,
    ) -> None:
        self._owns_client = client is None
        self._client = client or httpx.Client(
            timeout=REQUEST_TIMEOUT_SECONDS,
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        self._now_fn = now_fn
        self._sleep_fn = sleep_fn
        self._rng = rng
        init_db()

    def close(self) -> None:
        if self._client is not None and self._owns_client:
            self._client.close()
            self._client = None

    def __enter__(self) -> "HttpClient":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def _now(self) -> datetime:
        return self._now_fn() if self._now_fn is not None else utcnow()

    def _sleep(self, seconds: float) -> None:
        if seconds <= 0:
            return
        if self._sleep_fn is not None:
            self._sleep_fn(seconds)
        else:
            time.sleep(seconds)

    def _jitter(self, base: float) -> float:
        rng = self._rng if self._rng is not None else random
        return float(rng.uniform(0.0, max(0.0, base)))

    def _send(
        self,
        method: str,
        url: str,
        params: dict[str, Any] | None,
        headers: dict[str, str] | None,
        json_body: Any,
    ) -> Any:
        assert self._client is not None
        kwargs: dict[str, Any] = {}
        if params:
            kwargs["params"] = params
        if headers:
            kwargs["headers"] = headers
        if json_body is not None:
            kwargs["json"] = json_body
        if method.upper() == "GET":
            return self._client.get(url, **kwargs)
        return self._client.request(method.upper(), url, **kwargs)

    def _log_health(self, provider: str, now: datetime, **fields: Any) -> None:
        try:
            update_ingest_health(provider, now=now, **fields)
        except Exception:
            # Health logging must never break the outbound call path.
            pass

    def fetch_with_guard(
        self,
        provider: str,
        url: str,
        params: dict[str, Any] | None = None,
        ttl_s: int | float | None = None,
        *,
        method: str = "GET",
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        now: datetime | None = None,
    ) -> GuardedResponse:
        """Fetch a URL under cadence, cache, token-bucket, retry and circuit rules."""
        now = now or self._now()
        raw_provider = str(provider or "")
        policy = get_provider_policy(provider)
        valid, detail = validate_policy(policy)
        if not policy or not valid:
            try:
                init_db()
                if raw_provider:
                    self._log_health(
                        raw_provider,
                        now,
                        status="blocked_missing_config",
                        last_error=detail,
                        cache_hit=False,
                    )
            except Exception:
                pass
            raise RateLimitConfigError(
                f"Refusing to poll {raw_provider!r}: {detail} "
                "Define a rate-limit config entry before polling."
            )

        canonical = resolve_provider(provider) or str(policy["provider"])
        endpoint = url
        params_hash = canonical_params_hash(params)
        interval_seconds = int(policy["interval_seconds"])
        ttl = (
            float(policy["default_ttl_seconds"])
            if ttl_s is None
            else max(0.0, float(ttl_s))
        )

        entry = guard_cache_get(canonical, endpoint, params_hash)
        state = guard_state_get(canonical, endpoint, params_hash)

        # 1. Fresh TTL cache: no network, no token.
        if entry is not None:
            try:
                expires_at = from_iso(str(entry["expires_at"]))
            except (TypeError, ValueError):
                expires_at = now
            if expires_at > now:
                return _cached_response(
                    entry,
                    provider=canonical,
                    url=url,
                    status_code=int(entry.get("status_code") or 200),
                )

        # 2. Open circuit: refuse before network and token consumption.
        health = get_ingest_health(canonical)
        open_until = health.get("circuit_open_until") if health else None
        if not open_until:
            usage_latest = api_usage_latest(canonical)
            if usage_latest:
                open_until = usage_latest.get("circuit_open_until")
        if open_until:
            try:
                open_until_dt = from_iso(str(open_until))
            except (TypeError, ValueError):
                open_until_dt = None
            if open_until_dt is not None and open_until_dt > now:
                message = (
                    f"{canonical}: circuit open until {to_iso(open_until_dt)}; "
                    "polling paused for cooldown."
                )
                self._log_health(
                    canonical,
                    now,
                    status="circuit_open",
                    last_error=str((health or {}).get("last_error") or message),
                    circuit_open_until=to_iso(open_until_dt),
                    cache_hit=False,
                )
                return GuardedResponse(
                    provider=canonical,
                    url=url,
                    status_code=503,
                    content=message.encode("utf-8"),
                    headers=httpx.Headers({"content-type": "text/plain; charset=utf-8"}),
                    cache_hit=False,
                    attempts=0,
                    error="circuit_open",
                    circuit_open_until=to_iso(open_until_dt),
                )

        # 3. Provider cadence per (provider, endpoint, params_key): no faster than interval.
        if state and state.get("last_attempt_at"):
            try:
                last_attempt = from_iso(str(state["last_attempt_at"]))
            except (TypeError, ValueError):
                last_attempt = None
            if last_attempt is not None:
                elapsed = (now - last_attempt).total_seconds()
                if elapsed < interval_seconds:
                    if entry is not None:
                        try:
                            stale = from_iso(str(entry["expires_at"])) <= now
                        except (TypeError, ValueError):
                            stale = True
                        return _cached_response(
                            entry,
                            provider=canonical,
                            url=url,
                            status_code=int(entry.get("status_code") or 200),
                            cadence_deferred=True,
                            stale=stale,
                        )
                    retry_at = last_attempt + timedelta(seconds=interval_seconds)
                    message = (
                        f"{canonical}: poll cadence not due until {to_iso(retry_at)}; "
                        "refused before network."
                    )
                    return GuardedResponse(
                        provider=canonical,
                        url=url,
                        status_code=503,
                        content=message.encode("utf-8"),
                        headers=httpx.Headers({"content-type": "text/plain; charset=utf-8"}),
                        cache_hit=False,
                        attempts=0,
                        error="cadence_not_due",
                    )

        request_headers: dict[str, str] = dict(headers or {})
        if entry is not None:
            etag = str(entry.get("etag") or "")
            last_modified = str(entry.get("last_modified") or "")
            if etag and not any(key.lower() == "if-none-match" for key in request_headers):
                request_headers["If-None-Match"] = etag
            if last_modified and not any(
                key.lower() == "if-modified-since" for key in request_headers
            ):
                request_headers["If-Modified-Since"] = last_modified

        requests_per_window = int(policy["requests_per_window"])
        window_seconds = int(policy["window_seconds"])
        max_retries = int(policy["max_retries"])
        retry_base = float(policy["retry_base_seconds"])
        cooldown_seconds = int(policy["circuit_cooldown_seconds"])

        attempts = 0
        retry_delays: list[float] = []
        last_retry_after: float | None = None
        last_429_at: str | None = (health or {}).get("last_429_at")

        while True:
            attempts += 1
            usage = api_usage_acquire(
                canonical, requests_per_window, window_seconds, now
            )
            window_start = usage["window_start"]
            if not usage["allowed"]:
                message = (
                    f"{canonical}: local token bucket exhausted "
                    f"({usage['req_count']}/{usage['requests_per_window']} in window); "
                    "refused before network."
                )
                self._log_health(
                    canonical,
                    now,
                    status="rate_limited_local",
                    last_error=message,
                    retries=attempts - 1,
                    cache_hit=False,
                    **({"last_429_at": last_429_at} if last_429_at else {}),
                )
                return GuardedResponse(
                    provider=canonical,
                    url=url,
                    status_code=429,
                    content=message.encode("utf-8"),
                    headers=httpx.Headers({"content-type": "text/plain; charset=utf-8"}),
                    cache_hit=False,
                    attempts=attempts - 1,
                    retry_delays=retry_delays,
                    error="token_bucket_exhausted",
                )

            guard_state_mark(
                canonical,
                endpoint,
                params_hash,
                attempted_at=now,
                status_code=None,
                error="",
            )

            try:
                response = self._send(method, url, params, request_headers, json_body)
                status_code = int(getattr(response, "status_code", 500))
                content = _response_bytes(response)
                response_headers = _response_headers(response)
            except httpx.HTTPError as exc:
                # Transport failures use the same retry loop as 5xx responses.
                response = None
                status_code = 599
                content = f"{type(exc).__name__}: {exc}".encode("utf-8")
                response_headers = httpx.Headers()
            except Exception as exc:  # defensive: never bypass the guard
                response = None
                status_code = 599
                content = f"{type(exc).__name__}: {exc}".encode("utf-8")
                response_headers = httpx.Headers()

            # 304 Not Modified: zero-payload cache hit.
            if status_code == 304:
                if entry is not None:
                    etag_new = response_headers.get("etag")
                    last_modified_new = response_headers.get("last-modified")
                    guard_cache_touch(
                        canonical,
                        endpoint,
                        params_hash,
                        checked_at=now,
                        expires_at=now + timedelta(seconds=ttl),
                        etag=etag_new,
                        last_modified=last_modified_new,
                    )
                    guard_state_mark(
                        canonical,
                        endpoint,
                        params_hash,
                        attempted_at=now,
                        status_code=304,
                        error="",
                    )
                    api_usage_clear_circuit(canonical)
                    self._log_health(
                        canonical,
                        now,
                        status="not_modified",
                        last_status_code=304,
                        last_error="",
                        last_attempt_at=now,
                        last_network_at=now,
                        last_success_at=now,
                        circuit_open_until=None,
                        consecutive_failures=0,
                        retries=attempts - 1,
                        cache_hit=1,
                        **({"last_429_at": last_429_at} if last_429_at else {}),
                    )
                    return _cached_response(
                        entry,
                        provider=canonical,
                        url=url,
                        status_code=304,
                        not_modified=True,
                    )
                guard_state_mark(
                    canonical,
                    endpoint,
                    params_hash,
                    attempted_at=now,
                    status_code=304,
                    error="304 without cached payload",
                )
                self._log_health(
                    canonical,
                    now,
                    status="not_modified",
                    last_status_code=304,
                    last_error="304 without cached payload",
                    last_attempt_at=now,
                    last_network_at=now,
                    consecutive_failures=0,
                    retries=attempts - 1,
                    cache_hit=0,
                )
                return GuardedResponse(
                    provider=canonical,
                    url=url,
                    status_code=304,
                    content=b"",
                    headers=response_headers,
                    cache_hit=False,
                    not_modified=True,
                    attempts=attempts,
                    retry_delays=retry_delays,
                    error="not_modified_without_cache",
                )

            # 2xx: persist the body, ETag and Last-Modified.
            if 200 <= status_code < 300:
                etag = response_headers.get("etag", "")
                last_modified = response_headers.get("last-modified", "")
                content_type = response_headers.get("content-type", "")
                expires_at = now + timedelta(seconds=ttl)
                guard_cache_put(
                    canonical,
                    endpoint,
                    params_hash,
                    status_code=status_code,
                    content_type=content_type,
                    etag=etag,
                    last_modified=last_modified,
                    body=content,
                    fetched_at=now,
                    checked_at=now,
                    expires_at=expires_at,
                )
                guard_state_mark(
                    canonical,
                    endpoint,
                    params_hash,
                    attempted_at=now,
                    status_code=status_code,
                    error="",
                )
                api_usage_clear_circuit(canonical)
                self._log_health(
                    canonical,
                    now,
                    status="ok",
                    last_status_code=status_code,
                    last_error="",
                    last_attempt_at=now,
                    last_network_at=now,
                    last_success_at=now,
                    circuit_open_until=None,
                    consecutive_failures=0,
                    retries=attempts - 1,
                    cache_hit=0,
                    **({"last_429_at": last_429_at} if last_429_at else {}),
                )
                return GuardedResponse(
                    provider=canonical,
                    url=url,
                    status_code=status_code,
                    content=content,
                    headers=response_headers,
                    cache_hit=False,
                    attempts=attempts,
                    retry_delays=retry_delays,
                    retry_after=last_retry_after,
                )

            # Retryable: 429 or 5xx (and transport failures mapped to 599).
            if status_code == 429 or 500 <= status_code < 600:
                if status_code == 429:
                    last_429_at = to_iso(now)
                    api_usage_mark_429(canonical, now, window_start)
                    self._log_health(canonical, now, last_429_at=now)

                retry_after = parse_retry_after(
                    response_headers.get("retry-after"), now
                )
                wait_too_long = (
                    retry_after is not None and retry_after > MAX_RETRY_WAIT_SECONDS
                )

                if attempts <= max_retries and not wait_too_long:
                    if retry_after is not None:
                        delay = retry_after
                    else:
                        delay = retry_base * (2 ** (attempts - 1)) + self._jitter(
                            retry_base
                        )
                        if status_code == 429:
                            delay = max(delay, MIN_429_RETRY_SECONDS)
                    last_retry_after = retry_after
                    retry_delays.append(round(delay, 6))
                    self._sleep(delay)
                    now = self._now()
                    continue

                # Retries exhausted (or the provider asked to wait too long):
                # trip one breaker for this provider. A long Retry-After holds
                # the circuit for the requested wait, up to the cap.
                cooldown = float(cooldown_seconds)
                if wait_too_long and retry_after is not None:
                    cooldown = max(cooldown, min(retry_after, MAX_CIRCUIT_WAIT_SECONDS))
                circuit_until = now + timedelta(seconds=cooldown)
                api_usage_set_circuit(canonical, circuit_until, window_start)
                detail_text = content.decode("utf-8", errors="replace").strip()[:240]
                error_message = (
                    f"{canonical}: HTTP {status_code} after {attempts} attempt(s) "
                    f"({attempts - 1} retries); circuit open until {to_iso(circuit_until)}."
                )
                if wait_too_long:
                    error_message += (
                        f" Retry-After {int(retry_after)}s is over the "
                        f"{int(MAX_RETRY_WAIT_SECONDS)}s wait cap; circuit held "
                        f"for {int(cooldown)}s."
                    )
                if detail_text:
                    error_message += f" {detail_text}"
                guard_state_mark(
                    canonical,
                    endpoint,
                    params_hash,
                    attempted_at=now,
                    status_code=status_code,
                    error=error_message,
                )
                prior_health = get_ingest_health(canonical) or {}
                failures = int(prior_health.get("consecutive_failures") or 0) + 1
                self._log_health(
                    canonical,
                    now,
                    status="circuit_open",
                    last_status_code=status_code,
                    last_error=error_message,
                    last_attempt_at=now,
                    last_network_at=now,
                    circuit_open_until=to_iso(circuit_until),
                    consecutive_failures=failures,
                    retries=attempts - 1,
                    cache_hit=0,
                    **({"last_429_at": last_429_at} if last_429_at else {}),
                )
                return GuardedResponse(
                    provider=canonical,
                    url=url,
                    status_code=status_code,
                    content=content,
                    headers=response_headers,
                    cache_hit=False,
                    attempts=attempts,
                    retry_delays=retry_delays,
                    retry_after=last_retry_after,
                    error="circuit_open",
                    circuit_open_until=to_iso(circuit_until),
                )

            # Other 4xx: no retry, no circuit trip; record the failure.
            detail_text = content.decode("utf-8", errors="replace").strip()[:240]
            error_message = f"{canonical}: HTTP {status_code}: {detail_text}".strip()
            guard_state_mark(
                canonical,
                endpoint,
                params_hash,
                attempted_at=now,
                status_code=status_code,
                error=error_message,
            )
            prior_health = get_ingest_health(canonical) or {}
            failures = int(prior_health.get("consecutive_failures") or 0) + 1
            self._log_health(
                canonical,
                now,
                status="error",
                last_status_code=status_code,
                last_error=error_message,
                last_attempt_at=now,
                last_network_at=now,
                consecutive_failures=failures,
                retries=attempts - 1,
                cache_hit=0,
                **({"last_429_at": last_429_at} if last_429_at else {}),
            )
            return GuardedResponse(
                provider=canonical,
                url=url,
                status_code=status_code,
                content=content,
                headers=response_headers,
                cache_hit=False,
                attempts=attempts,
                retry_delays=retry_delays,
                error=f"http_{status_code}",
            )


_INIT_KWARGS = {"client", "now_fn", "sleep_fn", "rng"}


def fetch_with_guard(
    provider: str,
    url: str,
    params: dict[str, Any] | None = None,
    ttl_s: int | float | None = None,
    **kwargs: Any,
) -> GuardedResponse:
    """Module-level wrapper around HttpClient.fetch_with_guard(...)."""
    init_kwargs = {key: kwargs.pop(key) for key in list(kwargs) if key in _INIT_KWARGS}
    with HttpClient(**init_kwargs) as client:
        return client.fetch_with_guard(provider, url, params, ttl_s, **kwargs)
