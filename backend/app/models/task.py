from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from .event import EventRecord


class TaskNode(BaseModel):
    task_id: str
    title: str
    status: str = "unknown"
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    meta: Dict[str, Any] = Field(default_factory=dict)
    children: List["TaskNode"] = Field(default_factory=list)


class TaskDetail(BaseModel):
    task: TaskNode
    events: List[EventRecord]


TaskNode.model_rebuild()
