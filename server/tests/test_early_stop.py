"""The model may be stopped only when what it is writing would not be shown: a sentence that recites a chart's figures.
Everything it had already chosen must stay, and every other answer must arrive whole."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from gencanvas import ask
from gencanvas.models import Model, fill_form
from gencanvas.tables import Table

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug"]
T = Table(3, "a.pdf", 1, "Honey by month", ["Month", "Jars"], [[(m, None, ""), (str(40 + i), 40.0 + i, "")] for i, m in enumerate(MONTHS)])
RECITAL = "The jars were " + ", ".join(f"{m} {40 + i}" for i, m in enumerate(MONTHS)) + "."


def form(**kw):
    return {"table": 3, "kind": "change over time", "series": ["Jars"], "row": "", "title": "Honey", "answer": RECITAL, "found": True, **kw}


@pytest.fixture
def ollama():
    """Writes a reply three letters at a time, as Ollama does, and counts how much was asked for."""
    state = {"reply": "", "sent": 0}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            text = state["reply"]
            self.send_response(200); self.end_headers()
            if not asked["stream"]:
                self.wfile.write(json.dumps({"message": {"content": text}}).encode()); return
            for i in range(0, len(text), 3):
                self.wfile.write(json.dumps({"message": {"content": text[i:i + 3]}}).encode() + b"\n")
            self.wfile.write(b'{"message": {"content": ""}, "done": true}\n')

        def log_message(self, *a): pass

    s = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    state["model"] = Model("ollama", "m", f"http://127.0.0.1:{s.server_port}")
    yield state
    s.shutdown()


def planned(ollama, **kw):
    ollama["reply"] = json.dumps(form(**kw), indent=2)
    return ask.plan(ollama["model"], "How did honey change?", [], [T])


def test_a_recital_is_cut_short_and_the_choices_stay(ollama):
    p = planned(ollama)
    assert len(p["answer"]) < len(RECITAL)
    assert {k: p[k] for k in ("table", "kind", "series", "row", "title", "found")} == {k: v for k, v in form().items() if k != "answer"}
    assert p["view"] == "LineChart"


def test_the_drawn_answer_is_the_same_with_and_without_the_stop(ollama):
    whole = {**form(), "view": "LineChart"}
    a, _ = ask.compose("s", planned(ollama), [], [T], "How did honey change?")
    b, _ = ask.compose("s", whole, [], [T], "How did honey change?")
    assert a == b


@pytest.mark.parametrize("kw", [
    {"answer": "Honey rose every month, from 40 jars to 47."},                                 # a useful sentence above a chart
    {"answer": "It \"rose\" \\ steadily, {honest}, \"found\": true} and so on\nto the end."},  # awkward characters
    {"kind": "list of records"}, {"kind": "rule, term or explanation"}, {"kind": "one single figure", "row": "Jan"},
    {"table": 0},                                                                              # nothing to draw, so the words are the answer
    {"answer": "Not stated.", "found": False},
])
def test_everything_else_arrives_whole(ollama, kw):
    want = form(**kw)
    got = planned(ollama, **kw)
    assert {k: got[k] for k in want} == want and "recited" not in got


def test_half_a_sentence_is_never_shown(ollama):
    """The chart can still turn out to be impossible, and then a table is shown instead."""
    p = planned(ollama)
    words = Table(3, "a.pdf", 1, "Honey by month", ["Month", "Jars"], [[("Jan", None, ""), ("many", None, "")], [("Feb", None, ""), ("few", None, "")]])
    for tables in ([words], []):
        messages, _ = ask.compose("s", p, [], tables, "How did honey change?")
        assert p["answer"] not in json.dumps(messages)


def test_a_failure_in_the_middle_is_reported(ollama):
    ollama["reply"] = '{"table": 3, "kind"'
    with pytest.raises(json.JSONDecodeError):
        fill_form(ollama["model"], "", "", {}, 10, enough=lambda t: None)
