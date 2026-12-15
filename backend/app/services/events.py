"""In-process, merchant-scoped publish/subscribe for the live feed (SSE).

Works for a single API process. For several workers/pods swap ``publish`` for Redis pub/sub or
PostgreSQL LISTEN/NOTIFY; the rest of the system only talks to ``EventBroker``.
Delivery is best-effort: a slow client's oldest events are dropped; the UI re-syncs through GET /payments.
"""
from __future__ import annotations

import asyncio
import itertools
import threading
from typing import Any


class EventBroker:
    def __init__(self, queue_size: int = 200):
        self._subs: dict[str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue]]] = {}
        self._lock = threading.Lock()
        self._ids = itertools.count(1)
        self._queue_size = queue_size

    def subscribe(self, merchant_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=self._queue_size)
        with self._lock:
            self._subs.setdefault(merchant_id, set()).add((asyncio.get_running_loop(), q))
        return q

    def unsubscribe(self, merchant_id: str, q: asyncio.Queue) -> None:
        with self._lock:
            subs = self._subs.get(merchant_id, set())
            for item in list(subs):
                if item[1] is q:
                    subs.discard(item)
            if not subs:
                self._subs.pop(merchant_id, None)

    def subscriber_count(self, merchant_id: str) -> int:
        with self._lock:
            return len(self._subs.get(merchant_id, ()))

    def publish(self, merchant_id: str, event_type: str, data: dict[str, Any]) -> int:
        """Thread-safe. Only subscribers of THIS merchant ever receive the event (tenant isolation)."""
        event = {"id": next(self._ids), "type": event_type, "data": data}
        with self._lock:
            targets = list(self._subs.get(merchant_id, ()))
        for loop, q in targets:
            loop.call_soon_threadsafe(_offer, q, event)
        return len(targets)


def _offer(q: asyncio.Queue, event: dict) -> None:
    if q.full():
        try:
            q.get_nowait()
        except asyncio.QueueEmpty:
            pass
    try:
        q.put_nowait(event)
    except asyncio.QueueFull:
        pass
