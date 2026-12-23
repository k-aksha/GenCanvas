"""Embedding backends. All return L2-normalised float32 arrays of shape (n, dim)."""
from __future__ import annotations

import hashlib
import json
import re
import urllib.error
import urllib.request
from typing import Protocol

import numpy as np

from .config import Config

_TOK = re.compile(r"[a-z0-9]+")


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> np.ndarray: ...


def _normalise(m: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(m, axis=1, keepdims=True)
    n[n == 0] = 1.0
    return (m / n).astype(np.float32)


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder. Offline; for tests and CI only."""

    def __init__(self, dim: int = 256):
        self.dim = dim
        self.name = f"hash-{dim}"

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in _TOK.findall(t.lower()):
                h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=8).digest(), "big")
                out[i, h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        return _normalise(out)


class OllamaEmbedder:
    def __init__(self, model: str, url: str, batch: int = 16):
        self.model, self.url, self.batch = model, url.rstrip("/"), batch
        self.name = f"ollama:{model}"

    def _post(self, texts: list[str]) -> list[list[float]]:
        req = urllib.request.Request(
            f"{self.url}/api/embed",
            data=json.dumps({"model": self.model, "input": texts}).encode(),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                return json.load(r)["embeddings"]
        except urllib.error.HTTPError as e:
            body = e.read().decode(errors="replace")[:300]
            raise RuntimeError(f"Ollama error {e.code}: {body}. Try: ollama pull {self.model}") from e
        except urllib.error.URLError as e:
            raise RuntimeError(f"Cannot reach Ollama at {self.url} ({e.reason}). Is it running? (open the Ollama app or `ollama serve`)") from e

    def embed(self, texts: list[str]) -> np.ndarray:
        rows: list[list[float]] = []
        for i in range(0, len(texts), self.batch):
            rows.extend(self._post(texts[i : i + self.batch]))
        return _normalise(np.asarray(rows, dtype=np.float32))


def make_embedder(cfg: Config) -> Embedder:
    if cfg.embed_backend == "hash":
        return HashEmbedder()
    if cfg.embed_backend == "ollama":
        return OllamaEmbedder(cfg.embed_model, cfg.ollama_url)
    raise ValueError(f"unknown embed backend: {cfg.embed_backend}")
