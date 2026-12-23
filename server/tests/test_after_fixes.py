"""Side effects the fixes of 22 December 2026 must not have: joining separate tables, hiding gaps, losing a good file."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.parse import parse
from gencanvas.rag_pipeline.service import Service
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer
from test_parsing import ruled

from gencanvas import ask
from gencanvas.api import create_app
from gencanvas.tables import TableStore, extract

S = getSampleStyleSheet()
W = {"colWidths": [120, 80]}


def pages(path, *body, footer=None):
    mark = (lambda c, d: c.drawString(72, 40, footer.format(d.page))) if footer else (lambda c, d: None)
    SimpleDocTemplate(str(path)).build(list(body), onFirstPage=mark, onLaterPages=mark)
    return extract(path)


CREWS = [["Crew", "Hours"], *[[f"Crew {i}", str(i)] for i in range(1, 30)]]


@pytest.mark.parametrize("second,title", [
    ([["Crew", "Hours"], ["Crew 1", "90"], ["Crew 2", "80"]], "Hours in 2024"),      # same headings, its own title
    ([["Van", "Miles"], ["Red", "400"], ["Blue", "310"]], None),                    # no title, its own headings
    ([["Crew", "2024"], ["Crew 1", "90"], ["Crew 2", "80"]], None),                 # a year for a heading looks like a figure
], ids=["own title", "own headings", "a year as heading"])
def test_two_separate_tables_are_not_joined(tmp_path, second, title):
    got = pages(tmp_path / "a.pdf", ruled(CREWS, **W), PageBreak(), *([Paragraph(title, S["Heading3"])] if title else []), ruled(second, **W))
    assert [g for _, _, g in got] == [CREWS, second]


def test_a_sentence_after_a_table_ends_it(tmp_path):
    more = [["Crew 30", "7"], ["Crew 31", "8"]]
    got = pages(tmp_path / "a.pdf", ruled(CREWS, **W), Spacer(1, 6), Paragraph("Hours were checked by the site office.", S["BodyText"]), PageBreak(), ruled(more, **W))
    assert got[0][2] == CREWS


@pytest.mark.parametrize("rows", [60, 38, 120])
def test_page_numbers_do_not_break_a_long_table(tmp_path, rows):
    grid = [["Crew", "Hours"], *[[f"Crew {i}", str(i)] for i in range(rows)]]
    got = pages(tmp_path / "a.pdf", Paragraph("All crews", S["Heading3"]), ruled(grid, **W), footer="Site report, page {}")
    assert [(p, t, g) for p, t, g in got] == [(1, "All crews", grid)]


def draw(tmp_path, view, grid, question="Show it", series=()):
    store = TableStore(tmp_path / "t.db")
    store.replace_document("a.pdf", [(1, "Rain", grid)])
    t = store.all()[0]
    kind = {v: k for k, v in ask.KINDS.items()}[view]
    p = {"table": t.id, "kind": kind, "view": view, "series": list(series), "row": "", "title": "Rain", "answer": "See the figures.", "found": True}
    body = ask.compose("s", p, [], [t], question, None)[0][0]["createSurface"]
    return body["components"], body["dataModel"]


@pytest.mark.parametrize("view", ["LineChart", "BarChart"])
def test_a_missing_figure_is_a_gap_that_is_named_and_never_zero(tmp_path, view):
    comps, data = draw(tmp_path, view, [["Month", "Rain"], ["Jan", "81"], ["Feb", "n/a"], ["Mar", "64"]])
    assert data["series"][0]["values"] == [81, None, 64]
    assert any("Feb" in c.get("text", "") for c in comps)


@pytest.mark.parametrize("view", ["PieChart", "FunnelChart", "ScatterChart", "ComboChart"])
def test_no_other_chart_breaks_on_a_missing_figure(tmp_path, view):
    comps, _ = draw(tmp_path, view, [["Site", "Cost", "Rate"], ["A", "$8", "10%"], ["B", "-", "20%"], ["C", "$6", "30%"], ["D", "$2", "5%"]])
    assert not {"PieChart", "FunnelChart"} & {c["component"] for c in comps}


def test_a_column_of_words_or_mostly_blanks_is_not_figures(tmp_path):
    store = TableStore(tmp_path / "t.db")
    store.replace_document("a", [(1, "x", [["Site", "Note", "Sparse"], ["A", "12", "5"], ["B", "closed", "-"], ["C", "9", "-"]])])
    assert store.all()[0].numeric_columns() == []


@pytest.fixture
def site(tmp_path):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())
    return TestClient(create_app(tmp_path / "data", svc, lambda *a: None)), svc, tmp_path / "data"


def test_a_bad_new_version_leaves_the_good_one_as_it_was(site):
    c, svc, data = site
    good = b"# Keys\n\nThe spare key hangs behind the clock."
    put = lambda body: c.post("/api/documents", files={"file": ("keys.md", body)}).status_code
    assert put(good) == 200 and put(b"   ") == 422
    working = svc.embedder.inner.embed
    svc.embedder.inner.embed = lambda texts: (_ for _ in ()).throw(RuntimeError("search model stopped"))
    assert put(b"# Keys\n\nThe spare key is lost.") == 422
    svc.embedder.inner.embed = working
    count = lambda w: sum(h["count"] for h in c.get("/api/documents/search", params={"q": w}).json().values())
    assert (count("clock"), count("lost")) == (1, 0)
    assert (data / "uploads/keys.md").read_bytes() == good and list((data / "incoming").iterdir()) == []
    assert c.post("/api/documents", files={"file": ("other.md", b"Other text.")}).status_code == 200  # reading again must not bring the bad text in
    assert (count("clock"), count("lost")) == (1, 0)


@pytest.mark.parametrize("raw,want", [
    ("naïve café".encode() + b" \xff end", "naïve café \ufffd end"), ("Größe".encode("utf-16"), "Größe"), ("\ufeff# Title".encode(), "# Title"),
])
def test_other_encodings(tmp_path, raw, want):
    (tmp_path / "a.txt").write_bytes(raw)
    assert parse(tmp_path / "a.txt")[0].text == want
