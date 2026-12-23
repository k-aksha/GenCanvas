"""Heading-aware chunking. Splits markdown on headings, then packs paragraphs to a word budget."""
from __future__ import annotations

import re
from dataclasses import dataclass

from .parse import Block

_HEADING = re.compile(r"^(#{1,6})\s+(.*\S)\s*$")


@dataclass
class Chunk:
    ord: int
    text: str
    heading: str
    page: int | None


def _sections(block: Block):
    """Yield (heading_path, body_text) for one block. A heading with nothing under it has an empty body."""
    path: list[tuple[int, str]] = []
    buf: list[str] = []
    bare = False   # the last heading has had no text and no smaller heading under it so far

    def flush():
        body = "\n".join(buf).strip()
        buf.clear()
        return body

    for line in block.text.splitlines():
        m = _HEADING.match(line)
        if m:
            body = flush()
            level = len(m.group(1))
            if body or (bare and level <= path[-1][0]):
                yield " > ".join(t for _, t in path), body
            while path and path[-1][0] >= level:
                path.pop()
            path.append((level, m.group(2).strip()))
            bare = True
        else:
            buf.append(line)
            bare = bare and not line.strip()
    body = flush()
    if body or bare:
        yield " > ".join(t for _, t in path), body


def _pack(paragraphs: list[str], max_words: int, overlap: int) -> list[str]:
    """Passages of at most `max_words`, each starting with the last `overlap` words of the one before."""
    overlap = max(0, min(overlap, max_words // 2))
    tail = lambda words: words[-overlap:] if overlap else []
    out: list[str] = []
    cur: list[str] = []
    for para in paragraphs:
        words = para.split()
        # start a new passage at a paragraph break, unless this one holds little beyond the overlap
        if len(cur) > overlap and len(cur) + len(words) > max_words:
            out.append(" ".join(cur))
            cur = tail(cur)
        while len(cur) + len(words) > max_words:   # too long even so: cut inside the paragraph
            room = max_words - len(cur)
            cur, words = cur + words[:room], words[room:]
            out.append(" ".join(cur))
            cur = tail(cur)
        cur = cur + words
    if cur:
        out.append(" ".join(cur))
    return out


def chunk_blocks(blocks: list[Block], max_words: int = 220, overlap: int = 40) -> list[Chunk]:
    chunks: list[Chunk] = []
    for block in blocks:
        for heading, body in _sections(block):
            if not body:
                chunks.append(Chunk(ord=len(chunks), text=heading, heading=heading, page=block.page))
                continue
            paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
            for text in _pack(paras, max_words, overlap):
                # prefix heading so the embedding and keyword index see the context
                full = f"{heading}\n{text}" if heading else text
                chunks.append(Chunk(ord=len(chunks), text=full, heading=heading, page=block.page))
    return chunks
