from __future__ import annotations

from typing import Dict, List, Optional

from ..models import EventRecord, TaskNode


def build_task_tree(run_id: str, events: List[EventRecord]) -> TaskNode:
    nodes: Dict[str, TaskNode] = {}
    parent_map: Dict[str, str] = {}

    def ensure(task_id: str, title: Optional[str] = None) -> TaskNode:
        if task_id not in nodes:
            nodes[task_id] = TaskNode(task_id=task_id, title=title or task_id)
        return nodes[task_id]

    root = TaskNode(task_id=run_id, title=run_id, status="unknown")

    for event in events:
        if event.event_type == "run_started":
            root.status = "running"
            root.started_at = event.timestamp
        elif event.event_type == "run_finished":
            root.status = "completed"
            root.completed_at = event.timestamp

        if event.event_type == "task_created":
            tasks = event.payload.get("tasks")
            if isinstance(tasks, list) and tasks:
                group = ensure("research_subtasks", "research_subtasks")
                if "research" in nodes:
                    parent_map["research_subtasks"] = "research"
                for task in tasks:
                    task_id = str(task).strip()
                    if not task_id:
                        continue
                    child = ensure(task_id, task_id)
                    if child.status == "unknown":
                        child.status = "created"
                    parent_map[task_id] = "research_subtasks"
            continue

        if event.event_type == "task_started" and event.task_id:
            node = ensure(event.task_id)
            node.status = "running"
            node.started_at = event.timestamp
            node.meta.update(event.payload)
            continue

        if event.event_type == "task_completed" and event.task_id:
            node = ensure(event.task_id)
            node.status = "completed"
            node.completed_at = event.timestamp
            node.meta.update(event.payload)
            continue

    children: List[TaskNode] = []
    for task_id, node in nodes.items():
        parent_id = parent_map.get(task_id)
        if parent_id and parent_id in nodes:
            nodes[parent_id].children.append(node)
        else:
            children.append(node)

    root.children = children
    if root.status == "unknown" and children:
        root.status = "running"
    return root
