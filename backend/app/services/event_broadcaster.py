from __future__ import annotations

import asyncio
from typing import Any, Dict, Optional, Set


class EventBroadcaster:
    """In-memory pub/sub: daemon threads publish, async SSE consumers subscribe."""

    def __init__(self) -> None:
        self._subscribers: Set[asyncio.Queue] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue()
        self._subscribers.add(q)
        self._loop = asyncio.get_running_loop()
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def publish(self, event_dict: Dict[str, Any]) -> None:
        loop = self._loop
        if loop is None or loop.is_closed():
            return
        try:
            loop.call_soon_threadsafe(self._enqueue, event_dict)
        except RuntimeError:
            pass

    def _enqueue(self, event_dict: Dict[str, Any]) -> None:
        for q in list(self._subscribers):
            q.put_nowait(event_dict)
