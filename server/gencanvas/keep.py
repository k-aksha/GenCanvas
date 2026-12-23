"""Second chances: removed documents wait 30 days before they are gone, and everything is copied once a day.

A backup has the same layout as the data folder. To go back to one, stop the app and run:
    uv run python -m gencanvas.keep 2026-12-23
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
import sqlite3
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

log = logging.getLogger(__name__)
DAYS = 30  # how long a removed document can be put back
COPIES = 7  # daily backups kept
DAY = 86_400
DATABASES = ("board.db", "rag_pipeline/collections/documents.db")
FOLDERS = ("uploads", "rag_pipeline/staging")


class Removed:
    """Documents taken out, each in a folder of its own with the time it was removed."""

    def __init__(self, data: Path, clock=time.time):
        self.home, self.clock = data / "removed", clock

    def put(self, file: Path) -> None:
        place = self.home / secrets.token_hex(8)
        place.mkdir(parents=True)
        (place / "info.json").write_text(json.dumps({"name": file.name, "removed": self.clock()}))
        os.replace(file, place / "file")

    def list(self) -> list[dict]:
        out = []
        for info in self.home.glob("*/info.json"):
            d = json.loads(info.read_text())
            left = DAYS - int((self.clock() - d["removed"]) // DAY)
            if left > 0 and (info.parent / "file").exists():
                out.append({"id": info.parent.name, "name": d["name"], "days_left": left, "removed": d["removed"]})
        return sorted(out, key=lambda d: -d["removed"])

    def find(self, removed_id: str) -> tuple[Path, str] | None:
        """The kept file and its name. Looked up in the list, so an id can never point outside the folder."""
        return next(((self.home / d["id"] / "file", d["name"]) for d in self.list() if d["id"] == removed_id), None)

    def erase(self, removed_id: str) -> bool:
        if not self.find(removed_id):
            return False
        shutil.rmtree(self.home / removed_id)
        return True

    def expire(self) -> None:
        waiting = {d["id"] for d in self.list()}
        for place in self.home.glob("*"):
            if place.is_dir() and place.name not in waiting:
                shutil.rmtree(place, ignore_errors=True)


def _copy(src: str, dst: str) -> None:
    """Originals are never changed in place, so a second name for the same file is as good as a copy and takes no space."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


class Backups:
    def __init__(self, data: Path, clock=time.time):
        self.data, self.home, self.clock, self.lock = data, data / "backups", clock, threading.Lock()

    def list(self) -> list[str]:
        return sorted(p.name for p in self.home.glob("????-??-??") if p.is_dir())

    def _empty(self) -> bool:
        """With nothing left there is nothing to copy, and the last good copy must not be pushed out."""
        if not all((self.data / name).exists() for name in DATABASES):
            return True
        with closing(sqlite3.connect(self.data / DATABASES[0])) as a, closing(sqlite3.connect(self.data / DATABASES[1])) as b:
            return not a.execute("SELECT 1 FROM answers LIMIT 1").fetchone() and not b.execute("SELECT 1 FROM docs LIMIT 1").fetchone()

    def daily(self) -> bool:
        """Makes today's backup if there is none yet. Returns whether it made one."""
        with self.lock:
            self._tidy()
            place = self.home / time.strftime("%Y-%m-%d", time.localtime(self.clock()))
            if place.exists() or self._empty():
                return False
            new = self.home / "unfinished"
            shutil.rmtree(new, ignore_errors=True)
            for name in DATABASES:
                (new / name).parent.mkdir(parents=True, exist_ok=True)
                src, dst = sqlite3.connect(self.data / name), sqlite3.connect(new / name)
                try:
                    src.backup(dst)
                finally:
                    src.close(), dst.close()
            for name in FOLDERS:
                if (self.data / name).exists():
                    shutil.copytree(self.data / name, new / name, copy_function=_copy if name == "uploads" else shutil.copy2)
            new.rename(place)  # a backup is there whole or not at all
            for old in self.list()[:-COPIES]:
                shutil.rmtree(self.home / old)
            return True

    def forget(self) -> None:
        """Someone asked for something to be gone for good, so it may not live on in a backup."""
        with self.lock:
            (self.data / "tidy").touch()  # a file, so it is still done after a restart
            shutil.rmtree(self.home, ignore_errors=True)

    def _tidy(self) -> None:
        """A database keeps deleted text in its unused parts. This writes both out afresh, without it."""
        if not (self.data / "tidy").exists():
            return
        for name in DATABASES:
            if (self.data / name).exists():
                with closing(sqlite3.connect(self.data / name)) as db:
                    if db.execute("SELECT 1 FROM sqlite_master WHERE name='chunks_fts'").fetchone():
                        db.execute("INSERT INTO chunks_fts(chunks_fts) VALUES('optimize')")  # the word index has leftovers of its own
                        db.commit()
                    db.execute("VACUUM")
                    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        (self.data / "tidy").unlink()


def restore(data: Path, day: str) -> Path:
    """Puts a backup back. What was there is moved aside, not deleted; returns where."""
    backups = Backups(data)
    if day not in backups.list():
        raise ValueError(f"There is no backup for {day}. There is one for: {', '.join(backups.list()) or 'no day yet'}.")
    aside = data / f"before-restore-{time.strftime('%Y%m%d-%H%M%S')}"
    aside.mkdir()
    for name in ("board.db", "board.db-wal", "board.db-shm", "rag_pipeline", "uploads"):
        if (data / name).exists():
            (data / name).rename(aside / name)
    shutil.copytree(backups.home / day, data, dirs_exist_ok=True)
    (data / "uploads").mkdir(exist_ok=True)
    return aside


def main() -> None:
    import socket

    data = Path(os.environ.get("GENCANVAS_DATA", Path(__file__).resolve().parents[2] / "data"))
    if len(sys.argv) != 2:
        sys.exit(f"Name a day. Backups: {', '.join(Backups(data).list()) or 'none yet'}")
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", int(os.environ.get("GENCANVAS_PORT", "8790")))) == 0:
            sys.exit("GenCanvas is running. Stop it first, then run this again.")
    try:
        print(f"Done. What was there before is in {restore(data, sys.argv[1])}")
    except ValueError as e:
        sys.exit(str(e))


if __name__ == "__main__":
    main()
