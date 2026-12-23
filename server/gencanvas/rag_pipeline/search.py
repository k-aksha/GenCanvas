"""Hybrid retrieval: vector + BM25 keyword, fused with Reciprocal Rank Fusion."""
from __future__ import annotations

from dataclasses import dataclass, field

from .embed import Embedder
from .store import Store

RRF_K = 60


@dataclass
class Hit:
    chunk_id: int
    score: float
    path: str
    title: str
    heading: str
    page: int | None
    text: str
    via: list[str] = field(default_factory=list)


def hybrid_search(store: Store, embedder: Embedder, query: str, k: int = 5,
                  tags: list[str] | None = None, pool: int = 30) -> list[Hit]:
    qv = embedder.embed([query])[0]
    vec = store.vector_search(qv, pool, tags)
    kw = store.keyword_search(query, pool, tags)
    fused: dict[int, float] = {}
    via: dict[int, list[str]] = {}
    for name, ranked in (("vector", vec), ("keyword", kw)):
        for rank, (cid, _) in enumerate(ranked):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
            via.setdefault(cid, []).append(name)
    top = sorted(fused.items(), key=lambda x: -x[1])[:k]
    rows = store.get_chunks([c for c, _ in top])
    return [Hit(c, s, rows[c].path, rows[c].title, rows[c].heading, rows[c].page, rows[c].text, via[c])
            for c, s in top if c in rows]
