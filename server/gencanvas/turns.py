"""One model in memory, so one job at a time. People go first, in the order they came; reading files fits in between."""
from __future__ import annotations

import contextlib
import threading
from collections import deque

IN_A_ROW = 5  # after this many people, a waiting file gets one short turn, so it always finishes


class Turns:
    def __init__(self):
        self._change = threading.Condition()
        self._held = False
        self._serving = None  # whoever holds the turn, unless it is background work
        self._line: deque = deque()  # people waiting
        self._asked: set = set()  # which of those, and of the one being served, are questions
        self._files = 0  # background jobs waiting
        self._row = 0  # people served while a background job waited

    def busy(self) -> bool:
        return self._held

    def _take(self, me, tell=lambda ahead: None):
        """Waits for a turn. `tell` hears how many questions are ahead, each time that changes."""
        with self._change:
            self._line.append(me)
            told = None
            try:
                while self._held or self._line[0] is not me or (self._files and self._row >= IN_A_ROW):
                    before = list(self._line)[:self._line.index(me)]
                    ahead = len(self._asked.intersection(before)) + (self._held and self._serving in self._asked)
                    if ahead != told:
                        tell(ahead)
                        told = ahead
                    self._change.wait()
            except BaseException:
                self._line.remove(me)
                self._asked.discard(me)
                self._change.notify_all()
                raise
            self._line.popleft()
            self._serving = me
            self._held, self._row = True, self._row + 1 if self._files else 0

    def __enter__(self):
        self._take(object())
        return self

    @contextlib.contextmanager
    def question(self, tell):
        """A turn for a question. Other people's questions count it when they are told how many are ahead."""
        me = object()
        self._asked.add(me)
        self._take(me, tell)
        try:
            yield
        finally:
            self.__exit__()

    def __exit__(self, *_):
        with self._change:
            self._asked.discard(self._serving)
            self._held, self._serving = False, None
            self._change.notify_all()

    @property
    @contextlib.contextmanager
    def background(self):
        """A turn for work nobody is watching the clock on. Keep each one short."""
        with self._change:
            self._files += 1
            self._change.wait_for(lambda: not self._held and (not self._line or self._row >= IN_A_ROW))
            self._files -= 1
            self._held, self._row = True, 0
        try:
            yield
        finally:
            self.__exit__()
