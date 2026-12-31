"""Gestionnaire de tâches de fond (import, analyse, génération, rendu)."""
from __future__ import annotations

import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .events import bus


class Job:
    def __init__(self, kind: str, label: str) -> None:
        self.id = "job_" + uuid.uuid4().hex[:8]
        self.kind = kind
        self.label = label
        self.progress = 0.0
        self.status = "queued"   # queued | running | done | error | cancelled
        self.message = ""
        self.result: Any = None
        self.error: str | None = None
        self.created = time.time()
        self.finished: float | None = None
        self.cancel_event = threading.Event()
        self._cancel_hooks: list[Callable[[], None]] = []
        self._last_emit = 0.0
        self.done_event = threading.Event()

    # API utilisable par la fonction de travail
    def set_progress(self, p: float, message: str | None = None) -> None:
        self.progress = max(0.0, min(1.0, float(p)))
        if message is not None:
            self.message = message
        now = time.time()
        if now - self._last_emit > 0.15 or self.progress >= 1.0:
            self._last_emit = now
            bus.emit("job", self.to_dict())

    def on_cancel(self, hook: Callable[[], None]) -> None:
        self._cancel_hooks.append(hook)

    @property
    def cancelled(self) -> bool:
        return self.cancel_event.is_set()

    def cancel(self) -> None:
        self.cancel_event.set()
        for h in self._cancel_hooks:
            try:
                h()
            except Exception:
                pass

    def to_dict(self) -> dict:
        return {
            "id": self.id, "kind": self.kind, "label": self.label, "progress": round(self.progress, 4),
            "status": self.status, "message": self.message, "error": self.error,
            "result": self.result if isinstance(self.result, (str, int, float, dict, list, type(None))) else str(self.result),
            "created": self.created, "finished": self.finished,
        }


class JobManager:
    def __init__(self, workers: int = 4) -> None:
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="job")
        self.heavy = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render")
        self.jobs: dict[str, Job] = {}

    def submit(self, kind: str, label: str, fn: Callable[[Job], Any], heavy: bool = False,
               on_done: Callable[[Job], None] | None = None) -> Job:
        job = Job(kind, label)
        self.jobs[job.id] = job
        bus.emit("job", job.to_dict())

        def _run():
            job.status = "running"
            bus.emit("job", job.to_dict())
            try:
                job.result = fn(job)
                job.status = "cancelled" if job.cancelled else "done"
                job.progress = 1.0 if job.status == "done" else job.progress
            except Exception as e:  # noqa: BLE001
                job.status = "cancelled" if job.cancelled else "error"
                job.error = str(e)[-2000:]
                if job.status == "error":
                    traceback.print_exc()
                    bus.log(kind, f"Erreur « {label} » : {str(e)[-300:]}", "error")
            job.finished = time.time()
            bus.emit("job", job.to_dict())
            if on_done:
                try:
                    on_done(job)
                except Exception:
                    traceback.print_exc()
            job.done_event.set()

        (self.heavy if heavy else self.pool).submit(_run)
        self._prune()
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def cancel(self, job_id: str) -> bool:
        j = self.jobs.get(job_id)
        if j and j.status in ("queued", "running"):
            j.cancel()
            return True
        return False

    def list(self) -> list[dict]:
        return [j.to_dict() for j in sorted(self.jobs.values(), key=lambda j: -j.created)][:50]

    def _prune(self) -> None:
        if len(self.jobs) > 200:
            done = sorted((j for j in self.jobs.values() if j.finished), key=lambda j: j.finished or 0)
            for j in done[:100]:
                self.jobs.pop(j.id, None)


jobs = JobManager()
