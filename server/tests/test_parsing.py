"""Reading files. Every expected value is what a person would read off the page, decided before the code was run."""
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.parse import parse
from gencanvas.rag_pipeline.service import Service
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.pdfgen import canvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from gencanvas.api import create_app
from gencanvas.tables import TableStore, extract, parse_number

S = getSampleStyleSheet()
GRID = TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey)])


def ruled(rows, **k):
    t = Table(rows, **k)
    t.setStyle(GRID)
    return t


def pdf(path, *body):
    SimpleDocTemplate(str(path), pagesize=A4).build(list(body))
    return path


@pytest.fixture
def site(tmp_path):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())
    return TestClient(create_app(tmp_path / "data", svc, lambda *a: None))


def send(site, name, body):
    return site.post("/api/documents", files={"file": (name, body)})


# --- figures ------------------------------------------------------------------------------

@pytest.mark.parametrize("text,value,unit", [
    ("1,234.56", 1234.56, ""), ("$1,200", 1200, "$"), ("12.5%", 12.5, "%"), ("0", 0, ""),
    ("-500", -500, ""), ("-$500", -500, "$"), ("$-500", -500, "$"), ("($1,200)", -1200, "$"), ("(12%)", -12, "%"),
    ("+8%", 8, "%"), ("$1.2m", 1_200_000, "$"), ("£3bn", 3e9, "£"), ("₹1,20,000", 120_000, "₹"),
    ("1,200 €", 1200, "€"), ("¥5,000", 5000, "¥"),
])
def test_a_printed_figure_is_read_as_its_value(text, value, unit):
    assert parse_number(text) == (pytest.approx(value), unit)


@pytest.mark.parametrize("text", ["", "-", "—", "n/a", "Q1", "INV-104", "10-12", "01/02/2025", "3.5x", "about 40", "1.2.3"])
def test_text_that_is_not_one_figure_is_not_charted(text):
    assert parse_number(text) is None


def test_a_continental_figure_is_never_read_as_another_number():
    got = parse_number("1.234,56")  # one thousand two hundred and thirty-four, and a bit
    assert got is None or got[0] == pytest.approx(1234.56)


# --- tables in PDFs ------------------------------------------------------------------------

def test_every_cell_lands_in_its_own_row_and_column(tmp_path):
    rows = [["Clinic", "Visits", "Cost"], ["Ashford", "1,204", "$40,110"], ["Brill", "987", "$31,020"], ["Corby", "1,530", "$52,900"]]
    page, title, grid = extract(pdf(tmp_path / "a.pdf", Paragraph("Clinics in 2025", S["Heading3"]), ruled(rows)))[0]
    assert (page, title, grid) == (1, "Clinics in 2025", rows)


def test_two_tables_on_one_page_keep_their_own_titles(tmp_path):
    a, b = [["Crop", "Tons"], ["Oats", "40"], ["Rye", "22"]], [["Barn", "Cows"], ["East", "31"], ["West", "28"]]
    got = extract(pdf(tmp_path / "a.pdf", Paragraph("Harvest", S["Heading3"]), ruled(a), Spacer(1, 30), Paragraph("Herd", S["Heading3"]), ruled(b)))
    assert [(t, g) for _, t, g in got] == [("Harvest", a), ("Herd", b)]


def test_words_wrapped_inside_a_cell_are_one_cell(tmp_path):
    rows = [["Item", "Pounds"], [Paragraph("Repairs to the north roof and the gutters above the old kitchen", S["BodyText"]), "900"], ["Paint", "120"]]
    grid = extract(pdf(tmp_path / "a.pdf", ruled(rows, colWidths=[120, 60])))[0][2]
    assert grid[1] == ["Repairs to the north roof and the gutters above the old kitchen", "900"]


@pytest.mark.parametrize("repeat", [0, 1], ids=["heading printed once", "heading printed on every page"])
def test_a_table_that_runs_over_the_page_loses_no_rows(tmp_path, repeat):
    rows = [["Ticket", "Hours"], *[[f"T{i}", str(i)] for i in range(1, 91)]]
    store = TableStore(tmp_path / "t.db")
    store.replace_document("a", extract(pdf(tmp_path / "a.pdf", ruled(rows, repeatRows=repeat))))
    stored = [(r[0][0], r[1][1]) for t in store.all() for r in t.rows]
    assert stored == [(f"T{i}", float(i)) for i in range(1, 91)]


def test_one_missing_figure_does_not_hide_the_rest_of_the_column(tmp_path):
    store = TableStore(tmp_path / "t.db")
    store.replace_document("a", [(1, "Rain", [["Month", "Millimetres"], ["Jan", "81"], ["Feb", "n/a"], ["Mar", "64"]])])
    assert store.all()[0].numeric_columns() == [1]


def test_prose_in_a_box_is_not_a_table(tmp_path):
    assert extract(pdf(tmp_path / "a.pdf", ruled([[Paragraph("Please lock the side gate when you leave.", S["BodyText"])]]))) == []


# --- text ----------------------------------------------------------------------------------

def test_each_page_keeps_its_number(tmp_path):
    blocks = parse(pdf(tmp_path / "a.pdf", Paragraph("Otters live here.", S["BodyText"]), PageBreak(), Paragraph("Badgers live there.", S["BodyText"])))
    assert [(b.page, w in b.text) for b, w in zip(blocks, ("Otters", "Badgers"))] == [(1, True), (2, True)]


def test_a_file_saved_by_windows_notepad_keeps_its_letters(tmp_path):
    f = tmp_path / "a.txt"
    f.write_bytes("Café lunch costs £12 at Zoë’s".encode("cp1252"))
    assert parse(f)[0].text == "Café lunch costs £12 at Zoë’s"


def test_an_invisible_mark_at_the_start_does_not_hide_the_first_heading(site):
    assert send(site, "a.md", b"\xef\xbb\xbf# Parking\n\nUse the rear car park.").status_code == 200
    got = site.get("/api/documents/search", params={"q": "parking"}).json()
    assert list(got.values())[0]["count"] == 1
    svc_doc = site.get("/api/documents").json()[0]
    assert svc_doc["chunks"] == 1


@pytest.mark.parametrize("name,body", [("broken.pdf", b"%PDF-1.4 this is not really a pdf"), ("blank.txt", b"  \n \n")])
def test_a_file_that_cannot_be_read_says_so_and_is_not_listed(site, name, body):
    r = send(site, name, body)
    assert 400 <= r.status_code < 500 and name in r.json()["detail"]
    assert site.get("/api/documents").json() == []


def test_a_scanned_page_is_refused_not_added_empty(site, tmp_path):
    c = canvas.Canvas(str(tmp_path / "scan.pdf"))
    c.rect(80, 80, 300, 500, fill=1)
    c.save()
    assert 400 <= send(site, "scan.pdf", (tmp_path / "scan.pdf").read_bytes()).status_code < 500
    assert site.get("/api/documents").json() == []


def test_a_locked_pdf_is_refused_with_a_reason(site, tmp_path):
    c = canvas.Canvas(str(tmp_path / "locked.pdf"), encrypt="secret")
    c.drawString(80, 700, "Salaries")
    c.save()
    r = send(site, "locked.pdf", (tmp_path / "locked.pdf").read_bytes())
    assert 400 <= r.status_code < 500 and any(w in r.json()["detail"].lower() for w in ("password", "encrypt", "locked"))


def test_a_new_version_of_a_file_replaces_the_old_one_everywhere(site, tmp_path):
    for word, tons in (("maples", "40"), ("birches", "55")):
        f = pdf(tmp_path / "trees.pdf", Paragraph(f"We planted {word}.", S["BodyText"]), ruled([["Wood", "Tons"], ["North", tons], ["South", "9"]]))
        assert send(site, "trees.pdf", f.read_bytes()).status_code == 200
    docs = site.get("/api/documents").json()
    assert len(docs) == 1 and len(docs[0]["tables"]) == 1
    count = lambda q: sum(h["count"] for h in site.get("/api/documents/search", params={"q": q}).json().values())
    assert (count("maples"), count("birches")) == (0, 1)
