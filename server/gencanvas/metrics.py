"""What happened each time a document was read or an answer's interface was generated.

Two logs in board.db, and the totals worked out from them. Nothing leaves the computer.
"""
from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

SCHEMA = """
CREATE TABLE IF NOT EXISTS parse_log(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, doc TEXT, name TEXT, status TEXT, reason TEXT,
  seconds REAL, bytes INTEGER, pages INTEGER, pages_with_text INTEGER, words INTEGER, chars INTEGER, unreadable INTEGER,
  passages INTEGER, tables INTEGER, rejected INTEGER, backfilled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS ui_log(id INTEGER PRIMARY KEY AUTOINCREMENT, created TEXT, answer_id INTEGER, question TEXT, status TEXT, step TEXT, reason TEXT,
  view TEXT, components TEXT, notes TEXT, seconds REAL, backfilled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS facts(key TEXT PRIMARY KEY, value TEXT);
"""
# What a healthy setup should reach. Starting values; change them here.
EXPECTED = {"parse_failure_rate": 5.0, "clean_text": 98.0, "pages_with_text": 95.0, "ui_success": 95.0, "ui_seconds": 10.0}

# Characters a PDF gives when its font does not say what the glyph means.
_UNREADABLE = re.compile(r"\(cid:\d+\)|[\ufffd\ue000-\uf8ff\x00-\x08\x0b\x0c\x0e-\x1f]")
_PAGE = re.compile(r"^<!-- page: (\d+) -->[ \t]*$", re.M)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def measure(md: str) -> dict:
    """How much text came out of a document, and how much of it is unreadable."""
    pages = len(set(_PAGE.findall(md)))
    text = _PAGE.sub("", md)
    return {"pages_with_text": pages, "words": len(text.split()), "chars": len(re.sub(r"\s", "", text)),
            "unreadable": len(_UNREADABLE.findall(text))}


def _share(part: float, whole: float) -> float | None:
    return round(100 * part / whole, 1) if whole else None


class Metrics:
    def __init__(self, db: sqlite3.Connection, lock):
        self.db, self.lock = db, lock
        with lock, db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO facts VALUES('logging_since', ?)", (now(),))

    def fact(self, key: str) -> str | None:
        with self.lock:
            row = self.db.execute("SELECT value FROM facts WHERE key=?", (key,)).fetchone()
        return row[0] if row else None

    def set_fact(self, key: str, value: str) -> None:
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO facts VALUES(?,?)", (key, value))

    def _insert(self, table: str, row: dict) -> int:
        row = {"created": now(), **row}
        with self.lock, self.db:
            return self.db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", tuple(row.values())).lastrowid

    def _rows(self, table: str) -> list[dict]:
        with self.lock:
            cur = self.db.execute(f"SELECT * FROM {table} ORDER BY created DESC, id DESC")
            return [dict(zip([c[0] for c in cur.description], r)) for r in cur.fetchall()]

    # --- reading documents
    def parsed(self, doc: str, status: str, **values) -> int:
        """status: read, failed, or refused (wrong type or too large, so never tried)."""
        return self._insert("parse_log", {"doc": doc, "name": Path(doc).name, "status": status, **values})

    def known_documents(self) -> set[str]:
        return {r["doc"] for r in self._rows("parse_log") if r["status"] == "read"}

    def latest(self) -> dict[str, dict]:
        """The newest successful reading of each document."""
        out: dict[str, dict] = {}
        for r in self._rows("parse_log"):
            if r["status"] == "read" and r["doc"] and r["doc"] not in out:
                out[r["doc"]] = {"added": r["created"], "bytes": r["bytes"], "pages": r["pages"], "pages_with_text": r["pages_with_text"], "words": r["words"],
                                 "clean": _share(r["chars"] - r["unreadable"], r["chars"])}
        return out

    def forget_document(self, doc: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE parse_log SET name=NULL, doc=NULL WHERE doc=?", (doc,))

    # --- generating interfaces
    def generated(self, question: str, status: str, **values) -> int:
        """status: checked (valid A2UI), drawn (the page confirmed it) or failed."""
        for k in ("components", "notes"):
            if k in values:
                values[k] = json.dumps(values[k])
        return self._insert("ui_log", {"question": question, "status": status, **values})

    def drawn(self, log_id: int, ok: bool, reason: str = "") -> None:
        with self.lock, self.db:
            if ok:  # a failure once seen stays on record
                self.db.execute("UPDATE ui_log SET status='drawn' WHERE id=? AND status='checked'", (log_id,))
            else:
                self.db.execute("UPDATE ui_log SET status='failed', step='Drawing on the page', reason=? WHERE id=?", (reason[:300], log_id))

    def forget_answer(self, answer_id: int) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE ui_log SET question=NULL, answer_id=NULL WHERE answer_id=?", (answer_id,))

    def backfill_answers(self) -> None:
        """Answers saved before logging began. They passed the A2UI check when they were saved."""
        with self.lock:
            rows = self.db.execute("SELECT id, question, messages, meta, created FROM answers").fetchall()
        for i, question, messages, meta, created in rows:
            m, body = json.loads(meta), json.loads(messages)
            if "log" in m or not body:
                continue
            m["log"] = self.generated(question, "checked", answer_id=i, view=m.get("view"), components=components(body), notes=m.get("notes", []),
                                      seconds=m.get("seconds"), created=created.replace(" ", "T") + "Z", backfilled=1)
            with self.lock, self.db:
                self.db.execute("UPDATE answers SET meta=? WHERE id=?", (json.dumps(m), i))

    # --- totals
    def report(self) -> dict:
        parse, ui = self._rows("parse_log"), self._rows("ui_log")
        for r in ui:
            r["components"], r["notes"] = json.loads(r["components"] or "[]"), json.loads(r["notes"] or "[]")
        for r in parse:
            r["clean"] = _share(r["chars"] - r["unreadable"], r["chars"]) if r["chars"] else None
        read = [r for r in parse if r["status"] == "read"]
        total = lambda k: sum(r[k] or 0 for r in read)
        tried = [r for r in parse if r["status"] != "refused"]
        good = [r for r in ui if r["status"] != "failed"]
        times = [r["seconds"] for r in ui if r["seconds"] is not None]
        paged = [r for r in read if r["pages"]]
        held = sum(any(n.startswith(("removed answer text", "showed the passage", "held back the answer")) for n in r["notes"]) for r in ui)
        with self.lock:
            since = self.db.execute("SELECT value FROM facts WHERE key='logging_since'").fetchone()[0]
        return {
            "since": since, "expected": EXPECTED,
            "parsing": {
                "tried": len(tried), "failed": len(tried) - len(read), "refused": len(parse) - len(tried),
                "failure_rate": _share(len(tried) - len(read), len(tried)),
                "bytes": total("bytes"), "pages": total("pages"), "words": total("words"), "passages": total("passages"),
                "clean": _share(total("chars") - total("unreadable"), total("chars")), "unreadable": total("unreadable"),
                "pages_with_text": _share(sum(r["pages_with_text"] for r in paged), sum(r["pages"] for r in paged)),
                "tables": total("tables"), "rejected": total("rejected"), "log": parse,
            },
            "ui": {
                "tried": len(ui), "failed": len(ui) - len(good), "success": _share(len(good), len(ui)),
                "drawn": sum(r["status"] == "drawn" for r in ui), "seconds": round(median(times), 1) if times else None,
                "held_back": held, "changed": sum(any(" changed to " in n for n in r["notes"]) for r in ui),
                "failed_at": Counter(r["step"] for r in ui if r["status"] == "failed").most_common(),
                "components": Counter(c for r in good for c in r["components"]).most_common(), "log": ui,
            },
        }


def components(messages: list[dict]) -> list[str]:
    """Component names in an answer, without the Column that only holds the others."""
    return [c["component"] for m in messages for c in m.get("createSurface", {}).get("components", []) if c["component"] != "Column"]
