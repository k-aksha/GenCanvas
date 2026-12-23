"""Progress, Tabs and Steps, added only when the data calls for them. Code only; anything unsure stays as it was."""
from __future__ import annotations

import re

from . import ask
from .harness import words

STEPS = False  # right once in four tries on the components test, so off until it does better
_DONE = re.compile(r"\b(done|complet\w*|finished|progress|paid( off)?|so far|filled|delivered|installed)\b", re.I)
_BOTH = re.compile(r"\b(chart|graph|picture|plot)\b.*\b(table|figures|numbers)\b|\b(table|figures|numbers)\b.*\b(chart|graph|picture|plot)\b", re.I)
_LIST = re.compile(r"\b(?:stages|steps|phases)\s*(?:are)?\s*:\s*([^.;]+)|\bgoes through\s+([^.;]+)", re.I)
_NOW = re.compile(r"\b(under ?way|now|current(ly)?|in progress|at present|being)\b", re.I)
_ASKS_STEPS = re.compile(r"\b(stages?|steps?|phases?|how far|where (has|is|are)|got to|reached)\b", re.I)


def steps(question: str, hits: list) -> tuple[list[str], int] | None:
    """The stages one passage lists, and the one it says is happening now. Both must be stated."""
    if not _ASKS_STEPS.search(question):
        return None
    for h in hits:
        for m in _LIST.finditer(h.text):
            items = [x.strip() for x in re.split(r",|\band\b", m[1] or m[2]) if x.strip()]
            before = h.text[: m.start()].split(".")[-2:]
            if not 3 <= len(items) <= 8 or any(len(x.split()) > 4 for x in items) or not words(" ".join([*before, m[0]])) & words(question):
                continue
            after = re.split(r"[.;]|\band\b(?= (?:the )?\w+ (?:is|are))", h.text[m.end():][:300])
            active = [n for s in after if _NOW.search(s) for n, x in enumerate(items) if words(x) & words(s)]
            if len(set(active)) == 1:
                return [x[0].upper() + x[1:] for x in items], active[0]
    return None


def add(messages: list, meta: dict, question: str, hits: list, tables: list) -> tuple[list, dict]:
    body = messages[0]["createSurface"]
    comps, data = [c for c in body["components"] if c["id"] != "root"], body["dataModel"]
    t = next((x for x in tables if x.id == meta["table"]), None)
    view, note, top = meta["view"], None, None

    if t and view == "Metric":
        m = next(c for c in comps if c["component"] == "Metric")
        row = next((r for r in t.rows if m["label"].startswith(f"{r[0][0]}, ")), None)
        col = next((i for i, h in enumerate(t.header) if row and m["label"] == f"{row[0][0]}, {h}"), None)
        if col and row[col][1] is not None and row[col][2] == "%" and 0 <= row[col][1] <= 100 and _DONE.search(f"{t.title} {t.header[col]}"):
            comps.insert(comps.index(m) + 1, {"id": "progress", "component": "Progress", "label": row[0][0], "value": {"@path": "/share"}})
            data, note = {**data, "share": row[col][1]}, "added Progress: the figure is the share of something that is finished"
    elif t and view == "BarChart":
        c = next(c for c in comps if c["id"] == "chart")
        got = data["series"]
        if len(got) == 1 and len(data["labels"]) <= 5 and c.get("unit") == "%" and all(v is not None and 0 <= v <= 100 for v in got[0]["values"]) and _DONE.search(f"{t.title} {got[0]['name']}"):
            bars = [{"id": f"progress{n}", "component": "Progress", "label": x, "value": {"@path": f"/shares/{n}"}} for n, x in enumerate(data["labels"])]
            at = comps.index(c)
            comps[at: at + 1] = [{"id": "heading", "component": "Heading", "text": c["title"], "level": "h2"}, *bars]
            data, view, note = {"shares": got[0]["values"]}, "Progress", "BarChart changed to Progress: a few shares of finished work"
    if t and view in ask.CHARTS and _BOTH.search(question):
        at = next(n for n, c in enumerate(comps) if c["id"] == "chart")
        comps[at:at] = [{"id": "tabs", "component": "Tabs", "tabs": [{"title": "Chart", "child": "chart"}, {"title": "Table", "child": "table"}]}]
        comps.insert(at + 2, {"id": "table", "component": "Table", "columns": t.header, "rows": {"@path": "/rows"}, "status": {"@path": "/status"}})
        data, note = {**data, "rows": [[c[0] for c in r] for r in t.rows], "status": "ready"}, "added Tabs: a chart and its table were both asked for"
        top = [c["id"] for c in comps if c["id"] not in ("chart", "table")]
    if STEPS and not t and view == "Text" and (found := steps(question, hits)) and not any(c["component"] == "Alert" for c in comps):
        comps.insert(1, {"id": "steps", "component": "Steps", "items": found[0], "current": found[1]})
        note = "added Steps: the document lists the stages and says which one is under way"
    if not note:
        return messages, meta
    out = ask._message(body["surfaceId"], comps, data)
    if top:
        out[0]["createSurface"]["components"][0]["children"] = top
        ask.validate_payload([ask.CATALOG], out)
    return out, {**meta, "view": view, "notes": [*meta["notes"], note], "added": sorted({c["component"] for c in comps} & {"Progress", "Tabs", "Steps"})}
