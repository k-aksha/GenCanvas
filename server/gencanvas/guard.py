"""Lets several threads use RagPipeline's one database connection: one statement at a time, with its rows read before the next."""
from __future__ import annotations

import threading


class Rows:
    def __init__(self, cursor):
        self.lastrowid, self.rowcount, self.description = cursor.lastrowid, cursor.rowcount, cursor.description
        self._rows = iter(cursor.fetchall() if cursor.description else [])

    def fetchone(self):
        return next(self._rows, None)

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return self._rows


class Guarded:
    def __init__(self, db):
        self._db, self._lock = db, threading.RLock()

    def execute(self, *a):
        with self._lock:
            return Rows(self._db.execute(*a))

    def executemany(self, *a):
        with self._lock:
            return Rows(self._db.executemany(*a))

    def __enter__(self):
        self._lock.acquire()
        self._db.__enter__()
        return self

    def __exit__(self, *e):
        try:
            return self._db.__exit__(*e)
        finally:
            self._lock.release()

    def __getattr__(self, name):  # commit, close, executescript...
        found = getattr(self._db, name)
        if not callable(found):
            return found

        def call(*a, **k):
            with self._lock:
                return found(*a, **k)
        return call


def guard(store):
    if not isinstance(store.db, Guarded):
        store.db = Guarded(store.db)
    return store
