from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class EventRecord(BaseModel):
    event_id: str
    timestamp: str
    event_type: str
    run_id: str
    task_id: Optional[str] = None
    agent_id: Optional[str] = None
    payload: Dict[str, Any] = Field(default_factory=dict)
