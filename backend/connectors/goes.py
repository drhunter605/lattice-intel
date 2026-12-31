"""NOAA SWPC GOES primary X-ray flux connector (keyless RF/ionospheric context).

Uses the public SWPC JSON product with recent GOES satellite X-ray flux. The
two standard X-ray bands are logged as Part 9 context observations (domain rf).
This is space-weather context, not lightning or cloud imagery. Raw GOES
GLM/ABI NetCDF granules stay stubs because they are heavy per-poll files.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ..http_guard import HttpClient
from ..normalize import to_iso, utcnow
from .base import ConnectorResult

UTC = timezone.utc
GOES_PROVIDER = "noaa_goes"
GOES_XRAY_URL = "https://services.swpc.noaa.gov/json/goes/primary/xrays-6-hour.json"
GOES_SITE_URL = "https://www.swpc.noaa.gov/products/goes-x-ray-flux"
GOES_CACHE_SECONDS = 1800
GOES_STALE_AFTER_SECONDS = 3 * 3600
BAND_INFO: dict[str, tuple[str, str]] = {
    "0.05-0.4nm": ("xray_flux_short", "0.05-0.4 nm"),
    "0.1-0.8nm": ("xray_flux_long", "0.1-0.8 nm"),
}


def _parse_time(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def xray_class(flux: float) -> str:
    """Return the standard solar flare class letter for a long-band flux."""
    if flux >= 1e-4:
        return "X"
    if flux >= 1e-5:
        return "M"
    if flux >= 1e-6:
        return "C"
    if flux >= 1e-7:
        return "B"
    return "A"


def normalize_goes_xray(
    payload: Any,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Turn SWPC GOES X-ray rows into Part 9 context observations."""
    now = now or utcnow()
    if not isinstance(payload, list):
        return []
    latest_by_band: dict[str, tuple[datetime, dict[str, Any]]] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        energy = str(row.get("energy") or "").strip().lower()
        if energy not in BAND_INFO:
            continue
        observed_at = _parse_time(row.get("time_tag"))
        if observed_at is None:
            continue
        if observed_at > now + timedelta(minutes=15):
            continue
        previous = latest_by_band.get(energy)
        if previous is None or observed_at >= previous[0]:
            latest_by_band[energy] = (observed_at, row)
    observations: list[dict[str, Any]] = []
    for energy, (observed_at, row) in sorted(latest_by_band.items()):
        if (now - observed_at).total_seconds() > GOES_STALE_AFTER_SECONDS:
            continue
        try:
            flux = float(row.get("flux"))
        except (TypeError, ValueError):
            continue
        if flux <= 0:
            continue
        metric, band_label = BAND_INFO[energy]
        satellite = str(row.get("satellite") or "primary").strip()
        flare_class = xray_class(flux)
        observations.append(
            {
                "observation_id": (
                    f"part9:goes:xray:{metric}:{satellite}:"
                    f"{observed_at:%Y%m%dT%H%M}"
                ),
                "kind": "goes_xray",
                "source": "noaa_goes",
                "domain": "rf",
                "metric": metric,
                "value": flux,
                "unit": "W/m2",
                "lat": None,
                "lon": None,
                "location_id": "GLOBAL",
                "location_name": "GOES satellite (global)",
                "observed_at": to_iso(observed_at),
                "title": (
                    f"GOES-{satellite} X-ray flux {flux:.2e} W/m2 "
                    f"({band_label}) — class {flare_class}"
                ),
                "summary": (
                    f"NOAA SWPC GOES-{satellite} primary X-ray flux {flux:.3e} W/m2 in the "
                    f"{band_label} band (flare class {flare_class}). Solar X-ray flares can "
                    "disturb HF radio and satellite links. Space-weather context only; a flux "
                    "reading is not jamming, an outage cause, or an attack."
                ),
                "raw": {
                    "time_tag": str(row.get("time_tag") or ""),
                    "satellite": satellite,
                    "energy": energy,
                    "band": band_label,
                    "flux_w_m2": flux,
                    "observed_flux_w_m2": row.get("observed_flux"),
                    "electron_correction_w_m2": row.get("electron_correction"),
                    "electron_contamination": bool(row.get("electron_contaminaton")),
                    "flare_class": flare_class,
                    "source_feed": "NOAA SWPC GOES primary X-ray flux (6-hour window)",
                    "source_url": GOES_SITE_URL,
                    "synthetic": False,
                },
                "synthetic": False,
            }
        )
    return observations


def fetch_noaa_goes(client: HttpClient, now: datetime | None = None) -> ConnectorResult:
    now = now or utcnow()
    try:
        response = client.fetch_with_guard(
            GOES_PROVIDER, GOES_XRAY_URL, {}, GOES_CACHE_SECONDS
        )
    except Exception as exc:
        return ConnectorResult(
            status="error",
            message=f"GOES request failed: {type(exc).__name__}: {str(exc)[:180]}",
        )
    if response.status_code == 304:
        return ConnectorResult(status="empty", message="GOES X-ray flux not modified (cache hit).")
    if response.status_code >= 400:
        return ConnectorResult(
            status="error", message=f"GOES X-ray flux returned HTTP {response.status_code}."
        )
    try:
        payload = response.json()
    except ValueError:
        return ConnectorResult(status="error", message="GOES X-ray flux returned a non-JSON body.")
    observations = normalize_goes_xray(payload, now)
    if not observations:
        return ConnectorResult(
            status="empty",
            message="GOES X-ray flux returned no fresh usable readings.",
        )
    return ConnectorResult(
        status="ok",
        message=(
            f"{len(observations)} GOES X-ray flux reading(s) logged as RF/ionospheric "
            "context; space-weather context only."
        ),
        fetched=len(observations),
        data={
            "kind": "context",
            "source": "noaa_goes",
            "count": len(observations),
            "observations": observations,
        },
    )
