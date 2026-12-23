"""RagPipeline on its own: reading, splitting, storing and searching. No model needed."""
from dataclasses import replace

import pytest

from gencanvas.api import _pipeline_home
from gencanvas.rag_pipeline.chunk import chunk_blocks
from gencanvas.rag_pipeline.config import Config
from gencanvas.rag_pipeline.embed import HashEmbedder
from gencanvas.rag_pipeline.parse import Block
from gencanvas.rag_pipeline.service import Service


@pytest.fixture()
def svc(tmp_path):
    return Service(replace(Config.from_env(), home=tmp_path / "home"), HashEmbedder())


def _staged(svc, coll):
    from gencanvas.rag_pipeline.stage import staging_dir
    return sorted(p for p in staging_dir(svc.cfg, coll).iterdir() if p.is_dir())


def test_documents_from_before_the_new_name_are_still_found(tmp_path):
    (tmp_path / "ragkit" / "collections").mkdir(parents=True)
    (tmp_path / "ragkit" / "collections" / "docs.db").write_text("kept")
    home = _pipeline_home(tmp_path)
    assert home == tmp_path / "rag_pipeline" and not (tmp_path / "ragkit").exists()
    assert (home / "collections" / "docs.db").read_text() == "kept"
    assert _pipeline_home(tmp_path) == home  # and nothing happens the second time


def test_a_new_search_model_needs_no_second_reading(svc, tmp_path):
    f = tmp_path / "a.md"; f.write_text("# X200\n\nThe default address is 192.168.10.50.")
    svc.ingest("kb", [f])
    other = Service(svc.cfg, HashEmbedder(dim=128))
    with pytest.raises(RuntimeError):
        other.store("kb")
    f.unlink()
    assert other.reindex("kb").added == 1
    assert "192.168.10.50" in other.search("kb", "default address", 3)[0].text


def test_chunker_keeps_heading_path_and_respects_budget():
    md = "# Policy\n\n## Leave\n\n" + "\n\n".join(f"Paragraph {i} " + "word " * 80 for i in range(6))
    chunks = chunk_blocks([Block(md)], max_words=150, overlap=20)
    assert len(chunks) > 1
    assert all(c.heading == "Policy > Leave" for c in chunks)
    assert all(len(c.text.split()) <= 150 + 20 + 6 for c in chunks)


def test_chunker_handles_giant_paragraph_and_empty_input():
    assert chunk_blocks([Block("")]) == []
    words = [f"w{i}" for i in range(1000)]
    big = chunk_blocks([Block("# H\n\n" + " ".join(words))], max_words=200, overlap=20)
    assert len(big) >= 5
    seen = {w for c in big for w in c.text.split()}
    assert set(words) <= seen          # no text is lost
    same = chunk_blocks([Block("# H\n\n" + "x " * 1000)], max_words=200, overlap=20)
    assert len(same) >= 5              # repeated content is not collapsed


def test_changed_file_is_replaced_not_duplicated(svc, tmp_path):
    f = tmp_path / "a.md"
    f.write_text("# A\n\nThe launch code is alpha.")
    svc.ingest("t", [f])
    f.write_text("# A\n\nThe launch code is bravo.")
    st = svc.ingest("t", [f])
    assert st.updated == 1
    s = svc.store("t").stats()
    assert s["documents"] == 1 and s["chunks"] == 1
    hits = svc.search("t", "launch code", 3)
    assert "bravo" in hits[0].text and "alpha" not in hits[0].text


def test_tag_filter_isolates_documents(svc, tmp_path):
    (tmp_path / "hr.md").write_text("# HR\n\nSalary bands are confidential.")
    (tmp_path / "eng.md").write_text("# Eng\n\nSalary of the build server is zero.")
    svc.ingest("t", [tmp_path / "hr.md"], ["team:hr"])
    svc.ingest("t", [tmp_path / "eng.md"], ["team:eng"])
    hits = svc.search("t", "salary", 5, ["team:eng"])
    assert hits and all("eng.md" in h.path for h in hits)
    none = svc.search("t", "salary", 5, ["team:nobody"])
    assert none == []


def test_embedder_mismatch_is_refused(svc, tmp_path, monkeypatch):
    f = tmp_path / "a.md"; f.write_text("# A\n\nhello world")
    svc.ingest("t", [f])
    svc.store("t").close()
    svc2 = Service(svc.cfg, HashEmbedder())
    svc2.embedder.name = "some-other-model"
    with pytest.raises(RuntimeError, match="re-index|Re-ingest"):
        svc2.store("t")


def test_unsupported_and_empty_files_reported(svc, tmp_path):
    (tmp_path / "empty.md").write_text("   \n")
    st = svc.ingest("t", [tmp_path])
    assert st.added == 0 and st.failed


def test_index_works_after_source_is_deleted(svc, tmp_path):
    from gencanvas.rag_pipeline.stage import index_stage, parse_stage
    f = tmp_path / "gone.md"; f.write_text("# G\n\nThe vault combination is 4-8-15.")
    parse_stage(svc.cfg, "s", [f])
    f.unlink()                                # index reads staged markdown, not the original
    st = index_stage(svc.cfg, "s", svc.store("s"), svc.embedder)
    assert st.added == 1
    hits = svc.search("s", "vault combination", 1)
    assert "4-8-15" in hits[0].text


def test_hand_edited_markdown_is_honoured_on_reindex(svc, tmp_path):
    from gencanvas.rag_pipeline.stage import index_stage, parse_stage
    f = tmp_path / "d.md"; f.write_text("# D\n\nTotal is 100 dollars. OCR NOISE ###")
    parse_stage(svc.cfg, "s", [f]); index_stage(svc.cfg, "s", svc.store("s"), svc.embedder)
    cm = _staged(svc, "s")[0] / "content.md"
    cm.write_text(cm.read_text().replace(" OCR NOISE ###", ""))      # cleanup step
    st = index_stage(svc.cfg, "s", svc.store("s"), svc.embedder)
    assert st.updated == 1
    hits = svc.search("s", "total dollars", 1)
    assert "NOISE" not in hits[0].text
    # and re-parsing an unchanged source must NOT overwrite the human edit
    assert parse_stage(svc.cfg, "s", [f]).skipped == 1
    assert "NOISE" not in cm.read_text()


def test_tag_change_does_not_reembed(svc, tmp_path):
    f = tmp_path / "t.md"; f.write_text("# T\n\nsecret plans")
    calls = {"n": 0}
    orig = svc.embedder.embed
    svc.embedder.embed = lambda texts: (calls.__setitem__("n", calls["n"] + 1), orig(texts))[1]
    svc.ingest("s", [f], ["a"])
    n = calls["n"]
    svc.ingest("s", [f], ["b"])
    assert calls["n"] == n                                          # no new embedding calls
    assert svc.search("s", "secret", 3, ["b"]) and not svc.search("s", "secret", 3, ["a"])


def test_cache_sees_writes_from_another_process_connection(svc, tmp_path):
    from gencanvas.rag_pipeline.store import Store
    from gencanvas.rag_pipeline.service import collection_db
    f = tmp_path / "x.md"; f.write_text("# X\n\nalpha document")
    svc.ingest("s", [f])
    assert svc.search("s", "alpha", 3)                           # warms the in-memory matrix
    g = tmp_path / "y.md"; g.write_text("# Y\n\nzebra document")
    from gencanvas.rag_pipeline.stage import index_stage, parse_stage
    parse_stage(svc.cfg, "s", [g])
    other = Store(collection_db(svc.cfg, "s"), svc.embedder.name)   # a second connection = the child process
    index_stage(svc.cfg, "s", other, svc.embedder)
    # keyword search reads SQLite live, so check the VECTOR side explicitly: the cached matrix must refresh
    qv = svc.embedder.embed(["zebra document"])[0]
    got = svc.store("s").vector_search(qv, 5)
    assert len(got) == 2, "vector cache is stale: it does not include the document indexed by the other connection"
    hits = svc.search("s", "zebra", 3)
    assert any("zebra" in h.text for h in hits)
