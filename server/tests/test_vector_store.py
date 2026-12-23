"""The search database. Results are compared with a separate calculation written here, not with the store's own."""
import math
import random
import time

import numpy as np
import pytest
from gencanvas.rag_pipeline.chunk import Chunk
from gencanvas.rag_pipeline.store import Store


def unit(rnd, dim=32):
    v = [rnd.gauss(0, 1) for _ in range(dim)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def chunks(texts):
    return [Chunk(i, t, "", 1) for i, t in enumerate(texts)]


def add(store, path, texts, vecs, tags=()):
    return store.add_document(path, path, path, list(tags), chunks(texts), np.asarray(vecs, dtype=np.float32))


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "s.db", "test")


def ids_of(store, doc):
    return [c["id"] for c in store.get_document(doc)["chunks"]]


@pytest.mark.parametrize("k", [1, 5, 50, 600])
def test_finds_exactly_the_nearest_passages_in_order(store, k):
    rnd = random.Random(1)
    vecs = [unit(rnd) for _ in range(600)]
    ids = [i for n in range(6) for i in ids_of(store, add(store, f"d{n}", ["x"] * 100, vecs[n * 100:n * 100 + 100]))]
    for _ in range(5):
        q = unit(rnd)
        by_hand = sorted(zip(ids, (sum(a * b for a, b in zip(q, v)) for v in vecs)), key=lambda x: -x[1])[:k]
        got = store.vector_search(np.array(q), k)
        assert [i for i, _ in got] == [i for i, _ in by_hand]
        assert [s for _, s in got] == pytest.approx([s for _, s in by_hand], abs=1e-5)


def test_search_gives_the_same_result_after_a_restart(tmp_path):
    rnd = random.Random(2)
    a = Store(tmp_path / "s.db", "test")
    add(a, "d", [f"t{i}" for i in range(50)], [unit(rnd) for _ in range(50)])
    q = np.array(unit(rnd))
    before = a.vector_search(q, 10)
    a.close()
    assert Store(tmp_path / "s.db", "test").vector_search(q, 10) == before


def test_a_removed_document_is_gone_from_both_searches_and_others_stay(store):
    rnd = random.Random(3)
    v, w = unit(rnd), unit(rnd)
    old, new = add(store, "old", ["heron"], [v]), add(store, "new", ["kestrel"], [w])
    kept = ids_of(store, new)
    store.delete_document(old)
    assert [i for i, _ in store.vector_search(np.array(v), 10)] == kept
    assert store.keyword_search("heron", 10) == [] and [i for i, _ in store.keyword_search("kestrel", 10)] == kept
    left = [store.db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("docs", "chunks", "vecs", "chunks_fts")]
    assert left == [1, 1, 1, 1]
    store.delete_document(new)
    assert store.vector_search(np.array(v), 10) == []


def test_searching_one_group_is_not_drowned_out_by_the_others(store):
    rnd = random.Random(4)
    q = unit(rnd)
    add(store, "loud", ["badger badger badger"] * 200, [q] * 200, ["sales"])
    mine = ids_of(store, add(store, "quiet", ["a badger seen once near the far fence of the lower field last spring"], [unit(rnd)], ["legal"]))
    assert [i for i, _ in store.vector_search(np.array(q), 5, ["legal"])] == mine
    assert [i for i, _ in store.keyword_search("badger", 5, ["legal"])] == mine


def test_text_is_never_dropped_in_silence_when_a_vector_is_missing(store):
    rnd = random.Random(5)
    with pytest.raises(Exception):
        add(store, "d", ["one", "two", "three"], [unit(rnd), unit(rnd)])


def test_a_vector_of_the_wrong_size_cannot_break_later_searches(store):
    rnd = random.Random(6)
    good = ids_of(store, add(store, "good", ["one"], [unit(rnd, 32)]))
    try:
        add(store, "bad", ["two"], [unit(rnd, 16)])
    except Exception:
        pass
    assert good[0] in [i for i, _ in store.vector_search(np.array(unit(rnd, 32)), 5)]


def test_a_document_that_fails_halfway_leaves_nothing_behind(store):
    rnd = random.Random(8)

    def failing():
        yield Chunk(0, "half", "", 1)
        raise OSError("disk full")
    with pytest.raises(OSError):
        store.add_document("half", "h", "half", [], failing(), np.array([unit(rnd), unit(rnd)]))
    add(store, "whole", ["whole"], [unit(rnd)])
    assert [d["path"] for d in store.list_documents()] == ["whole"]


@pytest.mark.parametrize("query,text", [
    ("invoice INV-2041", "Payment of INV-2041 is late."), ("cafe", "The café opens at eight."), ("café", "The café opens at eight."),
    ("Zoë", "Ask Zoë about parking."), ("Allah", "In the name of Allāh."), ("Allāh", "In the name of Allāh."), ("policies", "The travel policy changed."),
])
def test_a_word_is_found_however_it_is_accented_or_ended(store, query, text):
    rnd = random.Random(9)
    add(store, "other", ["Nothing to see here.", "The boiler was serviced in May."], [unit(rnd), unit(rnd)])
    want = ids_of(store, add(store, "d", [text], [unit(rnd)]))
    assert [i for i, _ in store.keyword_search(query, 1)] == want


@pytest.mark.parametrize("query", ["", "?", "the of and", '"unclosed', "a AND OR NOT (", "x'); DROP TABLE docs;--", "*", "col:umn NEAR/2"])
def test_odd_questions_never_break_the_search(store, query):
    add(store, "d", ["plain text"], [unit(random.Random(1))])
    store.keyword_search(query, 5)
    assert store.stats()["documents"] == 1


def test_twenty_thousand_passages_are_searched_in_well_under_a_second(store):
    m = np.random.default_rng(1).normal(size=(20_000, 768)).astype(np.float32)
    m /= np.linalg.norm(m, axis=1, keepdims=True)
    add(store, "big", ["x"] * len(m), m)
    store.vector_search(m[0], 5)  # the first search reads them from disk
    t0 = time.perf_counter()
    top = store.vector_search(m[12_345], 5)
    assert time.perf_counter() - t0 < 0.5 and top[0][1] == pytest.approx(1, abs=1e-4)
