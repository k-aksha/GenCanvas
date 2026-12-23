"""SQLite store: documents, chunks, FTS5 keyword index, and float32 vectors.

Vector search is brute-force cosine over a numpy matrix held in memory. That is deliberate for the
target (small/mid companies, roughly <= 200k chunks => ~600 MB at 768 dims). Phase 0 measures this;
if it fails the memory budget, swap in sqlite-vec / LanceDB behind the same methods.
"""
from __future__ import annotations

import re
import sqlite3
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import numpy as np

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, path TEXT UNIQUE, sha256 TEXT, title TEXT, ingested_at REAL);
CREATE TABLE IF NOT EXISTS doc_tags(doc_id INTEGER, tag TEXT, PRIMARY KEY(doc_id, tag));
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, doc_id INTEGER, ord INTEGER, heading TEXT, page INTEGER, text TEXT);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS vecs(chunk_id INTEGER PRIMARY KEY, v BLOB);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, heading, tokenize='porter unicode61');
"""

_STOP = set("""a an the of and or to in on for with is are was were be by at as it its this that from what which who whom whose how when where why do does did can could should would
if so not no than then but i me my we our you your he him his she her they them their there these those has have had am been being about into any some""".split())


@dataclass
class ChunkRow:
    id: int
    doc_id: int
    path: str
    title: str
    ord: int
    heading: str
    page: int | None
    text: str


class Store:
    def __init__(self, path: Path, embedder_name: str, dim: int | None = None):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        self._check_meta(embedder_name, dim)
        self._cache: tuple[np.ndarray, np.ndarray, np.ndarray] | None = None  # ids, doc_ids, matrix
        self._version = self._data_version()

    # --- versioning guard: vectors from different models must never mix -------------------
    def _check_meta(self, embedder_name: str, dim: int | None) -> None:
        row = self.db.execute("SELECT v FROM meta WHERE k='embedder'").fetchone()
        if row is None:
            self.db.execute("INSERT INTO meta VALUES('embedder', ?)", (embedder_name,))
            self.db.commit()
        elif row["v"] != embedder_name:
            raise RuntimeError(
                f"Collection was built with embedder '{row['v']}' but '{embedder_name}' is configured. "
                "Re-ingest into a new collection (changing the embedding model requires re-indexing)."
            )

    def close(self) -> None:
        self.db.close()

    def _data_version(self) -> int:
        # changes when ANOTHER connection (e.g. an indexing child process) commits to this database
        return self.db.execute("PRAGMA data_version").fetchone()[0]

    # --- writes ---------------------------------------------------------------------------
    def find_by_path(self, path: str):
        return self.db.execute("SELECT * FROM docs WHERE path=?", (path,)).fetchone()

    def doc_tags(self, doc_id: int) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT tag FROM doc_tags WHERE doc_id=?", (doc_id,))]

    def set_tags(self, doc_id: int, tags: list[str]) -> None:
        self.db.execute("DELETE FROM doc_tags WHERE doc_id=?", (doc_id,))
        for t in tags:
            self.db.execute("INSERT OR IGNORE INTO doc_tags VALUES(?,?)", (doc_id, t))
        self.db.commit()

    def delete_document(self, doc_id: int) -> None:
        with self.db:
            self._delete(doc_id)
        self._cache = None

    def _delete(self, doc_id: int) -> None:
        ids = [r[0] for r in self.db.execute("SELECT id FROM chunks WHERE doc_id=?", (doc_id,))]
        for cid in ids:
            self.db.execute("DELETE FROM chunks_fts WHERE rowid=?", (cid,))
            self.db.execute("DELETE FROM vecs WHERE chunk_id=?", (cid,))
        self.db.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
        self.db.execute("DELETE FROM doc_tags WHERE doc_id=?", (doc_id,))
        self.db.execute("DELETE FROM docs WHERE id=?", (doc_id,))

    def add_document(self, path: str, sha: str, title: str, tags: list[str], chunks, vectors: np.ndarray,
                     replaces: int | None = None) -> int:
        """All or nothing. `replaces` is the id of an older version, removed only if the new one is stored."""
        chunks, vectors = list(chunks), [np.asarray(v, dtype=np.float32) for v in vectors]
        if len(chunks) != len(vectors):
            raise ValueError(f"{len(chunks)} passages but {len(vectors)} vectors")
        known = self.db.execute("SELECT length(v) / 4 FROM vecs LIMIT 1").fetchone()
        sizes = {v.shape for v in vectors} | ({(known[0],)} if known else set())
        if len(sizes) > 1:
            raise ValueError(f"vectors of different sizes cannot share a collection: {sorted(sizes)}")
        with self.db:
            if replaces is not None:
                self._delete(replaces)
            doc_id = self._insert(path, sha, title, tags, chunks, vectors)
        self._cache = None
        return doc_id

    def _insert(self, path: str, sha: str, title: str, tags: list[str], chunks, vectors) -> int:
        cur = self.db.execute(
            "INSERT INTO docs(path, sha256, title, ingested_at) VALUES(?,?,?,?)", (path, sha, title, time.time())
        )
        doc_id = cur.lastrowid
        for t in tags:
            self.db.execute("INSERT OR IGNORE INTO doc_tags VALUES(?,?)", (doc_id, t))
        for ch, vec in zip(chunks, vectors):
            c = self.db.execute(
                "INSERT INTO chunks(doc_id, ord, heading, page, text) VALUES(?,?,?,?,?)",
                (doc_id, ch.ord, ch.heading, ch.page, ch.text),
            )
            cid = c.lastrowid
            self.db.execute("INSERT INTO chunks_fts(rowid, text, heading) VALUES(?,?,?)", (cid, ch.text, ch.heading))
            self.db.execute("INSERT INTO vecs VALUES(?,?)", (cid, vec.tobytes()))
        return doc_id

    # --- reads ----------------------------------------------------------------------------
    def stats(self) -> dict:
        q = lambda s: self.db.execute(s).fetchone()[0]
        return {"documents": q("SELECT COUNT(*) FROM docs"), "chunks": q("SELECT COUNT(*) FROM chunks"),
                "embedder": self.db.execute("SELECT v FROM meta WHERE k='embedder'").fetchone()[0]}

    def _matrix(self):
        v = self._data_version()
        if v != self._version:
            self._cache, self._version = None, v
        if self._cache is None:
            rows = self.db.execute(
                "SELECT c.id, c.doc_id, v.v FROM chunks c JOIN vecs v ON v.chunk_id=c.id ORDER BY c.id"
            ).fetchall()
            if not rows:
                self._cache = (np.zeros(0, np.int64), np.zeros(0, np.int64), np.zeros((0, 1), np.float32))
            else:
                ids = np.fromiter((r[0] for r in rows), np.int64, len(rows))
                docs = np.fromiter((r[1] for r in rows), np.int64, len(rows))
                mat = np.vstack([np.frombuffer(r[2], dtype=np.float32) for r in rows])
                self._cache = (ids, docs, mat)
        return self._cache

    def _allowed_docs(self, tags: list[str] | None):
        if not tags:
            return None
        marks = ",".join("?" * len(tags))
        return {r[0] for r in self.db.execute(f"SELECT DISTINCT doc_id FROM doc_tags WHERE tag IN ({marks})", tags)}

    def vector_search(self, qv: np.ndarray, k: int, tags: list[str] | None = None) -> list[tuple[int, float]]:
        ids, docs, mat = self._matrix()
        if len(ids) == 0:
            return []
        scores = mat @ qv.astype(np.float32)
        allowed = self._allowed_docs(tags)
        if allowed is not None:
            scores = np.where(np.isin(docs, list(allowed)), scores, -np.inf)
        k = min(k, len(ids))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [(int(ids[i]), float(scores[i])) for i in top if np.isfinite(scores[i])]

    @staticmethod
    def fts_query(q: str) -> str | None:
        toks = [t for t in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", q).lower()) if t not in _STOP]
        return " OR ".join(f'"{t}"' for t in toks) if toks else None

    def keyword_search(self, query: str, k: int, tags: list[str] | None = None) -> list[tuple[int, float]]:
        m = self.fts_query(query)
        if not m:
            return []
        allowed = self._allowed_docs(tags)
        if allowed is not None and not allowed:
            return []
        inside = "" if allowed is None else f" AND rowid IN (SELECT id FROM chunks WHERE doc_id IN ({','.join('?' * len(allowed))}))"
        rows = self.db.execute(
            f"SELECT rowid, bm25(chunks_fts) AS s FROM chunks_fts WHERE chunks_fts MATCH ?{inside} ORDER BY s LIMIT ?",
            (m, *(allowed or ()), k),
        ).fetchall()
        return [(r[0], -float(r[1])) for r in rows]

    def list_documents(self) -> list[dict]:
        rows = self.db.execute(
            "SELECT d.id, d.path, d.title, d.ingested_at, COUNT(c.id) AS chunks, COALESCE(SUM(LENGTH(TRIM(c.text)) - LENGTH(REPLACE(REPLACE(TRIM(c.text), char(10), ' '), ' ', '')) + 1),0) AS words "
            "FROM docs d LEFT JOIN chunks c ON c.doc_id=d.id GROUP BY d.id ORDER BY d.ingested_at DESC").fetchall()
        return [{**dict(r), "tags": self.doc_tags(r["id"])} for r in rows]

    def get_document(self, doc_id: int) -> dict | None:
        r = self.db.execute("SELECT id, path, title, ingested_at FROM docs WHERE id=?", (doc_id,)).fetchone()
        if r is None:
            return None
        chunks = [dict(c) | {"words": len(c["text"].split())} for c in self.db.execute(
            "SELECT id, ord, heading, page, text FROM chunks WHERE doc_id=? ORDER BY ord", (doc_id,))]
        return {**dict(r), "tags": self.doc_tags(doc_id), "chunks": chunks}

    def get_chunks(self, ids: list[int]) -> dict[int, ChunkRow]:
        if not ids:
            return {}
        rows = self.db.execute(
            f"SELECT c.id, c.doc_id, d.path, d.title, c.ord, c.heading, c.page, c.text "
            f"FROM chunks c JOIN docs d ON d.id=c.doc_id WHERE c.id IN ({','.join('?'*len(ids))})", ids
        ).fetchall()
        return {r["id"]: ChunkRow(**dict(r)) for r in rows}
