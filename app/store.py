from __future__ import annotations

import asyncio
import heapq
import itertools
from dataclasses import dataclass, field

from app.models import Event, RuntimeLog


@dataclass(order=True)
class PrioritizedItem:
    priority: int
    counter: int
    event: Event = field(compare=False)


class EventQueue:
    def __init__(self) -> None:
        self._heap: list[PrioritizedItem] = []
        self._counter = itertools.count()
        self._cv = asyncio.Condition()

    async def put(self, event: Event) -> None:
        async with self._cv:
            heapq.heappush(self._heap, PrioritizedItem(-event.priority, next(self._counter), event))
            self._cv.notify(1)

    async def get(self, timeout_s: float | None = None) -> Event | None:
        async with self._cv:
            if timeout_s is None:
                while not self._heap:
                    await self._cv.wait()
            elif not self._heap:
                try:
                    await asyncio.wait_for(self._cv.wait(), timeout=timeout_s)
                except TimeoutError:
                    return None
            if not self._heap:
                return None
            return heapq.heappop(self._heap).event


class RuntimeState:
    def __init__(self) -> None:
        self.sessions: dict[str, dict[str, str]] = {}
        self.session_queues: dict[str, EventQueue] = {}
        self.logs: list[RuntimeLog] = []
        self.current_host: str | None = None
        self.last_event_time: float | None = None
        self.last_action_type: str | None = None

    def add_log(self, entry: RuntimeLog) -> None:
        self.logs.append(entry)
        if len(self.logs) > 1000:
            self.logs = self.logs[-1000:]

    def recent_logs(self, limit: int = 100) -> list[RuntimeLog]:
        return self.logs[-limit:]

    def status_snapshot(self) -> dict[str, object]:
        active = any(s.get("state") == "live" for s in self.sessions.values())
        qsize = sum(len(q._heap) for q in self.session_queues.values())
        return {
            "session_active": active,
            "current_host": self.current_host,
            "last_event_time": self.last_event_time,
            "last_action_type": self.last_action_type,
            "event_queue_size": qsize,
        }
