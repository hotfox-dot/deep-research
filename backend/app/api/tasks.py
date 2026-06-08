from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from ..models import TaskDetail, TaskNode
from ..services import EventFilters, build_task_tree

router = APIRouter()


@router.get("/runs/{run_id}/tasks", response_model=TaskNode)
def get_task_tree(run_id: str, request: Request) -> TaskNode:
    store = request.app.state.event_store
    events = store.query_events(EventFilters(run_id=run_id), limit=None)
    if not events:
        raise HTTPException(status_code=404, detail="Run not found or no events")
    return build_task_tree(run_id, events)


@router.get("/tasks/{task_id}", response_model=TaskDetail)
def get_task_detail(
    task_id: str,
    request: Request,
    run_id: str = Query(..., description="Run id"),
) -> TaskDetail:
    store = request.app.state.event_store
    all_events = store.query_events(EventFilters(run_id=run_id), limit=None)
    if not all_events:
        raise HTTPException(status_code=404, detail="Run not found or no events")

    tree = build_task_tree(run_id, all_events)
    node = _find_task(tree, task_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Task not found")

    task_events = store.query_events(
        EventFilters(run_id=run_id, task_id=task_id),
        limit=None,
    )
    return TaskDetail(task=node, events=task_events)


def _find_task(root: TaskNode, task_id: str) -> Optional[TaskNode]:
    if root.task_id == task_id:
        return root
    for child in root.children:
        found = _find_task(child, task_id)
        if found:
            return found
    return None
