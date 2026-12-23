"""Two independent stages with files in between.

  parse stage : source file --(parser)--> staging/<collection>/<key>/content.md + meta.json
  index stage : content.md --(chunk, embed)--> SQLite store

content.md is the single source of truth between them: human-readable, hand-editable (cleanup before
indexing), and re-indexable with a different embedding model without parsing again. Page numbers are
kept as `<!-- page: N -->` markers."""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path

from .chunk import chunk_blocks
from .config import Config
from .embed import Embedder
from .parse import SUPPORTED, Block, parse
from .store import Store

_PAGE = re.compile(r"^<!-- page: (\d+) -->[ \t]*$", re.M)


@dataclass
class ParseStats:
    parsed: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)


@dataclass
class IngestStats:
    added: int = 0
    updated: int = 0
    skipped: int = 0
    failed: list[str] = field(default_factory=list)
    chunks: int = 0
    parsed: int = 0


def staging_dir(cfg: Config, collection: str) -> Path:
    return cfg.home / "staging" / collection


def doc_key(path: Path) -> str:
    return hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:16]


def iter_files(paths: list[Path]):
    for p in paths:
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and f.suffix.lower() in SUPPORTED and not f.name.startswith("."):
                    yield f
        elif p.is_file():
            yield p


def blocks_to_md(blocks: list[Block]) -> str:
    parts = []
    for b in blocks:
        t = b.text.strip()
        if t:
            parts.append(f"<!-- page: {b.page} -->\n\n{t}" if b.page else t)
    return ("\n\n".join(parts) + "\n") if parts else ""


def md_to_blocks(md: str) -> list[Block]:
    marks = list(_PAGE.finditer(md))
    if not marks:
        return [Block(md)]
    out = []
    pre = md[: marks[0].start()].strip()
    if pre:
        out.append(Block(pre))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(md)
        out.append(Block(md[m.end():end].strip(), int(m.group(1))))
    return out


def parse_stage(cfg: Config, collection: str, paths: list[Path], tags: list[str] | None = None,
                on_file=None) -> ParseStats:
    emit = on_file or (lambda **_: None)
    st = ParseStats()
    root = staging_dir(cfg, collection)
    for f in iter_files(paths):
        t0 = time.perf_counter()
        emit(path=str(f), state="parsing")
        try:
            src_sha = hashlib.sha256(f.read_bytes()).hexdigest()
            d = root / doc_key(f)
            meta_p, md_p = d / "meta.json", d / "content.md"
            if meta_p.exists() and md_p.exists():
                meta = json.loads(meta_p.read_text())
                if meta.get("source_sha256") == src_sha and meta.get("parser") == cfg.parser:
                    if tags and sorted(meta.get("tags", [])) != sorted(tags):   # tags replace when provided
                        meta["tags"] = sorted(tags)
                        meta_p.write_text(json.dumps(meta, indent=2))
                    st.skipped += 1
                    emit(path=str(f), state="skipped", ms=round((time.perf_counter() - t0) * 1000), detail="unchanged")
                    continue
            md = blocks_to_md(parse(f, cfg.parser))
            if not md.strip():
                st.failed.append(f"{f}: no text extracted")
                emit(path=str(f), state="failed", detail="no text extracted")
                continue
            d.mkdir(parents=True, exist_ok=True)
            md_p.write_text(md, encoding="utf-8")
            meta_p.write_text(json.dumps({
                "source_path": str(f.resolve()), "source_sha256": src_sha, "title": f.stem,
                "parser": cfg.parser, "tags": sorted(tags or []), "parsed_at": time.time()}, indent=2))
            st.parsed += 1
            emit(path=str(f), state="parsed", ms=round((time.perf_counter() - t0) * 1000),
                 detail=f"{len(md.split())} words")
        except Exception as e:  # keep going; report per-file failures
            st.failed.append(f"{f}: {e}")
            emit(path=str(f), state="failed", detail=str(e)[:300])
    return st


def put_text(cfg: Config, collection: str, path: Path, md: str, tags: list[str] | None = None) -> None:
    """Stages text that was already taken out of the file, so the parse stage finds it done."""
    d = staging_dir(cfg, collection) / doc_key(path)
    d.mkdir(parents=True, exist_ok=True)
    (d / "content.md").write_text(md, encoding="utf-8")
    (d / "meta.json").write_text(json.dumps({
        "source_path": str(path.resolve()), "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "title": path.stem,
        "parser": cfg.parser, "tags": sorted(tags or []), "parsed_at": time.time()}, indent=2))


def index_stage(cfg: Config, collection: str, store: Store, embedder: Embedder, on_file=None) -> IngestStats:
    emit = on_file or (lambda **_: None)
    st = IngestStats()
    root = staging_dir(cfg, collection)
    if not root.exists():
        return st
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        t0 = time.perf_counter()
        path = d.name
        try:
            meta = json.loads((d / "meta.json").read_text())
            path = meta["source_path"]
            emit(path=path, state="indexing")
            content = (d / "content.md").read_text(encoding="utf-8")
            csha = hashlib.sha256(content.encode()).hexdigest()
            tags = meta.get("tags", [])
            existing = store.find_by_path(path)
            if existing and existing["sha256"] == csha:
                if sorted(store.doc_tags(existing["id"])) != sorted(tags):
                    store.set_tags(existing["id"], tags)      # tag change needs no re-embedding
                st.skipped += 1
                emit(path=path, state="skipped", ms=round((time.perf_counter() - t0) * 1000), detail="already indexed")
                continue
            chunks = chunk_blocks(md_to_blocks(content), cfg.chunk_words, cfg.chunk_overlap)
            if not chunks:
                st.failed.append(f"{path}: no text to index")
                emit(path=path, state="failed", detail="no text to index")
                continue
            vecs = embedder.embed([c.text for c in chunks])
            store.add_document(path, csha, meta.get("title", Path(path).stem), tags, chunks, vecs,
                               replaces=existing["id"] if existing else None)
            if existing:
                st.updated += 1
            else:
                st.added += 1
            st.chunks += len(chunks)
            emit(path=path, state="indexed", ms=round((time.perf_counter() - t0) * 1000), chunks=len(chunks),
                 detail=f"{len(chunks)} chunks")
        except Exception as e:
            st.failed.append(f"{d.name}: {e}")
            emit(path=path, state="failed", detail=str(e)[:300])
    return st


def ingest_paths(cfg: Config, collection: str, store: Store, embedder: Embedder, paths: list[Path],
                 tags: list[str] | None = None) -> IngestStats:
    """Both stages, one after the other."""
    ps = parse_stage(cfg, collection, paths, tags)
    st = index_stage(cfg, collection, store, embedder)
    st.parsed = ps.parsed
    st.failed = ps.failed + st.failed
    return st
