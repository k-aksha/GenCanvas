"""What people are promised: a removed document can come back for 30 days, there is a copy of every day,
what is deleted on purpose is really gone, and no other website can change anything here."""
import json
import time
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from gencanvas.api import create_app
from gencanvas.keep import Backups, Removed, restore
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.service import Service

PLAN = {"found": True, "view": "Text", "table": 0, "series": [], "row": "", "title": "T", "answer": "Nine days."}
TEXT = b"# Leave\n\nStaff get nine days of leave. The walrus is on the crest."
DAY = 86_400


def site(data, **more):
    data.mkdir(exist_ok=True)
    svc = Service(replace(Config.from_env(), home=data / "rag_pipeline"), HashEmbedder())
    return TestClient(create_app(data, svc, lambda *a: dict(PLAN), **more), raise_server_exceptions=False)


def add(c, name="leave.md", body=TEXT):
    assert c.post("/api/documents", files={"file": (name, body)}).status_code == 200


def names(c):
    return sorted(d["name"] for d in c.get("/api/documents").json())


def drop(c, name="leave.md"):
    assert c.delete(f"/api/documents/{next(d['id'] for d in c.get('/api/documents').json() if d['name'] == name)}").status_code == 204


def settle(c):
    for _ in range(200):
        jobs = c.get("/api/uploads").json()
        if all(j["state"] == "failed" for j in jobs):
            return jobs
        time.sleep(0.02)
    raise AssertionError("still reading")


def test_a_removed_document_comes_back_with_its_text(tmp_path):
    c = site(tmp_path / "d")
    add(c); drop(c)
    assert names(c) == [] and c.get("/api/documents/search", params={"q": "walrus"}).json() == {}
    kept, = c.get("/api/removed").json()
    assert kept["name"] == "leave.md" and kept["days_left"] == 30
    assert c.post(f"/api/removed/{kept['id']}/restore").status_code == 202
    assert settle(c) == []
    assert names(c) == ["leave.md"] and len(c.get("/api/documents/search", params={"q": "walrus"}).json()) == 1
    assert c.get("/api/removed").json() == []


def test_putting_back_never_replaces_a_newer_document(tmp_path):
    c = site(tmp_path / "d")
    add(c); drop(c); add(c, body=b"# Leave\n\nStaff get twelve days.")
    kept, = c.get("/api/removed").json()
    r = c.post(f"/api/removed/{kept['id']}/restore")
    assert r.status_code == 409 and "leave.md" in r.json()["detail"]
    assert c.get("/api/documents/search", params={"q": "walrus"}).json() == {}
    assert len(c.get("/api/removed").json()) == 1


def test_a_document_that_cannot_be_read_again_is_still_kept(tmp_path):
    c = site(tmp_path / "d")
    add(c); drop(c)
    kept, = c.get("/api/removed").json()
    (tmp_path / "d" / "removed" / kept["id"] / "file").write_bytes(b"")
    c.post(f"/api/removed/{kept['id']}/restore")
    assert [j["state"] for j in settle(c)] == ["failed"]
    assert [d["id"] for d in c.get("/api/removed").json()] == [kept["id"]]


def test_removed_documents_go_after_30_days_and_not_before(tmp_path):
    now = [1_800_000_000.0]
    r = Removed(tmp_path, lambda: now[0])
    f = tmp_path / "a.pdf"; f.write_bytes(b"x"); r.put(f)
    now[0] += 29.9 * DAY; r.expire()
    assert [d["days_left"] for d in r.list()] == [1]
    now[0] += 0.2 * DAY
    assert r.list() == []
    r.expire()
    assert list((tmp_path / "removed").iterdir()) == []


@pytest.mark.parametrize("bad", ["..", "%2e%2e", "../uploads", "nothing", "..%2Fuploads"])
def test_only_kept_documents_can_be_named(tmp_path, bad):
    c = site(tmp_path / "d")
    add(c)
    assert c.delete(f"/api/removed/{bad}").status_code in (404, 405)
    assert names(c) == ["leave.md"] and (tmp_path / "d" / "uploads" / "leave.md").exists()


def files_holding(folder, word):
    return [p for p in folder.rglob("*") if p.is_file() and word in p.read_bytes()]


def test_deleting_now_leaves_no_file_and_no_backup(tmp_path):
    d = tmp_path / "d"
    c = site(d)
    add(c); add(c, "other.md", b"# Other\n\nThe gate is green."); assert Backups(d).daily()
    drop(c)
    kept, = c.get("/api/removed").json()
    assert files_holding(d / "backups", b"walrus")
    assert c.delete(f"/api/removed/{kept['id']}").status_code == 204
    assert not (d / "backups").exists() and not (d / "removed" / kept["id"]).exists()
    assert not files_holding(d / "uploads", b"walrus") and not files_holding(d / "rag_pipeline" / "staging", b"walrus")


def test_cleared_questions_do_not_live_on_in_a_backup(tmp_path):
    d = tmp_path / "d"
    c = site(d)
    add(c); c.post("/api/ask", json={"question": "Is the zebra question private?"}); assert Backups(d).daily()
    assert files_holding(d / "backups", b"zebra")
    assert c.delete("/api/board").status_code == 204
    assert not (d / "backups").exists()


def test_a_backup_a_day_seven_kept_and_an_emptied_app_never_pushes_out_a_good_one(tmp_path):
    d = tmp_path / "d"
    c = site(d)
    now = [1_800_000_000.0]
    b = Backups(d, lambda: now[0])
    assert not b.daily()  # nothing to copy yet
    add(c)
    assert b.daily() and not b.daily()
    for _ in range(9):
        now[0] += DAY; assert b.daily()
    assert len(b.list()) == 7
    before = b.list()
    drop(c)
    now[0] += DAY
    assert not b.daily() and b.list() == before


def test_going_back_to_a_backup_brings_everything_and_loses_nothing(tmp_path):
    d = tmp_path / "d"
    c = site(d)
    add(c); c.post("/api/ask", json={"question": "How much leave is there?"}); b = Backups(d); b.daily()
    drop(c); add(c, "later.md", b"# Later\n\nAdded after the backup.")
    aside = restore(d, b.list()[0])
    again = site(d)
    assert names(again) == ["leave.md"] and [a["question"] for a in again.get("/api/board").json()] == ["How much leave is there?"]
    assert len(again.get("/api/documents/search", params={"q": "walrus"}).json()) == 1
    assert (aside / "uploads" / "later.md").exists()
    with pytest.raises(ValueError, match="no backup"):
        restore(d, "2001-01-01")


def test_the_running_app_makes_its_own_backup(tmp_path):
    d = tmp_path / "d"
    add(site(d))
    with site(d):
        for _ in range(100):
            if Backups(d).list(): break
            time.sleep(0.02)
    assert len(Backups(d).list()) == 1


# --- other websites
CHANGES = [("post", "/api/uploads"), ("post", "/api/documents"), ("delete", "/api/board"), ("post", "/api/ask"), ("put", "/api/settings"), ("put", "/api/agents"), ("post", "/api/agents")]


@pytest.mark.parametrize("origin", ["https://elsewhere.example", "null", "http://localhost:9999", "http://localhost:8790.elsewhere.example"])
def test_another_website_cannot_change_anything(tmp_path, origin):
    c = site(tmp_path / "d")
    c.base_url = "http://localhost:8790"
    for method, path in CHANGES:
        assert c.request(method, path, headers={"Origin": origin}).status_code == 403, path
    assert c.post("/api/uploads", files={"files": ("x.md", b"# Hello there")}, headers={"Origin": origin}).status_code == 403
    assert names(c) == [] and c.get("/api/uploads").json() == []


def test_this_page_and_programs_on_this_computer_still_work(tmp_path):
    c = site(tmp_path / "d")
    c.base_url = "http://localhost:8790"
    assert c.post("/api/uploads", files={"files": ("x.md", b"# Hello there")}, headers={"Origin": "http://localhost:8790"}).status_code == 202
    settle(c)
    add(c)  # no Origin at all, as from a script
    assert names(c) == ["leave.md", "x.md"]


def test_a_site_that_points_its_own_name_here_gets_nothing(tmp_path):
    c = site(tmp_path / "d", hosts=["localhost", "127.0.0.1"])
    assert c.get("/api/documents", headers={"Host": "elsewhere.example"}).status_code == 400
    assert c.get("/api/documents", headers={"Host": "localhost:8790"}).status_code == 200
    assert c.get("/api/documents", headers={"Host": "127.0.0.1:8790"}).status_code == 200


def test_what_is_deleted_for_good_is_in_no_file_at_all(tmp_path):
    """Databases keep deleted text in their unused parts unless told not to. The page says no copy stays."""
    d = tmp_path / "d"
    c = site(d)
    add(c); add(c, "other.md", b"# Other\n\nThe gate is green.")
    c.post("/api/ask", json={"question": "Is the zebra question private?"})
    Backups(d).daily()
    drop(c)
    kept, = c.get("/api/removed").json()
    assert c.delete(f"/api/removed/{kept['id']}").status_code == 204 and c.delete("/api/board").status_code == 204
    assert Backups(d).daily()
    for word in (b"walrus", b"zebra"):
        assert [str(p.relative_to(d)) for p in files_holding(d, word)] == []
