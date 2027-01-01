"""FastAPI application: JSON API plus the static LATTICE console."""

from __future__ import annotations

import base64
import os
import secrets
import threading
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .brief import build_brief
from .config import FRONTEND_DIR, PIR
from .db import (
    count_watchlist,
    get_snapshot,
    list_alert_feedback,
    list_watchlist,
    set_alert_feedback,
)
from .exposure import build_area_exposure
from .ingest import get_live_dynamic_regions, get_overview, run_live_ingest
from .normalize import to_iso, utcnow
from .part3 import get_hub, run_er, submit_feedback
from .part4 import get_part4
from .part5 import get_part5
from .part6 import get_part6
from .part7 import get_part7
from .part8 import get_part8
from .part9 import get_part9
from .regions import PRIMARY_REGION_ID, REGIONS
from .seed import seed_demo_if_needed
from .snapshots import capture_snapshot, snapshot_content
from .tradecraft import get_tradecraft


class SnapshotRequest(BaseModel):
    url: str = Field(..., min_length=8, max_length=2048)
    text: str | None = Field(default=None, max_length=5_000_000)
    official_status: str = Field(default="", max_length=160)
    forgeability: str = Field(default="", max_length=160)


class FeedbackRequest(BaseModel):
    feedback: str = Field(..., pattern="^(useful|false_positive|gap)$")
    note: str = Field(default="", max_length=1000)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    seed_demo_if_needed()
    yield


app = FastAPI(
    title="LATTICE",
    version=__version__,
    description=(
        "Open-source all-source fusion core for one PIR, plus a multi-INT tradecraft layer. "
        "Public feeds and synthetic demo data only."
    ),
    lifespan=_lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1024)


def _access_password() -> str:
    return os.getenv("LATTICE_ACCESS_PASSWORD", "").strip()


def _login_required() -> bool:
    flag = os.getenv("LATTICE_REQUIRE_LOGIN", "").strip().lower()
    return flag in {"1", "true", "yes", "on"}


@app.middleware("http")
async def _require_password(request: Request, call_next):
    """Optional shared password (HTTP Basic). Off unless the login is turned on."""
    password = _access_password() if _login_required() else ""
    if not password or request.url.path == "/api/health" or request.method == "OPTIONS":
        return await call_next(request)
    authorized = False
    header = request.headers.get("authorization", "")
    if header[:6].lower() == "basic ":
        try:
            decoded = base64.b64decode(header[6:].strip()).decode("utf-8")
            _, _, supplied = decoded.partition(":")
            authorized = secrets.compare_digest(supplied, password)
        except Exception:
            authorized = False
    if not authorized:
        return JSONResponse(
            status_code=401,
            content={"detail": "Password required."},
            headers={"WWW-Authenticate": 'Basic realm="LATTICE", charset="UTF-8"'},
        )
    return await call_next(request)



@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "service": "lattice"}


@app.get("/api/overview")
def overview(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_overview(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/exposure")
def exposure(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(50.0, ge=1, le=500),
    max_items: int = Query(3, ge=1, le=10),
) -> dict:
    """Return the static area-exposure reference card around one point."""
    return build_area_exposure(lat, lon, radius_km=radius_km, max_items=max_items)


@app.get("/api/regions")
def regions() -> dict:
    """Return the region fields the map UI needs, without feed or policy internals."""
    fields = (
        "id",
        "pir_id",
        "name",
        "kind",
        "aoi_name",
        "polygon",
        "bbox",
        "center",
        "places",
        "question",
        "intent",
        "local_gaps",
    )
    dynamic_fields = (
        "id",
        "pir_id",
        "name",
        "kind",
        "aoi_name",
        "polygon",
        "bbox",
        "center",
        "places",
        "question",
        "intent",
        "local_gaps",
        "score",
        "categories",
        "sources",
        "event_ids",
        "metrics",
        "exposure",
        "rationale",
        "window_start",
        "window_end",
        "updated_at",
        "expires_at",
    )
    return {
        "primary_region_id": PRIMARY_REGION_ID,
        "regions": [
            {field: region[field] for field in fields if field in region}
            for region in REGIONS
        ],
        "dynamic_regions": [
            {field: region[field] for field in dynamic_fields if field in region}
            for region in get_live_dynamic_regions()
        ],
    }


@app.get("/api/watchlist")
def watchlist(
    mode: str = Query("live", pattern="^(demo|live)$"),
    q: str = Query("", max_length=120),
    limit: int = Query(50, ge=1, le=200),
) -> dict:
    if mode == "demo":
        return {"mode": mode, "count": 0, "matched": 0, "query": q, "entries": []}
    entries = list_watchlist(mode, q, limit)
    return {
        "mode": mode,
        "count": count_watchlist(mode),
        "matched": len(entries),
        "query": q,
        "entries": entries,
    }


@app.get("/api/events")
def events(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    data = get_overview(mode)
    return {
        "generated_at": data["generated_at"],
        "mode": mode,
        "count": len(data["events"]),
        "events": data["events"],
    }


_ingest_lock = threading.Lock()
_job_state_lock = threading.Lock()
_job_state: dict = {
    "status": "idle",
    "started_at": None,
    "finished_at": None,
    "done": 0,
    "total": 0,
    "current_source": "",
    "error": "",
    "summary": None,
}


def _job_snapshot() -> dict:
    with _job_state_lock:
        snapshot = dict(_job_state)
    snapshot["running"] = snapshot.get("status") == "running"
    return snapshot


def _update_job_progress(done: int, total: int, source: str) -> None:
    with _job_state_lock:
        _job_state["total"] = int(total)
        _job_state["done"] = max(0, min(int(done), int(total))) if total else int(done)
        _job_state["current_source"] = source or ""


def _run_ingest_job() -> None:
    try:
        summary = run_live_ingest(progress=_update_job_progress)
        with _job_state_lock:
            _job_state["status"] = "done"
            _job_state["summary"] = summary
            _job_state["done"] = _job_state.get("total") or _job_state.get("done") or 0
            _job_state["finished_at"] = to_iso(utcnow())
            _job_state["current_source"] = ""
    except Exception as exc:
        with _job_state_lock:
            _job_state["status"] = "error"
            _job_state["error"] = f"{type(exc).__name__}: {exc}"[:500]
            _job_state["finished_at"] = to_iso(utcnow())
    finally:
        _ingest_lock.release()


@app.post("/api/ingest")
def ingest() -> dict:
    """Run live collection synchronously; returns the connector summary."""
    if not _ingest_lock.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail=(
                "A live collection is already running. "
                "Wait for it to finish, then refresh."
            ),
        )
    try:
        summary = run_live_ingest()
        return {"ok": True, "summary": summary, "overview": get_overview("live")}
    finally:
        _ingest_lock.release()


@app.post("/api/ingest/start")
def ingest_start() -> dict:
    """Start one live collection in the background and return at once."""
    if not _ingest_lock.acquire(blocking=False):
        snapshot = _job_snapshot()
        if snapshot.get("status") != "running":
            # A synchronous run holds the lock; report it as running so the page polls.
            snapshot["status"] = "running"
            snapshot["running"] = True
            snapshot["started_at"] = snapshot.get("started_at") or to_iso(utcnow())
            snapshot["total"] = snapshot.get("total") or 0
        return {"ok": True, "job": snapshot}
    with _job_state_lock:
        _job_state.update(
            {
                "status": "running",
                "started_at": to_iso(utcnow()),
                "finished_at": None,
                "done": 0,
                "total": 0,
                "current_source": "",
                "error": "",
                "summary": None,
            }
        )
    try:
        threading.Thread(
            target=_run_ingest_job, name="lattice-ingest-job", daemon=True
        ).start()
    except Exception as exc:
        with _job_state_lock:
            _job_state["status"] = "error"
            _job_state["error"] = f"Could not start collection: {exc}"[:500]
            _job_state["finished_at"] = to_iso(utcnow())
        _ingest_lock.release()
        raise HTTPException(status_code=500, detail=_job_state["error"]) from exc
    return {"ok": True, "job": _job_snapshot()}


@app.get("/api/ingest/status")
def ingest_status() -> dict:
    """Return progress for the current or latest background collection."""
    return {"ok": True, "job": _job_snapshot()}


@app.get("/api/brief")
def brief(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    return build_brief(get_overview(mode))


@app.get("/api/brief.md")
def brief_markdown(mode: str = Query("demo", pattern="^(demo|live)$")) -> Response:
    doc = build_brief(get_overview(mode))
    return Response(
        content=doc["markdown"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{doc["filename"]}"'},
    )


@app.get("/api/tradecraft")
def tradecraft(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    return get_tradecraft(mode)


@app.get("/api/hub")
def hub(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_hub(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part4")
def part4(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part4(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part5")
def part5(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part5(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part6")
def part6(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part6(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part7")
def part7(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part7(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part8")
def part8(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part8(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/part9")
def part9(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_part9(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/entity-resolution/run")
def entity_resolution_run(
    mode: str = Query("demo", pattern="^(demo|live)$"),
    rebuild_profiles: bool = Query(False),
) -> dict:
    try:
        return run_er(mode, rebuild_profiles=rebuild_profiles)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/analyst/queue/{item_id}/feedback")
def analyst_feedback(
    item_id: str,
    payload: FeedbackRequest,
    mode: str = Query("demo", pattern="^(demo|live)$"),
) -> dict:
    try:
        return submit_feedback(mode, item_id, payload.feedback, payload.note)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Analyst queue item not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/snapshots", status_code=201)
def create_snapshot(
    payload: SnapshotRequest,
    mode: str = Query("live", pattern="^(demo|live)$"),
) -> dict:
    """Capture a URL or supplied text as a hash-addressed evidence snapshot."""
    try:
        return capture_snapshot(
            mode,
            url=payload.url,
            text=payload.text,
            official_status=payload.official_status or "Unassessed — captured by analyst",
            forgeability=payload.forgeability or "Not assessed",
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Snapshot fetch failed: {type(exc).__name__}: {str(exc)[:160]}",
        ) from exc


@app.get("/api/snapshots/{snapshot_hash}")
def snapshot_meta(snapshot_hash: str, mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    snapshot = get_snapshot(mode, snapshot_hash)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    return snapshot


@app.get("/api/snapshots/{snapshot_hash}/content")
def snapshot_raw(snapshot_hash: str, mode: str = Query("demo", pattern="^(demo|live)$")) -> Response:
    result = snapshot_content(mode, snapshot_hash)
    if result is None:
        raise HTTPException(status_code=404, detail="Snapshot not found")
    content, content_type = result
    return Response(content=content, media_type=content_type)


@app.get("/api/alerts/feedback")
def alerts_feedback_list(mode: str = Query("live", pattern="^(demo|live)$")) -> dict:
    """Return saved analyst triage verdicts keyed by alert_id."""
    return {"mode": mode, "feedback": list_alert_feedback(mode)}


@app.post("/api/alerts/{alert_id}/feedback")
def alerts_feedback_set(
    alert_id: str,
    payload: FeedbackRequest,
    mode: str = Query("live", pattern="^(demo|live)$"),
) -> dict:
    """Save analyst triage feedback ('useful', 'false_positive', 'gap') for an alert."""
    try:
        saved = set_alert_feedback(mode, alert_id, payload.feedback, payload.note)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "item": saved}


@app.get("/api/meta")
def meta() -> dict:
    data = get_overview("demo")
    return {
        "version": __version__,
        "pir": PIR,
        "category_meta": data["category_meta"],
        "scoring": data["scoring"],
        "sources": data["sources"],
        "caveats": data["caveats"],
    }


@app.get("/api/pir")
def pir() -> dict:
    return {"version": __version__, "pir": PIR}


# Static console. Keep this mount last so /api/* routes win.
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="console")
