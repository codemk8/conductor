"""FastAPI app for the Conductor "architect's cockpit" UI.

Run with: python3.13 -m uvicorn server.main:app --port 8788  (cwd = repo root)
See server/API.md for the exact contract.
"""
from __future__ import annotations

import asyncio
import time

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from server import service, store
from server.models import (
    ApproveRequest,
    AttachDagRequest,
    AttributionRequest,
    CreateRunRequest,
    IntegrationRequest,
    RequestChangesRequest,
    ResultRequest,
    ReviewRequest,
    RunRecord,
    RunSummary,
)
from server.service import ApiError

app = FastAPI(title="Conductor UI API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(ApiError)
async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


def _run_or_404(run_id: str) -> RunRecord:
    run = store.load(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")
    return run


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/runs", response_model=list[RunSummary])
def list_runs():
    runs = store.list_runs()
    summaries = [service.to_summary(r) for r in runs]
    summaries.sort(key=lambda s: s.created_at, reverse=True)
    return summaries


@app.post("/api/runs", response_model=RunRecord, status_code=201)
def create_run(body: CreateRunRequest):
    return service.create_run(
        goal=body.goal,
        repo=body.repo,
        dag=body.dag,
        recorded_defects=body.recorded_defects,
        validate=body.validate_,
    )


@app.post("/api/runs/{run_id}/dag", response_model=RunRecord)
def attach_dag(run_id: str, body: AttachDagRequest):
    return service.attach_dag(run_id, body.dag)


@app.post("/api/runs/{run_id}/validate", response_model=RunRecord)
def validate_run(run_id: str):
    return service.validate_run(run_id)


@app.get("/api/runs/{run_id}", response_model=RunRecord)
def get_run(run_id: str):
    return _run_or_404(run_id)


@app.get("/api/runs/{run_id}/stream")
async def stream_run(run_id: str, request: Request):
    if store.load(run_id) is None:
        raise HTTPException(status_code=404, detail=f"run '{run_id}' not found")

    async def gen():
        last_mtime: float | None = None
        last_keepalive = time.monotonic()
        while True:
            if await request.is_disconnected():
                break
            mtime = store.get_mtime(run_id)
            if mtime is None:
                break  # run file gone
            if mtime != last_mtime:
                run = store.load(run_id)
                if run is not None:
                    yield f"event: run\ndata: {run.model_dump_json()}\n\n"
                last_mtime = mtime
                last_keepalive = time.monotonic()
            elif time.monotonic() - last_keepalive >= 15:
                yield ": keepalive\n\n"
                last_keepalive = time.monotonic()
            await asyncio.sleep(1)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@app.post("/api/runs/{run_id}/nodes/{node_id}/review", response_model=RunRecord)
def review_node(run_id: str, node_id: str, body: ReviewRequest):
    return service.review_node(run_id, node_id, body.decision, body.note)


@app.post("/api/runs/{run_id}/approve", response_model=RunRecord)
def approve_plan(run_id: str, body: ApproveRequest):
    return service.approve_plan(run_id, body.note)


@app.post("/api/runs/{run_id}/request-changes", response_model=RunRecord)
def request_changes(run_id: str, body: RequestChangesRequest):
    return service.request_changes(run_id, body.note)


@app.post("/api/runs/{run_id}/dispatch")
def dispatch(run_id: str):
    run, prompts = service.dispatch(run_id)
    return {"run": run.model_dump(mode="json"), "prompts": prompts}


@app.post("/api/runs/{run_id}/nodes/{node_id}/result", response_model=RunRecord)
def record_node_result(run_id: str, node_id: str, body: ResultRequest):
    return service.record_node_result(run_id, node_id, body.passed, body.tail)


@app.post("/api/runs/{run_id}/integration", response_model=RunRecord)
def record_integration(run_id: str, body: IntegrationRequest):
    return service.record_integration(run_id, body.passed, body.tail)


@app.post("/api/runs/{run_id}/defects/{index}/attribution", response_model=RunRecord)
def set_attribution(run_id: str, index: int, body: AttributionRequest):
    return service.set_attribution(run_id, index, body.attribution)
