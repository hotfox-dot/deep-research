from __future__ import annotations

from typing import Any, Dict, List

from typing_extensions import TypedDict
from pydantic import BaseModel, Field
from typing import List, Literal


class CurrentPlanRuntime(BaseModel):
    """当前计划的运行时状态"""
    status: Literal["planning", "researching", "evaluating"] = "planning"
    pending_subtasks: List[str] = Field(default_factory=list)
    completed_subtasks: List[str] = Field(default_factory=list)
    latest_findings: List[str] = Field(default_factory=list)   # 本 plan 累计压缩后的 findings
    new_findings: List[str] = Field(default_factory=list)       # 本轮新产生的 compressed findings（用于 evaluating）


class SourceItem(TypedDict, total=False):
    source_id: str
    title: str
    url: str
    snippet: str
    content: str
    source_type: str


class ChildStep(TypedDict, total=False):
    step: int
    thought: str
    action: str
    action_input: str
    observation: str


class ChildAgentState(TypedDict):
    task: str
    summary: str
    done: bool
    scratchpad: List[Dict[str, Any]]
    reflections: List[Dict[str, Any]]


class DeepResearchState(TypedDict):
    query: str
    messages: List[str]
    clarify_result: Dict[str, Any]
    brief: str
    macro_plan: List[Dict[str, Any]]
    research_findings: List[Dict[str, Any]]
    compressed_findings: List[str]
    child_findings: List[Dict[str, Any]]
    scratchpad: List[Dict[str, Any]]
    source_pool: List[SourceItem]
    needs_user_input: bool
    research_enough: bool
    final_answer: str
    # State-driven supervisor fields
    current_plan_id: int                    # active plan index into macro_plan
    new_findings: List[str]                 # latest compressed findings for current evaluation
    current_plan_runtime: CurrentPlanRuntime
    current_plan_facts: dict[str, Any]     # 供 supervisor 在评估时使用的当前计划相关事实（如当前 plan 的子任务列表、已完成的子任务列表等）
