from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    home: Path
    embed_backend: str      # "ollama" | "hash" (hash = offline, for tests)
    embed_model: str        # Ollama model tag
    ollama_url: str
    parser: str             # "auto" | "docling" | "basic"
    chunk_words: int
    chunk_overlap: int

    @classmethod
    def from_env(cls) -> "Config":
        e = os.environ.get
        return cls(
            home=Path("~/.gencanvas").expanduser(),  # GenCanvas passes its own data folder
            embed_backend=e("GENCANVAS_EMBED_BACKEND", "ollama"),
            embed_model=e("GENCANVAS_EMBED_MODEL", "embeddinggemma"),
            ollama_url=e("GENCANVAS_OLLAMA_URL", "http://127.0.0.1:11434"),
            parser=e("GENCANVAS_PARSER", "auto"),
            chunk_words=int(e("GENCANVAS_CHUNK_WORDS", "220")),
            chunk_overlap=int(e("GENCANVAS_CHUNK_OVERLAP", "40")),
        )
