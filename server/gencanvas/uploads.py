"""Files waiting to be read, one after another, each with how far it has got."""
from __future__ import annotations

import contextlib
import itertools
import logging
import threading
import time
from collections import deque
from pathlib import Path

log = logging.getLogger(__name__)
# Where each stage starts and ends, from timing real books: finding tables took about a third, indexing most of the rest.
STAGES = {"tables": (0, 35, "Looking for tables"), "text": (35, 40, "Reading the text"), "index": (40, 99, "Making it searchable")}


class Uploads:
    def __init__(self, read):
        """`read(path, progress)` does the work and raises with a message for the user when it cannot."""
        self.read, self.jobs, self.waiting = read, {}, deque()
        self.ids, self.lock = itertools.count(1), threading.Lock()
        self.wake = threading.Event()
        self.worker: threading.Thread | None = None

    def add(self, path: Path) -> dict:
        with self.lock:
            job = {"id": next(self.ids), "name": path.name, "state": "waiting", "percent": 0, "stage": "Waiting", "error": None}
            self.jobs[job["id"]] = job
            self.waiting.append((job, path))
            if self.worker is None:
                self.worker = threading.Thread(target=self._run, daemon=True)
                self.worker.start()
        self.wake.set()
        return dict(job)

    def refused(self, name: str, reason: str) -> dict:
        with self.lock:
            job = {"id": next(self.ids), "name": name, "state": "failed", "percent": 0, "stage": "", "error": reason}
            self.jobs[job["id"]] = job
            return dict(job)

    def list(self) -> list[dict]:
        with self.lock:
            return [dict(j) for j in self.jobs.values()]

    def dismiss(self, job_id: int) -> bool:
        """Clears a finished or failed file from the list, or takes a waiting one out of the queue."""
        with self.lock:
            job = self.jobs.get(job_id)
            if not job or job["state"] == "reading":
                return False
            for item in [w for w in self.waiting if w[0] is job]:
                self.waiting.remove(item)
                item[1].unlink(missing_ok=True)
            del self.jobs[job_id]
            return True

    def _run(self):
        while True:
            self.wake.wait()
            with self.lock:
                if not self.waiting:
                    self.wake.clear()
                    continue
                job, path = self.waiting.popleft()
                job |= {"state": "reading", "stage": "Starting"}

            def progress(stage: str, part: float):
                start, end, label = STAGES[stage]
                if path.suffix.lower() != ".pdf":  # no tables to look for, so the scale starts at the text
                    start, end = {"text": (0, 5), "index": (5, 99)}[stage]
                job.update(stage=label, percent=max(job["percent"], round(start + (end - start) * min(part, 1))))

            try:
                self.read(path, progress)
                with self.lock:
                    self.jobs.pop(job["id"], None)  # it is now in the list of documents
            except Exception as e:
                log.info("could not read %s: %s", path.name, e)
                job.update(state="failed", stage="", error=str(getattr(e, "detail", None) or e)[:300])
            time.sleep(0.05)


class Prepared:
    """The embedder, with the vectors of a file made beforehand. Storing the file then takes no model time."""

    def __init__(self, inner):
        self.inner, self.name = inner, inner.name
        self.on = threading.local()

    @contextlib.contextmanager
    def using(self, vectors: dict):
        self.on.vectors = vectors
        try:
            yield
        finally:
            self.on.vectors = None

    def embed(self, texts):
        import numpy as np

        ready = getattr(self.on, "vectors", None)
        if ready and all(t in ready for t in texts):
            return np.stack([ready[t] for t in texts])
        return self.inner.embed(texts)
