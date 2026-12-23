"""Extracts tables from PDFs into SQLite, so charts are filled from stored figures."""
from __future__ import annotations

import re
import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tables(id INTEGER PRIMARY KEY, doc TEXT, page INTEGER, title TEXT);
CREATE TABLE IF NOT EXISTS cells(table_id INTEGER, row INTEGER, col INTEGER, text TEXT, num REAL, unit TEXT,
  PRIMARY KEY(table_id, row, col));
CREATE TABLE IF NOT EXISTS answers(id INTEGER PRIMARY KEY, question TEXT, messages TEXT, meta TEXT,
  created TEXT DEFAULT CURRENT_TIMESTAMP);
"""
_NUM = re.compile(r"^(?P<cur>[$€£₹¥])?\s*(?P<n>\d[\d,]*(?:\.\d+)?)\s*(?P<s>[KkMm]|bn)?\s*(?P<after>[%$€£₹¥])?$")
_SIGN = re.compile(r"^([$€£₹¥]?)\s*([-−+])\s*")
_MISSING = re.compile(r"^([-–—]+|\.\.+|…|n\.?/?a\.?|not available|tbc|)$", re.I)
_PAGE_NUMBER = re.compile(r"^\W*(page)?\W*\d+(\s*(of|/)\s*\d+)?\W*$", re.I)
_SCALE = {"k": 1e3, "m": 1e6, "bn": 1e9}


def parse_number(text: str) -> tuple[float, str] | None:
    """'$42,000' -> (42000, '$'); '(1,200)' -> (-1200, ''); '12%' -> (12, '%'). None if not a number."""
    t = (text or "").strip()
    neg = t.startswith("(") and t.endswith(")")
    t = t[1:-1].strip() if neg else t
    if sign := _SIGN.match(t):  # the sign may stand before or after the currency
        neg, t = neg or sign[2] != "+", sign[1] + t[sign.end():]
    m = _NUM.match(t)
    if not m or (m["cur"] and m["after"]):
        return None
    n = float(m["n"].replace(",", "")) * _SCALE.get((m["s"] or "").lower(), 1)
    return (-n if neg else n), m["cur"] or m["after"] or ""


def figures(cells: list[tuple[str, float | None, str]]) -> bool:
    """Whether these cells hold figures. Some may be left out ("n/a", "-"), but no more than half, and none may be words."""
    known = sum(c[1] is not None for c in cells)
    return 0 < len(cells) <= 2 * known and all(c[1] is not None or _MISSING.match(c[0].strip()) for c in cells)


@dataclass
class Table:
    id: int
    doc: str
    page: int
    title: str
    header: list[str]
    rows: list[list[tuple[str, float | None, str]]]  # (text, number, unit)

    @property
    def labels(self) -> list[str]:
        return [r[0][0] for r in self.rows]

    def numeric_columns(self) -> list[int]:
        return [c for c in range(1, len(self.header)) if figures([r[c] for r in self.rows])]


class TableStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript(SCHEMA)

    def replace_document(self, doc: str, found: list[tuple[int, str, list[list[str]]]]) -> int:
        with self.lock, self.db:
            self._delete(doc)
            for page, title, grid in found:
                tid = self.db.execute("INSERT INTO tables(doc,page,title) VALUES(?,?,?)", (doc, page, title)).lastrowid
                for r, row in enumerate(grid):
                    for c, text in enumerate(row):
                        n = parse_number(text) if r and c else None
                        self.db.execute("INSERT INTO cells VALUES(?,?,?,?,?,?)", (tid, r, c, text, *(n or (None, ""))))
        return len(found)

    def remove_document(self, doc: str) -> None:
        with self.lock, self.db:
            self._delete(doc)

    def _delete(self, doc: str) -> None:
        self.db.execute("DELETE FROM cells WHERE table_id IN (SELECT id FROM tables WHERE doc=?)", (doc,))
        self.db.execute("DELETE FROM tables WHERE doc=?", (doc,))

    def all(self) -> list[Table]:
        with self.lock:
            heads = self.db.execute("SELECT id,doc,page,title FROM tables ORDER BY id").fetchall()
            cells = self.db.execute("SELECT table_id,row,text,num,unit FROM cells ORDER BY table_id,row,col").fetchall()
        grids: dict[int, dict[int, list]] = {}
        for tid, r, text, num, unit in cells:
            grids.setdefault(tid, {}).setdefault(r, []).append((text, num, unit))
        return [Table(i, d, p, t, [c[0] for c in grids[i][0]], [grids[i][r] for r in sorted(grids[i]) if r])
                for i, d, p, t in heads]


def extract(pdf: Path) -> list[tuple[int, str, list[list[str]]]]:
    return scan(pdf)[0]


def scan(pdf: Path, progress=lambda part: None) -> tuple[list[tuple[int, str, list[list[str]]]], int, int]:
    """Every ruled table as (page, title, grid), how many grids were rejected, and the page count.

    The title is the line of text just above the table. A table that runs over the page is joined back into one.
    """
    import pdfplumber

    found: list[_Piece] = []
    with pdfplumber.open(pdf) as doc:
        pages = len(doc.pages)
        last: tuple[int, list[_Piece], list[dict]] = (0, [], [])
        for page in doc.pages:
            progress(page.page_number / pages)
            pieces = []
            for t in page.find_tables():
                grid = [[re.sub(r"\s+", " ", c or "").strip() for c in row] for row in t.extract()]
                if grid := [r for r in grid if any(r)]:
                    pieces.append(_Piece(page.page_number, t.bbox[1], t.bbox[3], sorted({round(c[0]) for c in t.cells} | {round(t.bbox[2])}), grid))
            pieces.sort(key=lambda p: p.top)
            lines = page.extract_text_lines() if pieces else []
            for p in pieces:
                above = [ln for ln in lines if ln["bottom"] <= p.top + 1 and p.top - ln["bottom"] < 40]
                p.title = above[-1]["text"].strip() if above else f"Table on page {p.page}"
            number, before, old_lines = last
            joined = pieces and before and number == page.page_number - 1 and _continues(before[-1], old_lines, pieces[0], lines)
            if joined:
                whole, more = before[-1], pieces[0]
                whole.grid += more.grid[1:] if more.grid[0] == whole.grid[0] else more.grid
                whole.bottom = more.bottom
            else:
                found += pieces[:1]
            found += pieces[1:]
            # the joined table may run on over the next page as well
            last = (page.page_number, [before[-1], *pieces[1:]] if joined else pieces, lines)
    kept = [p for p in found if _is_table(p.grid)]
    return [(p.page, p.title, p.grid) for p in kept], len(found) - len(kept), pages


@dataclass
class _Piece:
    """The part of a table that is on one page."""
    page: int
    top: float
    bottom: float
    edges: list[int]  # where its columns start, and where the last one ends
    grid: list[list[str]]
    title: str = ""


def _is_table(grid: list[list[str]]) -> bool:
    # Page borders and underlines look like a grid, but their rows hold one run of prose, not several cells.
    return len(grid) >= 2 and len(grid[0]) >= 2 and sum(sum(map(bool, r)) >= 2 for r in grid) >= 0.6 * len(grid)


def _continues(a: _Piece, a_lines: list[dict], b: _Piece, b_lines: list[dict]) -> bool:
    """Whether `b`, first on its page, is the rest of `a`, last on the page before."""
    if len(a.grid[0]) < 2 or len(a.edges) != len(b.edges) or any(abs(x - y) > 3 for x, y in zip(a.edges, b.edges)):
        return False
    # Only running headers, footers and page numbers may stand between the two parts.
    shape = lambda ln: (re.sub(r"\d+", "0", ln["text"]).strip(), round(ln["top"] / 4))
    running = {shape(ln) for ln in a_lines} & {shape(ln) for ln in b_lines}
    between = [ln for ln in a_lines if ln["top"] >= a.bottom - 1] + [ln for ln in b_lines if ln["bottom"] <= b.top + 1]
    if any(shape(ln) not in running and not _PAGE_NUMBER.match(ln["text"]) for ln in between):
        return False
    head, first = a.grid[0], b.grid[0]
    if first == head:
        return True
    if first[0] and first[0] == head[0]:  # a new table of the same kind, with its own headings
        return False
    # Words standing where the first part has figures are headings of a new table.
    cells = lambda c: [(r[c], *(parse_number(r[c]) or (None, ""))) for r in a.grid[1:]]
    return not any(figures(cells(c)) and parse_number(first[c]) is None and not _MISSING.match(first[c]) for c in range(1, min(len(head), len(first))))
