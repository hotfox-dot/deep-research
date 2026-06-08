"""Child React Agent 模块

实现子任务级别的 Tool-Calling Agent，支持 JSON Action 输出格式。
"""
from __future__ import annotations

from typing import Any, Dict, List

from core.prompts import (
    AgentOutput,
    child_react_prompt_system,
    child_react_prompt_user,
)
from core.state import ChildAgentState
from utils import (
    msg_text,
    invoke_llm,
    parse_action_json,
    merge_sources,
)


class ChildReactAgent:
    """Per-subtask Tool-Calling Agent (JSON Action 版本)

    支持 prompt_template.py 中最新的 JSON 输出格式。
    """

    def __init__(self, llm: Any, tools: List[Any], max_steps: int = 8, verbose: bool = False, trace: Any = None):
        self.llm = llm
        self.tools = tools
        self.max_steps = max_steps
        self.verbose = verbose
        self.trace = trace

        self.tool_map = {getattr(t, "name", f"tool_{i}"): t for i, t in enumerate(tools)}

        # Supported actions come from registered tools + Finish.
        self.supported_actions = set(self.tool_map.keys()) | {"Finish"}
        self.action_aliases = {"web_read": "summarise_note"}
        # 优先使用 json_schema（Ollama 原生），fallback 到 tool calling
        self.structured_llm = self.llm.with_structured_output(
            AgentOutput,
            method="json_schema"  # Ollama 推荐；如果报错可尝试 method="function_calling" 或不传
        )

    def _resolve_action_name(self, action_name: str) -> str:
        return self.action_aliases.get(action_name, action_name)

    def _schema_fields(self, tool: Any) -> List[str]:
        args_schema = getattr(tool, "args_schema", None)
        if args_schema is None:
            return []
        try:
            if hasattr(args_schema, "model_json_schema"):
                schema = args_schema.model_json_schema()
            elif isinstance(args_schema, dict):
                schema = args_schema
            else:
                schema = {}
            properties = schema.get("properties", {}) if isinstance(schema, dict) else {}
            return list(properties.keys()) if isinstance(properties, dict) else []
        except Exception:
            return []

    def _normalize_tool_input(self, tool: Any, tool_input: Any) -> Any:
        if isinstance(tool_input, dict):
            return tool_input

        fields = self._schema_fields(tool)
        if len(fields) == 1:
            return {fields[0]: tool_input}
        if tool_input is None:
            return {}
        if not fields:
            return tool_input
        return {"input": tool_input}

    def _invoke_tool(self, tool_name: str, tool_input: Any) -> dict:
        """Schema-first tool invocation via standard StructuredTool.invoke."""
        if tool_name not in self.tool_map:
            if self.trace is not None:
                self.trace.tool_completed(payload={"tool": tool_name, "status": "missing"})
            return {"Error: Tool": f'{tool_name} not found.'}

        tool = self.tool_map[tool_name]

        try:
            normalized_input = self._normalize_tool_input(tool, tool_input)
            if self.trace is not None:
                self.trace.tool_started(payload={"tool": tool_name, "input": normalized_input})
            observation = tool.invoke(normalized_input)
            if self.trace is not None:
                self.trace.tool_completed(
                    payload={
                        "tool": tool_name,
                        "status": "success",
                        "observation_keys": list(observation.keys()) if isinstance(observation, dict) else [],
                    }
                )
            return observation if observation is not None else {}
        except Exception as e:
            if self.trace is not None:
                self.trace.error("child_agent", "tool_invoke_error", e, {"tool": tool_name})
            return {"Tool execution error": str(e)}

    def _collect_evidence(self, observation: dict, source_pool: List, collected_pages: List[Dict]) -> None:
        """从工具返回中提取 sources 和 pages"""
        data = observation
        if not isinstance(data, dict):
            return
        # 提取 sources
        if isinstance(data.get("sources"), list):
            source_pool[:] = merge_sources(source_pool, data["sources"])

        # 提取 pages（优先使用 pages 字段，其次从 sources 构造）
        if isinstance(data.get("pages"), list):
            for page in data["pages"]:
                if isinstance(page, dict):
                    self._upsert_page(
                        collected_pages,
                        url=str(page.get("url", "")),
                        title=str(page.get("title", "")),
                        content=str(page.get("content", "")),
                    )

    def _upsert_page(self, pages: List[Dict], url: str, title: str, content: str) -> None:
        """页面去重更新"""
        u = str(url).strip()
        if not u:
            return
        if '处理失败' in content:
            return
        for p in pages:
            if p.get("url") == u:
                if content and len(content) > len(p.get("content", "")):
                    p["content"] = content
                if title and not p.get("title"):
                    p["title"] = title
                return
        pages.append({"url": u, "title": title.strip(), "content": content.strip()})

    def run(self, task: str, brief: str) -> Dict[str, Any]:
        """执行子任务，支持 JSON Action 输出 + 改进的 fallback 逻辑"""
        if self.trace is not None:
            self.trace.agent_started(payload={"task": task, "max_steps": self.max_steps}, task_id=task)

        state: ChildAgentState = {
            "task": task,
            "summary": "",
            "done": False,
            "scratchpad": "",
            "reflections": [],
        }

        scratchpad_history: List[Dict[str, Any]] = []
        source_pool: List[Dict[str, Any]] = []
        collected_pages: List[Dict[str, str]] = []
        reflections: List[Dict[str, Any]] = []
        consecutive_failures = 0
        fallback_triggered = False
        # 延迟导入以避免循环依赖
        from tools.registry import _format_tools
        system_prompt = child_react_prompt_system(tools_desc=_format_tools(self.tools), )

        def _build_scratchpad(history: List[Dict[str, Any]]) -> str:
            blocks: List[str] = []
            for entry in history:
                blocks.append(
                    "\n".join(
                        [
                            f"Step {entry.get('step', '')}:",
                            f"Thought: {entry.get('thought', '')}",
                            f"Action: {entry.get('action', '')}",
                            f"Input: {entry.get('action_input', '')}",
                            f"Observation: {entry.get('observation', '')}",
                        ]
                    )
                )
            return "\n".join(blocks)

        def _trim_search_snippets(history: List[Dict[str, Any]]) -> None:
            for entry in history:
                if entry.get("action") not in {"serpapi_search", "tavily_search"}:
                    continue
                observation = entry.get("observation")
                if not isinstance(observation, dict):
                    continue
                sources = observation.get("sources")
                if not isinstance(sources, list):
                    continue
                for source in sources:
                    if isinstance(source, dict) and "snippet" in source:
                        source.pop("snippet", None)

        for step in range(1, self.max_steps + 1):
            # 记录执行前的pages数量
            num_pages = len(collected_pages)
            user_prompt = child_react_prompt_user(
                task=task,
                scratchpad=_build_scratchpad(scratchpad_history)
            )
            messages = [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ]
            raw_response = msg_text(invoke_llm(self.llm, messages, self.trace, "child_agent_step"))
            parsed = parse_action_json(raw_response)

            thought = parsed["thought"]
            action = self._resolve_action_name(parsed["action"])
            action_input = parsed["action_input"]
            if self.trace is not None:
                self.trace.agent_thought(
                    payload={
                        "task": task,
                        "step": step,
                        "thought": thought,
                        "action": action,
                        "action_input": action_input,
                    },
                    task_id=task,
                )

            if action == "Finish":
                answer = action_input.get("answer", "") if isinstance(action_input, dict) else ""
                state["done"] = True
                print(f'[Child] Task Finished: {answer}')
                break

            elif action not in self.supported_actions:
                observation = f"Invalid action: {action}. Supported: {self.supported_actions}"
                consecutive_failures += 1
            else:
                try:
                    if action == "summarise_note":
                        action_input.setdefault("task", task)
                        action_input["reflections"] = list(reflections)
                    observation = self._invoke_tool(action, action_input)
                    self._collect_evidence(observation, source_pool, collected_pages)
                    if action == "summarise_note" and isinstance(observation, dict) and "reflection" in observation:
                        reflections.append(observation["reflection"])
                        state["reflections"] = list(reflections)
                    consecutive_failures = 0

                    if self.verbose:
                        print(
                            f"[Child] Observation: {observation.keys() if isinstance(observation, dict) else observation}")

                except Exception as exc:
                    observation = {"Tool error": exc}
                    consecutive_failures += 1
                    if self.verbose:
                        print(f"[Child Error] {exc}")

            # 更新 scratchpad（用于下一次 prompt）
            observation = observation["reflection"] if "reflection" in observation else observation
            if action == "summarise_note":
                _trim_search_snippets(scratchpad_history)
            action_input.pop("task", None)
            scratchpad_history.append(
                {
                    "step": step,
                    "thought": thought,
                    "action": action,
                    "action_input": action_input,
                    "observation": observation,
                }
            )
            if self.trace is not None:
                self.trace.evidence_added(
                    payload={
                        "task": task,
                        "step": step,
                        "observation": observation,
                        "collected_pages": collected_pages[num_pages:],
                    },
                    task_id=task,
                )
            print(f"Child Agent Step {step} collected_pages : {len(collected_pages)}\n")
            # === 连续失败保护 ===
            if consecutive_failures >= 3:
                state["summary"] = self._answer_from_model_knowledge(task, brief)
                state["done"] = True
                fallback_triggered = True
                if self.verbose:
                    print(f"[Child:{task[:40]}...] Fallback triggered after 3 consecutive failures.")
                break

        # ==================== 关键修复 ====================
        # 只有当没有触发 fallback 时，才执行 grounded notes
        if not fallback_triggered:
            if collected_pages:
                all_notes = []
                for p in collected_pages:
                    url = p.get("url", "").strip()
                    title = p.get("title").strip()
                    content = p.get("content", "").strip()
                    if content:
                        all_notes.append(f"**{title}**:{title}.URL:{url}\n{content}\n\n")
                state["summary"] = "\n\n---\n\n".join(all_notes)
            else:
                state["summary"] = "该子任务暂无有效来源信息。"

        if self.trace is not None:
            self.trace.agent_finished(
                payload={
                    "task": task,
                    "done": state.get("done", False),
                    "summary_len": len(state.get("summary", "")),
                    "source_count": len(source_pool),
                },
                task_id=task,
            )
        state["scratchpad"] = scratchpad_history
        return {
            "child_state": state,
            "sources": source_pool,
            "scratchpad": scratchpad_history,
        }

    def _answer_from_model_knowledge(self, task: str, brief: str) -> str:
        prompt = (
            "你是专业的研究助理。由于外部工具连续调用失败，无法获取最新实时信息。\n"
            "请**仅基于你已有的知识**，直接、客观地回答以下子任务。\n"
            "要求：\n"
            "1. 用中文回答，结构清晰（使用小标题）\n"
            "2. 明确标注：【此回答基于模型内置知识，非实时检索结果】\n"
            "3. 指出可能存在的时效性风险\n\n"
            f"全局研究 Brief：\n{brief}\n\n"
            f"当前子任务：\n{task}"
        )
        return msg_text(invoke_llm(self.llm, prompt, self.trace, "child_agent_fallback")).strip()
