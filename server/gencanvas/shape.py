"""What a table is, worked out from its cells, and which views can show it honestly. No question, no model."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import ask
from .tables import Table

_TIME = re.compile(r"^((jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?|(q|h|wk|week|month|quarter|year|fy)\s?\d+|(19|20)\d\d)([\s/'-]*(q[1-4]|h[12]|\d{2,4}))*$", re.I)
_TIME_HEAD = re.compile(r"^(month|quarter|year|week|date|period|half)$", re.I)
_ID = re.compile(r"^[a-z]{0,3}[-. ]?\d+$", re.I)
_NOT_PARTS = re.compile(r"\b(average|avg|mean|rate|score|rating|temperature|price|per|index|age|target)\b", re.I)

_STAGE_HEAD = re.compile(r"\b(stages?|steps?|phases?|status|milestones?|progress|funnel|pipeline|journey)\b", re.I)
_STAGE_TITLE = re.compile(r"\b(funnel|pipeline|journey|drop[- ]?off|conversion|stages?|steps?)\b|\bfrom\b.+\bto\b", re.I)
_DONE_WORD = re.compile(r"\b(?!(?:need|seed|feed|speed|bed|red|shed|breed|weed|med)\b)\w{2,}ed\b|\b(sent|paid|sold|won|met|made|begun|started|bought|given|taken|shown|built|left|kept)\b", re.I)


def _stages(t: Table, rows: list[str]) -> bool:
    """Whether the rows are steps one group passes through, so the same people or things are counted again on each row.

    Falling figures alone do not say so: a list of costs sorted by size falls too.
    """
    done = sum(bool(_DONE_WORD.search(x)) for x in rows)
    return bool(_STAGE_HEAD.search(t.header[0]) or _STAGE_TITLE.search(t.title)) or done * 2 > len(rows)


@dataclass
class Shape:
    heads: list[str]  # columns of figures, without a total beside them
    rows: list[str]  # row names, without a total under them
    unit: dict[str, str]
    time_rows: bool
    time_cols: bool
    ids: bool  # rows are samples or records, so their names mean nothing on an axis
    percent: list[str]
    amounts: list[str]
    parts: list[str]  # columns whose rows add up to a whole
    falling: list[str]  # columns that only go down, row by row
    target: str | None
    mixed_rows: bool  # dates along the top, with an amount in one row and a percentage in another
    all_figures: bool
    views: list[str] = field(default_factory=list)


def shape(t: Table) -> Shape:
    numeric = [t.header[c] for c in t.numeric_columns()]
    heads = [h for h in numeric if not ask._TOTAL.match(h)] or numeric
    kept = [r for r in t.rows if not ask._TOTAL.match(r[0][0])] or t.rows
    rows = [r[0][0] for r in kept]
    column = {h: [r[t.header.index(h)] for r in kept] for h in heads}
    unit = {h: next((c[2] for c in cs if c[2]), "") for h, cs in column.items()}
    dated = lambda names: len(names) > 1 and sum(bool(_TIME.match(n.strip())) for n in names) >= 0.8 * len(names)
    time_rows, time_cols = dated(rows) or bool(_TIME_HEAD.match(t.header[0])), dated(heads)
    ids = not time_rows and len(rows) > 2 and all(_ID.match(r.strip()) for r in rows)
    percent, amounts = [h for h in heads if unit[h] == "%"], [h for h in heads if unit[h] != "%"]
    values = {h: [c[1] for c in cs] for h, cs in column.items()}
    whole = [h for h in heads if None not in values[h]]  # a gap ("n/a") leaves out part of a whole, or a stage
    plain_rows = not time_rows and not ids
    parts = [h for h in whole if plain_rows and not time_cols and len(rows) >= 2 and min(values[h]) >= 0 and not _NOT_PARTS.search(h) and (unit[h] != "%" or 99 <= sum(values[h]) <= 101)]
    falling = [h for h in whole if plain_rows and not time_cols and len(rows) >= 3 and all(a >= b for a, b in zip(values[h], values[h][1:])) and values[h][0] > values[h][-1]]
    if falling and _stages(t, rows):  # counted again on each row, so the rows do not add up to a whole
        parts = [h for h in parts if h not in falling or unit[h] == "%"]
    target = next((h for h in t.header[1:] if ask._TARGET.match(h)), None)
    row_units = [{c[2] for c in r[1:] if c[1] is not None} for r in kept]
    mixed = time_cols and any(u == {"%"} for u in row_units) and any("%" not in u for u in row_units)
    s = Shape(heads, rows, unit, time_rows, time_cols, ids, percent, amounts, parts, falling, target, mixed, len(numeric) == len(t.header) - 1)
    if heads:
        pairs = max((sum(a is not None and b is not None for a, b in zip(values[g], values[h])) for n, g in enumerate(heads) for h in heads[n + 1:]), default=0)
        fits = {"LineChart": time_rows or time_cols, "BarChart": len(rows) > 1 or len(heads) > 1, "PieChart": bool(parts), "ComboChart": bool(percent and amounts) or mixed,
                "ScatterChart": len(heads) > 1 and pairs > 3 and not time_cols, "FunnelChart": bool(falling), "Metric": True}
        s.views = [v for v, ok in fits.items() if ok]
    s.views += ["Table", "Text"]
    return s


def names(t: Table) -> list[str]:
    """What a plan may name in this table: its columns of figures, and its rows when dates run along the top."""
    s = shape(t)
    return [*s.heads, *([s.target] if s.target and s.target not in s.heads else []), *(s.rows if len(s.heads) > 1 else [])]
