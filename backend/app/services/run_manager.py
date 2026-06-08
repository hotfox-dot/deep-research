from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)


@dataclass
class PendingQuestion:
    question: str
    response_event: threading.Event = field(default_factory=threading.Event)
    response: str = ""


@dataclass
class RunHandle:
    run_id: str
    status: str = "starting"
    error: Optional[str] = None
    _pending_question: Optional[PendingQuestion] = field(default=None, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)
    _cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)


class RunManager:
    def __init__(self, broadcaster: Any = None) -> None:
        self._runs: Dict[str, RunHandle] = {}
        self._lock = threading.Lock()
        self._broadcaster = broadcaster

    def get_run(self, run_id: str) -> Optional[RunHandle]:
        with self._lock:
            return self._runs.get(run_id)

    def list_runs(self) -> list[RunHandle]:
        with self._lock:
            return list(self._runs.values())

    def start_run(
        self,
        question: str,
        model: str,
        serpapi_key: str,
        tavily_api_key: 'str',
        num_results: int = 5,
        max_iterations: int = 3,
        tool_names: str = "tavily_search,summarise_note,write_word,think_tool",
        output_dir: str = "outputs",
        output_docx_name: str = "agent_result.md",
        skip_clarification: bool = False,
        verbose: bool = False,
        trace_enabled: bool = True,
        trace_dir: str = "outputs/traces",
        checkpoint_db_path: str | None = None,
        checkpoint_thread_id: str | None = None,
        checkpoint_id: str | None = None,
        resume_from_checkpoint: bool = False,
        on_complete: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    ) -> str:
        run_id = f"web_{uuid.uuid4().hex[:12]}"
        handle = RunHandle(run_id=run_id, status="running")

        with self._lock:
            self._runs[run_id] = handle

        thread = threading.Thread(
            target=self._execute,
            args=(handle,),
            kwargs=dict(
                question=question,
                model=model,
                serpapi_key=serpapi_key,
                tavily_api_key=tavily_api_key,
                num_results=num_results,
                max_iterations=max_iterations,
                tool_names=tool_names,
                output_dir=output_dir,
                output_docx_name=output_docx_name,
                skip_clarification=skip_clarification,
                verbose=verbose,
                trace_enabled=trace_enabled,
                trace_dir=trace_dir,
                checkpoint_db_path=checkpoint_db_path,
                checkpoint_thread_id=checkpoint_thread_id,
                checkpoint_id=checkpoint_id,
                resume_from_checkpoint=resume_from_checkpoint,
                on_complete=on_complete,
            ),
            daemon=True,
        )
        thread.start()
        return run_id

    def cancel_run(self, run_id: str) -> bool:
        handle = self.get_run(run_id)
        if handle is None:
            return False
        with handle._lock:
            if handle.status not in ("running", "starting", "waiting_input"):
                return False
            handle._cancel_event.set()
            # If waiting for user input, unblock the thread
            pq = handle._pending_question
            if pq is not None and not pq.response_event.is_set():
                pq.response = ""
                pq.response_event.set()
            handle.status = "cancelled"
        return True

    def delete_run(self, run_id: str) -> bool:
        with self._lock:
            handle = self._runs.get(run_id)
            if handle is None:
                return False
            # Cancel if still running
            if handle.status in ("running", "starting", "waiting_input"):
                handle._cancel_event.set()
                with handle._lock:
                    pq = handle._pending_question
                    if pq is not None and not pq.response_event.is_set():
                        pq.response = ""
                        pq.response_event.set()
                    handle.status = "cancelled"
            del self._runs[run_id]
        return True

    def submit_response(self, run_id: str, response: str) -> bool:
        handle = self.get_run(run_id)
        if handle is None:
            return False
        with handle._lock:
            pq = handle._pending_question
            if pq is None or pq.response_event.is_set():
                return False
            pq.response = response
            pq.response_event.set()
            handle._pending_question = None
            handle.status = "running"
        return True

    def _ask_user_handler_factory(self, handle: RunHandle, timeout: float = 600.0) -> Callable[[str], str]:
        def handler(question: str) -> str:
            pq = PendingQuestion(question=question)
            with handle._lock:
                handle._pending_question = pq
                handle.status = "waiting_input"
            if not pq.response_event.wait(timeout=timeout):
                with handle._lock:
                    handle._pending_question = None
                    handle.status = "running"
                return ""
            return pq.response
        return handler

    def _execute(
        self,
        handle: RunHandle,
        question: str,
        model: str,
        serpapi_key: str,
        tavily_api_key: str,
        num_results: int,
        max_iterations: int,
        tool_names: str,
        output_dir: str,
        output_docx_name: str,
        skip_clarification: bool,
        verbose: bool,
        trace_enabled: bool,
        trace_dir: str,
        checkpoint_db_path: str | None,
        checkpoint_thread_id: str | None,
        checkpoint_id: str | None,
        resume_from_checkpoint: bool,
        on_complete: Optional[Callable[[str, Dict[str, Any]], None]],
    ) -> None:
        from core.engine import run_deep_research
        from core.trace import TraceManager

        try:
            ask_user_handler = None
            if not skip_clarification:
                ask_user_handler = self._ask_user_handler_factory(handle)

            trace = None
            if trace_enabled:
                trace = TraceManager(base_dir=trace_dir)
                if self._broadcaster is not None:
                    trace._on_event = self._broadcaster.publish

            result = run_deep_research(
                question=question,
                model=model,
                serpapi_key=serpapi_key,
                tavily_api_key=tavily_api_key,
                num_results=num_results,
                tool_names=tool_names,
                output_dir=output_dir,
                output_docx_name=output_docx_name,
                max_iterations=max_iterations,
                verbose=verbose,
                trace_enabled=trace_enabled,
                trace_dir=trace_dir,
                checkpoint_db_path=checkpoint_db_path,
                checkpoint_thread_id=checkpoint_thread_id,
                checkpoint_id=checkpoint_id,
                resume_from_checkpoint=resume_from_checkpoint,
                ask_user_handler=ask_user_handler,
                trace=trace,
            )
            handle.status = "completed"
            if on_complete:
                on_complete(handle.run_id, result)
        except Exception as exc:
            logger.exception("Run %s failed", handle.run_id)
            handle.status = "failed"
            handle.error = str(exc)
