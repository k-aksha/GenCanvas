"""Which column of figures a question is about. Asked on its own, after the plan, with each column's unit in view.

Filling in the whole plan, a small model goes by a shared word: "the heating bill" became the litres of oil, not the cost.
"""
from __future__ import annotations

from . import ask
from .models import Model, fill_form
from .shape import shape
from .tables import Table

PICK = """Choose the column of figures that answers a question.
Question: {question}
Columns of table {id}, “{title}”:
{columns}
meaning: in a few words, what the question wants measured. Money words such as bill, spend, pay, earn or expensive mean a column of money.
columns: the one column that measures it. Name two only if the question itself asks for two things."""


def pick(model: Model, question: str, plan: dict, hits: list, tables: list[Table]) -> list[str] | None:
    """The columns the question asks for, or None when there is nothing to choose between."""
    t = next((x for x in tables if x.id == plan["table"]), None)
    if t is None or not plan["found"] or plan["view"] == "Text":
        return None
    s = shape(t)
    if plan["view"] == "Table" and not s.all_figures:  # a list of records stays a list
        return None
    if len(s.heads) < 2 or s.time_cols or s.mixed_rows:
        return None
    # A grid of one measure, such as visits by day and hour or scores by subject, is read whole.
    if ask.suited("BarChart", question, t, [])[0] in ("Heatmap", "RadarChart"):
        return None
    example = lambda head: next(r[t.header.index(head)][0] for r in t.rows if r[t.header.index(head)][1] is not None)
    listed = "\n".join(f"- {head}, for example {example(head)}" for head in s.heads)
    form = {"type": "object", "properties": {"meaning": {"type": "string"}, "columns": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"enum": s.heads}}}, "required": ["meaning", "columns"]}
    # The same opening as the plan, so the model does not read the sources again.
    r = fill_form(model, ask.RULES, f"{ask.sources_text(hits, tables)}\n\n{PICK.format(question=question, id=t.id, title=t.title, columns=listed)}", form, 120)
    return [h for h in s.heads if h in r["columns"]]
