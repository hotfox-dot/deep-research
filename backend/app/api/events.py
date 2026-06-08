from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

from ..models import EventRecord
from ..services import EventFilters
from .utils import parse_csv

router = APIRouter()


@router.get("/events", response_model=list[EventRecord])
def list_events(
    request: Request,
    run_id: str | None = None,
    task_id: str | None = None,
    agent_id: str | None = None,
    event_type: str | None = None,
    since: str | None = None,
    limit: int | None = Query(200, ge=1, le=5000),
) -> list[EventRecord]:
    store = request.app.state.event_store
    filters = EventFilters(
        run_id=run_id,
        task_id=task_id,
        agent_id=agent_id,
        event_types=parse_csv(event_type),
    )
    return store.query_events(filters=filters, since=since, limit=limit)


@router.get("/events/{event_id}", response_model=EventRecord)
def get_event(event_id: str, request: Request) -> EventRecord:
    store = request.app.state.event_store
    event = store.get_event(event_id)
    if not event:
        raise HTTPException(status_code=404, detail="Event not found")
    return event


@router.get("/state")
def get_state(
    request: Request,
    run_id: str | None = None,
    limit: int | None = Query(500, ge=1, le=5000),
) -> dict:
    store = request.app.state.event_store
    filters = EventFilters(run_id=run_id)
    events = store.query_events(filters=filters, limit=limit)
    runs = store.list_runs()
    return {
        "runs": [r.model_dump() for r in runs],
        "events": [e.model_dump() for e in events],
    }
