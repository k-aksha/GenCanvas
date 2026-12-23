"""Two promises. Someone waiting sees how many questions are ahead of theirs, and it is true.
And the same question gets its saved answer back only while nothing that could change the answer has changed."""
import json
import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

import gencanvas.api as api
from gencanvas.api import create_app
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service
from gencanvas.turns import Turns


class Planner:
    def __init__(self):
        self.asked, self.gate, self.fail = [], threading.Event(), False
        self.gate.set()

    def __call__(self, model, question, hits, tables):
        self.asked.append(question)
        assert self.gate.wait(10)
        if self.fail:
            raise RuntimeError("Cannot reach Ollama")
        return {"found": True, "view": "Text", "table": 0, "series": [], "row": "", "title": "T", "answer": hits[0].text.split(".")[0] + ".", "kind": ""}


@pytest.fixture
def plan():
    return Planner()


def start(tmp_path, plan):
    return TestClient(create_app(tmp_path, Service(replace(Config.from_env(), home=tmp_path / "rag_pipeline"), HashEmbedder()), plan), raise_server_exceptions=False)


def add(c, name, text):
    assert c.post("/api/documents", files={"file": (name, text.encode())}).status_code == 200


@pytest.fixture
def c(tmp_path, plan):
    c = start(tmp_path, plan)
    add(c, "birds.md", "# Birds\n\nThe heron stands by the pond.")
    return c


def ask(c, q="Where does the heron stand?"):
    r = c.post("/api/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def until(what, seconds=10):
    end = time.time() + seconds
    while not what():
        assert time.time() < end, "took too long"
        time.sleep(0.005)


# --- the place in the queue
def test_each_person_waiting_sees_how_many_questions_are_ahead_and_it_counts_down(c, plan):
    plan.gate.clear()
    seen = {}

    def one(q):
        seen[q] = [json.loads(x) for x in c.post("/api/ask/stream", json={"question": q}).text.splitlines()]
    threads = []
    for i, q in enumerate(("Where is heron one?", "Where is heron two?", "Where is heron three?", "Where is heron four?")):
        threads.append(threading.Thread(target=one, args=(q,))); threads[-1].start()
        until(lambda: len(plan.asked) == 1); time.sleep(0.1)
    plan.gate.set()
    [t.join(10) for t in threads]
    ahead = [[e["stage"] for e in events if "ahead of yours" in e.get("stage", "")] for events in seen.values()]
    assert ahead[0] == []
    assert ahead[1] == ["1 question ahead of yours"]
    assert ahead[2] == ["2 questions ahead of yours", "1 question ahead of yours"]
    assert ahead[3] == ["3 questions ahead of yours", "2 questions ahead of yours", "1 question ahead of yours"]
    assert all("answer" in events[-1] for events in seen.values())


def test_other_work_is_not_called_a_question():
    turns, told = Turns(), []

    def wait():
        with turns.question(told.append):
            pass
    for job in (turns, turns.background):  # removing a document, reading a file
        with job:
            t = threading.Thread(target=wait); t.start(); time.sleep(0.05)
        t.join(5)
    assert told == [0, 0]


def test_a_question_that_does_not_wait_is_told_nothing():
    told = []
    with Turns().question(told.append):
        pass
    assert told == []


def test_someone_whose_connection_breaks_while_waiting_does_not_block_the_rest():
    turns, done = Turns(), []

    def broken(ahead):
        raise ValueError("gone")

    def first():
        with pytest.raises(ValueError):
            with turns.question(broken):
                done.append("never")

    def second():
        with turns.question(lambda n: None):
            done.append("second")
    with turns:
        ts = [threading.Thread(target=f) for f in (first, second)]
        for t in ts:
            t.start(); time.sleep(0.03)
    [t.join(5) for t in ts]
    assert done == ["second"] and not turns.busy()


# --- the saved answer
def test_the_same_question_gets_the_saved_answer_without_the_model(c, plan):
    first = ask(c)
    again = ask(c)
    assert len(plan.asked) == 1
    assert again["id"] == first["id"] and again["messages"] == first["messages"]
    assert again["reused"] and not first.get("reused")
    assert len(c.get("/api/board").json()) == 1


@pytest.mark.parametrize("same", ["where does the heron stand", "  Where  does the heron stand ? ", "WHERE DOES THE HERON STAND?"])
def test_capitals_spaces_and_the_question_mark_do_not_matter(c, plan, same):
    ask(c); ask(c, same)
    assert len(plan.asked) == 1


@pytest.mark.parametrize("other", ["Where does the heron stand by?", "Where did the heron stand?", "Where does the heron stand in 2024?"])
def test_any_other_wording_is_a_new_question(c, plan, other):
    ask(c); ask(c, other)
    assert len(plan.asked) == 2


def test_a_saved_answer_does_not_wait_in_the_queue(c, plan):
    ask(c)
    plan.gate.clear()
    t = threading.Thread(target=ask, args=(c, "Where is the pond?")); t.start()
    until(lambda: len(plan.asked) == 2)
    t0 = time.time()
    assert ask(c)["reused"] and time.time() - t0 < 1
    plan.gate.set(); t.join(5)


def test_two_people_asking_the_same_thing_at_once_cost_one_answer(c, plan):
    plan.gate.clear()
    ts = [threading.Thread(target=ask, args=(c,)) for _ in range(3)]
    [t.start() for t in ts]
    until(lambda: plan.asked); time.sleep(0.1)
    plan.gate.set()
    [t.join(5) for t in ts]
    assert len(plan.asked) == 1 and len(c.get("/api/board").json()) == 1


def test_adding_changing_or_removing_a_document_means_a_new_answer(c, plan):
    ask(c)
    add(c, "fish.md", "# Fish\n\nThe carp swims in the lake.")
    assert not ask(c).get("reused")
    add(c, "birds.md", "# Birds\n\nThe heron stands by the river now.")
    assert not ask(c).get("reused")
    fish = next(d["id"] for d in c.get("/api/documents").json() if d["name"] == "fish.md")
    assert c.delete(f"/api/documents/{fish}").status_code == 204
    last = ask(c)
    assert not last.get("reused") and "river" in json.dumps(last["messages"]) and len(plan.asked) == 4
    assert ask(c)["reused"]


def test_a_document_that_is_put_back_with_other_text_never_brings_an_old_answer(c, plan):
    ask(c)
    c.delete(f"/api/documents/{c.get('/api/documents').json()[0]['id']}")
    assert c.post("/api/ask", json={"question": "Where does the heron stand?"}).status_code == 409  # nothing to answer from
    add(c, "birds.md", "# Birds\n\nThe heron stands by the mill.")
    assert "mill" in json.dumps(ask(c)["messages"])


def test_a_document_changed_during_an_answer_does_not_make_that_answer_count_as_current(c, plan):
    plan.gate.clear()
    t = threading.Thread(target=ask, args=(c,)); t.start()
    until(lambda: plan.asked)
    u = threading.Thread(target=add, args=(c, "birds.md", "# Birds\n\nThe heron stands by the river now.")); u.start()
    time.sleep(0.1)
    plan.gate.set(); t.join(5); u.join(5)
    assert "river" in json.dumps(ask(c)["messages"]) and len(plan.asked) == 2


def test_removing_the_answer_or_clearing_history_means_a_new_one(c, plan):
    c.delete(f"/api/board/{ask(c)['id']}")
    assert not ask(c).get("reused")
    c.delete("/api/board")
    assert not ask(c).get("reused") and len(plan.asked) == 3


def test_an_answer_the_page_could_not_draw_is_not_given_again(c, plan):
    c.post(f"/api/metrics/ui/{ask(c)['meta']['log']}", json={"ok": False, "reason": "no"})
    assert not ask(c).get("reused")


def test_a_failed_question_is_asked_again(c, plan):
    plan.fail = True
    assert c.post("/api/ask", json={"question": "Where does the heron stand?"}).status_code == 503
    plan.fail = False
    assert not ask(c).get("reused")


def test_it_is_kept_over_a_restart_but_not_over_a_new_version_of_the_app(c, plan, tmp_path, monkeypatch):
    ask(c)
    assert ask(start(tmp_path, plan))["reused"]
    monkeypatch.setattr(api, "VERSION", "another")
    assert not ask(start(tmp_path, plan)).get("reused")


def test_another_model_answers_for_itself(tmp_path, plan, monkeypatch):
    monkeypatch.setenv("GENCANVAS_MODEL", "one")
    c = start(tmp_path, plan)
    add(c, "birds.md", "# Birds\n\nThe heron stands by the pond.")
    ask(c)
    monkeypatch.setenv("GENCANVAS_MODEL", "two")
    assert not ask(start(tmp_path, plan)).get("reused")


def test_a_reused_answer_is_not_counted_as_a_new_one_in_the_metrics(c, plan):
    ask(c)
    before = c.get("/api/metrics").json()
    ask(c)
    assert c.get("/api/metrics").json() == before


def test_an_agent_that_may_see_only_some_documents_never_gets_a_saved_answer(c, plan):
    add(c, "secret.md", "# Secret\n\nThe otter hides under the bridge.")
    ids = {d["name"]: d["id"] for d in c.get("/api/documents").json()}
    c.put("/api/agents", json={"on": True})
    key = c.post("/api/agents", json={"name": "A", "documents": [ids["birds.md"]]}).json()["key"]
    q = "Where does the otter hide?"
    assert "bridge" in json.dumps(ask(c, q)["messages"])
    with c:
        r = c.post("/mcp/", headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream", "Host": "localhost:8790"},
                   json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "ask", "arguments": {"question": q}}})
    assert r.status_code == 200, r.text
    assert "bridge" not in r.text and len(plan.asked) == 2
