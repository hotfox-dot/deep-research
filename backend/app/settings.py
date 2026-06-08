from __future__ import annotations

import os
from pathlib import Path
from typing import List

from pydantic import BaseModel, Field


class Settings(BaseModel):
    outputs_dir: str = Field(default_factory=lambda: os.getenv("AGENT_OUTPUTS_DIR", "outputs"))
    extra_trace_dirs: str = Field(default_factory=lambda: os.getenv("AGENT_TRACE_DIRS", ""))
    index_refresh_sec: float = Field(default_factory=lambda: float(os.getenv("AGENT_INDEX_REFRESH_SEC", "2.0")))
    sse_poll_sec: float = Field(default_factory=lambda: float(os.getenv("AGENT_SSE_POLL_SEC", "0.5")))
    heartbeat_sec: float = Field(default_factory=lambda: float(os.getenv("AGENT_SSE_HEARTBEAT_SEC", "15.0")))

    def resolve_roots(self) -> List[Path]:
        roots: List[Path] = []

        outputs = Path(self.outputs_dir).resolve()
        if outputs.exists():
            roots.append(outputs)
            traces = outputs / "traces"
            if traces.exists():
                roots.append(traces)

        for part in self.extra_trace_dirs.split(","):
            candidate = part.strip()
            if not candidate:
                continue
            path = Path(candidate).resolve()
            if path.exists():
                roots.append(path)

        unique: List[Path] = []
        seen = set()
        for root in roots:
            if root in seen:
                continue
            seen.add(root)
            unique.append(root)
        return unique
