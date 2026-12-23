"""Saying "not in your documents": what a bare answer must hold, and what reaches the reader when it does not."""
import json

import pytest

from gencanvas import ask, doubt, pipeline
from gencanvas.tables import Table
from gencanvas.rag_pipeline.search import Hit

num = lambda text, n, unit="": (text, n, unit)
ROOF = Table(1, "a.pdf", 1, "Repairs", ["Item", "Spend", "Days"], [[num("Roof", None), num("£900", 900.0, "£"), num("3", 3.0)], [num("Gate", None), num("£150", 150.0, "£"), num("1", 1.0)]])
HIT = Hit(1, 0.0, "/x/rules.pdf", "Rules", "Hours", 2, "The cafe shuts at six every day. Dogs stay outside.", ["words"])


def plan(kind, table=0, row="", answer="The cafe shuts at six.", series=()):
    return {"table": table, "kind": kind, "view": ask.KINDS[kind], "series": list(series), "row": row, "title": "T", "answer": answer, "found": True}


def shown(p, question, hits=(), tables=(), **more):
    messages, meta = pipeline.answer("s", p, question, list(hits), list(tables), **more)
    return messages[0]["createSurface"]["components"], meta


@pytest.mark.parametrize("question, short", [
    ("When does the cafe open?", ""),
    ("How long does the course last?", "every spring"),
    ("What does the badge cost?", "badge"),
    ("Which school is it?", "the school"),
])
def test_a_related_fact_is_not_an_answer(question, short):
    assert doubt.missing(question, short)


@pytest.mark.parametrize("question, short", [
    ("When does the cafe shut?", "six"),
    ("How long is the break?", "half an hour"),
    ("How much is a helmet?", "lent at no extra cost"),
    ("How many can I borrow?", "unlimited"),
    ("Can I bring my dog?", "dogs stay outside"),
    ("Is the badge free?", "free"),
    ("Which is cheaper, the rose or the fern?", "the fern"),
    ("Who keeps the keys?", "Ada Holt"),
])
def test_a_real_answer_is_let_through(question, short):
    assert doubt.missing(question, short) is None


def test_the_reader_is_told_and_sees_the_closest_text():
    comps, _ = shown(plan("rule, term or explanation"), "When does the cafe open?", [HIT], find=lambda *_: "")
    assert any(c["component"] == "Alert" for c in comps)
    assert "shuts at six" in next(c for c in comps if c["id"] == "closest")["text"]


def test_a_bare_answer_outweighs_the_quick_check():
    comps, _ = shown(plan("rule, term or explanation"), "When does the cafe shut?", [HIT], covered="no", find=lambda *_: "six")
    assert not any(c["component"] == "Alert" for c in comps)


def test_a_reply_that_was_cut_off_does_not_hide_the_answer(monkeypatch):
    def cut(*_):
        raise json.JSONDecodeError("cut", "", 0)
    monkeypatch.setattr(doubt, "fill_form", cut)
    comps, _ = shown(plan("rule, term or explanation"), "When does the cafe shut?", [HIT], find=lambda *a: doubt.find(None, *a))
    assert not any(c["component"] == "Alert" for c in comps)


def test_the_big_figure_is_the_one_the_answer_gives():
    comps, _ = shown(plan("one single figure", 1, "Roof", "The roof cost £900."), "What did the roof cost?", tables=[ROOF], find=lambda *_: "£900", pick=lambda *_: pytest.fail("no need to ask"))
    assert next(c for c in comps if c["component"] == "Metric")["value"] == "£900"


def test_a_chart_is_not_asked_for_a_bare_answer():
    shown(plan("compare categories", 1, series=["Spend"], answer=""), "Compare the repairs", tables=[ROOF], find=lambda *_: pytest.fail("asked without a reason"))


def test_a_question_that_ends_as_a_chart_is_treated_as_one():
    stages = Table(1, "a.pdf", 1, "From visit to sale", ["Step", "People"], [[num(a, None), num(str(n), float(n))] for a, n in (("Visited", 90), ("Asked", 40), ("Bought", 12))])
    comps, _ = shown(plan("one single figure", 1, "Bought", "12 people bought.", ["People"]), "How many visitors end up buying, and where do we lose them?", tables=[stages], find=lambda *_: "at the first step")
    assert not any(c["component"] == "Alert" for c in comps)


def test_a_doubt_still_counts_after_a_bare_answer():
    comps, _ = shown(plan("one single figure", 1, "Gate", "The gate cost £150."), "What do our lawyers cost?", tables=[ROOF], find=lambda *_: "£150", retry=lambda *_: False)
    assert any(c["component"] == "Alert" for c in comps)


def test_a_weekday_is_not_an_unknown_name():
    assert doubt.doubt(plan("rule, term or explanation", answer="At six."), "When does the cafe shut on a Tuesday?", [HIT], []) is None
