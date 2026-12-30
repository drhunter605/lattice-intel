"""NOAA NDBC buoy and CO-OPS tide-gauge connectors (keyless marine context)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..models import NormalizedEvent
from ..normalize import utcnow
from .base import ConnectorResult

UTC = timezone.utc
NDBC_LATEST_URL = "https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt"
NDBC_CACHE_SECONDS = 1800
NDBC_LOOKBACK_HOURS = 48
NDBC_PROVIDER = "noaa_ndbc"
# Fixed subset near monitored coastlines and automatic-region seas.
NDBC_STATION_IDS = (
    "41025", "41037", "41010", "41013", "42003", "46042", "46026",
    "44025", "CPXA2", "UNLA2", "DPLA2", "22101", "22105", "51202",
)

COOPS_URL = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
COOPS_STATION_IDS = ("8638610", "8723214", "8771341")
COOPS_CACHE_SECONDS = 1800
COOPS_LOOKBACK_HOURS = 48
COOPS_PROVIDER = "noaa_coops"


def _num(value: str | None) -> float | None:
    text = str(value or "").strip()
    if not text or text.upper() == "MM":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _fmt(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "n/a"
    return f"{value:.{digits}f}".rstrip("0").rstrip(".")


def normalize_ndbc_latest(
    text: str,
    now: datetime | None = None,
    limit: int = 30,
) -> list[NormalizedEvent]:
    """Parse selected stations from the NDBC latest-observations snapshot."""
    now = now or utcnow()
    if not text or not text.strip():
        return []
    selected = set(NDBC_STATION_IDS)
    events: list[NormalizedEvent] = []
    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < 20:
            continue
        station = parts[0]
        if station not in selected:
            continue
        try:
            lat = float(parts[1])
            lon = float(parts[2])
            observed_at = datetime(
                int(parts[3]), int(parts[4]), int(parts[5]),
                int(parts[6]), int(parts[7]), tzinfo=UTC,
            )
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        if now - observed_at > timedelta(hours=NDBC_LOOKBACK_HOURS):
            continue
        if observed_at > now + timedelta(minutes=30):
            continue
        wind_dir = _num(parts[8])
        wind = _num(parts[9])
        gust = _num(parts[10])
        wave = _num(parts[11])
        wave_period = _num(parts[12])
        pressure = _num(parts[15])
        air_temp = _num(parts[17])
        water_temp = _num(parts[18])
        tide = _num(parts[21]) if len(parts) > 21 else None
        if all(value is None for value in (wind, gust, wave, pressure, air_temp, water_temp)):
            continue
        bits = []
        if wind is not None:
            bits.append(f"wind {_fmt(wind, 1)} m/s")
        if gust is not None:
            bits.append(f"gust {_fmt(gust, 1)} m/s")
        if wind_dir is not None:
            bits.append(f"from {_fmt(wind_dir, 0)} deg")
        if wave is not None:
            bits.append(f"waves {_fmt(wave, 1)} m")
        if wave_period is not None:
            bits.append(f"period {_fmt(wave_period, 0)} s")
        if pressure is not None:
            bits.append(f"pressure {_fmt(pressure, 1)} hPa")
        if air_temp is not None:
            bits.append(f"air {_fmt(air_temp, 1)} C")
        if water_temp is not None:
            bits.append(f"water {_fmt(water_temp, 1)} C")
        detail = ", ".join(bits)
        title = f"NDBC station {station}: {bits[0] if bits else 'marine observation'}"
        summary = (
            f"NOAA NDBC latest marine observation at station {station}: {detail}. "
            "Context only; a buoy reading is not a hazard, incident, or strike attribution."
        )
        events.append(
            NormalizedEvent(
                source="noaa_ndbc",
                external_id=f"ndbc:{station}",
                category="maritime",
                title=title[:300],
                summary=summary[:900],
                lat=lat,
                lon=lon,
                observed_at=observed_at,
                url=f"https://www.ndbc.noaa.gov/station_page.php?station={station}",
                location_name=f"NDBC station {station}",
                location_precision="point",
                scope="global",
                raw={
                    "context_type": "ndbc_marine_observation",
                    "context_lookback_hours": NDBC_LOOKBACK_HOURS,
                    "station_id": station,
                    "wind_dir_deg": wind_dir,
                    "wind_mps": wind,
                    "gust_mps": gust,
                    "wave_height_m": wave,
                    "wave_period_s": wave_period,
                    "pressure_hpa": pressure,
                    "air_temp_c": air_temp,
                    "water_temp_c": water_temp,
                    "tide_ft": tide,
                    "source_feed": "NOAA NDBC latest observations",
                    "note": "Marine observation context only; not an incident attribution.",
                },
            )
        )
        if len(events) >= limit:
            break
    events.sort(key=lambda item: item.observed_at, reverse=True)
    return events


def fetch_noaa_ndbc(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard(
            NDBC_PROVIDER, NDBC_LATEST_URL, None, NDBC_CACHE_SECONDS
        )
    except Exception as exc:
        return ConnectorResult(
            status="error", message=f"NOAA NDBC request failed: {type(exc).__name__}: {str(exc)[:180]}"
        )
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="NOAA NDBC latest observations not modified.")
    if response.status_code >= 400:
        return ConnectorResult(status="error", message=f"NOAA NDBC returned HTTP {response.status_code}.")
    events = normalize_ndbc_latest(response.text, now)
    if not events:
        return ConnectorResult(
            status="empty",
            message="NOAA NDBC latest observations had no usable selected station inside the lookback.",
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(events)} NOAA NDBC marine observation(s) from selected stations; context only."
        ),
        events=events,
        fetched=len(events),
        data={
            "kind": "maritime_context",
            "source": "noaa_ndbc",
            "count": len(events),
            "snapshot": True,
        },
    )


def normalize_coops_water_level(
    payload: Any,
    station_id: str,
    now: datetime | None = None,
) -> list[NormalizedEvent]:
    """Parse one CO-OPS water-level response into a point context event."""
    now = now or utcnow()
    if not isinstance(payload, dict) or payload.get("error"):
        return []
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    rows = payload.get("data") if isinstance(payload.get("data"), list) else []
    parsed: list[tuple[datetime, dict[str, Any]]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            observed_at = datetime.strptime(str(row.get("t") or "")[:16], "%Y-%m-%d %H:%M").replace(tzinfo=UTC)
            value = float(row.get("v"))
        except (TypeError, ValueError):
            continue
        if now - observed_at > timedelta(hours=COOPS_LOOKBACK_HOURS):
            continue
        if observed_at > now + timedelta(minutes=30):
            continue
        parsed.append((observed_at, row))
    if not parsed:
        return []
    parsed.sort(key=lambda item: item[0], reverse=True)
    observed_at, row = parsed[0]
    station_name = str(metadata.get("name") or station_id).strip()
    station_id = str(metadata.get("id") or station_id).strip()
    try:
        lat = float(metadata.get("lat"))
        lon = float(metadata.get("lon"))
    except (TypeError, ValueError):
        lat = lon = None
    if lat is not None and lon is not None and not (-90 <= lat <= 90 and -180 <= lon <= 180):
        lat = lon = None
    try:
        sigma = float(row.get("s")) if row.get("s") not in (None, "") else None
    except (TypeError, ValueError):
        sigma = None
    value = float(row["v"])
    quality = str(row.get("q") or "").strip()
    flags = str(row.get("f") or "").strip()
    title = f"NOAA tide gauge {station_name}: water level {_fmt(value, 3)} m"
    summary = (
        f"NOAA CO-OPS water-level observation at {station_name} (station {station_id}), "
        f"datum MLLW, {_fmt(value, 3)} m"
        + (f", sigma {_fmt(sigma, 3)} m" if sigma is not None else "")
        + (f", quality {quality}" if quality else "")
        + ". Context only; a tide reading is not flooding, an incident, or a strike attribution."
    )
    return [
        NormalizedEvent(
            source="noaa_coops",
            external_id=f"coops:{station_id}",
            category="maritime",
            title=title[:300],
            summary=summary[:900],
            lat=lat,
            lon=lon,
            observed_at=observed_at,
            url=f"https://tidesandcurrents.noaa.gov/stationhome.html?id={station_id}",
            location_name=f"{station_name} tide gauge",
            location_precision="point" if lat is not None and lon is not None else "aoi",
            scope="global",
            raw={
                "context_type": "coops_water_level",
                "context_lookback_hours": COOPS_LOOKBACK_HOURS,
                "station_id": station_id,
                "station_name": station_name,
                "value_m": value,
                "sigma_m": sigma,
                "quality": quality,
                "flags": flags,
                "datum": "MLLW",
                "product": "water_level",
                "source_feed": "NOAA CO-OPS Tides and Currents",
                "note": "Marine observation context only; not an incident attribution.",
            },
        )
    ]


def fetch_noaa_coops(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    events: list[NormalizedEvent] = []
    failures: list[str] = []
    for station_id in COOPS_STATION_IDS:
        params = {
            "product": "water_level",
            "application": "LATTICE",
            "format": "json",
            "units": "metric",
            "time_zone": "gmt",
            "datum": "MLLW",
            "date": "latest",
            "station": station_id,
        }
        try:
            response = client.fetch_with_guard(
                COOPS_PROVIDER, COOPS_URL, params, COOPS_CACHE_SECONDS
            )
        except Exception as exc:
            failures.append(f"{station_id}: {type(exc).__name__}")
            continue
        if response.status_code == 304:
            continue
        if response.status_code >= 400:
            failures.append(f"{station_id}: HTTP {response.status_code}")
            continue
        try:
            payload = response.json()
        except ValueError:
            failures.append(f"{station_id}: non-JSON")
            continue
        if isinstance(payload, dict) and payload.get("error"):
            failures.append(f"{station_id}: API error")
            continue
        parsed = normalize_coops_water_level(payload, station_id, now)
        if not parsed:
            failures.append(f"{station_id}: no recent usable value")
            continue
        events.extend(parsed)
    if not events:
        return ConnectorResult(
            status="error",
            message="NOAA CO-OPS returned no usable tide gauge values"
            + (f" ({'; '.join(failures[:3])})" if failures else ""),
        )
    message = f"{len(events)} NOAA CO-OPS tide-gauge observation(s); context only."
    if failures:
        message += f" {len(failures)} station request(s) failed: {'; '.join(failures[:3])}."
    return ConnectorResult(
        status="ok",
        message=message,
        events=events,
        fetched=len(events),
        data={
            "kind": "maritime_context",
            "source": "noaa_coops",
            "count": len(events),
            "failed_stations": failures,
            "snapshot": True,
        },
    )
