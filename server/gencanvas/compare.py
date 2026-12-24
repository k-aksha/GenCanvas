"""Two things from two documents, side by side. Each side is searched for on its own, so neither borrows the other's facts."""
from __future__ import annotations

import re
from pathlib import Path

from . import ask as asking

_TOPIC = r"(?:\s+(?:on|in terms of|regarding)\s+(?P<topic>.+?))?"
_FORMS = [re.compile(p + _TOPIC + r"\s*[?.!]*\s*$", re.I) for p in (
    r"^\s*(?:please\s+)?compare\s+(?P<a>.+?)\s+(?:and|with|to|against|vs\.?|versus)\s+(?P<b>.+?)",
    r"^\s*(?:what(?:'s| is| are)\s+)?(?:the\s+)?differences?\s+between\s+(?P<a>.+?)\s+and\s+(?P<b>.+?)",
    r"^\s*(?P<a>.+?)\s+(?:vs\.?|versus)\s+(?P<b>.+?)",
)]
_SMALL = {"the", "a", "an", "our", "my", "of"}
ROWS = 6


def sides(question: str) -> tuple[str, str, str] | None:
    """(first, second, what about them) when the question sets two things against each other."""
    for form in _FORMS:
        if m := form.match(question):
            return m["a"].strip(), m["b"].strip(), (m["topic"] or "").strip()
    return None


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower())) - _SMALL


def _side(subject: str, topic: str, search) -> list:
    """The passages for one side, all from one document: the one its name points at, else the best match."""
    hits = search(f"{subject} {topic}".strip())
    named = [h for h in hits if _words(subject) <= _words(Path(h.path).stem)]
    top = (named or hits)[0].path if hits else None
    return [h for h in hits if h.path == top][:4]


def evidence(question: str, search, tables: list) -> tuple[tuple, list, list] | None:
    """The two sides and their passages, or None when this is better answered the ordinary way."""
    if not (found := sides(question)):
        return None
    a, b, topic = found
    first, second = _side(a, topic, search), _side(b, topic, search)
    if not first or not second or first[0].path == second[0].path:
        return None
    # A ruled table that the question is about draws a better comparison than sentences do.
    if asking.rank_tables(question, tables, first + second):
        return None
    return found, first, second


def checked(rows: list[dict], first_text: str, second_text: str) -> list[list[str]]:
    """A cell is kept only if its figures are in its own side's passages; a row empty on both sides goes."""
    out = []
    for row in rows[:ROWS]:
        cells = []
        for key, source in (("first", first_text), ("second", second_text)):
            value = " ".join(str(row.get(key, "")).split())
            cells.append("Not found" if not value or value.lower() == "not found" or asking.unsupported_figures(value, source) else value)
        if cells != ["Not found", "Not found"]:
            out.append([" ".join(str(row.get("aspect", "")).split()), *cells])
    return out


def unnamed(rows: list[list[str]], names: tuple[str, str]) -> list[list[str]]:
    """A row is about both sides, so the word that tells one side from the other comes out of its name."""
    only = _words(names[0]) ^ _words(names[1])
    for row in rows:
        kept = [w for w in row[0].split() if not _words(w) or not _words(w) <= only]
        if kept and len(kept) < len(row[0].split()):
            row[0] = " ".join(kept)
            row[0] = row[0][0].upper() + row[0][1:]
    return rows


def compose(surface: str, names: tuple[str, str], rows: list[list[str]], first: list, second: list) -> tuple[list[dict], dict]:
    pages = lambda hits: ", ".join(str(p) for p in sorted({h.page or 1 for h in hits}))
    comps = [
        {"id": "heading", "component": "Heading", "text": f"{names[0]} and {names[1]}", "level": "h2"},
        {"id": "table", "component": "Table", "columns": ["", *names], "rows": {"@path": "/rows"}, "status": {"@path": "/status"}},
        {"id": "source", "component": "Text", "variant": "caption",
         "text": f"Source: {Path(first[0].path).name}, page {pages(first)}; {Path(second[0].path).name}, page {pages(second)}. Each column was read only from its own document."},
    ]
    passages = [p for i, hits in ((1, first), (2, second)) for p in asking.support(" ".join(r[i] for r in rows), hits, limit=2)]
    return asking._message(surface, comps, {"rows": rows, "status": "ready"}), {
        "view": "Table", "asked_view": "Table", "table": None, "notes": [], "source": None, "passages": passages}
