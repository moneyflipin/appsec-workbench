"""Local readout of saved runs. No analyzer or build commands are executed."""

from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import sqlite3
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import TypeAdapter
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import storage
from .models import History, Kind, Outcome, Project, Run, Sentinel, Workbench

MAX_BYTES = 1_048_576
Slug = Annotated[str, Query(pattern=r"^[a-z0-9][a-z0-9._-]{0,62}$")]
REPORT = TypeAdapter(Sentinel | Workbench)


def unique_keys(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON keys")
    return result


def import_run(path, project, data):
    try:
        raw = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_keys)
        report = REPORT.validate_python(raw)
        with storage.connection(path) as db:
            return storage.save(db, project, raw, report)
    except (ValueError, RecursionError, OverflowError) as exc:
        raise HTTPException(422, "Expected a valid, finished SAST or DAST summary.json") from exc


def create_app(database=None):
    path = Path(database or os.getenv("APPSEC_DB") or Path.home() / ".appsec-workbench/history.db")

    @asynccontextmanager
    async def lifespan(app):
        storage.initialize(path)
        yield

    app = FastAPI(title="AppSec Workbench", version="0.8.0", lifespan=lifespan,
                  description="Import completed local summaries. No scans are started.",
                  redoc_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid path or query parameter"}, status_code=422)

    @app.exception_handler(sqlite3.Error)
    async def unavailable(request, exc):
        return JSONResponse({"detail": "Local storage unavailable"}, status_code=503)

    @app.get("/health")
    def health():
        with storage.connection(path) as db:
            db.execute("SELECT id FROM runs LIMIT 1")
        return {"status": "ok", "version": app.version}

    @app.post("/api/v1/runs", response_model=Run, response_model_exclude_none=True,
              status_code=201, responses={200: {"model": Run, "description": "Already imported"},
              413: {"description": "Over 1 MiB"}, 415: {"description": "Expected JSON"}},
              openapi_extra={"requestBody": {"required": True, "content": {
                  "application/json": {"schema": {"oneOf": [
                      {"$ref": "#/components/schemas/Sentinel"},
                      {"$ref": "#/components/schemas/Workbench"}
                  ]}, "example": {
                      "mode": "single", "status": "ok", "duration_seconds": 5.2,
                      "input_before": 1, "input_used": 1}}}}})
    async def add_run(project: Slug, request: Request, response: Response):
        """Post a summary.json directly. Project names are lowercase URL slugs."""
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Cross-origin writes are disabled")
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "Use application/json")
        body = bytearray()
        async for part in request.stream():
            if len(body) + len(part) > MAX_BYTES:
                raise HTTPException(413, "Report exceeds 1 MiB")
            body.extend(part)
        run, created = await run_in_threadpool(import_run, path, project, body)
        response.status_code = 201 if created else 200
        response.headers["Location"] = f"/api/v1/runs/{run['id']}"
        return run

    @app.get("/api/v1/runs", response_model=History, response_model_exclude_none=True)
    def list_runs(project: Slug | None = None, kind: Kind | None = None,
                  outcome: Outcome | None = None, limit: int = Query(25, ge=1, le=100),
                  offset: int = Query(0, ge=0, le=2**31 - 1),
                  before_id: int | None = Query(None, ge=1, le=2**63 - 1)):
        """List the newest imports first. Total counts all matching rows."""
        with storage.connection(path) as db:
            return storage.history(db, project, kind, outcome, limit, offset, before_id)

    @app.get("/api/v1/runs/{run_id}", response_model=Run, response_model_exclude_none=True)
    def get_run(run_id: int):
        if not 0 < run_id < 2**63:
            raise HTTPException(404, "Run not found")
        with storage.connection(path) as db:
            row = db.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Run not found")
            return storage.unpack(row)

    @app.get("/api/v1/projects", response_model=list[Project])
    def projects():
        with storage.connection(path) as db:
            return [dict(row) for row in db.execute("""
                SELECT project AS name, count(*) AS runs, max(imported_at) AS last_import
                FROM runs GROUP BY project ORDER BY max(id) DESC
            """)]

    ui = Path(__file__).resolve().parents[1] / "frontend" / "dist"
    if (ui / "index.html").is_file():
        app.mount("/", StaticFiles(directory=ui, html=True), name="dashboard")

    return app


app = create_app()
