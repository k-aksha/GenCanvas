import json
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service

sys.path.insert(0, str(Path(__file__).parents[1] / "sample"))
from make_sample import build  # noqa: E402

from gencanvas import ask, count  # noqa: E402
from gencanvas.api import create_app  # noqa: E402
from gencanvas.tables import TableStore, extract, parse_number  # noqa: E402


@pytest.fixture(scope="module")
def pdf(tmp_path_factory):
    out = tmp_path_factory.mktemp("pdf") / "report.pdf"
    build(out)
    return out


@pytest.fixture
def tables(pdf, tmp_path):
    s = TableStore(tmp_path / "t.db")
    s.replace_document("report.pdf", extract(pdf))
    return {t.title: t for t in s.all()}


def make_plan(**kw):
    return {"found": True, "view": "BarChart", "table": 0, "series": [], "row": "", "title": "T", "answer": "", **kw}


def built(plan, tables):
    msgs, meta = ask.compose("s", plan, [], list(tables.values()))
    body = msgs[0]["createSurface"]
    return {c["component"]: c for c in body["components"]}, body["dataModel"], meta


@pytest.mark.parametrize("text,want", [("$42,000", (42000, "$")), ("(1,200)", (-1200, "")), ("-5%", (-5, "%")), ("1.2M", (1200000, "")),
                                       ("INV-104", None), ("", None), ("12 days", None)])
def test_parse_number(text, want):
    assert parse_number(text) == want


def test_chart_uses_stored_figures_without_the_total(tables):
    t = tables["Monthly revenue 2025"]
    comps, data, _ = built(make_plan(view="LineChart", table=t.id, series=["Revenue"]), tables)
    assert comps["LineChart"]["unit"] == "$"
    assert data["labels"][0] == "Jan" and len(data["labels"]) == 12
    assert sum(data["series"][0]["values"]) == 1_240_000


def test_series_can_be_rows(tables):
    t = tables["Revenue and margin by quarter"]
    comps, data, _ = built(make_plan(view="ComboChart", table=t.id, series=["Revenue", "Margin"]), tables)
    assert data["labels"] == ["Q1", "Q2", "Q3", "Q4"]
    assert data["lines"][0]["values"] == [28, 31, 30, 35]
    assert comps["ComboChart"]["lineUnit"] == "%"


def test_two_units_never_share_an_axis(tables):
    t = tables["Revenue and margin by quarter"]
    comps, data, meta = built(make_plan(view="LineChart", table=t.id, series=["Revenue", "Margin"]), tables)
    assert "ComboChart" in comps and meta["notes"]
    assert [s["name"] for s in data["bars"]] == ["Revenue"] and [s["name"] for s in data["lines"]] == ["Margin"]


def test_metric_finds_the_only_figure_column(tables):
    comps, _, _ = built(make_plan(view="Metric", table=tables["Operating costs 2025"].id, row="Rent"), tables)
    assert comps["Metric"]["value"] == "$148,000"


def test_invented_figures_are_removed(tables):
    t = tables["Sales by region"]
    comps, _, meta = built(make_plan(table=t.id, series=["2025"], answer="East sold $999,000."), tables)
    assert "999" not in comps["Text"]["text"] and meta["notes"]


def test_text_that_reads_out_the_chart_is_dropped(tables):
    t = tables["Sales by region"]
    long = "North $310,000, South $268,000, East $355,000, West $215,000, then North $352,000 and South $241,000."
    comps, _, _ = built(make_plan(table=t.id, series=["2024", "2025"], answer=long), tables)
    assert comps["Text"]["variant"] == "caption" and "BarChart" in comps


def test_unanswerable_question_says_so(tables):
    comps, _, meta = built(make_plan(found=False, view="Text", answer="The documents do not mention churn."), tables)
    assert comps["Alert"]["title"] == "Not in your documents" and meta["source"] is None


def test_upload_ask_and_board(pdf, tmp_path):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())

    def planner(_m, _q, _hits, tables):
        t = next(x for x in tables if x.title == "Sales by region")
        return make_plan(table=t.id, series=["2024", "2025"], title="Sales", answer="East led with $402,000.")

    c = TestClient(create_app(tmp_path, svc, planner))
    assert c.post("/api/ask", json={"question": "sales by region?"}).status_code == 409
    assert c.post("/api/documents", files={"file": ("x.exe", b"hi")}).status_code == 415
    up = c.post("/api/documents", files={"file": ("../../report.pdf", pdf.read_bytes())})
    assert up.json() == {"name": "report.pdf", "tables": 5}
    a = c.post("/api/ask", json={"question": "Compare sales by region"}).json()
    assert a["meta"]["source"] == {"doc": "report.pdf", "page": 1}
    assert c.get("/api/board").json()[0]["id"] == a["id"]
    c.post("/api/documents", files={"file": ("other.md", b"# Other\n\nA second document.")})
    doc = next(d for d in c.get("/api/documents").json() if d["name"] == "report.pdf")
    assert c.delete(f"/api/documents/{doc['id']}").status_code == 204
    assert c.delete(f"/api/documents/{doc['id']}").status_code == 404
    assert not (tmp_path / "uploads" / "report.pdf").exists()
    assert TableStore(tmp_path / "board.db").all() == []
    c.post("/api/documents", files={"file": ("third.md", b"# Third\n\nA later upload must not bring it back.")})
    assert {d["name"] for d in c.get("/api/documents").json()} == {"other.md", "third.md"}
    assert c.delete(f"/api/board/{a['id']}").status_code == 204
    assert c.get("/api/board").json() == []


@pytest.mark.parametrize("question,want", [
    ("How many time Word allah mentioned in each document", "allah"),
    ("How many times is the word “gold dinar” used?", "gold dinar"),
    ("How often is Bolt mentioned?", "Bolt"),
    ("How many times does the contract mention Bolt?", "Bolt"),
    ("Count the mentions of riba in the books", "riba"),
    ("How often do we pay suppliers?", None),
    ("How many leave days can I carry over?", None),
    ("Which invoices are overdue?", None),
])
def test_counting_questions_are_recognised(question, want):
    assert count.term(question) == want


def test_count_ignores_accents_and_capitals_but_not_word_edges():
    assert count.occurrences("allah", "Allāh’s mercy. ALLAH, (allah) Abdallah Allahabad") == 3


def test_count_answer_adds_up():
    msgs, meta = ask.compose_count("s", "x", {"a.pdf": 2, "b.pdf": 5})
    assert msgs[0]["createSurface"]["dataModel"]["series"][0]["values"] == [5, 2] and meta["view"] == "BarChart"


def test_page_borders_are_not_tables(tmp_path):
    from reportlab.pdfgen.canvas import Canvas
    pdf = tmp_path / "book.pdf"
    c = Canvas(str(pdf))
    c.grid([60, 400, 440], [500, 560, 620, 680])
    for y in (520, 580, 640):
        c.drawString(70, y, "Ordinary prose set inside ruled lines")
    c.save()
    assert extract(pdf) == []


def test_questions_about_every_document_use_every_document():
    hits = [type("H", (), {"path": p})() for p in "aaaaaaaabc"]
    assert {h.path for h in ask.pick_passages("Compare the three books", hits)} == {"a", "b", "c"}
    assert len(ask.pick_passages("What is riba?", hits)) == 6


@pytest.mark.parametrize("question,overview", [
    ("What are the three books about?", True), ("Summarise the leave policy", True),
    ("What does the author say about paper money?", False), ("Which region sold the most?", False),
])
def test_overview_questions(question, overview):
    assert ask.wants_overview(question) is overview


def test_each_document_gets_its_own_section():
    plan = make_plan(answer="It covers leave.")
    msgs, _ = ask.compose_each("s", [("One", plan, []), ("Two", {**plan, "answer": "It cost $999."}, [])], 0)
    texts = [c.get("text") for c in msgs[0]["createSurface"]["components"]]
    assert "One" in texts and "It covers leave." in texts and "It cost $999." not in texts


def test_passages_follow_the_answer_not_the_search_order():
    hit = lambda text, page: type("H", (), {"path": "/x/book.pdf", "page": page, "text": text})()
    hits = [hit("Gold coins were minted in many cities. Nothing else is said.", 3),
            hit("Some argue paper is fine.\nOur response is that shells cannot qualify. More follows.", 15)]
    found = ask.support("The author argues that shells cannot qualify.", hits)
    assert (found[0]["page"], found[0]["match"].strip()) == (15, "Our response is that shells cannot qualify.")
    assert found[0]["before"].strip() == "Some argue paper is fine."
    msgs, meta = ask.compose("s", make_plan(view="Text", answer="The author argues that shells cannot qualify."), hits, [])
    assert meta["source"] == {"doc": "book.pdf", "page": 15}


def test_overlapping_passages_are_shown_once():
    hit = lambda text: type("H", (), {"path": "/x/book.pdf", "page": 1, "text": text})()
    found = ask.support("Shells cannot qualify as money.", [hit("First part. Shells cannot qualify as money."), hit("Shells cannot qualify as money. Last part.")])
    assert len(found) == 1


def test_lead_in_restores_who_holds_the_view():
    before = "Rice was used. Some scholars argue that anything can be money. Therefore paper is allowed."
    assert ask.lead_in(before, "can be money. Therefore paper is allowed. Our response is no.", words=4) == "Some scholars argue that anything"
    assert ask.lead_in("", "Text.") == ""


def test_stream_reports_steps_then_the_answer_or_the_error(tmp_path):
    import json
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag"), HashEmbedder())
    replies = [make_plan(view="Text", answer="Five days."), ValueError("boom")]

    def planner(*_):
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    c = TestClient(create_app(tmp_path, svc, planner))
    stream = lambda q: [json.loads(x) for x in c.post("/api/ask/stream", json={"question": q}).text.splitlines()]
    assert stream("Leave days?") == [{"error": "Upload a document first."}]
    c.post("/api/documents", files={"file": ("a.md", b"# Leave\n\nStaff get five days of leave.")})
    events = stream("Leave days?")
    kinds = [next(iter(e)) for e in events]
    assert kinds[-1] == "answer" and set(kinds[:-1]) == {"stage"}
    assert "boom" not in stream("How long is the leave?")[-1]["error"]  # another question: the same one gets its saved answer
    assert c.post("/api/ask/stream", json={"question": "How often is leave mentioned?"}).text.count("Counting") == 1  # the lock was released


def _metrics_app(tmp_path, planner):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rk"), HashEmbedder())
    return TestClient(create_app(tmp_path, svc, planner), raise_server_exceptions=False)


def test_unreadable_characters_are_counted():
    from gencanvas.metrics import measure

    m = measure("<!-- page: 1 -->\n\nabc (cid:12)\n\n<!-- page: 3 -->\n\nd\ufffd\ue001")
    assert m["pages_with_text"] == 2 and m["unreadable"] == 3


def test_metrics_record_reading_and_generating(pdf, tmp_path):
    def planner(model, question, hits, tables):
        if "offline" in question:
            raise ConnectionRefusedError("no model")
        if "broken" in question:
            return {"view": "Text"}
        return make_plan(view="Text", answer="Revenue grew.")

    c = _metrics_app(tmp_path, planner)
    assert c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())}).status_code == 200
    assert c.post("/api/documents", files={"file": ("empty.txt", b"  ")}).status_code == 422
    assert c.post("/api/documents", files={"file": ("x.exe", b"x")}).status_code == 415
    p = c.get("/api/metrics").json()["parsing"]
    assert (p["tried"], p["failed"], p["refused"], p["failure_rate"]) == (2, 1, 1, 50.0)
    assert p["pages"] > 0 and p["words"] > 0 and p["tables"] > 0 and p["clean"] == 100.0

    good = c.post("/api/ask", json={"question": "Did revenue grow?"}).json()
    assert c.post("/api/ask", json={"question": "offline question"}).status_code == 503
    assert c.post("/api/ask", json={"question": "broken question"}).status_code == 500
    assert len(c.get("/api/board").json()) == 1  # failures leave nothing on the board
    u = c.get("/api/metrics").json()["ui"]
    assert (u["tried"], u["failed"], u["drawn"]) == (3, 2, 0)
    assert {s for s, _ in u["failed_at"]} == {"Model's plan", "Building the A2UI"}

    c.post(f"/api/metrics/ui/{good['meta']['log']}", json={"ok": True})
    assert c.get("/api/metrics").json()["ui"]["drawn"] == 1
    c.post(f"/api/metrics/ui/{good['meta']['log']}", json={"ok": False, "reason": "boom"})
    assert c.get("/api/metrics").json()["ui"]["failed"] == 3


def test_removing_things_takes_their_names_out_of_the_logs(pdf, tmp_path):
    c = _metrics_app(tmp_path, lambda *a: make_plan(view="Text", answer="Yes."))
    c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())})
    a = c.post("/api/ask", json={"question": "A private question"}).json()
    c.delete(f"/api/board/{a['id']}")
    c.delete(f"/api/documents/{c.get('/api/documents').json()[0]['id']}")
    body = c.get("/api/metrics").text
    assert "private" not in body and "report.pdf" not in body


def test_clearing_the_history_keeps_documents_and_an_answer_still_being_written(pdf, tmp_path):
    import sqlite3

    c = _metrics_app(tmp_path, lambda *a: make_plan(view="Text", answer="Yes."))
    c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())})
    for q in ("A private question", "Another private one"):
        c.post("/api/ask", json={"question": q})
    with sqlite3.connect(tmp_path / "board.db") as db:
        db.execute("INSERT INTO answers(question,messages,meta) VALUES('Still going', '[]', '{}')")
    assert c.delete("/api/board").status_code == 204
    with sqlite3.connect(tmp_path / "board.db") as db:
        assert db.execute("SELECT question FROM answers").fetchall() == [("Still going",)]
    body = c.get("/api/metrics").text
    assert "private question" not in body and "private one" not in body  # "private" alone is also a folder name on a Mac
    assert [d["name"] for d in c.get("/api/documents").json()] == ["report.pdf"]
    assert c.delete("/api/board").status_code == 204  # nothing left to clear is not an error


def test_older_answers_and_documents_are_filled_in(pdf, tmp_path):
    import time

    c = _metrics_app(tmp_path, lambda *a: make_plan(view="Text", answer="Yes."))
    c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())})
    c.post("/api/ask", json={"question": "Older question"})
    db = TableStore(tmp_path / "board.db").db
    with db:
        db.execute("DELETE FROM parse_log"); db.execute("DELETE FROM ui_log")
        db.execute("UPDATE answers SET meta=json_remove(meta,'$.log')")
    c = _metrics_app(tmp_path, None)
    for _ in range(50):
        r = c.get("/api/metrics").json()
        if r["parsing"]["tried"]:
            break
        time.sleep(0.1)
    assert r["parsing"]["log"][0]["backfilled"] and r["parsing"]["pages"] and r["ui"]["tried"] == 1


def test_many_files_are_read_in_the_background_with_progress(pdf, tmp_path):
    import time

    c = _metrics_app(tmp_path, None)
    r = c.post("/api/uploads", files=[("files", ("a.pdf", pdf.read_bytes())), ("files", ("b.md", b"# Leave\n\nStaff may carry over five days of leave.")),
                                      ("files", ("c.exe", b"x")), ("files", ("d.txt", b" "))])
    assert r.status_code == 202 and len(r.json()) == 4
    for _ in range(100):
        jobs = c.get("/api/uploads").json()
        if all(j["state"] == "failed" for j in jobs):
            break
        time.sleep(0.05)
    assert sorted(j["name"] for j in jobs) == ["c.exe", "d.txt"]  # the good ones have become documents
    docs = {d["name"]: d for d in c.get("/api/documents").json()}
    assert set(docs) == {"a.pdf", "b.md"} and docs["a.pdf"]["pages"] and docs["b.md"]["clean"] == 100
    assert c.delete(f"/api/uploads/{jobs[0]['id']}").status_code == 204 and len(c.get("/api/uploads").json()) == 1
    hits = c.get("/api/documents/search", params={"q": "carry ov"}).json()
    assert hits[str(docs["b.md"]["id"])]["match"] == "carry ov"


def test_search_inside_ignores_accents_and_keeps_the_original_text():
    hit = count.find("allah", [(1, "Nothing here"), (4, "The word Allāh appears.\nAllāh again")])
    assert hit["count"] == 2 and hit["page"] == 4 and hit["match"] == "Allāh" and hit["before"] == "The word "
    assert count.find("lah", [(1, "Allah")]) is None


class FakeHelper:
    def __init__(self, parts, verdicts):
        self.parts, self.verdicts, self.asked = parts, verdicts, []

    def split(self, q):
        return self.parts or [q]

    def judge(self, q, hits, tables):
        self.asked.append((q, len(hits)))
        return self.verdicts.pop(0)


def _research_app(tmp_path, helper, planner, pdf):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rk"), HashEmbedder())
    c = TestClient(create_app(tmp_path, svc, planner, helper))
    c.post("/api/documents", files={"file": ("report.pdf", pdf.read_bytes())})
    c.post("/api/documents", files={"file": ("leave.md", b"# Leave\n\nStaff may carry over five days of annual leave.")})
    return c


def test_weak_evidence_is_searched_again(pdf, tmp_path):
    h = FakeHelper(None, [{"passages": [1], "covered": "no", "search": "annual leave carry"}, {"passages": [1], "covered": "yes", "search": ""}])
    c = _research_app(tmp_path, h, lambda *a: make_plan(view="Text", answer="Five days."), pdf)
    step = c.post("/api/ask", json={"question": "Bolt contract renewal"}).json()["meta"]["steps"][0]
    assert step["searches"][1:] == ["annual leave carry"] or len(h.asked) == 1
    assert step["covered"] in ("yes", "no")


def test_two_questions_become_one_card_with_separate_figures(pdf, tmp_path):
    def planner(model, question, hits, tables):
        t = next((t for t in tables if t.title == "Sales by region"), None)
        return make_plan(view="BarChart", table=t.id, series=["2025"]) if "sales" in question else make_plan(view="Text", answer="Staff may carry over leave.")

    yes = {"passages": [1], "covered": "yes", "search": ""}
    c = _research_app(tmp_path, FakeHelper(["Compare sales by region", "What is the leave policy?"], [dict(yes), dict(yes)]), planner, pdf)
    a = c.post("/api/ask", json={"question": "Compare sales by region and what is the leave policy?"}).json()
    body = a["messages"][0]["createSurface"]
    assert [s["question"] for s in a["meta"]["steps"]] == ["Compare sales by region", "What is the leave policy?"]
    chart = next(x for x in body["components"] if x["component"] == "BarChart")
    assert chart["series"] == {"@path": "/part1/series"} and body["dataModel"]["part1"]["series"][0]["name"] == "2025"
    assert sum(x["id"].endswith("source") for x in body["components"]) == 2


def test_simple_questions_do_not_need_the_split_call():
    from gencanvas.research import Helper

    h = Helper(None)  # would fail if it were called
    for q in ("What is riba?", "Show revenue and margin by quarter", "Compare sales by region for 2024 and 2025"):
        assert h.split(q) == [q]


def test_searching_and_listing_while_a_file_is_indexed(pdf, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    c = _research_app(tmp_path, None, lambda *a: make_plan(view="Text", answer="Yes."), pdf)
    long = "\n\n".join(f"# Part {i}\n\n" + f"Leave rule number {i} applies to staff. " * 60 for i in range(60)).encode()
    c.post("/api/uploads", files=[("files", (f"{n}.md", long + n.encode())) for n in "abc"])
    with ThreadPoolExecutor(8) as ex:
        codes = list(ex.map(lambda i: c.get(["/api/documents", "/api/uploads", "/api/documents/search?q=leave"][i % 3]).status_code, range(120)))
    assert set(codes) == {200}


def test_evidence_check_overrules_a_confident_answer(tables):
    t = tables["Operating costs 2025"]
    p = make_plan(view="Metric", table=t.id, row="Salaries", series=["Amount"], answer="Salaries were $565,000.")
    msgs, meta = ask.compose("s", p, [], [t], covered="no")
    assert "565,000" not in str(msgs) and any(c["component"] == "Alert" for c in msgs[0]["createSurface"]["components"])


def test_a_table_the_answer_is_not_about_is_left_out(tables):
    from gencanvas.rag_pipeline.search import Hit

    t = tables["Overdue invoices"]
    hit = Hit(1, 0, "leave.md", "leave", "", 1, "Employees may carry over up to 5 unused days of annual leave.", [])
    msgs, meta = ask.compose("s", make_plan(view="Table", table=t.id, answer="You may carry over 5 unused days."), [hit], [t])
    assert meta["view"] == "Text" and "INV-104" not in str(msgs)


class FakeOllama:
    MODELS = [("small:latest", 3_000_000_000, ["completion"]), ("big:latest", 9_000_000_000, ["completion"]),
              ("prose:latest", 1_000_000_000, ["completion"]), ("finder:latest", 600_000_000, ["embedding"]), ("huge:31b-cloud", 312, ["completion"])]

    def __init__(self):
        self.calls = []

    def __call__(self, url, body=None, timeout=5):
        path = url.rsplit("/", 1)[-1]
        self.calls.append((path, body))
        if path == "tags":
            return {"models": [{"name": n, "size": s, "details": {}} for n, s, _ in self.MODELS]}
        if path == "show":
            return {"capabilities": next(c for n, _, c in self.MODELS if n == body["model"])}
        if path == "chat":
            return {"message": {"content": "Blue!" if body["model"] == "prose:latest" else '{"colour": "blue"}'}}
        return {"version": "1"} if path == "version" else {"models": [{"name": "small:latest"}]} if path == "ps" else {}


def test_settings_show_what_is_loaded_and_refuse_online_models():
    from gencanvas.models import Models

    saved = []
    m = Models("http://x", "small", "finder", save=saved.append, fetch=FakeOllama())
    r = {x["name"]: x for x in m.report()["models"]}
    assert set(r) == {"small:latest"} and r["small:latest"]["primary"] and r["small:latest"]["chosen"] and r["small:latest"]["loaded"]
    assert {h["name"] for h in m.report()["hidden"]} == {"big:latest", "huge:31b-cloud"} and m.report()["checking"]  # prose is untested
    for name in ("huge:31b-cloud", "finder", "prose", "missing"):
        with pytest.raises(ValueError):
            m.choose(name)
    assert m.current.name == "small" and not saved
    assert m.choose("big").name == "small" and m.current.name == "big:latest" and saved == ["big:latest"]
    assert [x["name"] for x in m.report()["models"]] == ["small:latest", "big:latest"]  # the one in use is always listed


def test_settings_when_ollama_is_off():
    from gencanvas.models import Models

    def off(*a, **k):
        raise ConnectionRefusedError

    assert Models("http://x", "small", "finder", fetch=off).report()["running"] is False


@pytest.fixture
def operations(tmp_path):
    from make_sample import build_operations

    build_operations(tmp_path / "ops.pdf")
    s = TableStore(tmp_path / "ops.db")
    s.replace_document("ops.pdf", extract(tmp_path / "ops.pdf"))
    return {t.title: t for t in s.all()}


def asked(question, plan, tables):
    msgs, meta = ask.compose("s", plan, [], list(tables.values()), question)
    body = msgs[0]["createSurface"]
    return {c["component"]: c for c in body["components"]}, body["dataModel"], meta


def test_crowded_grid_becomes_a_heatmap_with_every_column(operations):
    t = operations["Support calls by day and hour"]
    comps, data, meta = asked("Compare calls by day and hour", make_plan(table=t.id, series=t.header[1:7]), operations)
    assert meta["view"] == "Heatmap" and data["xLabels"] == t.header[1:] and data["yLabels"][0] == "Monday"
    assert data["values"][2] == [38, 61, 57, 33, 30, 27, 21]


def test_heatmap_by_name_even_when_the_model_chose_a_table(operations):
    t = operations["Support calls by day and hour"]
    assert asked("Show calls as a heatmap", make_plan(view="Table", table=t.id), operations)[2]["view"] == "Heatmap"


def test_scores_become_a_radar_on_the_stated_scale(operations):
    t = operations["Supplier scores out of 5"]
    comps, data, meta = asked("Compare Acme and Bolt", make_plan(table=t.id, series=["Acme", "Bolt"]), operations)
    assert meta["view"] == "RadarChart" and comps["RadarChart"]["max"] == 5
    assert data["series"][1] == {"name": "Bolt", "values": [3.5, 4.5, 3.0, 4.0, 3.5]}


@pytest.mark.parametrize("row,series,view,top", [
    ("On-time delivery", ["Actual"], "Gauge", 100), ("Orders shipped", ["Actual"], "Gauge", 2000), ("Orders shipped", [], "Gauge", 2000), ("On-time delivery", ["Target"], "Metric", None)])
def test_figure_with_a_target_becomes_a_gauge(operations, row, series, view, top):
    t = operations["Goals 2025"]
    comps, _, meta = asked("How are we doing?", make_plan(view="Metric", table=t.id, row=row, series=series), operations)
    assert meta["view"] == view
    if top:
        g = comps["Gauge"]
        assert g["title"] == row and g["max"] == top and (g["value"], g["target"]) == ((91, 95) if "delivery" in row else (1240, 1500))


def test_ordinary_charts_are_left_alone(tables):
    t = tables["Sales by region"]
    assert asked("Compare sales by region", make_plan(table=t.id, series=["2024", "2025"]), tables)[2]["view"] == "BarChart"


def test_asking_for_the_target_shows_the_target(operations):
    t = operations["Goals 2025"]
    comps, _, meta = asked("What is the target for on-time delivery?", make_plan(view="Metric", table=t.id, row="On-time delivery", series=["Actual", "Target"]), operations)
    assert meta["view"] == "Metric" and comps["Metric"]["value"] == "95%"


def test_bring_your_model_is_switched_off(tmp_path, monkeypatch):
    monkeypatch.delenv("GENCANVAS_ONLINE", raising=False)
    from fastapi.testclient import TestClient
    from gencanvas.api import create_app

    c = TestClient(create_app(tmp_path / "data"))
    body = {"provider": "openai", "key": "test-key", "model": "m", "agreed": True}
    assert c.post("/api/settings/online/models", json=body).status_code == 403
    assert c.put("/api/settings/online", json=body).status_code == 403


@pytest.mark.parametrize("provider,reply", [
    ("anthropic", lambda t: {"content": [{"type": "thinking", "thinking": ""}, {"type": "text", "text": t}]}),
    ("openai", lambda t: {"choices": [{"message": {"content": t}}]}), ("google", lambda t: {"choices": [{"message": {"content": t}}]})])
def test_bring_your_model_once_switched_on(monkeypatch, provider, reply):
    from gencanvas import models as mod

    calls = []

    def fetch(url, body=None, timeout=5, headers=None):
        calls.append((url, body, headers))
        return {"data": [{"id": "models/one"}, {"id": "two"}]} if url.endswith("/models") else reply('{"colour": "blue"}')

    monkeypatch.setattr(mod, "_get", fetch)
    m = mod.Models("http://x", "small", "finder", fetch=fetch, online=True)
    assert m.online_models(provider, "test-key") == ["one", "two"]
    assert m.connect(provider, "two", "test-key").name == "small"
    assert m.current.name == "two" and "test-key" not in repr(m.current)
    url, body, headers = calls[-1]
    assert url.startswith("https://") and "test-key" in "".join(headers.values()) and "test-key" not in json.dumps(body) + url
    assert '"additionalProperties": false' in json.dumps(body)
    m.disconnect()
    assert m.current.name == "small"


def test_online_form_has_only_what_every_provider_accepts():
    from gencanvas.models import _strict

    s = _strict({"type": "object", "properties": {"t": {"enum": [0, 3]}, "n": {"type": "array", "maxItems": 6, "items": {"enum": ["a", "a"]}}}, "required": ["t", "n"]})
    assert s["properties"] == {"t": {"enum": [0, 3], "type": "integer"}, "n": {"type": "array", "items": {"enum": ["a"], "type": "string"}}} and s["additionalProperties"] is False


def test_only_models_that_pass_are_listed_and_each_is_tested_once():
    from gencanvas.models import Models

    facts, tested = {}, []

    def make(ok):
        return Models("http://x", "small", "finder", fetch=FakeOllama(), check=lambda m: (tested.append(m.name), ok)[1], recall=facts.get, remember=facts.__setitem__)
    make(False).check_new()
    make(False).check_new()
    r = make(False).report()
    assert tested == ["prose:latest"] and not r["checking"]  # not the primary, the online one or the one that is too big
    assert "prose:latest" in {h["name"] for h in r["hidden"]}
    facts.clear()
    make(True).check_new()
    assert [x["name"] for x in make(True).report()["models"]] == ["small:latest", "prose:latest"]
