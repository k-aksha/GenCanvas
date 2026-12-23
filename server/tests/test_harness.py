"""The harness, tested from outside by its promise: show the uploaded figures honestly, fix clear slips, leave good answers alone.

The tables, questions and expected views were written by hand before the first run, by a different author from the harness.
Whether a table holds dates, or parts of a whole, is stated here by hand and never asked of the harness itself.
"""
import copy
import itertools
import sys
from pathlib import Path

import pytest

from gencanvas import ask
from gencanvas.tables import TableStore

TRIAL = Path(__file__).parents[2] / "training"
try:
    from gencanvas import harness
except ImportError:
    sys.path.insert(0, str(TRIAL))
    harness = pytest.importorskip("harness", reason="the harness is not here")

# name: (grid, dates?, columns that are parts of a whole)
GRIDS = {
    "rain": ([["Month", "Rain mm"], ["Jan", "81"], ["Feb", "60"], ["Mar", "64"], ["Apr", "42"], ["May", "39"], ["Jun", "47"]], True, []),
    "wards": ([["Ward", "Beds", "Nurses"], ["Elm", "24", "9"], ["Oak", "30", "14"], ["Ash", "18", "8"], ["Yew", "26", "11"]], False, ["Beds", "Nurses"]),
    "budget": ([["Heading", "Spend"], ["Books", "$4,000"], ["Trips", "$2,500"], ["Sports", "$1,500"], ["Music", "$2,000"], ["Total", "$10,000"]], False, ["Spend"]),
    "temps": ([["Oven", "Average heat"], ["A", "210"], ["B", "195"], ["C", "220"]], False, []),
    "profit": ([["Branch", "Profit"], ["Hove", "$9,000"], ["Lewes", "-$4,000"], ["Rye", "$2,000"]], False, []),
    "pass": ([["Subject", "Pass rate"], ["Maths", "81%"], ["Art", "93%"], ["French", "77%"]], False, []),
    "sales": ([["Quarter", "Revenue", "Margin"], ["Q1", "$200", "20%"], ["Q2", "$240", "22%"], ["Q3", "$230", "19%"], ["Q4", "$300", "25%"]], True, []),
    "hiring": ([["Stage", "People"], ["Applied", "400"], ["Interviewed", "90"], ["Offered", "20"], ["Joined", "14"]], False, []),
    "plots": ([["Plot", "Water", "Yield"], ["P1", "10", "31"], ["P2", "14", "38"], ["P3", "18", "47"], ["P4", "22", "55"], ["P5", "26", "58"]], False, []),
    "wide": ([["Site", "2022", "2023", "2024", "2025"], ["Kiln", "50", "54", "61", "70"], ["Mill", "44", "43", "40", "38"]], True, []),
}


@pytest.fixture(scope="module")
def T(tmp_path_factory):
    store = TableStore(tmp_path_factory.mktemp("h") / "t.db")
    store.replace_document("book.pdf", [(1, name.title(), grid) for name, (grid, _, _) in GRIDS.items()])
    return dict(zip(GRIDS, store.all()))


KIND = {v: k for k, v in ask.KINDS.items()}


def plan(t, view, series=(), row="", answer="See the figures.", found=True):
    return {"table": t.id, "kind": KIND[view], "view": view, "series": list(series), "row": row, "title": "Figures", "answer": answer, "found": found}


# --- good answers are left alone -------------------------------------------------------------

@pytest.mark.parametrize("name,question,view,series,row", [
    ("rain", "How did rainfall develop from January to June?", "LineChart", ["Rain mm"], ""),
    ("wards", "Compare the wards by beds", "BarChart", ["Beds"], ""),
    ("wards", "Compare beds and nurses in each ward", "BarChart", ["Beds", "Nurses"], ""),
    ("budget", "What share of the money goes on each heading?", "PieChart", ["Spend"], ""),
    ("temps", "Which oven runs hottest?", "BarChart", ["Average heat"], ""),
    ("sales", "Show revenue and margin by quarter", "ComboChart", ["Revenue", "Margin"], ""),
    ("hiring", "Where do we lose applicants on the way to joining?", "FunnelChart", ["People"], ""),
    ("plots", "Does more water go with a higher yield?", "ScatterChart", ["Water", "Yield"], ""),
    ("wards", "How many beds does Oak have?", "Metric", ["Beds"], "Oak"),
    ("wide", "How has output at each site changed since 2022?", "LineChart", ["Kiln", "Mill"], ""),
    ("budget", "List what we spent, as a table", "Table", [], ""),
])
def test_a_right_answer_is_not_touched(T, name, question, view, series, row):
    p = plan(T[name], view, series, row)
    got, _ = harness.fix(copy.deepcopy(p), question, [T[name]])
    assert (got["view"], set(got["series"]), got["row"]) == (view, set(series), row)


# --- clear slips are put right ----------------------------------------------------------------

@pytest.mark.parametrize("name,question,wrong,series,views,want", [
    ("rain", "How did rainfall change over the half year?", "PieChart", ["Rain mm"], {"LineChart"}, ["Rain mm"]),
    ("wards", "Compare the wards by nurses", "LineChart", ["Nurses"], {"BarChart"}, ["Nurses"]),
    ("wards", "Compare the number of beds in each ward", "BarChart", ["Beds", "Nurses"], {"BarChart"}, ["Beds"]),
    ("wards", "Compare the number of beds in each ward", "BarChart", ["Elm", "Oak"], {"BarChart"}, ["Beds"]),
    ("wards", "Compare beds across the wards", "ComboChart", ["Beds"], {"BarChart"}, ["Beds"]),
    ("sales", "How did margin move through the year?", "ComboChart", ["Revenue", "Margin"], {"LineChart"}, ["Margin"]),
    ("sales", "How did revenue move through the year?", "BarChart", ["Revenue"], {"LineChart"}, ["Revenue"]),
    ("wide", "How has Mill done since 2022?", "LineChart", ["Kiln", "Mill"], {"LineChart"}, ["Mill"]),
    ("budget", "How is the budget split up?", "BarChart", ["Spend"], {"PieChart"}, ["Spend"]),
    ("temps", "What share of the heat is each oven?", "PieChart", ["Average heat"], {"BarChart", "Table"}, None),
    ("profit", "How is profit split between branches?", "PieChart", ["Profit"], {"BarChart", "Table"}, None),
    ("pass", "Compare pass rates by subject", "PieChart", ["Pass rate"], {"BarChart"}, ["Pass rate"]),
])
def test_a_clear_slip_is_put_right(T, name, question, wrong, series, views, want):
    got, notes = harness.fix(plan(T[name], wrong, series), question, [T[name]])
    assert got["view"] in views and (want is None or got["series"] == want)
    assert notes, "a change must leave a note"


def test_the_row_the_question_names_is_the_one_that_is_read(T):
    got, _ = harness.fix(plan(T["wards"], "Metric", ["Beds"], "Elm"), "How many beds are there in Yew?", [T["wards"]])
    assert (got["view"], got["row"], got["series"]) == ("Metric", "Yew", ["Beds"])


# --- whatever the model says, nothing dishonest is drawn ----------------------------------------

QUESTIONS = ["Tell me about this", "How did it change over time?", "What share does each have?", "Which is highest?", "Is there a link between them?", "How many were there?"]
VIEWS = ["LineChart", "BarChart", "PieChart", "ComboChart", "ScatterChart", "FunnelChart", "Metric", "Table"]


@pytest.mark.parametrize("name", GRIDS)
def test_no_choice_by_the_model_draws_something_misleading(T, name):
    t, (_, dates, parts) = T[name], GRIDS[name]
    figures, faults = {c[1] for r in t.rows for c in r if c[1] is not None}, []
    for view, question, series in itertools.product(VIEWS, QUESTIONS, [[], t.header[1:2], t.header[1:], t.labels[:2]]):
        p = plan(t, view, series, t.labels[0] if view == "Metric" else "")
        kept = copy.deepcopy(p)
        got, _ = harness.fix(p, question, [t])
        case = f"{view} {series} “{question}” -> {got['view']} {got['series']}"
        if p != kept:
            faults.append(f"changed the plan it was given: {case}")
        if any(got[k] != kept[k] for k in ("table", "answer", "found")):
            faults.append(f"changed the table or the answer: {case}")
        if not set(got["series"]) <= {*t.header[1:], *t.labels}:
            faults.append(f"named something not in the table: {case}")
        if got["view"] == "LineChart" and not dates:
            faults.append(f"joined separate things with a line: {case}")
        if got["view"] == "PieChart" and not set(got["series"] or t.header[1:]) <= set(parts):
            faults.append(f"cut a pie from things that are not parts of a whole: {case}")
        messages, _ = ask.compose("s", got, [], [t], question, None)
        drawn = messages[0]["createSurface"].get("dataModel", {})
        numbers = [v for s in drawn.get("series", []) or [] if isinstance(s, dict) for v in s.get("values", []) if isinstance(v, (int, float))]
        if not set(numbers) <= figures:
            faults.append(f"drew a figure that is not in the table: {case}")
    assert not faults, f"{len(faults)} faults, such as:\n" + "\n".join(faults[:6])


# --- small differences that should not matter -----------------------------------------------------

@pytest.mark.parametrize("name,question,view", [("wards", "Compare beds across the wards", "ComboChart"), ("budget", "How is the budget split up?", "BarChart"), ("rain", "How did rainfall change?", "PieChart")])
def test_capitals_punctuation_and_another_table_make_no_difference(T, name, question, view):
    t = T[name]
    base = harness.fix(plan(t, view, t.header[1:2]), question, [t])[0]
    for q, tables in ((question.upper(), [t]), (question.rstrip("?") + " please.", [t]), (question, [T["plots"], t, T["profit"]])):
        assert harness.fix(plan(t, view, t.header[1:2]), q, tables)[0] == base, q


def test_the_order_of_the_rows_does_not_change_the_choice(tmp_path):
    grid = GRIDS["wards"][0]
    out = []
    for i, rows in enumerate(itertools.permutations(grid[1:])):
        store = TableStore(tmp_path / f"{i}.db")
        store.replace_document("a", [(1, "Wards", [grid[0], *rows])])
        t = store.all()[0]
        got = harness.fix(plan(t, "BarChart", ["Beds"]), "Compare the wards by beds", [t])[0]
        out.append((got["view"], tuple(got["series"])))
    assert set(out) == {("BarChart", ("Beds",))}


def test_an_answer_that_was_not_found_stays_not_found(T):
    p = plan(T["wards"], "BarChart", ["Beds"], found=False, answer="The documents do not say.")
    got, _ = harness.fix(copy.deepcopy(p), "How many doctors work in Oak?", [T["wards"]])
    assert got["found"] is False and got["answer"] == p["answer"]
