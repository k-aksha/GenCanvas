"""The column question and the proof step: when they are asked, and what each reply does to the answer."""
import pytest

from gencanvas import ask, columns, doubt, pipeline
from gencanvas.tables import Table
from gencanvas.rag_pipeline.search import Hit

num = lambda text, n, unit="": (text, n, unit)
table = lambda head, *rows, title="Heating": Table(1, "a.pdf", 1, title, head, [[num(r[0], None), *r[1:]] for r in rows])
BILLS = table(["Quarter", "Oil litres", "Cost"], *[(q, num(str(o), float(o)), num(f"${c}", float(c), "$")) for q, o, c in (("Q1", 900, 1350), ("Q2", 400, 640), ("Q3", 150, 250))])
GRID = table(["Day", "Morning", "Noon", "Evening", "Night"], *[(d, *[num(str(n + i), float(n + i)) for i in range(4)]) for d, n in (("Mon", 3), ("Tue", 5), ("Wed", 8), ("Thu", 2))], title="Visits")
HIT = Hit(1, 0.0, "/x/rules.pdf", "Rules", "Hours", 2, "The tea room closes at five every day.", ["words"])


def plan(kind="change over time", t=1, series=(), answer="It went up.", found=True):
    return {"table": t, "kind": kind, "view": ask.KINDS[kind], "series": list(series), "row": "", "title": "T", "answer": answer, "found": found}


def drawn(messages):
    body = messages[0]["createSurface"]
    return {s["name"] for s in body["dataModel"].get("series", [])}, body["components"]


def test_the_picked_column_replaces_the_one_the_model_planned():
    messages, _ = pipeline.answer("s", plan(series=["Oil litres"]), "How did the bill change?", [], [BILLS], pick=lambda *_: ["Cost"])
    assert drawn(messages)[0] == {"Cost"}


def test_two_kinds_of_figure_get_a_scale_each():
    messages, _ = pipeline.answer("s", plan(series=["Oil litres"]), "Show oil and cost", [], [BILLS], pick=lambda *_: ["Oil litres", "Cost"])
    chart = next(c for c in drawn(messages)[1] if c["component"] == "ComboChart")
    assert chart.get("barUnit", "") != chart.get("lineUnit", "")  # a plain count has no unit


@pytest.mark.parametrize("p, t", [(plan(found=False), BILLS), (plan("rule, term or explanation"), BILLS), (plan("compare categories"), GRID)])
def test_the_model_is_not_asked_when_there_is_nothing_to_choose(monkeypatch, p, t):
    monkeypatch.setattr(columns, "fill_form", lambda *a: pytest.fail("asked without a reason"))
    assert columns.pick(None, "How busy are we?", p, [], [t]) is None


TEXT = plan("rule, term or explanation", 0, answer="The tea room closes at five.")


def test_a_proven_answer_is_shown():
    messages, _ = pipeline.answer("s", TEXT, "When does the tea room close?", [HIT], [], covered="no", prove=lambda *_: (True, None))
    assert "Alert" not in [c["component"] for c in drawn(messages)[1]]


def test_an_unproven_answer_is_held_back_and_shows_the_closest_text():
    messages, _ = pipeline.answer("s", TEXT, "When does it open?", [HIT], [], covered="no", prove=lambda *_: (False, ("The tea room closes at five every day.", HIT)))
    comps = drawn(messages)[1]
    assert any(c["component"] == "Alert" for c in comps)
    assert "closes at five" in next(c for c in comps if c["id"] == "closest")["text"]


@pytest.mark.parametrize("quote, stands", [("The tea room closes at five", True), ("The tea room closes at nine", False), ("", False)])
def test_a_quote_counts_only_if_the_document_really_says_it(monkeypatch, quote, stands):
    monkeypatch.setattr(doubt, "fill_form", lambda *a: {"wanted": "w", "quote": quote, "gives": "g", "stated": True})
    assert doubt.prove(None, "When does it close?", "At five.", [HIT], [])[0] is stands


def test_without_a_yes_the_quote_does_not_count(monkeypatch):
    monkeypatch.setattr(doubt, "fill_form", lambda *a: {"wanted": "w", "quote": "The tea room closes at five", "gives": "g", "stated": False})
    assert doubt.prove(None, "When does it open?", "At five.", [HIT], [])[0] is False
