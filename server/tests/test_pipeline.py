"""The harness where it joins the app: between the model's plan and the drawn answer."""
import pytest

from gencanvas import ask, pipeline
from gencanvas.tables import Table

num = lambda text, n, unit="": (text, n, unit)
COSTS = Table(1, "a.pdf", 1, "Costs 2025", ["Cost", "Amount"], [[num(a, None), num(f"${n}", float(n), "$")] for a, n in (("Rent", 40), ("Wages", 90), ("Power", 20))])
MONTHS = Table(2, "a.pdf", 1, "Repairs", ["Item", "Jan", "Feb"], [[num("Repair cost", None), num("$5", 5.0, "$"), num("$8", 8.0, "$")], [num("Repairs done", None), num("2", 2.0), num("3", 3.0)]])
WORK = Table(3, "a.pdf", 1, "Work finished", ["Job", "Done"], [[num("Roof", None), num("55%", 55.0, "%")], [num("Lift", None), num("90%", 90.0, "%")]])


def plan(kind, table=1, series=(), row="", answer="Rent is the figure.", found=True):
    return {"table": table, "kind": kind, "view": ask.KINDS[kind], "series": list(series), "row": row, "title": "T", "answer": answer, "found": found}


def draw(p, question, tables=(COSTS,), retry=None, **more):
    messages, meta = pipeline.answer("s", p, question, [], list(tables), retry=retry, **more)
    return [c["component"] for c in messages[0]["createSurface"]["components"]], meta


def never(*_):
    raise AssertionError("asked the model again without a reason")


def test_a_view_the_table_cannot_carry_is_replaced_and_noted():
    kinds, meta = draw(plan("amount and percentage together", series=["Rent", "Wages", "Power"]), "What makes up our costs?")
    assert "PieChart" in kinds and meta["notes"]


def test_a_good_answer_is_not_asked_again():
    kinds, _ = draw(plan("one single figure", row="Rent"), "What did rent cost?", retry=never)
    assert "Metric" in kinds


@pytest.mark.parametrize("stands", [True, False])
def test_a_doubted_answer_is_asked_again_once(stands):
    asked = []
    kinds, meta = draw(plan("one single figure", row="Rent"), "What do we pay our lawyers?", retry=lambda *a: asked.append(a) or stands)
    assert len(asked) == 1 and "Rent" in asked[0][0]
    assert ("Alert" in kinds) is not stands
    assert any("held back" in n for n in meta["notes"]) is not stands


def test_without_a_way_to_ask_the_answer_stays():
    assert "Alert" not in draw(plan("one single figure", row="Rent"), "What do we pay our lawyers?")[0]


def test_a_swapped_row_and_column_are_put_right_before_any_doubt():
    messages, _ = pipeline.answer("s", plan("one single figure", 2, ["Repair cost"], "Feb", "Repair cost was $8."), "What was the repair cost in Feb?", [], [MONTHS], retry=never)
    assert next(c for c in messages[0]["createSurface"]["components"] if c["component"] == "Metric")["value"] == "$8"


def test_extras_can_be_left_out():
    p = plan("one single figure", 3, ["Done"], "Roof", "Roof is 55% done.")
    assert "Progress" in draw(p, "How much of the roof is done?", [WORK])[0]
    assert "Progress" not in draw(p, "How much of the roof is done?", [WORK], parts=("fix", "doubt"))[0]
