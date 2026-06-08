from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict


def _json_safe(value: Any) -> Any:
    """Convert common runtime objects into JSON-serializable shapes."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_json_safe(v) for v in value]
    if hasattr(value, "model_dump"):
        try:
            return _json_safe(value.model_dump())
        except Exception:
            pass
    if hasattr(value, "dict"):
        try:
            return _json_safe(value.dict())
        except Exception:
            pass
    return str(value)


_TASK_ALLOC_LOCK = threading.Lock()


class EventType(str, Enum):
    TRACE = "trace"
    CHECKPOINT = "checkpoint"
    ERROR = "error"
    FINALIZE = "finalize"
    RUN_STARTED = "run_started"
    RUN_FINISHED = "run_finished"
    PLAN_GENERATED = "plan_generated"
    TASK_CREATED = "task_created"
    TASK_STARTED = "task_started"
    TASK_COMPLETED = "task_completed"
    AGENT_STARTED = "agent_started"
    AGENT_FINISHED = "agent_finished"
    AGENT_THOUGHT = "agent_thought"
    TOOL_STARTED = "tool_started"
    TOOL_COMPLETED = "tool_completed"
    EVIDENCE_ADDED = "evidence_added"
    REFLECTION_STARTED = "reflection_started"
    REFLECTION_COMPLETED = "reflection_completed"
    REPORT_GENERATED = "report_generated"


class EventSchema(TypedDict):
    event_id: str
    timestamp: str
    event_type: str
    run_id: str
    task_id: Optional[str]
    agent_id: Optional[str]
    payload: Dict[str, Any]


def _normalize_event_type(event_type: Any) -> str:
    if isinstance(event_type, EventType):
        return event_type.value
    return str(event_type)


def _next_task_num(base_dir: Path) -> int:
    base_dir.mkdir(parents=True, exist_ok=True)
    max_num = 0
    for child in base_dir.iterdir():
        if not child.is_dir():
            continue
        name = child.name
        if not name.startswith("task_"):
            continue
        suffix = name.split("task_", 1)[-1]
        if suffix.isdigit():
            max_num = max(max_num, int(suffix))
    return max_num + 1


def allocate_task_workspace(base_dir: str = "outputs") -> Dict[str, Any]:
    """Create and return a unique task workspace under the given output root."""
    root = Path(base_dir).resolve()
    with _TASK_ALLOC_LOCK:
        task_num = _next_task_num(root)
        while True:
            task_name = f"task_{task_num:04d}"
            task_dir = root / task_name
            try:
                task_dir.mkdir(parents=True, exist_ok=False)
                break
            except FileExistsError:
                task_num += 1

    trace_dir = task_dir / "traces"
    trace_dir.mkdir(parents=True, exist_ok=True)
    return {
        "task_num": task_num,
        "task_name": task_name,
        "task_dir": task_dir,
        "trace_dir": trace_dir,
    }


class TraceManager:
    """Thread-safe trace collector with checkpoint persistence."""

    def __init__(self, base_dir: str = "outputs", session_name: str = "deepresearch") -> None:
        workspace = allocate_task_workspace(base_dir)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.task_num = int(workspace["task_num"])
        self.task_name = str(workspace["task_name"])
        self.run_id = f"{session_name}_{stamp}_{uuid.uuid4().hex[:8]}"
        self.base_dir = Path(base_dir).resolve()
        self.task_dir = Path(workspace["task_dir"])
        self.run_dir = Path(workspace["trace_dir"])
        self.checkpoint_dir = self.run_dir / "checkpoints"
        self.events_path = self.run_dir / "events.jsonl"
        self.meta_path = self.run_dir / "meta.json"

        self._lock = threading.Lock()
        self._event_count = 0
        self._created_at = datetime.now().isoformat(timespec="seconds")
        self._token_usage: Dict[str, Dict[str, int]] = {}
        self._on_event = None  # Optional callback: Callable[[dict], None]

        self.checkpoint_dir.mkdir(parents=True, exist_ok=True)
        self.meta_path.write_text(
            json.dumps(
                {
                    "run_id": self.run_id,
                    "task_num": self.task_num,
                    "task_name": self.task_name,
                    "task_dir": str(self.task_dir),
                    "trace_dir": str(self.run_dir),
                    "created_at": self._created_at,
                    "events_path": str(self.events_path),
                    "checkpoint_dir": str(self.checkpoint_dir),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

    def event(self, category: str, name: str, payload: Dict[str, Any] | None = None) -> None:
        event_type = f"{category}.{name}"
        self.emit(event_type=event_type, payload=payload)

    def emit(
        self,
        event_type: str,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        safe_payload = _json_safe(payload or {})
        timestamp = datetime.now().isoformat(timespec="milliseconds")
        normalized_type = _normalize_event_type(event_type)
        task_value = str(task_id) if task_id is not None else None
        agent_value = str(agent_id) if agent_id is not None else None

        with self._lock:
            self._event_count += 1
            record: EventSchema = {
                "event_id": f"{self.run_id}:{self._event_count:06d}",
                "timestamp": timestamp,
                "event_type": normalized_type,
                "run_id": self.run_id,
                "task_id": task_value,
                "agent_id": agent_value,
                "payload": safe_payload,
            }
            line = json.dumps(record, ensure_ascii=False)
            with self.events_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            if self._on_event is not None:
                try:
                    self._on_event(record)
                except Exception:
                    pass

    def run_started(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.RUN_STARTED, payload=payload, task_id=task_id, agent_id=agent_id)

    def run_finished(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.RUN_FINISHED, payload=payload, task_id=task_id, agent_id=agent_id)

    def plan_generated(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.PLAN_GENERATED, payload=payload, task_id=task_id, agent_id=agent_id)

    def task_created(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.TASK_CREATED, payload=payload, task_id=task_id, agent_id=agent_id)

    def task_started(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.TASK_STARTED, payload=payload, task_id=task_id, agent_id=agent_id)

    def task_completed(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.TASK_COMPLETED, payload=payload, task_id=task_id, agent_id=agent_id)

    def agent_started(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.AGENT_STARTED, payload=payload, task_id=task_id, agent_id=agent_id)

    def agent_finished(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.AGENT_FINISHED, payload=payload, task_id=task_id, agent_id=agent_id)

    def agent_thought(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.AGENT_THOUGHT, payload=payload, task_id=task_id, agent_id=agent_id)

    def tool_started(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.TOOL_STARTED, payload=payload, task_id=task_id, agent_id=agent_id)

    def tool_completed(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.TOOL_COMPLETED, payload=payload, task_id=task_id, agent_id=agent_id)

    def evidence_added(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.EVIDENCE_ADDED, payload=payload, task_id=task_id, agent_id=agent_id)

    def reflection_started(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.REFLECTION_STARTED, payload=payload, task_id=task_id, agent_id=agent_id)

    def reflection_completed(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.REFLECTION_COMPLETED, payload=payload, task_id=task_id, agent_id=agent_id)

    def report_generated(
        self,
        payload: Dict[str, Any] | None = None,
        task_id: str | None = None,
        agent_id: str | None = None,
    ) -> None:
        self.emit(EventType.REPORT_GENERATED, payload=payload, task_id=task_id, agent_id=agent_id)

    def checkpoint(self, name: str, state: Dict[str, Any]) -> str:
        with self._lock:
            index = self._event_count
        file_name = f"{index:04d}_{name}.json"
        file_path = self.checkpoint_dir / file_name
        file_path.write_text(json.dumps(_json_safe(state), ensure_ascii=False, indent=2), encoding="utf-8")
        self.event("checkpoint", name, {"path": str(file_path)})
        return str(file_path)

    def _extract_token_counts(self, response: Any) -> Dict[str, int]:
        prompt_tokens = 0
        completion_tokens = 0
        total_tokens = 0

        usage_meta = getattr(response, "usage_metadata", None)
        if isinstance(usage_meta, dict):
            prompt_tokens = int(usage_meta.get("input_tokens") or usage_meta.get("prompt_tokens") or 0)
            completion_tokens = int(usage_meta.get("output_tokens") or usage_meta.get("completion_tokens") or 0)
            total_tokens = int(usage_meta.get("total_tokens") or 0)

        response_meta = getattr(response, "response_metadata", None)
        if isinstance(response_meta, dict):
            if prompt_tokens == 0:
                prompt_tokens = int(response_meta.get("prompt_eval_count") or 0)
            if completion_tokens == 0:
                completion_tokens = int(response_meta.get("eval_count") or 0)
            if total_tokens == 0:
                total_tokens = int(response_meta.get("total_tokens") or 0)

        if isinstance(response, dict):
            token_usage = response.get("token_usage") if isinstance(response.get("token_usage"), dict) else {}
            if prompt_tokens == 0:
                prompt_tokens = int(token_usage.get("prompt_tokens") or 0)
            if completion_tokens == 0:
                completion_tokens = int(token_usage.get("completion_tokens") or 0)
            if total_tokens == 0:
                total_tokens = int(token_usage.get("total_tokens") or 0)

        if total_tokens == 0:
            total_tokens = prompt_tokens + completion_tokens

        return {
            "prompt_tokens": max(prompt_tokens, 0),
            "completion_tokens": max(completion_tokens, 0),
            "total_tokens": max(total_tokens, 0),
        }

    def add_token_usage(self, model: str, response: Any) -> Dict[str, int]:
        model_name = str(model or "unknown").strip().lower()
        if not model_name:
            model_name = "unknown"

        counts = self._extract_token_counts(response)
        with self._lock:
            bucket = self._token_usage.setdefault(
                model_name,
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "call_count": 0},
            )
            bucket["prompt_tokens"] += counts["prompt_tokens"]
            bucket["completion_tokens"] += counts["completion_tokens"]
            bucket["total_tokens"] += counts["total_tokens"]
            bucket["call_count"] += 1
            return dict(bucket)

    def get_token_usage_summary(self, models: List[str] | None = None) -> Dict[str, Dict[str, int]]:
        with self._lock:
            summary = {k: dict(v) for k, v in self._token_usage.items()}

        if models is None:
            return summary

        out: Dict[str, Dict[str, int]] = {}
        for name in models:
            key = str(name or "unknown").strip().lower() or "unknown"
            out[key] = summary.get(
                key,
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "call_count": 0},
            )
        return out

    def error(self, category: str, name: str, error: Exception | str, payload: Dict[str, Any] | None = None) -> None:
        data = dict(payload or {})
        data["error"] = str(error)
        self.event(category, name, data)

    def finalize(self, payload: Dict[str, Any] | None = None) -> str:
        data = dict(payload or {})
        data["token_usage"] = self.get_token_usage_summary()
        self.event("run", "finalize", data)
        return str(self.run_dir)

