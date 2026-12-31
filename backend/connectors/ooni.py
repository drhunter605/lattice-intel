"""OONI Explorer aggregation connector (keyless internet accessibility context).

Polls the public OONI API aggregation endpoint for web-connectivity measurements
in the AOI countries. The latest complete UTC day gives a blocking ratio
(anomaly + confirmed over total measurements). OONI probes are volunteers and
cover specific test lists, so a high ratio is an accessibility signal, not proof
of a national outage. Rows are logged as Part 9 context (domain connectivity).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..config import PIR
from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

UTC = timezone.utc
OONI_PROVIDER = "ooni"
OONI_ENDPOINT = "https://api.ooni.io/api/v1/aggregation"
OONI_SITE_URL = "https://explorer.ooni.org/"
OONI_CACHE_SECONDS = 1800
OONI_LOOKBACK_DAYS = 7
OONI_MIN_MEASUREMENTS = 20
OONI_TEST_NAME = "web_connectivity"
OONI_COUNTRIES = {
    "IR": "Iran",
    "AE": "United Arab Emirates",
    "OM": "Oman",
}


def _parse_day(value: Any) -> str:
    text = str(value or "").strip()
    return text[:10] if len(text) >= 10 else ""


def normalize_ooni_aggregation(
    payloads: dict[str, Any],
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Build one blocking-ratio observation per country from OONI daily counts."""
    now = now or utcnow()
    bbox = PIR["bbox"]
    lat = (float(bbox["south"]) + float(bbox["north"])) / 2.0
    lon = (float(bbox["west"]) + float(bbox["east"])) / 2.0
    today = now.date()
    observations: list[dict[str, Any]] = []
    for code, payload in payloads.items():
        rows = payload.get("result") if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            continue
        days: dict[str, dict[str, int]] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            day = _parse_day(row.get("measurement_start_day"))
            if not day:
                continue
            try:
                day_date = datetime.strptime(day, "%Y-%m-%d").date()
            except ValueError:
                continue
            if day_date >= today:
                continue
            bucket = days.setdefault(
                day,
                {"measurement_count": 0, "anomaly_count": 0, "confirmed_count": 0,
                 "failure_count": 0, "ok_count": 0},
            )
            for key in bucket:
                try:
                    bucket[key] += max(0, int(row.get(key) or 0))
                except (TypeError, ValueError):
                    continue
        latest_day = ""
        for day in sorted(days, reverse=True):
            if days[day]["measurement_count"] >= OONI_MIN_MEASUREMENTS:
                latest_day = day
                break
        if not latest_day:
            continue
        counts = days[latest_day]
        total = counts["measurement_count"]
        blocked = counts["anomaly_count"] + counts["confirmed_count"]
        ratio = round(blocked / total, 4) if total else 0.0
        country_name = OONI_COUNTRIES.get(code, code)
        observations.append(
            {
                "observation_id": f"part9:ooni:{code}:{latest_day}",
                "kind": "internet_accessibility",
                "source": "ooni",
                "domain": "connectivity",
                "metric": "ooni_blocking_ratio",
                "value": ratio,
                "unit": "ratio 0-1",
                "lat": round(lat, 4),
                "lon": round(lon, 4),
                "location_id": code,
                "location_name": f"{country_name} (OONI probe country)",
                "observed_at": to_iso(now),
                "title": (
                    f"OONI web-connectivity blocking ratio {ratio:.3f} — "
                    f"{country_name} ({latest_day})"
                ),
                "summary": (
                    f"OONI web-connectivity probes in {country_name} on {latest_day} (UTC): "
                    f"{counts['anomaly_count']} anomaly and {counts['confirmed_count']} "
                    f"confirmed out of {total} measurements (ratio {ratio:.3f}); "
                    f"{counts['ok_count']} OK, {counts['failure_count']} failed. "
                    "Volunteer probe measurements on a test list; high values can be "
                    "censorship, filtering, or network failure. Accessibility context "
                    "only, not a national outage or attack attribution."
                ),
                "raw": {
                    "country_code": code,
                    "country_name": country_name,
                    "day": latest_day,
                    "test_name": OONI_TEST_NAME,
                    "measurement_count": total,
                    "anomaly_count": counts["anomaly_count"],
                    "confirmed_count": counts["confirmed_count"],
                    "failure_count": counts["failure_count"],
                    "ok_count": counts["ok_count"],
                    "blocking_ratio": ratio,
                    "country_scope": True,
                    "proxy_point": "AOI center",
                    "source_role": "direct_observation",
                    "source_feed": "OONI Explorer aggregation API (web_connectivity)",
                    "source_url": OONI_SITE_URL,
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    observations.sort(key=lambda row: str(row["location_id"]))
    return observations


def fetch_ooni(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    since = (now - timedelta(days=OONI_LOOKBACK_DAYS)).strftime("%Y-%m-%d")
    until = now.strftime("%Y-%m-%d")
    payloads: dict[str, Any] = {}
    errors: list[str] = []
    for code in OONI_COUNTRIES:
        params = {
            "since": since,
            "until": until,
            "probe_cc": code,
            "test_name": OONI_TEST_NAME,
            "axis_x": "measurement_start_day",
        }
        try:
            response = client.fetch_with_guard(
                OONI_PROVIDER, OONI_ENDPOINT, params, OONI_CACHE_SECONDS
            )
            if response.status_code == 304:
                continue
            if response.status_code >= 400:
                errors.append(f"{code}: HTTP {response.status_code}")
                continue
            payloads[code] = response.json()
        except Exception as exc:
            errors.append(f"{code}: {type(exc).__name__}: {str(exc)[:120]}")
    if errors and not payloads:
        return ConnectorResult(
            status="error", message="OONI aggregation request failed: " + "; ".join(errors)
        )
    observations = normalize_ooni_aggregation(payloads, now)
    if not observations:
        suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
        return ConnectorResult(
            status="empty",
            message=(
                f"OONI returned no complete day with at least {OONI_MIN_MEASUREMENTS} "
                f"web-connectivity measurements in the AOI countries.{suffix}"
            ),
        )
    suffix = f" Partial errors: {'; '.join(errors)}" if errors else ""
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(observations)} OONI country accessibility ratio(s) logged as connectivity "
            f"context; accessibility signal only, not a full outage.{suffix}"
        ),
        fetched=len(observations),
        data={
            "kind": "context",
            "source": "ooni",
            "count": len(observations),
            "observations": observations,
        },
    )
