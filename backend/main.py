"""FastAPI application: JSON API plus the static LATTICE console."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import __version__
from .brief import build_brief
from .config import FRONTEND_DIR, PIR
from .ingest import get_overview, run_live_ingest
from .seed import seed_demo_if_needed

@asynccontextmanager
async def _lifespan(_app: FastAPI):
    seed_demo_if_needed()
    yield


app = FastAPI(
    title="LATTICE",
    version=__version__,
    description="Open-source all-source fusion core for one PIR. Public proxy feeds only.",
    lifespan=_lifespan,
)


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "service": "lattice"}


@app.get("/api/overview")
def overview(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    try:
        return get_overview(mode)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/events")
def events(mode: str = Query("demo", pattern="^(demo|live)$")) -> dict:
    data = get_overview(mode)
    return {
        "generated_at": data["generated_at"],
        "mode": mode,
        "count": len(data["events"]),
        "events": data["events"],
    }


@app.post("/api/ingest")
def ingest() -> dict:
    """Run live collection synchronously; returns the connector summary."""
    summary = run_live_ingest()
    return {"ok": True, "summary": summary, "overview": get_overview("live")}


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
