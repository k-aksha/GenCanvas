"""From the model's plan to a drawn answer: put right, doubt, correct, compose, add parts.

The model is asked for the bare answer once, and a chart is asked about again only when code doubts it.
"""
from __future__ import annotations

from .count import plain
from . import ask, doubt, extras, harness


def answer(surface: str, plan: dict, question: str, hits: list, tables: list, covered: str | None = None, retry=None, prove=None, pick=None, find=None,
           parts=("fix", "doubt", "extras")) -> tuple[list[dict], dict]:
    """(messages, meta). Small questions for the model, each asked only when it is needed; None skips one.

    `find(question, hits, tables)` gives the bare answer the sources state, "" for none: asked for every answer in words,
    single figure or list. A chart shows the document's own figures, so it is checked only when something looks wrong:
    `prove(question, answer, hits, tables)` when it was judged missing. `retry(problem, question, hits, tables)` is asked
    when code doubts any answer. `pick(question, plan, hits, tables)` names the columns the question is about.
    """
    notes, closest, short, held = [], None, None, None
    if "fix" in parts:
        plan, notes = harness.upright(plan, question, tables)
    if "doubt" in parts and plan["found"]:
        final = harness.fix(plan, question, tables)[0]["view"] if "fix" in parts else plan["view"]  # the wording can still turn it into a chart
        if find and final not in ask.CHARTS and not ask.wants_overview(question):
            short = find(question, hits, tables)
            held = doubt.missing(question, short) if short is not None else None
            covered = None
        elif covered == "no" and prove:
            stated, closest = prove(question, plan["answer"], hits, tables)
            if stated:
                covered = None
                notes = [*notes, "kept the answer: the document's own words state it"]
        if retry and not held and covered != "no" and (problem := doubt.doubt(plan, question, hits, tables)) and not retry(problem, question, hits, tables):
            held = problem
        if held and not closest:
            closest = doubt.closest(plan["answer"], hits, tables)
    if held:
        plan = {**plan, "found": False, "title": "No answer found", "answer": "Your documents do not seem to say."}
        notes = [*notes, f"held back the answer: {held}"]
    if "fix" in parts:
        cols = _cell(plan, short, tables) or (pick(question, plan, hits, tables) if pick and covered != "no" else None)
        plan, more = harness.fix(plan, question, tables, columns=cols)
        notes = [*notes, *more]
    messages, meta = ask.compose(surface, plan, hits, tables, question, covered)
    meta["notes"] = [*notes, *meta["notes"]]
    if closest and not plan["found"] or closest and covered == "no":
        messages = ask.with_closest(messages, *closest)
    return extras.add(messages, meta, question, hits, tables) if "extras" in parts else (messages, meta)


def _cell(plan: dict, short: str | None, tables: list) -> list[str] | None:
    """The column a single figure stands in, when the bare answer is exactly one cell of the chosen row."""
    t = next((x for x in tables if x.id == plan["table"]), None)
    if not short or plan["view"] != "Metric" or t is None:
        return None
    row = next((r for r in t.rows if r[0][0] == plan["row"]), None)
    same = [t.header[i] for i, c in enumerate(row or []) if i and c[1] is not None and plain(c[0]) == plain(short)]
    return same if len(same) == 1 else None
