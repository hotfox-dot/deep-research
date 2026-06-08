from __future__ import annotations

import os

from fastapi import APIRouter, HTTPException, Query, Request

from ..models import (
    RunCreateRequest,
    RunCreateResponse,
    RunInfo,
    RunStatusResponse,
    UserResponseRequest,
)

router = APIRouter()


@router.get("/runs", response_model=list[RunInfo])
def list_runs(
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = None,
) -> list[RunInfo]:
    store = request.app.state.event_store
    runs = store.list_runs(status=status)
    return runs[offset : offset + limit]


@router.get("/runs/{run_id}", response_model=RunInfo)
def get_run(run_id: str, request: Request) -> RunInfo:
    store = request.app.state.event_store
    try:
        return store.get_run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Run not found") from exc


@router.post("/runs", response_model=RunCreateResponse)
def create_run(body: RunCreateRequest, request: Request) -> RunCreateResponse:
    manager = request.app.state.run_manager
    if manager is None:
        raise HTTPException(status_code=503, detail="RunManager not available")

    serpapi_key = body.serpapi_key or os.getenv("SERPAPI_API_KEY", "")
    tavily_api_key = body.tavily_api_key or os.getenv("TAVILY_API_KEY", "")

    if not tavily_api_key and not serpapi_key:
        raise HTTPException(
            status_code=400,
            detail="At least one API key (tavily_api_key or serpapi_key) is required. "
            "Pass in request body or set SERPAPI_API_KEY / TAVILY_API_KEY environment variables.",
        )

    try:
        run_id = manager.start_run(
            question=body.question,
            model=body.model,
            serpapi_key=serpapi_key,
            tavily_api_key=tavily_api_key,
            num_results=body.num_results,
            max_iterations=body.max_iterations,
            tool_names=body.tool_names,
            output_dir=body.output_dir,
            output_docx_name=body.output_docx_name,
            skip_clarification=body.skip_clarification,
            verbose=body.verbose,
            trace_enabled=body.trace_enabled,
            trace_dir=body.trace_dir,
            checkpoint_db_path=body.checkpoint_db_path,
            checkpoint_thread_id=body.checkpoint_thread_id,
            checkpoint_id=body.checkpoint_id,
            resume_from_checkpoint=body.resume_from_checkpoint,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return RunCreateResponse(run_id=run_id, status="running")


@router.get("/runs/{run_id}/status", response_model=RunStatusResponse)
def get_run_status(run_id: str, request: Request) -> RunStatusResponse:
    manager = request.app.state.run_manager
    if manager is None:
        raise HTTPException(status_code=503, detail="RunManager not available")

    handle = manager.get_run(run_id)
    if handle is None:
        raise HTTPException(status_code=404, detail="Run not found in RunManager")

    return RunStatusResponse(
        run_id=handle.run_id,
        status=handle.status,
        error=handle.error,
    )


@router.post("/runs/{run_id}/respond")
def respond_to_clarification(
    run_id: str,
    body: UserResponseRequest,
    request: Request,
) -> dict:
    manager = request.app.state.run_manager
    if manager is None:
        raise HTTPException(status_code=503, detail="RunManager not available")

    ok = manager.submit_response(run_id, body.response)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail="No pending question for this run, or run not found.",
        )

    return {"status": "ok", "run_id": run_id}


@router.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, request: Request) -> dict:
    manager = request.app.state.run_manager
    if manager is None:
        raise HTTPException(status_code=503, detail="RunManager not available")

    ok = manager.cancel_run(run_id)
    if not ok:
        raise HTTPException(
            status_code=400,
            detail="Run not found or not in a cancellable state.",
        )

    return {"status": "ok", "run_id": run_id}


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, request: Request) -> dict:
    manager = request.app.state.run_manager
    store = request.app.state.event_store

    # Try RunManager first (in-memory runs)
    deleted = False
    if manager is not None:
        deleted = manager.delete_run(run_id)

    # Also remove from EventStore (disk-based runs)
    if store is not None:
        deleted = store.delete_run(run_id) or deleted

    if not deleted:
        raise HTTPException(status_code=404, detail="Run not found")

    return {"status": "ok", "run_id": run_id}
