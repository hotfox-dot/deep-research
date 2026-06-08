from __future__ import annotations

import asyncio
import json
from typing import AsyncGenerator

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from ..models import EventRecord
from ..services import EventFilters
from .utils import parse_csv

router = APIRouter()


@router.get("/stream")
async def stream_events(
    request: Request,
    run_id: str | None = None,
    task_id: str | None = None,
    agent_id: str | None = None,
    event_type: str | None = None,
):
    broadcaster = request.app.state.event_broadcaster
    queue = broadcaster.subscribe()

    filters = EventFilters(
        run_id=run_id,
        task_id=task_id,
        agent_id=agent_id,
        event_types=parse_csv(event_type),
    )

    async def event_generator() -> AsyncGenerator[str, None]:
        try:
            while True:
                if await request.is_disconnected():
                    break

                try:
                    event_dict = await asyncio.wait_for(queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    yield "event: heartbeat\ndata: {}\n\n"
                    continue

                if _matches(event_dict, filters):
                    event_id = event_dict.get("event_id", "")
                    event_type = event_dict.get("event_type", "unknown")
                    data = json.dumps(event_dict, ensure_ascii=False)
                    yield f"id: {event_id}\nevent: {event_type}\ndata: {data}\n\n"
        finally:
            broadcaster.unsubscribe(queue)

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.get("/stream/user-input")
async def stream_user_input(request: Request, run_id: str | None = None):
    manager = request.app.state.run_manager
    if manager is None:
        async def empty():
            yield "event: error\ndata: {\"error\": \"RunManager not available\"}\n\n"
        return StreamingResponse(empty(), media_type="text/event-stream")

    async def input_generator() -> AsyncGenerator[str, None]:
        notified_runs: set[str] = set()
        while True:
            if await request.is_disconnected():
                break
            for handle in manager.list_runs():
                if run_id and handle.run_id != run_id:
                    continue
                with handle._lock:
                    pq = handle._pending_question
                    if pq is not None and not pq.response_event.is_set():
                        if handle.run_id not in notified_runs:
                            data = json.dumps({
                                "run_id": handle.run_id,
                                "question": pq.question,
                            }, ensure_ascii=False)
                            yield f"event: user_input_request\ndata: {data}\n\n"
                            notified_runs.add(handle.run_id)
            await asyncio.sleep(1.0)

    return StreamingResponse(input_generator(), media_type="text/event-stream")


def _matches(event_dict: dict, filters: EventFilters) -> bool:
    if filters.run_id and event_dict.get("run_id") != filters.run_id:
        return False
    if filters.task_id and event_dict.get("task_id") != filters.task_id:
        return False
    if filters.agent_id and event_dict.get("agent_id") != filters.agent_id:
        return False
    if filters.event_types and event_dict.get("event_type") not in filters.event_types:
        return False
    return True
