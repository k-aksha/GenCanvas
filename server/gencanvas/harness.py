"""The harness: checks the model's plan against the table and the question, and corrects slips. Code only, no model.

The table comes first: `shape.py` works out which views can show it honestly. The question's wording only chooses between
views that fit. `ON` lists the parts, so each can be switched off and measured.

It never changes a figure, the chosen table or the answer text. It only changes which view is drawn and which columns or
rows go in it, and every change leaves a note.
"""
from __future__ import annotations

import re

from . import ask
from .count import plain
from .tables import Table
from .shape import Shape, shape

ON = {"fit", "wording", "names"}

_STOP = set("a an the of for in on at by to per and or our we us you i my is are was were do does did how what which who when where show me give each every all with from it its this that total number".split())
_PAIR = re.compile(r"\b(versus|vs|against|next to|beside|alongside|together|both|as well as|along with|with (its|their|the)|and)\b", re.I)
_RELATION = re.compile(
    r"\b(link|connect(ed|ion)|relat(ed|ion|ionship)|correlat\w+|depend\w*|linked|go(es)? (up )?(hand in hand|together))\b"
    r"|\b(do|does|is|are|did|when|as)\b.*\b(\w{2,}er|more|less|fewer)\b.*\b(more|less|fewer|higher|lower|bigger|smaller|better|worse|longer|shorter|\w+er)\b"
    r"|\b(affect|influence|drive|lead to|mean)s?\b.*\b(more|less|fewer|higher|lower)\b", re.I)
_SHARE = re.compile(r"\b(shares?|proportions?|portions?|percentage of|split( up)?|divided?|carved?|break\s?down|broken down|breakdown|makes? up|made up|slices?|go(es)? to each|(the|everything|everyone) (rest|else)|where does .* (go|come from))\b", re.I)
_STAGES = re.compile(r"\b(funnel|pipeline|drop(s|ped)?[- ]?(off|out|away)|give up|fall away|lose|lost|stages?|steps?)\b", re.I)
_TREND = re.compile(r"\b(over time|over the|trend\w*|develop\w*|chang\w+|mov(e|ed|ing)|since|month by month|by month|each month|monthly|quarterly|yearly|year on year|through the|across the (months|year|season|quarters)|track|grow\w*|gone (up|down)|progress\w*)\b", re.I)
_MOST = re.compile(r"\b(which|who|what)\b.*\b(most|least|best|worst|highest|lowest|biggest|smallest|largest|fewest|\w+est)\b|\b(rank|compare|each|every|all|per|side by side|line up|stack up)\b", re.I)
_CHART = {"LineChart": re.compile(r"\b(line (chart|graph)|a line (of|for))\b", re.I), "BarChart": re.compile(r"\bbar (chart|graph)s?\b", re.I), "PieChart": re.compile(r"\bpie\b", re.I),
          "FunnelChart": re.compile(r"\bfunnel\b", re.I), "ScatterChart": re.compile(r"\bscatter\b", re.I), "Table": re.compile(r"\b(as|in) a table\b", re.I)}
_REST = re.compile(r"\b(the rest|everything else|everyone else)\b", re.I)
_ONE = re.compile(r"^\W*(how (many|much)|what (did|do|does|was|is|were|are)|what's)\b", re.I)
_GOAL = re.compile(r"\b(targets?|goals?|on track|meeting|hit(ting)?|quota)\b", re.I)


_MONTHS = {m[:3]: m for m in ("january", "february", "march", "april", "june", "july", "august", "september", "october", "november", "december")} | {"sept": "september"}


def _stem(w: str) -> str:
    if w in _MONTHS:
        return _MONTHS[w]
    if w in _MONTHS.values():
        return w
    for end in ("ings", "ing", "ies", "es", "ed", "s"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[: -len(end)] + ("y" if end == "ies" else "")
    return w[:-1] if w.endswith("e") and len(w) > 4 else w


def words(text: str) -> set[str]:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", plain(text)) if w not in _STOP}


def named(names: list[str], question: str) -> list[str]:
    """The names the question uses, whole or by a word that belongs to only one of them."""
    q, said = words(question), f" {' '.join(re.findall(r'[a-z0-9]+', plain(question)))} "
    bags = {n: words(n) for n in names}
    shared = set.intersection(*bags.values()) if len(bags) > 1 else set()  # "press" in Press A, Press B
    whole = [n for n, b in bags.items() if b - shared and b <= q or f" {' '.join(re.findall(r'[a-z0-9]+', plain(n)))} " in said]
    out = [n for n in whole if not any(bags[n] < bags[m] for m in whole)]
    for n, b in bags.items():
        own = {w for w in b if len(w) > 2 and sum(w in o for o in bags.values()) == 1}
        if n not in whole and own & q:
            out.append(n)
    return [n for n in names if n in out]


def _wanted(s: Shape, question: str, rows: list[str], cols: list[str], old: str) -> tuple[str, str] | None:
    """The view the wording clearly asks for, if the table can carry it."""
    says = lambda x: x.search(question)
    signs = [(v, says(x), "the question names it") for v, x in _CHART.items()]
    one = len(rows) == 1 and (len(cols) == 1 or len(s.heads) == 1) and says(_ONE) and not any(map(says, (_TREND, _STAGES, _REST)))
    signs += [
        ("Metric", one, "one row and one figure are named"),
        ("ScatterChart", says(_RELATION) and not s.time_rows | (s.unit.get(s.heads[0]) == "%"), "the question asks whether one figure moves with another"),
        ("Metric", s.target and says(_GOAL) and _closest(s.rows, question), "the question is about one figure and its target"),
        ("FunnelChart", says(_STAGES), "the figures fall through stages"),
        ("PieChart", says(_SHARE) and not (rows and old == "Metric") and old != "FunnelChart" and len(cols) < 2, "the question asks for parts of a whole"),
        ("ComboChart", set(cols) & set(s.percent) and set(cols) & set(s.amounts), "an amount and a percentage are both named"),
        ("BarChart", old == "Metric" and len(rows) != 1 and says(_MOST), "the question compares rows, not one figure"),
        ("LineChart" if s.time_rows else "BarChart", old == "Table" and s.all_figures and not s.ids and says(_MOST), "the table is all figures"),
        ("LineChart", old == "BarChart" and s.time_rows and says(_TREND), "the rows are dates and the question is about change"),
    ]
    return next(((v, why) for v, yes, why in signs if yes and v in s.views), None)


def _natural(s: Shape, rows: list[str], cols: list[str]) -> str:
    """The view this table suits when nothing else decides."""
    order = ["LineChart"] if s.time_rows or s.time_cols else ["ScatterChart"] if s.ids else ["FunnelChart"] if len(rows) > 1 and len(s.heads) == 1 else []
    if len(cols) > 1 and set(cols) & set(s.percent) and set(cols) & set(s.amounts):
        order.insert(0, "ComboChart")
    return next(v for v in [*order, "BarChart", "Table"] if v in s.views)


def upright(p: dict, question: str, tables: list[Table]) -> tuple[dict, list[str]]:
    """For one figure, the model sometimes names the column where the row belongs. Puts them the right way round."""
    t = next((x for x in tables if x.id == p["table"]), None)
    if t is None or p["view"] != "Metric" or p["row"] in t.labels or p["row"] not in t.header[1:]:
        return p, []
    rows = [x for x in p["series"] if x in t.labels] or named(t.labels, question) or (t.labels if len(t.labels) == 1 else [])
    if len(rows) != 1:
        return p, []
    return {**p, "row": rows[0], "series": [p["row"]]}, [f"read {rows[0]}, {p['row']}: the row and column were swapped"]


def fix(p: dict, question: str, tables: list[Table], on: set[str] = ON, columns: list[str] | None = None) -> tuple[dict, list[str]]:
    t = next((x for x in tables if x.id == p["table"]), None)
    if t is None or not p["found"] or p["view"] == "Text":
        return p, []
    s = shape(t)
    if not s.heads:
        return p, []
    p, notes, old = {**p, "series": list(p["series"])}, [], p["view"]
    rows, cols = named(s.rows, question), [h for h in columns or [] if h in s.heads] or named(s.heads, question)
    chosen = [x for x in p["series"] if x in s.heads]

    def turn(view: str, why: str):
        if p["view"] != view:
            notes.append(f"{p['view']} changed to {view}: {why}")
            p["view"], p["kind"] = view, next(k for k, v in ask.KINDS.items() if v == view)

    # 1. Which view? The wording picks between views that fit; otherwise the model's own choice stands if it fits.
    wanted = _wanted(s, question, rows, cols, old) if "wording" in on else None
    if wanted:
        turn(*wanted)
    if "fit" in on:
        if p["view"] not in s.views:
            turn(_natural(s, rows, cols), "the table cannot carry the first choice")
        have = cols or chosen
        if p["view"] == "ComboChart" and not s.mixed_rows and have and not (set(have) & set(s.percent) and set(have) & set(s.amounts)) and not (cols and _PAIR.search(question)):
            turn("LineChart" if s.time_rows else "BarChart", "only one kind of figure is wanted")
        if p["view"] == "Metric" and len(rows) != 1 and len(s.rows) > 1 and not words(p["row"]) & words(question) and len(cols) > 1:
            turn(_natural(s, rows, cols), "no single row is named")

    fits = {"PieChart": s.parts, "FunnelChart": s.falling}.get(p["view"])
    if columns and fits is not None and not set(cols) & set(fits):
        turn("LineChart" if s.time_rows else "BarChart", f"{', '.join(cols)} cannot be drawn as parts or stages")

    # 2. Which columns or rows go in it?
    if "names" not in on:
        return p, notes
    before = list(p["series"])
    if p["view"] == "Metric":
        goal = bool(s.target and _GOAL.search(question))
        pick = rows[0] if len(rows) == 1 else _closest(s.rows, question) if goal else None
        if pick and pick != p["row"]:
            p["row"] = pick
            notes.append(f"read the row {pick}, which the question names")
        real = [c for c in cols if c != s.target] or ([h for h in s.heads if h != s.target] if goal else [])
        if len(real) == 1 and not (goal and ask._ASKS_TARGET.search(question)):
            p["series"] = real
    elif p["view"] in ask.CHARTS:
        picked = [x for x in p["series"] if x in s.rows and x not in s.heads]
        if s.mixed_rows and p["view"] == "ComboChart":
            p["series"] = rows if len(rows) > 1 else s.rows[:6]
        elif s.time_cols and p["view"] == "LineChart":  # dates run along the top, so each row is a line
            p["series"] = rows or (picked if 0 < len(picked) < len(s.rows) else s.rows)[:6]
        elif p["view"] not in ("PieChart", "FunnelChart") and picked and 0 < len(rows) < len(s.rows) and len(s.heads) > 1 and not cols and len({s.unit[h] for h in s.heads}) == 1:
            p["series"] = rows
        else:
            p["series"] = _columns(p["view"], question, s.falling if p["view"] == "FunnelChart" else s.parts if p["view"] == "PieChart" else s.heads, chosen, cols, lambda h: s.unit[h])
    if p["series"] != before:
        notes.append(f"drew {', '.join(p['series']) or 'every column'} instead of {', '.join(before) or 'every column'}")
    return p, notes


def _columns(view: str, question: str, heads: list[str], chosen: list[str], asked: list[str], unit) -> list[str]:
    if view == "ScatterChart":
        pair = list(dict.fromkeys([*asked, *chosen, *heads]))[:2]
        return [h for h in heads if h in pair]
    if view == "ComboChart":
        have = [h for h in heads if h in asked or h in chosen]
        kinds = {unit(h) == "%" for h in have}
        return have if len(kinds) == 2 else have + [h for h in heads if (unit(h) == "%") not in kinds][:1]
    if view in ("PieChart", "FunnelChart"):
        return ([h for h in asked if h in heads] or [h for h in chosen if h in heads] or heads)[:1]
    if asked and (len(asked) > 1 or not (_PAIR.search(question) and len(chosen) > 1)):
        return asked
    return chosen or heads[:6]


def _closest(rows: list[str], question: str) -> str | None:
    q = words(question)
    best = sorted(rows, key=lambda r: -len(words(r) & q))
    return best[0] if best and words(best[0]) & q and (len(best) == 1 or len(words(best[0]) & q) > len(words(best[1]) & q)) else None
