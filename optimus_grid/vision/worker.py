"""Bounded handoff. No detector call or wait for capacity on the image thread."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from threading import Condition, Thread
from time import perf_counter, sleep
from typing import Callable

from .grid import Snapshot


@dataclass(frozen=True)
class Job:
    snapshot: Snapshot
    reason: str
    received: float


@dataclass(frozen=True)
class Result:
    job: Job
    started: float
    finished: float
    detections: tuple
    error: str | None


class Recognizer:
    """Preserve distinct onsets in FIFO order and coalesce ordinary work."""

    def __init__(self, detect: Callable, delay_ms: int = 0, capacity: int = 2):
        if not 0 <= delay_ms <= 2000 or capacity < 1:
            raise ValueError("invalid worker parameters")
        self.detect = detect
        self.delay_ms = delay_ms
        self.capacity = capacity
        self._wake = Condition()
        self._protected = deque()
        self._latest = None
        self._results = deque(maxlen=8)
        self._busy = False
        self._closing = False
        self._thread = Thread(target=self._run, name="grid-inference", daemon=True)
        self._stats = dict(requested=0, completed=0, failed=0, coalesced=0, overflow=0,
                           overwritten_results=0, peak_pending=0)
        self._thread.start()

    def submit(self, job: Job):
        with self._wake:
            if self._closing:
                raise RuntimeError("recognizer is closing")
            self._stats["requested"] += 1
            if job.reason in ("onset", "bootstrap", "surprise"):
                if len(self._protected) == self.capacity:
                    self._stats["overflow"] += 1
                    return False
                self._protected.append(job)
            if self._latest is not None:
                self._stats["coalesced"] += 1
            self._latest = job if job.reason not in ("onset", "bootstrap", "surprise") else None
            self._stats["peak_pending"] = max(self._stats["peak_pending"], self._pending())
            self._wake.notify()
            return True

    def _pending(self):
        return len(self._protected) + int(self._latest is not None)

    def poll(self):
        with self._wake:
            results = list(self._results)
            self._results.clear()
            return results, dict(self._stats, pending=self._pending(), busy=self._busy)

    def _run(self):
        while True:
            with self._wake:
                self._wake.wait_for(lambda: self._pending() or self._closing)
                if not self._pending():
                    return
                if self._protected:
                    job = self._protected.popleft()
                else:
                    job, self._latest = self._latest, None
                self._busy = True
            started = perf_counter()
            try:
                if self.delay_ms:
                    sleep(self.delay_ms / 1000)
                detections = tuple(self.detect(job.snapshot))
                error = None
            except Exception as exc:
                detections, error = (), type(exc).__name__
            result = Result(job, started, perf_counter(), detections, error)
            with self._wake:
                self._stats["failed" if error else "completed"] += 1
                if len(self._results) == self._results.maxlen:
                    self._stats["overwritten_results"] += 1
                self._results.append(result)
                self._busy = False

    def close(self, drain=True, timeout=10):
        with self._wake:
            self._closing = True
            if not drain:
                self._protected.clear()
                self._latest = None
            self._wake.notify_all()
        self._thread.join(timeout=timeout)
        if self._thread.is_alive():
            raise RuntimeError("recognizer shutdown timed out")
