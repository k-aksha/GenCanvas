"""Question -> found passages and tables -> the model's plan -> checked A2UI messages.

The model decides what to show. It never supplies the chart's numbers: those come from TableStore.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import replace
from pathlib import Path

from a2ui.core import Catalog
from a2ui.utils.renderer_state import validate_payload

from .count import plain
from .models import Model, fill_form
from .tables import Table, figures

CATALOG_PATH = Path(__file__).resolve().parents[2] / "catalog" / "catalog.json"
CATALOG = Catalog.from_json(json.loads(CATALOG_PATH.read_text()))
CATALOG_ID = json.loads(CATALOG_PATH.read_text())["catalogId"]
CHARTS = ["LineChart", "BarChart", "PieChart", "ComboChart", "ScatterChart", "FunnelChart", "Heatmap", "RadarChart", "Gauge"]
_WORD = re.compile(r"[a-z0-9]+")
_FIGURE = re.compile(r"\d[\d,]*(?:\.\d+)?")
_TARGET = re.compile(r"^(targets?|goals?|budget(ed)?|limit|quota|planned)\b", re.I)
_ASKS_TARGET = re.compile(r"\bwhat('s| is| was| are| were) (the|our) (\w+ ){0,3}(targets?|goals?|budget|limit|quota)\b", re.I)
_SCORES = re.compile(r"\b(scores?|scored|ratings?|rated)\b", re.I)
_SCALE = re.compile(r"\b(?:out of|0 to|1 to|0-|1-)\s?(5|10|20|100)\b", re.I)
_NAMED = {"Heatmap": re.compile(r"\bheat\s?-?map", re.I), "RadarChart": re.compile(r"\b(radar|spider)\b", re.I)}
_TOTAL = re.compile(r"^(grand |sub)?total\b", re.I)

# The model names the kind of question in plain words; code turns that into a view.
# Asked for a component name directly, the model chose Text for nearly everything.
KINDS = {
    "change over time": "LineChart",
    "compare categories": "BarChart",
    "shares of a whole": "PieChart",
    "amount and percentage together": "ComboChart",
    "relationship between two numbers": "ScatterChart",
    "drop-off through stages": "FunnelChart",
    "one single figure": "Metric",
    "list of records": "Table",
    "rule, term or explanation": "Text",
}

RULES = """You plan how to answer a question about company documents. Use only the passages and tables given.

Fill the fields in order:
table: the id of the table that holds the figures or records asked about, or 0 if only a passage answers it.
kind: what the question asks for.
- change over time: figures by month, quarter or year
- compare categories: figures for regions, departments, products or customers side by side
- shares of a whole: how a total splits up. The app works out the percentages from the amounts
- amount and percentage together: for example revenue and margin over the same labels
- relationship between two numbers: whether one moves with the other
- drop-off through stages: ordered steps where the number falls
- one single figure: the question wants exactly one number
- list of records: which items, invoices, orders or people
- rule, term or explanation: policies, contracts, reasons
series: the names to plot, copied exactly from that table's columns or row names.
row: for one single figure only, the row name to read. Otherwise empty.
title: a short title.
answer: the main point in plain sentences. One or two for figures; up to five for explanations or comparisons, covering each document asked about. Do not list every figure. Copy figures exactly as written in the sources. Give opinions and claims as the author's ("the author argues"), not as facts. Authors often report a view in order to reject it ("some argue... our response is..."): never give that view as the author's own.
found: true if the sources cover the question, even partly. false only if they say nothing about it."""


_SENTENCE = re.compile(r"[a-z,]{3,}[^.?!]{20,}[.?!]")
_EVERY = re.compile(r"\b(each|every|all|both|compare|across|between|two|three|four|five)\b.*\b(documents?|docs?|books?|files?|pdfs?|reports?|contracts?|policies)\b", re.I)


_OVERVIEW = re.compile(r"\b(is|are)\b.*\babout\s*\??$|\b(summar\w+|overview|main (argument|point|idea|topic|theme)s?)\b", re.I)


def opening(store, doc_id: int, words: int = 350) -> list:
    """Where a document says what it is about: the first real prose, past the cover, contents and dedications."""
    from .rag_pipeline.search import Hit

    doc = store.get_document(doc_id)
    prose = [c for c in doc["chunks"] if len(_SENTENCE.findall(c["text"])) >= 4 and c["text"].count("....") < 2]
    out, size = [], 0
    for c in prose[:3]:
        if size >= words:
            break
        out.append(Hit(c["id"], 0.0, doc["path"], doc["title"], c["heading"], c["page"], c["text"], ["opening"]))
        size += c["words"]
    return out


def wants_overview(question: str) -> bool:
    return bool(_OVERVIEW.search(question))


def wants_each(question: str) -> bool:
    return bool(_EVERY.search(question))


def compose_each(surface: str, parts: list[tuple[str, dict, list]], left_out: int) -> tuple[list[dict], dict]:
    """One section per document. Read together, the small model mixes documents up."""
    comps: list[dict] = [{"id": "heading", "component": "Heading", "text": "Your documents, one by one", "level": "h2"}]
    notes, passages = [], []
    for i, (name, p, hits) in enumerate(parts, 1):
        text = p["answer"].strip()
        if not text or unsupported_figures(text, "\n".join(h.text for h in hits)):
            notes.append(f"showed the passage for {name}: the summary could not be checked")
            text = _excerpt(hits[0].text) if hits else "No readable text."
        else:
            passages += support(text, hits, limit=1)
        comps += [{"id": f"name{i}", "component": "Heading", "text": name, "level": "h3"}, {"id": f"text{i}", "component": "Text", "text": text}]
    extra = f" {left_out} more not shown." if left_out else ""
    comps.append({"id": "source", "component": "Text", "variant": "caption", "text": f"Based on the opening and closest passages of each document, not every page.{extra}"})
    return _message(surface, comps, {}), {"view": "Text", "asked_view": "Text", "table": None, "notes": notes, "source": None, "passages": passages}


def pick_passages(question: str, ranked: list, k: int = 6, per_document: int = 2) -> list:
    """The best passages; for questions about every document, the best few from each one."""
    if not _EVERY.search(question):
        return ranked[:k]
    seen: dict[str, int] = {}
    out = []
    for h in ranked:
        seen[h.path] = seen.get(h.path, 0) + 1
        if seen[h.path] <= per_document:
            out.append(h)
    return out[:10]


def _words(s: str) -> set[str]:
    return set(_WORD.findall(s.lower()))


def rank_tables(question: str, tables: list[Table], hits: list, limit: int = 4) -> list[Table]:
    q = _words(question)
    pages = {(h.path, h.page) for h in hits}

    def score(t: Table) -> float:
        return 2 * len(q & _words(t.title)) + len(q & _words(" ".join(t.header + t.labels))) + ((t.doc, t.page) in pages)

    ranked = sorted(tables, key=lambda t: -score(t))
    return [t for t in ranked[:limit] if score(t) > 0]


def _describe(t: Table) -> str:
    rows = "\n".join(" | ".join(c[0] for c in r) for r in t.rows[:14])
    return f"Table {t.id}: {t.title}\n{' | '.join(t.header)}\n{rows}"


def sources_text(hits: list, tables: list[Table]) -> str:
    return "\n\n".join([f"Passage from {Path(h.path).name}, page {h.page or 1}:\n{h.text}" for h in hits] + [_describe(t) for t in tables])


def _reads_out(answer: str) -> bool:
    """Whether a sentence only recites the figures a chart already shows."""
    return len(_FIGURE.findall(answer)) > 5


def _recited(text: str) -> dict | None:
    """The plan, once its sentence has begun to read out the chart. That sentence is never shown, and writing it takes most of the time."""
    if '"answer"' not in text:
        return None
    try:
        p = json.loads(text + '", "found": true}')  # valid only while the model is still inside the sentence
    except json.JSONDecodeError:
        return None
    return {**p, "recited": True} if p.get("table") and KINDS.get(p.get("kind")) in CHARTS and _reads_out(p["answer"]) else None


def plan(model: Model, question: str, hits: list, tables: list[Table]) -> dict:
    names = sorted({n for t in tables for n in [*t.header[1:], *t.labels]})
    schema = {
        "type": "object",
        "properties": {
            "table": {"enum": [0, *[t.id for t in tables]]},
            "kind": {"enum": list(KINDS)},
            "series": {"type": "array", "maxItems": 6, "items": {"enum": names or [""]}},
            "row": {"enum": ["", *names]},
            "title": {"type": "string"},
            "answer": {"type": "string"},
            "found": {"type": "boolean"},
        },
        "required": ["table", "kind", "series", "row", "title", "answer", "found"],
    }
    sources = sources_text(hits, tables)
    p = fill_form(model, RULES, f"{sources}\n\nQuestion: {question}", schema, 700, enough=_recited)
    p["view"] = KINDS[p["kind"]]
    return p


_TRIAL = Table(1, "trial.pdf", 1, "Monthly sales 2025", ["Month", "Sales"], [[(m, None, ""), (f"${n},000", n * 1000.0, "$")] for m, n in (("Jan", 40), ("Feb", 44), ("Mar", 47), ("Apr", 52), ("May", 58))])


def can_answer(model: Model) -> bool:
    """A small exam on this app's own form: a chart question, then one the table cannot answer."""
    try:
        chart_plan = plan(model, "How did sales change month by month in 2025?", [], [_TRIAL])
        missing = plan(model, "Who is the chief executive?", [], [_TRIAL])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    return chart_plan["view"] == "LineChart" and chart_plan["table"] == 1 and not missing["found"]


def select(t: Table, wanted: list[str]) -> tuple[list[str], list[dict]]:
    """Labels and series from stored cells. Handles series held in columns or in rows."""
    numeric = t.numeric_columns()
    rows = [r for r in t.rows if not _TOTAL.match(r[0][0])] or t.rows
    by_row = [r for r in t.rows if r[0][0] in wanted]
    if by_row and not any(w in t.header for w in wanted):
        cols = [c for c in range(1, len(t.header)) if figures([r[c] for r in by_row]) and not _TOTAL.match(t.header[c])]
        # One figure per row means the rows are the categories, not the series.
        if len(cols) > 1:
            return [t.header[c] for c in cols], [_series(r[0][0], [r[c] for c in cols]) for r in by_row]
        rows = by_row if len(by_row) > 1 else rows
    cols = [c for c in numeric if t.header[c] in wanted] or [c for c in numeric if not _TOTAL.match(t.header[c])]
    rows = [r for r in rows if any(r[c][0].strip() for c in cols)]  # a row that only names a group is blank here
    return [r[0][0] for r in rows], [_series(t.header[c], [r[c] for r in rows]) for c in cols]


def suited(view: str, question: str, t: Table, wanted: list[str]) -> tuple[str, list[str], list[dict]]:
    """The three views the model is not offered. The table's shape decides, or the question names one."""
    labels, series = select(t, wanted)
    named = next((v for v, word in _NAMED.items() if word.search(question)), None)
    if any(v is None for s in series for v in s["values"]):  # only bars and lines can show a gap
        return view, labels, series
    if view not in ("BarChart", "LineChart") and not named:
        return view, labels, series
    # The model can list six names at most, so a wider table is read whole.
    every = select(t, []) if len(wanted) >= 6 or named else (labels, series)
    same = lambda s: len({x["unit"] for x in s}) == 1
    if named != "RadarChart" and same(every[1]) and not any(v is None for s in every[1] for v in s["values"]):
        rows, cols = len(every[0]), len(every[1])
        if (named and rows > 1 and cols > 1) or (view == "BarChart" and rows >= 4 and cols >= 4) or (rows > 1 and cols > 6):
            return "Heatmap", *every
    text = f"{question} {t.title} {' '.join(t.header)}"
    if named == "Heatmap" or not (named or (view == "BarChart" and _SCORES.search(text))):
        return view, labels, series
    if len(labels) in (2, 3) and 4 <= len(series) <= 8:  # the things compared are in the rows, their scores in the columns
        labels, series = [s["name"] for s in series], [{"name": n, "values": [s["values"][i] for s in series], "unit": series[0]["unit"] if same(series) else "mixed"} for i, n in enumerate(labels)]
    values = [v for s in series for v in s["values"]]
    if 4 <= len(labels) <= 8 and 1 <= len(series) <= 3 and same(series) and 0 <= min(values) and max(values) <= 100:
        return "RadarChart", labels, series
    return view, labels, series


def _top(t: Table, values: list[float]) -> int:
    """The top of a score's scale: the one the table states, else the smallest usual one that fits."""
    stated = _SCALE.search(f"{t.title} {' '.join(t.header)}")
    fits = [n for n in (5, 10, 20, 100) if n >= max(values)]
    return int(stated[1]) if stated and int(stated[1]) in fits else fits[0]


def gauge(t: Table, p: dict) -> dict | None:
    """One figure beside its target, when the table has both."""
    row = next((r for r in t.rows if r[0][0] == p["row"]), None)
    goal = next((i for i, h in enumerate(t.header) if i and _TARGET.match(h)), None)
    if row is None or goal is None:
        return None
    asked = [t.header.index(s) for s in p["series"] if s in t.header[1:]]
    numeric = [i for i in range(1, len(row)) if i != goal and row[i][1] is not None and row[i][2] == row[goal][2]]
    if asked == [goal]:  # only the target itself was asked for
        return None
    col = next((i for i in asked if i in numeric), numeric[0] if len(numeric) == 1 else None)
    if col is None or row[goal][1] is None or row[goal][1] <= 0 or row[col][1] < 0:
        return None
    value, target, unit = row[col][1], row[goal][1], row[goal][2]
    most = max(value, target)
    step = 10 ** math.floor(math.log10(most)) / 2
    top = 100 if unit == "%" and most <= 100 else math.ceil(most * 1.05 / step) * step
    return {"component": "Gauge", "title": row[0][0] if re.match(r"(actual|current|now|result|value)\b", t.header[col], re.I) else f"{row[0][0]}, {t.header[col]}", "value": value, "min": 0, "max": top, "target": target, **({"unit": unit} if unit else {})}


def _series(name: str, cells: list) -> dict:
    units = {c[2] for c in cells if c[1] is not None}
    return {"name": name, "values": [c[1] for c in cells], "unit": units.pop() if len(units) == 1 else ""}


def _public(series: list[dict]) -> list[dict]:
    return [{"name": s["name"], "values": s["values"]} for s in series]


def chart(view: str, title: str, labels: list[str], series: list[dict]) -> tuple[str, dict, dict] | None:
    """(component, properties, data), or None when the data cannot support the view."""
    if not series or not labels:
        return None
    b = lambda k: {"@path": f"/{k}"}
    data: dict = {"labels": labels, "status": "ready"}
    props: dict = {"title": title, "status": b("status")}
    unit = series[0]["unit"] if len({s["unit"] for s in series}) == 1 else ""
    # Two kinds of figure, such as money and a count, need two scales, whatever the model called it.
    units = list(dict.fromkeys(s["unit"] for s in series))
    if view in ("LineChart", "BarChart") and ({"%"} < set(units) or len(units) == 2):
        view = "ComboChart"
    if view == "Heatmap":
        data = {"xLabels": [s["name"] for s in series], "yLabels": labels, "values": [[s["values"][i] for s in series] for i in range(len(labels))], "status": "ready"}
        return view, {**props, **{k: b(k) for k in ("xLabels", "yLabels", "values")}, **({"unit": unit} if unit else {})}, data
    if view == "ScatterChart":
        if len(series) < 2:
            return None
        x, y = series[:2]
        points = [list(p) for p in zip(x["values"], y["values"]) if None not in p]
        if len(points) < 2:
            return None
        data = {"status": "ready", "series": [{"name": f"{x['name']} and {y['name']}", "points": points}]}
        return view, {**props, "series": b("series"), "xLabel": x["name"], "yLabel": y["name"]}, data
    if view == "ComboChart":
        second = "%" if "%" in units else units[-1]
        lines = [s for s in series if s["unit"] == second]
        bars = [s for s in series if s["unit"] != second]
        if lines and bars:
            data |= {"bars": _public(bars), "lines": _public(lines)}
            return view, {**props, "labels": b("labels"), "bars": b("bars"), "lines": b("lines"),
                          **({"barUnit": bars[0]["unit"]} if bars[0]["unit"] else {}), **({"lineUnit": second} if second else {})}, data
        view = "BarChart"
    if view in ("PieChart", "FunnelChart"):
        values = series[0]["values"]
        if None in values or (view == "PieChart" and (len(values) > 6 or min(values) < 0)):  # a whole with a part missing is not a whole
            view = "BarChart"
        else:
            data["values"] = values
            return view, {**props, "labels": b("labels"), "values": b("values"), **({"unit": series[0]["unit"]} if series[0]["unit"] else {})}, data
    if len({s["unit"] for s in series}) > 1:  # one axis cannot carry two units
        series = [s for s in series if s["unit"] == series[0]["unit"]]
        unit = series[0]["unit"]
    data["series"] = _public(series[:6])
    return view, {**props, "labels": b("labels"), "series": b("series"), **({"unit": unit} if unit else {})}, data


def unsupported_figures(answer: str, sources: str) -> list[str]:
    """Figures in the answer that appear nowhere in the sources."""
    norm = lambda s: {f.replace(",", "") for f in _FIGURE.findall(s)}
    return sorted(norm(answer) - norm(sources))


def lead_in(previous: str, text: str, words: int = 70) -> str:
    """The end of the previous passage that is not already in this one, from the start of a sentence."""
    before, here = previous.split(), text.split()
    overlap = next((n for n in range(min(len(before), len(here), 80), 0, -1) if before[-n:] == here[:n]), 0)
    tail = before[: len(before) - overlap]
    start = max(0, len(tail) - words)
    while start > 0 and not tail[start - 1].endswith((".", "?", "!", ".”", ".’")) and len(tail) - start < words * 2:
        start -= 1
    return " ".join(tail[start:])


def with_lead_in(store, hits: list) -> list:
    """Splitting can cut off "Some scholars argue", which turns a rejected view into the author's own."""
    out = []
    for h in hits:
        prev = store.db.execute("SELECT p.text FROM chunks c JOIN chunks p ON p.doc_id=c.doc_id AND p.ord=c.ord-1 WHERE c.id=?", (h.chunk_id,)).fetchone()
        lead = lead_in(prev[0], h.text) if prev else ""
        out.append(replace(h, text=f"{lead} {h.text}") if lead else h)
    return out


def support(answer: str, hits: list, limit: int = 3) -> list[dict]:
    """The passages closest to the answer's wording, best first, each split around its closest sentence.

    This shows where the wording came from. It does not prove the answer read the passage correctly.
    """
    words = lambda s: {w for w in _WORD.findall(plain(s)) if len(w) > 3}
    target, bags = words(answer), [words(h.text) for h in hits]
    rarity = {w: 1 / sum(w in b for b in bags) for w in target if any(w in b for b in bags)}
    weigh = lambda bag: sum(rarity.get(w, 0) for w in bag)
    ranked = sorted(zip(hits, bags), key=lambda x: -weigh(x[1]))
    out = []
    for h, bag in ranked:
        if not weigh(bag) or len(out) == limit:
            break
        text = " ".join(h.text.split())
        cuts = [0, *(m.end() for m in re.finditer(r"[.?!][\"”’)]*\s+(?=[A-Z“\"‘(])", text)), len(text)]
        spans = [(a, b) for a, b in zip(cuts, cuts[1:]) if b > a]
        a, b = max(spans, key=lambda s: weigh(words(text[s[0]:s[1]])))
        # Neighbouring passages overlap, so the same sentence can turn up twice, sometimes cut short.
        same = lambda p: p["doc"] == Path(h.path).name and (p["match"].strip().startswith(text[a:b].strip()) or text[a:b].strip().startswith(p["match"].strip()))
        if any(same(p) for p in out):
            continue
        out.append({"doc": Path(h.path).name, "page": h.page or 1, "before": text[:a], "match": text[a:b], "after": text[b:]})
    return out


def _speaks_of(answer: str, t: Table) -> bool:
    """Whether the answer names anything in the table's rows."""
    text = plain(answer)
    return any(len(c[0]) > 2 and re.search(rf"(?<!\w){re.escape(plain(c[0]))}(?!\w)", text) for r in t.rows for c in r)


def compose(surface: str, p: dict, hits: list, tables: list[Table], question: str = "", covered: str | None = None) -> tuple[list[dict], dict]:
    t = next((x for x in tables if x.id == p["table"]), None)
    notes: list[str] = []
    answer, view = "" if p.get("recited") else p["answer"].strip(), p["view"]  # a recited sentence was stopped halfway
    if covered == "no" and p["found"]:  # judged twice as missing, so a confident answer would be a guess
        p = {**p, "found": False, "title": "No answer found"}
        answer = "Your documents do not seem to say, even after searching again with other words."
        notes.append("held back the answer: the evidence check found nothing that states it")
    if not p["found"]:
        t = None
    if t and view in ("Table", "Metric") and hits and answer and not _speaks_of(answer, t):
        notes.append(f"left out the table “{t.title}”: the answer is not about it")
        t = None
    if t and view in ("Table", "Text") and any(word.search(question) for word in _NAMED.values()):
        view = "BarChart"  # a chart was asked for by name; suited() decides whether the table allows it
    if t is None:  # nothing to draw, so the answer is the sentence itself
        view = "Text"
    sources = "\n".join([h.text for h in hits] + [_describe(x) for x in tables])
    if bad := unsupported_figures(answer, sources):
        notes.append(f"removed answer text: figures not in the sources ({', '.join(bad)})")
        answer = "Here are the figures from the document." if t else ""
    title = p["title"].strip() or "Answer"
    if unsupported_figures(title, sources):
        title = t.title if t else "Answer"
    comps: list[dict] = [{"id": "heading", "component": "Heading", "text": title, "level": "h2"}]
    data: dict = {}
    if not p["found"]:
        comps.append({"id": "answer", "component": "Alert", "title": "Not in your documents", "message": answer, "tone": "info"})
    elif answer:
        comps.append({"id": "answer", "component": "Text", "text": answer})
    elif not t:
        comps.append({"id": "answer", "component": "Text", "text": "I could not give a reliable answer. These are the closest passages:"})
        for i, h in enumerate(hits[:3], 1):
            comps.append({"id": f"passage{i}", "component": "Text", "text": f"{_excerpt(h.text)} ({Path(h.path).name}, page {h.page or 1})"})
    if t and view in CHARTS:
        before = view
        view, labels, series = suited(view, question, t, p["series"])
        if view != before:
            notes.append(f"{before} changed to {view}: it suits this table better")
        made = chart(view, t.title, labels, series)
        if made:
            name, props, data = made
            if name == "RadarChart":
                props["max"] = _top(t, [v for s in series for v in s["values"]])
            comps = [c for c in comps if c["id"] != "heading"]  # the chart carries the title
            comps.append({"id": "chart", "component": name, **props})
            gaps = [l for i, l in enumerate(labels) if any(s["values"][i] is None for s in series)]
            if gaps:
                named = ", ".join(gaps) if len(gaps) < 5 else f"{', '.join(gaps[:3])} and {len(gaps) - 3} more"
                comps.append({"id": "gaps", "component": "Text", "variant": "caption", "text": f"The document leaves out a figure for {named}."})
            if name != view:
                notes.append(f"{view} changed to {name}: the data did not suit it")
            view = name
        else:
            notes.append(f"{view} changed to Table: not enough figures")
            view = "Table"
    if t and view in CHARTS and (p.get("recited") or _reads_out(answer)):
        comps = [c for c in comps if c["id"] != "answer"]  # it only reads out the chart
        notes.append("left out answer text: it repeated the chart's figures")
    if t and view == "Metric":
        goal = next((h for h in t.header[1:] if _TARGET.match(h)), None)
        if goal and _ASKS_TARGET.search(question):
            p = {**p, "series": [goal]}
        cell = _metric(t, p)
        if dial := gauge(t, p):
            comps = [c for c in comps if c["id"] != "heading"]  # the gauge carries the title
            comps.append({"id": "chart", **dial})
            view = "Gauge"
            notes.append("Metric changed to Gauge: the table has a target for it")
        elif cell:
            comps.append({"id": "metric", "component": "Metric", "label": cell[0], "value": cell[1]})
        else:
            view = "Table"
    if t and view == "Table":
        data = {"rows": [[c[0] for c in r] for r in t.rows], "status": "ready"}
        comps.append({"id": "table", "component": "Table", "columns": t.header, "rows": {"@path": "/rows"}, "status": {"@path": "/status"}})
    passages = support(p["answer"], [h for h in hits if not t or (h.path, h.page or 1) == (t.doc, t.page)]) if p["found"] else []
    if any(c["id"] == "passage1" for c in comps):
        passages = []  # already on the card
    src = (t.doc, t.page) if t else (passages[0]["doc"], passages[0]["page"]) if passages else (hits[0].path, hits[0].page or 1) if hits and p["found"] else None
    if src and not any(c["id"] == "passage1" for c in comps):
        several = [] if t or not _EVERY.search(question) else list(dict.fromkeys(Path(h.path).name for h in hits))
        page = "" if not t and wants_overview(question) else f", page {src[1]}"  # an overview has no single page
        text = f"Sources: {', '.join(several)}" if len(several) > 1 else f"Source: {Path(src[0]).name}{page}"
        comps.append({"id": "source", "component": "Text", "text": text, "variant": "caption"})
    messages = _message(surface, comps, data)
    meta = {"view": view, "asked_view": p["view"], "table": t.id if t else None, "notes": notes,
            "source": {"doc": Path(src[0]).name, "page": src[1]} if src else None, "passages": passages}
    return messages, meta


def with_closest(messages: list[dict], quote: str, hit) -> list[dict]:
    """Under "not in your documents", the closest text there is, so the reader can judge."""
    body = messages[0]["createSurface"]
    comps = [c for c in body["components"] if c["id"] != "root"]
    at = next((i for i, c in enumerate(comps) if c["component"] == "Alert"), None)
    if at is None:
        return messages
    comps.insert(at + 1, {"id": "closest", "component": "Text", "text": f"The closest text is: “{_excerpt(quote)}” ({Path(hit.path).name}, page {hit.page or 1})"})
    return _message(body["surfaceId"], comps, body["dataModel"])


def compose_parts(surface: str, made: list[tuple[list[dict], dict]]) -> tuple[list[dict], dict]:
    """One card from several answers, each keeping its own figures and its own source line."""
    comps, data = [], {}
    for i, (messages, _) in enumerate(made, 1):
        body = messages[0]["createSurface"]
        data[f"part{i}"] = body["dataModel"]
        for c in body["components"]:
            if c["id"] != "root":
                comps.append({k: {"@path": f"/part{i}{v['@path']}"} if isinstance(v, dict) and "@path" in v else v for k, v in c.items()} | {"id": f"part{i}_{c['id']}"})
    metas = [m for _, m in made]
    return _message(surface, comps, data), {
        "view": ", ".join(dict.fromkeys(m["view"] for m in metas)), "asked_view": ", ".join(dict.fromkeys(m["asked_view"] for m in metas)), "table": None,
        "notes": [n for m in metas for n in m["notes"]], "source": None, "passages": [p for m in metas for p in m.get("passages", [])]}


def _excerpt(text: str, size: int = 280) -> str:
    text = " ".join(text.split())
    return text if len(text) <= size else text[:size].rsplit(" ", 1)[0] + "…"


def compose_count(surface: str, word: str, counts: dict[str, int]) -> tuple[list[dict], dict]:
    """An answer built only from counted figures; the model is not involved."""
    ranked = sorted(counts.items(), key=lambda x: -x[1])
    total = sum(counts.values())
    times = lambda n: "once" if n == 1 else f"{n:,} times"
    data: dict = {}
    if total == 0:
        view = "Text"
        comps = [{"id": "answer", "component": "Text", "text": f"“{word}” does not appear in your documents."}]
    elif len(counts) == 1:
        view = "Metric"
        comps = [{"id": "metric", "component": "Metric", "label": f"“{word}” in {ranked[0][0]}", "value": f"{total:,}"}]
    else:
        view = "BarChart"
        data = {"labels": [n for n, _ in ranked], "series": [{"name": "Mentions", "values": [c for _, c in ranked]}], "status": "ready"}
        comps = [{"id": "answer", "component": "Text", "text": f"“{word}” appears {times(total)} in {len(counts)} documents, most in {ranked[0][0]} ({times(ranked[0][1])})."},
                 {"id": "chart", "component": "BarChart", "title": f"Mentions of “{word}”", "orientation": "horizontal",
                  "labels": {"@path": "/labels"}, "series": {"@path": "/series"}, "status": {"@path": "/status"}}]
    comps.append({"id": "source", "component": "Text", "variant": "caption",
                  "text": "Counted on every page. Capitals and accents are ignored; other spellings and scripts are not included."})
    return _message(surface, comps, data), {"view": view, "asked_view": view, "table": None, "notes": ["counted by code"], "source": None}


def _message(surface: str, comps: list[dict], data: dict) -> list[dict]:
    root = {"id": "root", "component": "Column", "children": [c["id"] for c in comps]}
    messages = [{"version": "1.0", "createSurface": {"surfaceId": surface, "catalogId": CATALOG_ID, "components": [root, *comps], "dataModel": data}}]
    validate_payload([CATALOG], messages)
    return messages


def _metric(t: Table, p: dict) -> tuple[str, str] | None:
    row = next((r for r in t.rows if r[0][0] == p["row"]), None)
    col = next((t.header.index(s) for s in p["series"] if s in t.header[1:]), None)
    if col is None and len(t.numeric_columns()) == 1:
        col = t.numeric_columns()[0]
    if row is None or col is None:
        return None
    return f"{row[0][0]}, {t.header[col]}", row[col][0]
