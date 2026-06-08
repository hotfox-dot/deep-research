"""Deep Research Agent 核心模块

实现基于 LangGraph 的四阶段深度研究流程：
clarify -> brief_write -> research -> summary_write
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Callable, Dict, List

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, StateGraph
from langgraph.types import Command

from agents import ChildReactAgent
from config import get_config
from core.prompts import (
    build_supervisor_system_prompt,
    build_supervisor_user_prompt,
    brief_write_prompt,
    clarify_prompt,
    compress_system_prompt,
    compress_user_prompt,
    macro_plan_prompt,
    summary_write_prompt,
)
from core.state import CurrentPlanRuntime, DeepResearchState
from core.trace import TraceManager
from tools import build_langchain_tools_by_names, _format_tools, set_trace_manager
from utils import (
    get_think_tool_schema,
    invoke_llm,
    merge_sources,
    msg_text,
    parse_action_json,
    safe_json,
    transition_plan_state,
)


def create_deep_research_app(
        llm: Any,
        tools: List[Any],
        max_main_rounds: int = 3,
        child_max_steps: int = 4,
        verbose: bool = False,
        trace: Any = None,
        checkpointer: Any = None,
        ask_user_handler: Callable[[str], str] | None = None,
) -> Any:
    """Build four-node deepresearch graph: clarify -> brief_write -> research -> summary_write."""
    ask_user_tool = next((t for t in tools if getattr(t, "name", "") == "cli_ask_user"), None)

    def clarify_node(state: DeepResearchState) -> DeepResearchState:
        print("clarify running")
        if trace is not None:
            trace.task_started(payload={"query": state.get("query", "")}, task_id="clarify")

        # 获取当前消息历史（第一次运行时为空）
        current_messages: List[str] = list(state.get("messages", []))

        # 第一次运行：把用户原始 query 作为初始消息
        if not current_messages:
            current_messages = [f"User: {state['query']}"]

        # 调用 prompt（推荐已修改为接收 messages 参数）
        prompt = clarify_prompt(query=state["query"], messages=current_messages)

        raw = msg_text(invoke_llm(llm, prompt, trace, "clarify"))
        result = safe_json(
            raw,
            {
                "need_clarification": False,
                "question": "",
                "verification": "我已获得足够的信息，将立即开始研究。"
            }
        )

        need_clarification = bool(result.get("need_clarification", False))
        question = str(result.get("question", "")).strip()
        verification = str(result.get("verification", "")).strip()

        # ==================== 需要继续澄清（多轮） ====================
        if need_clarification and question:
            user_answer = ""
            if ask_user_handler is not None:
                user_answer = str(ask_user_handler(question)).strip()
            elif ask_user_tool is not None:
                user_answer = str(ask_user_tool.run(question)).strip()

            if user_answer:
                # 记录完整对话历史
                current_messages.append(f"Assistant: {question}")
                current_messages.append(f"User: {user_answer}")

                new_state = {
                    **state,
                    "messages": current_messages,
                    "clarify_result": {  # 精简后的 clarify_result
                        "need_clarification": True,
                        "question": question,
                        "verification": "",
                    },
                    "needs_user_input": True,  # 关键：触发多轮循环
                }
            if trace is not None:
                trace.checkpoint(
                    "clarify_waiting_user",
                    {
                        "needs_user_input": True,
                        "messages": current_messages,
                        "clarify_result": new_state["clarify_result"],
                    },
                )
                trace.agent_thought(payload={"question": question}, agent_id="clarify")
            return new_state

        # ==================== 澄清完成或无需澄清 ====================
        if not need_clarification:
            if not verification:
                verification = f"已充分理解用户查询，将基于以下内容开始研究：{state['query']}"

            current_messages.append(f"Assistant: {verification}")

        print("[Clarify] 澄清完成，need_clarification =", need_clarification)

        new_state = {
            **state,
            "messages": current_messages,
            "clarify_result": {  # 精简版，只保留核心信息
                "need_clarification": False,
                "question": "",
                "verification": verification,
            },
            "needs_user_input": False,
        }
        if trace is not None:
            trace.checkpoint(
                "clarify_done",
                {
                    "needs_user_input": False,
                    "messages": current_messages,
                    "clarify_result": new_state["clarify_result"],
                },
            )
        trace.task_completed(task_id="clarify")
        return new_state

    def brief_write_node(state: DeepResearchState) -> DeepResearchState:
        print("brief_write running")
        if trace is not None:
            trace.task_started(payload={"message_count": len(state.get("messages", []))}, task_id="brief_write")
        # Convert clarify messages into actionable research brief.
        prompt = brief_write_prompt(state["messages"])
        brief = msg_text(invoke_llm(llm, prompt, trace, "brief_write")).strip()
        if verbose:
            print("[brief_write result]\n" + brief)
        next_state = {**state, "brief": brief}
        if trace is not None:
            trace.plan_generated(payload={"brief": brief}, task_id="brief_write")
            trace.task_completed(task_id="brief")
            trace.checkpoint("brief_written", {"brief": brief})
        return next_state

    def macro_plan_node(state: DeepResearchState) -> DeepResearchState:
        print("macro_plan running")
        if trace is not None:
            trace.task_started(payload={"brief_len": len(state.get("brief", ""))}, task_id="macro_plan")
        prompt = macro_plan_prompt(state["brief"])
        raw = msg_text(invoke_llm(llm, prompt, trace, "macro_plan")).strip()
        parsed = safe_json(raw, {})
        plan = parsed.get("research_plan", []) if isinstance(parsed, dict) else []
        for p in plan:
            p.setdefault("facts", {})
        if verbose:
            print(f"[macro_plan result] {len(plan)} plans generated")
        next_state = {**state, "macro_plan": plan}
        if trace is not None:
            trace.plan_generated(payload={"macro_plan": plan}, task_id="macro_plan")
            trace.task_completed(task_id="macro_plan")
            trace.checkpoint("macro_plan_done", {"plan_count": len(plan)})
        return next_state

    def research_node(state: DeepResearchState) -> DeepResearchState:
        """状态机驱动的 research node。

        状态流转:
          planning → think_tool(add_subtasks) → researching
          researching → ConductResearch → compress_research → evaluating
          evaluating → think_tool(reflection+plan_updates) → researching 或 summary_write
        """
        print("research running")
        if trace is not None:
            trace.task_started(
                payload={"status": state.get("current_plan_runtime", CurrentPlanRuntime()).status},
                task_id="research",
            )

        macro_plan = list(state.get("macro_plan", []))
        current_plan_id = int(state.get("current_plan_id", 0))
        runtime = state.get("current_plan_runtime", CurrentPlanRuntime())
        new_findings = list(state.get("new_findings", []))
        source_pool = list(state["source_pool"])
        findings = list(state["research_findings"])
        child_findings: List[Dict[str, Any]] = []
        child_scratchpad = list(state.get("scratchpad", []))
        status = runtime.status

        # No active plan → done
        if current_plan_id >= len(macro_plan):
            if trace is not None:
                trace.task_completed(payload={"reason": "all_plans_done"}, task_id="research")
            return Command(goto="summary_write", update={"research_enough": True})

        # ============================================================
        # 状态: researching → 直接执行 ConductResearch（无需 LLM）
        # ============================================================
        if status == "researching" and runtime.pending_subtasks:
            child_tools = [t for t in tools if
                           getattr(t, "name", "") in {"serpapi_search", "tavily_search", "summarise_note"}]

            def _run_child_subtask(index: int, task: str, total: int) -> Dict[str, Any]:
                if trace is not None:
                    trace.task_started(payload={"index": index + 1, "total": total, "task": task}, task_id=task)
                print(f"child_agent[{task}] running")
                child_agent = ChildReactAgent(llm=llm, tools=child_tools, max_steps=child_max_steps, verbose=verbose,
                                              trace=trace)
                child_result = child_agent.run(task=task, brief=state["brief"])
                child_state = child_result.get("child_state", {})
                child_sources = child_result.get("sources", [])
                print(f"[child note][{task}] completed\n")
                if trace is not None:
                    trace.task_completed(payload={"index": index + 1, "total": total, "task": task}, task_id=task)
                return {
                    "index": index,
                    "task": task,
                    "summary": child_state.get("summary", ""),
                    "scratchpad": child_state.get("scratchpad", ""),
                    "reflections": child_state.get("reflections", []),
                    "sources": child_sources,
                }

            tasks = runtime.pending_subtasks
            subtasks = [str(x).strip() for x in tasks if str(x).strip()]
            if not subtasks:
                subtasks = [f"补充研究: {state['query']}"]
            if trace is not None:
                trace.task_created(payload={"total": len(subtasks), "tasks": subtasks})
            print(f"当前任务列表：\n", '\n'.join(subtasks), "\n")

            ordered_results: Dict[int, Dict[str, Any]] = {}
            with ThreadPoolExecutor(max_workers=1) as executor:
                future_to_meta = {
                    executor.submit(_run_child_subtask, idx, task, len(subtasks)): (idx, task)
                    for idx, task in enumerate(subtasks)
                }
                for future in as_completed(future_to_meta):
                    idx, task = future_to_meta[future]
                    try:
                        ordered_results[idx] = future.result()
                    except Exception as exc:
                        ordered_results[idx] = {
                            "index": idx, "task": task,
                            "summary": f"子代理执行失败：{exc}", "scratchpad": "", "sources": [],
                        }

            for idx in range(len(subtasks)):
                result_item = ordered_results.get(idx, {
                    "task": subtasks[idx], "summary": "子代理执行失败：未返回结果",
                    "scratchpad": "", "sources": [],
                })
                source_pool[:] = merge_sources(source_pool, result_item.get("sources", []))
                findings.append(
                    {"task": result_item.get("task", subtasks[idx]), "summary": result_item.get("summary", "")})
                child_findings.append(
                    {"task": result_item.get("task", subtasks[idx]), "summary": result_item.get("summary", "")})
                child_scratchpad.append({
                    "task": result_item.get("task", subtasks[idx]),
                    "scratchpad": result_item.get("scratchpad", ""),
                    "reflections": result_item.get("reflections", []),
                })
                if trace is not None:
                    trace.checkpoint(
                        f"child_{idx + 1}_done",
                        {"task": result_item.get("task", subtasks[idx]), "summary": result_item.get("summary", ""),
                         "source_count": len(source_pool)},
                    )

            if trace is not None:
                trace.task_completed(payload={"total": len(subtasks)}, task_id="research_subtasks")
                trace.checkpoint("research_done", {"findings_count": len(findings), "source_count": len(source_pool)})
                trace.task_completed(payload={"reason": "conduct_research"}, task_id="research")
            # 更新runtime
            return Command(
                goto="compress_research",
                update={
                    "research_findings": findings,
                    "child_findings": child_findings,
                    "scratchpad": child_scratchpad,
                    "source_pool": source_pool,
                    "research_enough": False,
                    "current_plan_runtime": runtime,
                    "current_plan_id": current_plan_id,
                    "macro_plan": macro_plan,
                },
            )

        # ============================================================
        # 状态: planning 或 evaluating → 调用 LLM 决策
        # ============================================================
        child_tools = [t for t in tools if
                       getattr(t, "name", "") in {"serpapi_search", "tavily_search", "summarise_note"}]
        think_tool_obj = next((t for t in tools if getattr(t, "name", "") == "think_tool"), None)
        all_supervisor_tools = child_tools + ([think_tool_obj] if think_tool_obj else [])
        tools_desc = _format_tools(all_supervisor_tools)
        think_schema = get_think_tool_schema(think_tool_obj)

        # 从 macro_plan 读取当前 plan 已积累的 facts
        current_plan_facts = dict(macro_plan[current_plan_id].get("facts", {})) if current_plan_id < len(
            macro_plan) else {}

        system_prompt = build_supervisor_system_prompt(state["brief"], tools_desc, think_schema)
        user_prompt = build_supervisor_user_prompt(
            status=status,
            macro_plan=macro_plan,
            current_plan_id=current_plan_id,
            current_plan_runtime=runtime,
            new_findings=new_findings,
            current_plan_facts=current_plan_facts,
        )

        messages = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=user_prompt),
        ]

        planner_raw = invoke_llm(llm, messages, trace, f"research_supervisor_{status}")
        planner_text = msg_text(planner_raw)
        planner_data = parse_action_json(planner_text)

        thought = str(planner_data.get("thought", "")).strip()
        action_name = str(planner_data.get("action", "")).strip()
        action_args = planner_data.get("action_input") if isinstance(planner_data, dict) else {}
        if trace is not None:
            trace.agent_thought(payload={"thought": thought, "action": action_name, "status": status},
                                agent_id="research_supervisor")

        # --- think_tool ---
        if action_name == "think_tool":
            reflection = ""
            current_plan_summary = ""
            plan_updates = {}
            think_facts = {}
            if isinstance(action_args, dict):
                reflection = str(action_args.get("reflection", "")).strip()
                current_plan_summary = str(action_args.get("current_plan_summary", "")).strip()
                plan_updates = action_args.get("plan_updates", {})
                think_facts = action_args.get("current_plan_facts", {})
                if not isinstance(think_facts, dict):
                    think_facts = {}

            think_result = {
                "reflection": reflection,
                "current_plan_summary": current_plan_summary,
                "plan_updates": plan_updates,
            }

            new_id, new_runtime, goto = transition_plan_state(
                macro_plan, current_plan_id, runtime,
                think_tool_result=think_result,
                current_plan_facts=think_facts,
            )

            if trace is not None:
                trace.checkpoint(
                    f"think_tool_{status}",
                    {"new_status": new_runtime.status, "goto": goto, "plan_id": new_id},
                )

            return Command(
                goto=goto,
                update={
                    "current_plan_id": new_id,
                    "current_plan_runtime": new_runtime,
                    "macro_plan": macro_plan,
                },
            )

        # --- ConductResearch ---
        elif action_name == "ConductResearch":
            # ConductResearch 在 planning/evaluating 状态下不应该被调用
            # 但保留兼容性：直接执行
            tasks = action_args.get("tasks", []) if isinstance(action_args, dict) else []
            if tasks:
                # 设置 pending_subtasks 并转到 researching
                runtime.pending_subtasks = list(tasks)
                runtime.status = "researching"
                return Command(
                    goto="research",
                    update={
                        "current_plan_runtime": runtime,
                        "current_plan_id": current_plan_id,
                        "macro_plan": macro_plan,
                    },
                )

        # --- Finish ---
        elif action_name == "Finish":
            if trace is not None:
                trace.task_completed(payload={"reason": "finish"}, task_id="research")
            return Command(
                goto="summary_write",
                update={"research_enough": True},
            )

        # --- fallback ---
        if trace is not None:
            trace.agent_thought(
                payload={"error": "Unsupported action", "action": action_name},
                agent_id="research_supervisor",
            )
        return Command(
            goto="research",
            update={
                "current_plan_runtime": runtime,
                "current_plan_id": current_plan_id,
                "macro_plan": macro_plan,
            },
        )

    def compress_researcher_findings_node(state: DeepResearchState) -> DeepResearchState:
        print("compress_researcher_findings running")
        findings_payload = json.dumps(state.get("child_findings", []), ensure_ascii=False)
        system_prompt = compress_system_prompt()
        user_prompt = compress_user_prompt(findings_payload)
        compressed = msg_text(invoke_llm(
            llm,
            [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}, ],
            trace,
            "compress_findings",
        )
        ).strip()
        compressed_batches = list(state.get("compressed_findings", []))

        # 状态迁移: researching → evaluating
        runtime = state.get("current_plan_runtime", CurrentPlanRuntime())
        current_plan_id = int(state.get("current_plan_id", 0))
        macro_plan = list(state.get("macro_plan", []))

        new_id, new_runtime, goto = transition_plan_state(
            macro_plan, current_plan_id, runtime,
            compressed_content=compressed,
        )

        new_findings = [compressed] if compressed else []
        if compressed:
            compressed_batches.append(compressed)

        if trace is not None:
            trace.checkpoint("compressed_findings", {"len": len(compressed), "new_status": new_runtime.status})

        return {
            **state,
            "compressed_findings": compressed_batches,
            "current_plan_runtime": new_runtime,
            "current_plan_id": new_id,
            "macro_plan": macro_plan,
            "new_findings": new_findings,
        }

    def summary_write_node(state: DeepResearchState) -> DeepResearchState:
        print("summary_write running")
        if trace is not None:
            trace.task_started(
                payload={"needs_user_input": state.get("needs_user_input", False)},
                task_id="summary_write",
            )

        # Generate final markdown answer + references from findings and source pool.
        findings_text = "\n\n".join(state.get("compressed_findings", []))
        prompt = summary_write_prompt(
            messages=state["messages"],
            brief=state["brief"],
            findings=findings_text,
        )
        final_answer = msg_text(invoke_llm(llm, prompt, trace, "summary_write")).strip()
        print("[summary_write result]\n" + final_answer)
        result_state = {**state, "final_answer": final_answer}
        if trace is not None:
            trace.checkpoint("summary_done", {"final_answer_len": len(final_answer)})
            trace.report_generated(payload={"final_answer": final_answer}, task_id="summary_write")
        return result_state

    # Graph topology definition.
    graph = StateGraph(DeepResearchState)
    graph.add_node("clarify", clarify_node)
    graph.add_node("brief_write", brief_write_node)
    graph.add_node("macro_plan", macro_plan_node)
    graph.add_node("research", research_node)

    compress_graph = StateGraph(DeepResearchState)
    compress_graph.add_node("compress_researcher_findings", compress_researcher_findings_node)
    compress_graph.set_entry_point("compress_researcher_findings")
    compress_graph.add_edge("compress_researcher_findings", END)
    graph.add_node("compress_research", compress_graph.compile())

    graph.add_node("summary_write", summary_write_node)

    graph.set_entry_point("clarify")
    graph.add_conditional_edges(
        "clarify",
        lambda state: "clarify" if state.get("needs_user_input", False) else "brief_write",
        {
            "clarify": "clarify",  # 需要继续问用户 → 回到 clarify
            "brief_write": "brief_write"
        }
    )
    graph.add_edge("brief_write", "macro_plan")
    graph.add_edge("macro_plan", "research")
    graph.add_edge("compress_research", "research")
    graph.add_edge("summary_write", END)
    return graph.compile(checkpointer=checkpointer) if checkpointer is not None else graph.compile()


def run_deep_research(
        question: str,
        model: str = "",
        serpapi_key: str = "",
        tavily_api_key: str = "",
        num_results: int = 5,
        tool_names: str = "tavily_search,summarise_note,write_word,cli_ask_user",
        output_dir: str = "outputs",
        output_docx_name: str = "agent_result.md",
        max_iterations: int = 3,
        verbose: bool = False,
        trace_enabled: bool = True,
        trace_dir: str = "outputs/traces",
        checkpoint_db_path: str | None = None,
        checkpoint_thread_id: str | None = None,
        checkpoint_id: str | None = None,
        resume_from_checkpoint: bool = False,
        trace: Any | None = None,
        ask_user_handler: Callable[[str], str] | None = None,
) -> Dict[str, Any]:
    """Public runner for CLI entry.

    Notes:
    - `llm_retries`/`llm_retry_base_delay_sec` are reserved for future extension.
    - `cli_ask_user` is auto-injected for clarify interaction.
    - API keys and base URLs are loaded from config (.env file).
    """
    # 从配置获取默认值
    config = get_config()

    if trace is None and trace_enabled:
        trace = TraceManager(base_dir=trace_dir or config.output.trace_dir)

    # 使用配置中的 LLM 设置
    llm = ChatOpenAI(
        model=model or config.llm.model,
        temperature=config.llm.temperature,
        base_url=config.llm.base_url,
        api_key=config.llm.api_key,
    )
    parsed_tool_names = tool_names.split(',')

    # 使用配置中的搜索 API keys
    selected_tools = build_langchain_tools_by_names(
        tool_names=parsed_tool_names,
        serpapi_key=serpapi_key or config.search.serpapi_key,
        tavily_api_key=tavily_api_key or config.search.tavily_key,
        num_results=num_results,
        output_dir=output_dir or config.output.output_dir,
        default_docx_name=output_docx_name,
    )

    set_trace_manager(trace)
    try:
        # Minimal LangGraph checkpointing (direct SqliteSaver usage).
        if checkpoint_db_path:
            resolved_path = Path(checkpoint_db_path).resolve()
            if resolved_path.suffix.lower() != ".sqlite":
                resolved_path = resolved_path / "langgraph_checkpoints.sqlite"
        elif trace is not None:
            resolved_path = Path(trace.run_dir) / "langgraph_checkpoints.sqlite"
        else:
            resolved_path = Path(output_dir).resolve() / "langgraph_checkpoints.sqlite"

        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(str(resolved_path), check_same_thread=False)
        checkpointer = SqliteSaver(connection)
        checkpointer.setup()
        resolved_thread_id = checkpoint_thread_id or (
            trace.run_id if trace is not None else f"deepresearch_{uuid.uuid4().hex[:8]}"
        )
        checkpoint_config: Dict[str, Any] = {"configurable": {"thread_id": resolved_thread_id}}
        if checkpoint_id:
            checkpoint_config["configurable"]["checkpoint_id"] = checkpoint_id
        if trace is not None:
            trace.run_started(
                payload={
                    "question": question,
                    "model": model,
                    "num_results": num_results,
                    "max_iterations": max_iterations,
                    "tool_names": tool_names,
                    "checkpoint_db": str(resolved_path),
                    "thread_id": resolved_thread_id,
                    "checkpoint_id": checkpoint_id or "",
                }
            )

        app = create_deep_research_app(
            llm=llm,
            tools=selected_tools,
            max_main_rounds=max_iterations,
            child_max_steps=6,
            verbose=verbose,
            trace=trace,
            checkpointer=checkpointer,
            ask_user_handler=ask_user_handler,
        )

        init_state: DeepResearchState = {
            "query": question,
            "messages": [],
            "clarify_result": {},
            "brief": "",
            "macro_plan": [],
            "research_findings": [],
            "compressed_findings": [],
            "child_findings": [],
            "scratchpad": [],
            "source_pool": [],
            "needs_user_input": False,
            "research_enough": False,
            "final_answer": "",
            # State-driven supervisor fields
            "current_plan_id": 0,
            "new_findings": [],
            "current_plan_runtime": CurrentPlanRuntime(),
            "current_plan_facts": {},
        }

        if trace is not None:
            trace.checkpoint("init_state", init_state)

        invoke_input: Any = init_state
        if resume_from_checkpoint:
            snapshot = None
            try:
                snapshot = app.get_state(checkpoint_config)
            except Exception:
                snapshot = None
            if snapshot and getattr(snapshot, "values", None):
                invoke_input = None
                if trace is not None:
                    trace.agent_thought(
                        payload={"next": getattr(snapshot, "next", "") or "", "thread_id": resolved_thread_id},
                        agent_id="langgraph",
                    )

        try:
            result = app.invoke(invoke_input, config=checkpoint_config)
        except Exception as exc:
            if resume_from_checkpoint and invoke_input is None:
                if trace is not None:
                    trace.error("run", "resume_invoke_failed", exc)
                result = app.invoke(init_state, config=checkpoint_config)
            else:
                raise
        answer = str(result.get("final_answer", "")).strip()

        if trace is not None:
            trace.checkpoint(
                "graph_result",
                {
                    "final_answer_len": len(answer),
                    "findings_count": len(result.get("research_findings", [])),
                    "source_count": len(result.get("source_pool", [])),
                },
            )

        # Optional sink: persist final answer to markdown via writer tool.
        writer_tool = next((t for t in selected_tools if getattr(t, "name", "") == "write_word"), None)
        write_result = ""
        if writer_tool is not None and answer:
            write_result = str(writer_tool.run(answer, file_name=""))

        if trace is not None:
            trace.run_finished(payload={"answer_len": len(answer), "write_result": write_result})
            trace_path = trace.finalize()
            token_usage = trace.get_token_usage_summary(models=["mimo-v2.5-pro", "qwen3:14b"])
        else:
            trace_path = ""
            token_usage = {
                "mimo-v2.5-pro": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "call_count": 0},
                "qwen3:14b": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "call_count": 0},
            }

        return {
            "answer": answer,
            "raw": result,
            "word_result": write_result,
            "trace_path": trace_path,
            "token_usage": token_usage,
            "checkpoint_db": str(resolved_path),
            "checkpoint_thread_id": resolved_thread_id,
        }
    except Exception as exc:
        if trace is not None:
            trace.error("run", "failed", exc)
            trace_path = trace.finalize({"status": "failed"})
        else:
            trace_path = ""
        raise
    finally:
        set_trace_manager(None)


if __name__ == "__main__":
    from config import get_config
    config = get_config()
    llm = ChatOpenAI(
        model=config.llm.model,
        temperature=config.llm.temperature,
        base_url=config.llm.base_url,
        api_key=config.llm.api_key,
    )
    responses = llm.invoke("简述A2A的概念")
    print(responses)
