from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class RunInfo(BaseModel):
    run_id: str
    task_name: Optional[str] = None
    task_num: Optional[int] = None
    created_at: Optional[str] = None
    trace_dir: str
    events_path: str
    status: Optional[str] = None


class RunCreateRequest(BaseModel):
    question: str
    model: str = "qwen3:32b"
    serpapi_key: Optional[str] = None
    tavily_api_key: Optional[str] = None
    num_results: int = Field(default=5, ge=1, le=20)
    max_iterations: int = Field(default=3, ge=1, le=10)
    tool_names: str = "tavily_search,summarise_note,write_word,think_tool"
    output_dir: str = "outputs"
    output_docx_name: str = "agent_result.md"
    skip_clarification: bool = False
    verbose: bool = False
    trace_enabled: bool = True
    trace_dir: str = "outputs/traces"
    checkpoint_db_path: Optional[str] = None
    checkpoint_thread_id: Optional[str] = None
    checkpoint_id: Optional[str] = None
    resume_from_checkpoint: bool = False


class RunCreateResponse(BaseModel):
    run_id: str
    status: str


class RunStatusResponse(BaseModel):
    run_id: str
    status: str
    error: Optional[str] = None


class UserResponseRequest(BaseModel):
    response: str
