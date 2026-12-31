"""Bus d'événements Python -> interface (diffusé en Server-Sent Events)."""
from __future__ import annotations

import json
import queue
import threading
import time


class EventBus:
    def __init__(self) -> None:
        self._subs: list[queue.Queue] = []
        self._lock = threading.Lock()
        self.activity: list[dict] = []   # journal d'activité (IA / MCP / rendu)

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=2000)
        with self._lock:
            self._subs.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subs:
                self._subs.remove(q)

    def emit(self, event: str, data) -> None:
        payload = json.dumps({"event": event, "data": data}, ensure_ascii=False, default=str)
        with self._lock:
            subs = list(self._subs)
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def log(self, source: str, message: str, level: str = "info") -> None:
        entry = {"t": time.time(), "source": source, "message": message, "level": level}
        self.activity.append(entry)
        if len(self.activity) > 500:
            self.activity = self.activity[-500:]
        self.emit("activity", entry)

    def toast(self, message: str, level: str = "info") -> None:
        self.emit("toast", {"message": message, "level": level})


bus = EventBus()
