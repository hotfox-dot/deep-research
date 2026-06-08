from __future__ import annotations

import json
import logging
import shutil
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from threading import Lock
from typing import Dict, Iterable, List, Optional, Tuple

from ..models import EventRecord, RunInfo

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EventFilters:
    run_id: Optional[str] = None
    task_id: Optional[str] = None
    agent_id: Optional[str] = None
    event_types: Optional[List[str]] = None


class EventStore:
    def __init__(self, roots: List[Path], refresh_interval: float = 2.0) -> None:
        self._roots = [root.resolve() for root in roots]
        self._refresh_interval = max(refresh_interval, 0.1)
        self._lock = Lock()
        self._last_refresh = 0.0
        self._runs: Dict[str, RunInfo] = {}
        self._events_by_path: Dict[Path, str] = {}
        self.refresh()

    def refresh(self) -> None:
        runs, events_by_path = self._scan()
        with self._lock:
            self._runs = runs
            self._events_by_path = events_by_path
            self._last_refresh = time.time()

    def _maybe_refresh(self) -> None:
        if time.time() - self._last_refresh >= self._refresh_interval:
            self.refresh()

    def list_runs(self, status: Optional[str] = None) -> List[RunInfo]:
        self._maybe_refresh()
        runs = list(self._runs.values())
        for run in runs:
            run.status = self._run_status(run)
        if status:
            runs = [run for run in runs if run.status == status]
        runs.sort(key=self._run_sort_key, reverse=True)
        return runs

    def get_run(self, run_id: str) -> RunInfo:
        self._maybe_refresh()
        run = self._runs.get(run_id)
        if run is None:
            raise KeyError(run_id)
        run.status = self._run_status(run)
        return run

    def get_event_files(self, run_id: Optional[str] = None) -> List[Path]:
        self._maybe_refresh()
        if run_id:
            run = self._runs.get(run_id)
            if run is None:
                return []
            return [Path(run.events_path)]
        return list(self._events_by_path.keys())

    def init_offsets(self, run_id: Optional[str] = None) -> Dict[Path, int]:
        offsets: Dict[Path, int] = {}
        for path in self.get_event_files(run_id):
            try:
                offsets[path] = path.stat().st_size
            except FileNotFoundError:
                offsets[path] = 0
        return offsets

    def poll_new_events(
        self,
        offsets: Dict[Path, int],
        filters: EventFilters,
    ) -> Tuple[List[EventRecord], Dict[Path, int]]:
        self._maybe_refresh()
        events: List[EventRecord] = []
        updated = dict(offsets)
        for path in self.get_event_files(filters.run_id):
            run_id = self._events_by_path.get(path) or filters.run_id or "unknown"
            offset = updated.get(path, 0)
            chunk, new_offset = self._read_events_from_offset(path, run_id, offset)
            updated[path] = new_offset
            for event in chunk:
                if self._matches_filters(event, filters):
                    events.append(event)
        if len(events) > 1 and not filters.run_id:
            events.sort(key=lambda item: item.timestamp)
        return events, updated

    def query_events(
        self,
        filters: EventFilters,
        since: Optional[str] = None,
        limit: Optional[int] = 200,
    ) -> List[EventRecord]:
        self._maybe_refresh()
        results: List[EventRecord] = []
        since_filter = _SinceFilter(since, filters.run_id)
        for path in self.get_event_files(filters.run_id):
            run_id = self._events_by_path.get(path) or filters.run_id or "unknown"
            for line_no, line in self._iter_file_lines(path):
                event = self._parse_event_line(line, run_id, line_no)
                if event is None:
                    continue
                if not self._matches_filters(event, filters):
                    continue
                if not since_filter.accept(event):
                    continue
                results.append(event)
                if limit and len(results) >= limit:
                    return results
        if len(results) > 1 and not filters.run_id:
            results.sort(key=lambda item: item.timestamp)
        return results

    def get_event(self, event_id: str) -> Optional[EventRecord]:
        self._maybe_refresh()
        for path, run_id in self._events_by_path.items():
            for line_no, line in self._iter_file_lines(path):
                event = self._parse_event_line(line, run_id, line_no)
                if event and event.event_id == event_id:
                    return event
        return None

    def _scan(self) -> Tuple[Dict[str, RunInfo], Dict[Path, str]]:
        runs: Dict[str, RunInfo] = {}
        events_by_path: Dict[Path, str] = {}
        meta_files: List[Path] = []
        seen_meta: set[Path] = set()

        for root in self._roots:
            if not root.exists():
                continue
            for meta_path in root.rglob("meta.json"):
                meta_path = meta_path.resolve()
                if meta_path in seen_meta:
                    continue
                seen_meta.add(meta_path)
                meta_files.append(meta_path)

        for meta_path in meta_files:
            try:
                data = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception as exc:
                logger.warning("Failed to parse meta.json at %s: %s", meta_path, exc)
                continue

            run_id = str(data.get("run_id") or meta_path.parent.name)
            events_path = Path(data.get("events_path") or (meta_path.parent / "events.jsonl")).resolve()
            trace_dir = str(data.get("trace_dir") or meta_path.parent)
            run = RunInfo(
                run_id=run_id,
                task_name=data.get("task_name"),
                task_num=data.get("task_num"),
                created_at=data.get("created_at"),
                trace_dir=trace_dir,
                events_path=str(events_path),
            )
            if run_id not in runs:
                runs[run_id] = run
            events_by_path[events_path] = run_id

        for root in self._roots:
            if not root.exists():
                continue
            for events_path in root.rglob("events.jsonl"):
                path = events_path.resolve()
                if path in events_by_path:
                    continue
                run_id = self._infer_run_id(path)
                if run_id not in runs:
                    runs[run_id] = RunInfo(
                        run_id=run_id,
                        trace_dir=str(path.parent),
                        events_path=str(path),
                    )
                events_by_path[path] = run_id

        return runs, events_by_path

    def _infer_run_id(self, events_path: Path) -> str:
        parent = events_path.parent
        if parent.name == "traces" and parent.parent:
            return parent.parent.name
        return parent.name or "unknown"

    def _iter_file_lines(self, path: Path) -> Iterable[Tuple[int, str]]:
        try:
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                for line_no, line in enumerate(handle, start=1):
                    yield line_no, line
        except FileNotFoundError:
            return

    def _read_events_from_offset(
        self,
        path: Path,
        run_id: str,
        offset: int,
    ) -> Tuple[List[EventRecord], int]:
        events: List[EventRecord] = []
        try:
            with path.open("rb") as handle:
                handle.seek(0, 2)
                size = handle.tell()
                if offset > size:
                    offset = 0
                handle.seek(offset)
                while True:
                    start_pos = handle.tell()
                    line = handle.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", errors="replace")
                    event = self._parse_event_line(text, run_id, start_pos)
                    if event is not None:
                        events.append(event)
                return events, handle.tell()
        except FileNotFoundError:
            return [], offset

    def _parse_event_line(
        self,
        line: str,
        fallback_run_id: str,
        line_marker: int,
    ) -> Optional[EventRecord]:
        if not line.strip():
            return None
        try:
            data = json.loads(line)
        except json.JSONDecodeError as exc:
            logger.warning("Failed to parse event line: %s", exc)
            return None

        if isinstance(data, dict) and "event_type" in data:
            event_type = _normalize_event_type(str(data.get("event_type") or "unknown"))
            timestamp = str(data.get("timestamp") or data.get("ts") or "")
            run_id = str(data.get("run_id") or fallback_run_id or "unknown")
            task_id = data.get("task_id")
            agent_id = data.get("agent_id")
            payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
            event_id = str(data.get("event_id") or f"{run_id}:{line_marker}")
            return EventRecord(
                event_id=event_id,
                timestamp=timestamp,
                event_type=event_type,
                run_id=run_id,
                task_id=task_id,
                agent_id=agent_id,
                payload=payload,
            )

        if not isinstance(data, dict):
            return None

        category = str(data.get("category") or "unknown")
        name = str(data.get("name") or "unknown")
        event_type = _normalize_legacy_event_type(category, name)
        timestamp = str(data.get("ts") or data.get("timestamp") or "")
        run_id = str(data.get("run_id") or fallback_run_id or "unknown")
        payload = data.get("payload") if isinstance(data.get("payload"), dict) else {}
        event_id = str(data.get("event_id") or f"{run_id}:{line_marker}")
        return EventRecord(
            event_id=event_id,
            timestamp=timestamp,
            event_type=event_type,
            run_id=run_id,
            task_id=data.get("task_id"),
            agent_id=data.get("agent_id"),
            payload=payload,
        )

    def _matches_filters(self, event: EventRecord, filters: EventFilters) -> bool:
        if filters.run_id and event.run_id != filters.run_id:
            return False
        if filters.task_id and event.task_id != filters.task_id:
            return False
        if filters.agent_id and event.agent_id != filters.agent_id:
            return False
        if filters.event_types:
            return event.event_type in filters.event_types
        return True

    def _run_sort_key(self, run: RunInfo) -> Tuple[datetime, str]:
        if run.created_at:
            parsed = _parse_iso(run.created_at)
            if parsed:
                return parsed, run.run_id
        return datetime.min, run.run_id

    def delete_run(self, run_id: str) -> bool:
        with self._lock:
            run = self._runs.get(run_id)
            if run is None:
                return False

            # Remove files from disk
            trace_dir = Path(run.trace_dir)
            if trace_dir.exists():
                try:
                    shutil.rmtree(trace_dir)
                except Exception as exc:
                    logger.warning("Failed to remove trace dir %s: %s", trace_dir, exc)

            # Remove from in-memory index
            events_path = run.events_path
            self._events_by_path.pop(Path(events_path), None)
            self._runs.pop(run_id, None)

        return True

    def _run_status(self, run: RunInfo) -> str:
        status = "unknown"
        for event in self.query_events(EventFilters(run_id=run.run_id), limit=None):
            if event.event_type == "run_started":
                status = "running"
            if event.event_type == "run_finished":
                status = "completed"
            if event.event_type == "error":
                status = "failed"
        return status


class _SinceFilter:
    def __init__(self, since: Optional[str], run_id: Optional[str]) -> None:
        self.since_event_id: Optional[str] = None
        self.since_run_id: Optional[str] = None
        self.since_timestamp: Optional[datetime] = None
        self.event_id_seen = False

        if not since:
            return

        if ":" in since:
            self.since_event_id = since
            self.since_run_id = since.split(":", 1)[0] or run_id
            return

        parsed = _parse_iso(since)
        if parsed:
            self.since_timestamp = parsed

    def accept(self, event: EventRecord) -> bool:
        if self.since_event_id:
            if self.since_run_id and event.run_id != self.since_run_id:
                return False
            if not self.event_id_seen:
                if event.event_id == self.since_event_id:
                    self.event_id_seen = True
                return False
            return True

        if self.since_timestamp:
            event_ts = _parse_iso(event.timestamp)
            if event_ts:
                return event_ts >= self.since_timestamp
        return True


def _parse_iso(value: str) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(value)
    except Exception:
        return None


def _normalize_legacy_event_type(category: str, name: str) -> str:
    cat = category.lower().strip()
    nm = name.lower().strip()
    if cat == "run" and nm in {"start", "started"}:
        return "run_started"
    if cat == "run" and nm in {"finish", "finished", "finalize", "end"}:
        return "run_finished"
    if cat == "plan" and nm in {"generated", "created"}:
        return "plan_generated"
    return f"{category}.{name}"


def _normalize_event_type(event_type: str) -> str:
    normalized = event_type.strip()
    if normalized in {"run.start", "run.started"}:
        return "run_started"
    if normalized in {"run.finish", "run.finished", "run.finalize", "run.end"}:
        return "run_finished"
    return normalized
