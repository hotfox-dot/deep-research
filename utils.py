"""通用工具函数模块

从 deepresearch.py 提取的通用工具函数，供多个模块复用。
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from core.state import CurrentPlanRuntime


def msg_text(msg: Any) -> str:
    """Normalize model responses to plain text across providers/message shapes."""
    if hasattr(msg, "content"):
        content = msg.content
        if isinstance(content, str):
            return content
    return str(msg)


def invoke_llm(llm: Any, payload: Any, trace: Any = None, stage: str = "invoke") -> Any:
    """Invoke LLM and register token usage into trace when available."""
    response = llm.invoke(payload)
    if trace is not None and hasattr(trace, "add_token_usage"):
        try:
            trace.add_token_usage(getattr(llm, "model", "unknown"), response)
        except Exception as exc:
            trace.error("llm", f"{stage}:token_usage_error", exc)
    return response


def safe_json(text: str, default: Any = None) -> Any:
    """Best-effort JSON parse with fallback."""
    if not text:
        return default
    raw = text.strip()
    match = re.search(r"```json\s*(.*?)\s*```", raw, re.DOTALL)
    if match:
        raw = match.group(1)
    try:
        return json.loads(raw)
    except json.JSONDecodeError as e:
        print(f"解析字符串失败，错误信息: {e}\n{raw}")


def parse_action_json(raw: str) -> Dict[str, Any]:
    """解析 Action JSON 格式的 LLM 输出"""
    data = safe_json(raw, {})
    if not isinstance(data, dict):
        return {"thought": "", "action": "", "action_input": {}}

    thought = str(data.get("thought", "")).strip()
    action_block = data.get("action") or {}
    if isinstance(action_block, str):
        action_block = {"name": action_block, "args": {}}

    action_name = str(action_block.get("name", "")).strip() if isinstance(action_block, dict) else ""
    args = action_block.get("args") if isinstance(action_block, dict) else {}

    # Preserve raw args shape; tool-specific normalization is done before invoke.
    action_input: Any = args

    if action_name == "Finish":
        if isinstance(action_input, dict):
            answer = str(action_input.get("answer") or data.get("final_answer") or "").strip()
        else:
            answer = str(data.get("final_answer") or "").strip()
        action_input = {"answer": answer}

    return {
        "thought": thought,
        "action": action_name,
        "action_input": action_input,
    }


def merge_sources(pool: List[Dict[str, Any]], incoming: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge source items by `source_id` to build a deduplicated global source pool."""
    merged = list(pool)
    existing = {x.get("source_id") for x in merged}
    for src in incoming:
        sid = src.get("source_id")
        if sid and sid not in existing:
            merged.append(src)
            existing.add(sid)
    return merged


def source_brief(sources: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return citation sources using only title/url without numbering."""
    seen = set()
    out: List[Dict[str, Any]] = []
    for s in sources:
        title = str(s.get("title", "")).strip()
        url = str(s.get("url", "")).strip()
        key = (title, url)
        if key in seen:
            continue
        seen.add(key)
        if title or url:
            out.append({"title": title, "url": url})
    return out


def get_think_tool_schema(tool_obj: Any) -> str:
    """从 think_tool 的 args_schema 提取 JSON schema 字符串。"""
    if tool_obj is None:
        return "(not available)"
    schema = {}
    try:
        if hasattr(tool_obj, "args_schema") and tool_obj.args_schema:
            schema = tool_obj.args_schema.model_json_schema()
    except Exception:
        pass
    return json.dumps(schema, ensure_ascii=False, indent=2) if schema else "(schema unavailable)"


def transition_plan_state(
        macro_plan: List[Dict[str, Any]],
        current_plan_id: int,
        runtime: Any,
        compressed_content: str = "",
        think_tool_result: Dict[str, Any] | None = None,
        current_plan_facts: Dict[str, Any] | None = None,
) -> tuple:
    """
    状态迁移函数：根据当前 status 和输入，计算新的 (current_plan_id, runtime, goto).

    Returns:
        (new_plan_id, new_runtime, goto_node)
        goto_node: "research" | "compress_research" | "summary_write"
    """

    status = runtime.status

    # --- Planning → Researching ---
    if status == "planning" and think_tool_result:
        plan_updates = think_tool_result.get("plan_updates", {})
        add_subtasks = plan_updates.get("add_subtasks", [])
        # 持久化 facts 到 macro_plan
        if current_plan_facts:
            macro_plan[current_plan_id]["facts"] = current_plan_facts
        if add_subtasks:
            runtime = CurrentPlanRuntime(
                status="researching",
                pending_subtasks=list(add_subtasks),
                completed_subtasks=[],
                latest_findings=[],
                new_findings=[],
            )
        else:
            # LLM 未生成子任务，视为完成当前 plan
            macro_plan[current_plan_id]["summary"] = think_tool_result.get("current_plan_summary", "")
            current_plan_id += 1
            if current_plan_id >= len(macro_plan):
                return current_plan_id, CurrentPlanRuntime(status="planning"), "summary_write"
            runtime = CurrentPlanRuntime(status="planning")
        return current_plan_id, runtime, "research"

    # --- After compress → Evaluating ---
    if compressed_content and status == "researching":
        runtime.new_findings = [compressed_content]
        runtime.latest_findings.append(compressed_content)
        runtime.completed_subtasks.extend(runtime.pending_subtasks)
        runtime.pending_subtasks = []
        runtime.status = "evaluating"
        return current_plan_id, runtime, "research"

    # --- Evaluating → branch ---
    if status == "evaluating" and think_tool_result:
        plan_updates = think_tool_result.get("plan_updates", {})
        summary = think_tool_result.get("current_plan_summary", "")
        # 持久化 facts 到 macro_plan
        if current_plan_facts:
            macro_plan[current_plan_id]["facts"] = current_plan_facts

        # Branch A: plan complete
        if plan_updates.get("complete_current_plan", False):
            macro_plan[current_plan_id]["summary"] = summary
            macro_plan[current_plan_id]["status"] = 'completed'
            current_plan_id += 1
            macro_plan[current_plan_id]["status"] = 'active'
            if current_plan_id >= len(macro_plan):
                return current_plan_id, CurrentPlanRuntime(status="planning"), "summary_write"
            return current_plan_id, CurrentPlanRuntime(status="planning"), "research"

        # Branch B: not complete, add new subtasks
        add_subtasks = plan_updates.get("add_subtasks", [])
        if add_subtasks:
            runtime.pending_subtasks = list(add_subtasks)
            runtime.status = "researching"
        runtime.new_findings = []
        return current_plan_id, runtime, "research"

    return current_plan_id, runtime, "research"
