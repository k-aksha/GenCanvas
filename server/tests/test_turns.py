"""The promise: a question never waits for a whole file. It waits for one small batch at most, and meanwhile it sees
every document whole: the old version or the new one, never a mix. The model still does one thing at a time."""
import threading
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from gencanvas.api import create_app
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service
from gencanvas.turns import Turns


def book(word, chapters=60):
    return "\n\n".join(f"# Chapter {i}\n\n" + f"The {word} stands by gate {i}. " * 40 for i in range(chapters)).encode()


class Model:
    """Stands in for both models, and notices when two jobs run at once."""

    def __init__(self):
        self.name, self.inner, self.batch_time, self.fail_after = "hash-256", HashEmbedder(), 0.0, None
        self.busy, self.clashes, self.batches, self.lock = 0, 0, 0, threading.Lock()

    def job(self, seconds):
        with self.lock:
            self.busy += 1
            self.clashes += self.busy > 1
        time.sleep(seconds)
        with self.lock:
            self.busy -= 1

    def embed(self, texts):
        self.job(self.batch_time * len(texts) / 16 if len(texts) > 1 else 0)
        if len(texts) > 1:
            self.batches += 1
            if self.fail_after is not None and self.batches > self.fail_after:
                raise RuntimeError("Cannot reach Ollama")
        return self.inner.embed(texts)

    def plan(self, model, question, hits, tables):
        self.job(0.05)
        return {"found": True, "view": "Text", "table": 0, "series": [], "row": "", "title": "T", "answer": hits[0].text.split(".")[0] + ".", "kind": ""}


@pytest.fixture
def model():
    return Model()


@pytest.fixture
def c(tmp_path, model):
    svc = Service(replace(Config.from_env(), home=tmp_path / "rag_pipeline"), model)
    return TestClient(create_app(tmp_path, svc, model.plan), raise_server_exceptions=False)


def send(c, name, body):
    c.post("/api/uploads", files={"files": (name, body)})


def until(what, seconds=20):
    end = time.time() + seconds
    while not (got := what()):
        assert time.time() < end, "took too long"
        time.sleep(0.005)
    return got


def reading(c, least=1):
    """Waits until the file is properly under way."""
    until(lambda: any(j["state"] == "reading" and j["stage"] == "Making it searchable" and j["percent"] >= least for j in c.get("/api/uploads").json()))


def done(c):
    until(lambda: all(j["state"] == "failed" for j in c.get("/api/uploads").json()))
    return c.get("/api/uploads").json()


def said(c, question="Where does it stand?"):
    r = c.post("/api/ask", json={"question": question})
    assert r.status_code == 200, r.text
    return r.text


def test_a_question_does_not_wait_for_the_file(c, model):
    c.post("/api/documents", files={"file": ("small.md", b"# Small\n\nThe heron stands by the pond.")})
    model.batch_time = 0.2
    send(c, "book.md", book("walrus"))
    reading(c)
    t = time.time()
    assert "heron" in said(c, "Where does the heron stand?")
    assert time.time() - t < 1.0
    assert c.get("/api/uploads").json(), "the file was already finished, so this proved nothing"
    assert done(c) == []
    assert "walrus" in said(c, "Where does the walrus stand?")
    assert model.clashes == 0


def test_the_file_is_whole_afterwards_however_often_it_was_interrupted(c, model, tmp_path):
    c.post("/api/documents", files={"file": ("small.md", b"# Small\n\nThe heron stands by the pond.")})
    send(c, "plain.md", book("walrus")); done(c)
    model.batch_time = 0.1
    send(c, "busy.md", book("walrus"))
    reading(c)
    asked = 0
    while c.get("/api/uploads").json():
        asked += 1
        said(c, f"Where does it stand by gate {asked}?")  # a new question each time, since a repeated one is not worked out again
    assert asked >= 3
    docs = {d["name"]: d["chunks"] for d in c.get("/api/documents").json()}
    assert docs["busy.md"] == docs["plain.md"] > 50
    found = c.get("/api/documents/search", params={"q": "walrus"}).json()
    assert len(found) == 2 and len({f["count"] for f in found.values()}) == 1
    assert model.clashes == 0


def test_until_a_new_version_is_ready_the_old_one_is_seen_whole(c, model):
    c.post("/api/documents", files={"file": ("book.md", b"# Old\n\nThe heron stands by the pond.")})
    model.batch_time = 0.2
    send(c, "book.md", book("walrus"))
    reading(c)
    r = said(c)
    assert "heron" in r and "walrus" not in r
    assert "0" in str(c.post("/api/ask", json={"question": "How many times is walrus mentioned?"}).json()["messages"]) and not c.get("/api/documents/search", params={"q": "walrus"}).json()
    assert c.get("/api/uploads").json()
    done(c)
    assert "walrus" in said(c) and not c.get("/api/documents/search", params={"q": "heron"}).json()
    assert len(c.get("/api/documents").json()) == 1


def test_a_failure_halfway_leaves_the_old_version_and_nothing_of_the_new(c, model, tmp_path):
    c.post("/api/documents", files={"file": ("book.md", b"# Old\n\nThe heron stands by the pond.")})
    model.batches, model.fail_after = 0, 2
    send(c, "book.md", book("walrus"))
    assert "Ollama" in done(c)[0]["error"]
    model.fail_after = None
    assert "heron" in said(c) and not c.get("/api/documents/search", params={"q": "walrus"}).json()
    assert (tmp_path / "uploads" / "book.md").read_bytes().startswith(b"# Old")
    assert list((tmp_path / "incoming").iterdir()) == []


def test_removing_another_document_does_not_wait_for_the_file_either(c, model):
    c.post("/api/documents", files={"file": ("small.md", b"# Small\n\nThe heron stands by the pond.")})
    model.batch_time = 0.2
    send(c, "book.md", book("walrus"))
    reading(c)
    t = time.time()
    assert c.delete(f"/api/documents/{c.get('/api/documents').json()[0]['id']}").status_code == 204
    assert time.time() - t < 1.0 and c.get("/api/uploads").json()
    done(c)
    assert [d["name"] for d in c.get("/api/documents").json()] == ["book.md"]


def test_adding_the_same_file_again_does_not_index_it_again(c, model):
    send(c, "book.md", book("walrus")); done(c)
    before = model.batches
    send(c, "book.md", book("walrus")); assert done(c) == []
    assert model.batches == before and c.get("/api/documents").json()[0]["chunks"] > 50


# --- the order itself
def queue_up(turns, order, name, job, last=0.02):
    def run():
        with job:
            order.append(name)
            time.sleep(last)
    t = threading.Thread(target=run); t.start(); time.sleep(0.02)
    return t


def test_people_go_first_and_in_the_order_they_came():
    turns, order = Turns(), []
    with turns:
        ts = [queue_up(turns, order, n, turns.background if n == "file" else turns) for n in ("file", "a", "b", "c")]
    [t.join(5) for t in ts]
    assert order[:3] == ["a", "b", "c"] and order[3] == "file"


def test_a_steady_stream_of_questions_cannot_stop_a_file_for_ever():
    turns, order = Turns(), []
    with turns:
        ts = [queue_up(turns, order, n, turns.background if n == "file" else turns) for n in ("file", *range(10))]
    [t.join(5) for t in ts]
    assert len(order) == 11 and order.index("file") < 10


def test_a_failed_job_gives_its_turn_back():
    turns = Turns()
    for job in (turns, turns.background):
        with pytest.raises(ValueError):
            with job:
                raise ValueError
    with turns:
        assert turns.busy()
    assert not turns.busy()


def test_progress_only_goes_up_and_follows_the_work(c, model):
    model.batch_time = 0.1
    send(c, "book.md", book("walrus"))
    seen = []
    while jobs := c.get("/api/uploads").json():
        seen.append(jobs[0]["percent"])
        time.sleep(0.01)
    assert seen == sorted(seen) and len(set(seen)) >= 5 and max(seen) < 100
