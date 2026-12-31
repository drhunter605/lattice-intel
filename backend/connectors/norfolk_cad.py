"""City of Norfolk Fire-Rescue calls-for-service connector (keyless Socrata).

Polls the public Norfolk open-data dataset u9wr-q74w (daily Fire-Rescue call
counts by station). Rows are daily aggregate dispatch statistics for Norfolk,
VA, near the KAKQ monitored point in Hampton Roads. Events are placed at the
KAKQ proxy point and kept as global context only; they are counts, not
incident locations, and never add to alert scores.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from ..part9_config import LOCATION_BY_ID
from .base import ConnectorResult

UTC = timezone.utc
NORFOLK_PROVIDER = "norfolk_socrata"
NORFOLK_DATASET_URL = "https://data.norfolk.gov/resource/u9wr-q74w.json"
NORFOLK_SITE_URL = "https://data.norfolk.gov/d/u9wr-q74w"
NORFOLK_CACHE_SECONDS = 1800
NORFOLK_LOOKBACK_HOURS = 72
NORFOLK_PROXY_LOCATION_ID = "KAKQ"
COUNT_FIELDS: tuple[str, ...] = (
    "structure_fire",
    "brush_fire",
    "vehicle_fire",
    "marine_fire",
    "fire",
    "fire_alarm",
    "smoke_investigation",
    "medical_emergency",
    "medical_alarm",
    "co_alarm",
    "traffic_collision",
    "aircraft_emergency",
    "plane_crash",
    "technical_rescue",
    "water_rescue",
    "hazardous_material",
    "hazardous_condition",
    "fire_marshal",
    "public_service",
    "special_event",
    "pd_assist",
    "autoaid",
    "mutual_aid",
)


def _int(value: Any) -> int:
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return 0


def normalize_norfolk_fire_calls(
    payload: Any,
    now: datetime | None = None,
) -> list[NormalizedEvent]:
    """Turn Norfolk Fire-Rescue daily station rows into global context events."""
    now = now or utcnow()
    if not isinstance(payload, list):
        return []
    proxy = LOCATION_BY_ID.get(NORFOLK_PROXY_LOCATION_ID) or {}
    proxy_lat = float(proxy.get("lat", 36.98405))
    proxy_lon = float(proxy.get("lon", -77.00736))
    cutoff = now - timedelta(hours=NORFOLK_LOOKBACK_HOURS)
    parsed: list[tuple[datetime, str, dict[str, int], int]] = []
    for row in payload:
        if not isinstance(row, dict):
            continue
        station = str(row.get("stationid") or "").strip()
        date_text = str(row.get("callreceiveddate") or "").strip()[:10]
        if not station or len(date_text) != 10:
            continue
        try:
            observed_at = datetime.strptime(date_text, "%Y-%m-%d").replace(tzinfo=UTC)
        except ValueError:
            continue
        if observed_at < cutoff or observed_at > now + timedelta(days=1):
            continue
        counts = {field: _int(row.get(field)) for field in COUNT_FIELDS if _int(row.get(field)) > 0}
        total = _int(row.get("total")) or sum(counts.values())
        if total <= 0:
            continue
        parsed.append((observed_at, station, counts, total))
    if not parsed:
        return []
    latest_date = max(item[0] for item in parsed)
    events: list[NormalizedEvent] = []
    for observed_at, station, counts, total in parsed:
        if observed_at != latest_date:
            continue
        date_text = observed_at.strftime("%Y-%m-%d")
        detail = ", ".join(
            f"{field.replace('_', ' ')} {count}" for field, count in sorted(counts.items())
        )
        events.append(
            NormalizedEvent(
                source="norfolk_cad",
                external_id=f"norfolk_fire:{date_text}:{station}",
                category="other",
                title=f"Norfolk Fire-Rescue {station}: {total} calls on {date_text}"[:300],
                summary=(
                    f"City of Norfolk Fire-Rescue daily call counts for {date_text} "
                    f"(date-only, UTC) at {station}: {detail or 'no category detail'}. "
                    "Placed at the KAKQ monitored point as a labelled proxy; these are "
                    "dispatch counts by station, not incident locations. Context only; "
                    "never adds to alert scores."
                )[:900],
                lat=proxy_lat,
                lon=proxy_lon,
                observed_at=observed_at,
                url=NORFOLK_SITE_URL,
                location_name="Norfolk, VA (KAKQ proxy point)",
                location_precision="point",
                scope="global",
                raw={
                    "context_type": "norfolk_fire_rescue_daily",
                    "context_lookback_hours": NORFOLK_LOOKBACK_HOURS,
                    "date": date_text,
                    "date_only": True,
                    "station_id": station,
                    "total": total,
                    "counts": counts,
                    "proxy_location_id": NORFOLK_PROXY_LOCATION_ID,
                    "proxy_point": True,
                    "source_feed": (
                        "City of Norfolk Open Data — Fire-Rescue Calls for Service "
                        "(Socrata u9wr-q74w)"
                    ),
                    "note": (
                        "Daily aggregate dispatch counts at a proxy point; not incident "
                        "locations and never a strike, attack, or hazard attribution."
                    ),
                },
            )
        )
    events.sort(key=lambda item: (item.observed_at, item.raw.get("station_id") or ""), reverse=True)
    return events


def fetch_norfolk_fire_calls(
    client: HttpClient,
    now: datetime | None = None,
) -> ConnectorResult:
    now = now or utcnow()
    since = (now - timedelta(hours=NORFOLK_LOOKBACK_HOURS)).strftime("%Y-%m-%d")
    params = {
        "$where": f"callreceiveddate >= '{since}'",
        "$order": "callreceiveddate DESC, stationid ASC",
        "$limit": "200",
    }
    try:
        response = client.fetch_with_guard(
            NORFOLK_PROVIDER, NORFOLK_DATASET_URL, params, NORFOLK_CACHE_SECONDS
        )
    except Exception as exc:
        return ConnectorResult(
            status="error",
            message=f"Norfolk Fire-Rescue request failed: {type(exc).__name__}: {str(exc)[:180]}",
        )
    if response.status_code == 304:
        return ConnectorResult(
            status="empty", message="Norfolk Fire-Rescue calls not modified (cache hit)."
        )
    if response.status_code >= 400:
        return ConnectorResult(
            status="error",
            message=f"Norfolk Fire-Rescue calls returned HTTP {response.status_code}.",
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(
            status="error", message="Norfolk Fire-Rescue calls returned a non-JSON body."
        )
    if isinstance(payload, dict) and payload.get("error"):
        return ConnectorResult(
            status="error",
            message=f"Norfolk Fire-Rescue Socrata error: {str(payload.get('error'))[:180]}",
        )
    events = normalize_norfolk_fire_calls(payload, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message=(
                f"Norfolk Fire-Rescue returned no daily station rows inside the "
                f"{NORFOLK_LOOKBACK_HOURS} h lookback."
            ),
            data={"kind": "municipal_context", "source": "norfolk_cad", "snapshot": True},
        )
    latest_date = events[0].observed_at.strftime("%Y-%m-%d")
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} Norfolk Fire-Rescue daily station row(s) for {latest_date} "
            "(date-only, UTC) at the KAKQ proxy point; context only, never an incident location."
        ),
        events=events,
        fetched=len(events),
        data={
            "kind": "municipal_context",
            "source": "norfolk_cad",
            "count": len(events),
            "latest_date": latest_date,
            "snapshot": True,
        },
    )
