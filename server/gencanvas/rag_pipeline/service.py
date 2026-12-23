"""One place that owns the settings, the embedder and each collection's store."""
from __future__ import annotations

import re
import threading
from pathlib import Path

from .config import Config
from .embed import Embedder, make_embedder
from .search import Hit, hybrid_search
from .stage import IngestStats, index_stage, ingest_paths
from .store import Store


def collection_db(cfg: Config, name: str) -> Path:
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,62}", name):
        raise ValueError("collection name must be lowercase letters, digits, '-' or '_'")
    return cfg.home / "collections" / f"{name}.db"


class Service:
    def __init__(self, cfg: Config | None = None, embedder: Embedder | None = None):
        self.cfg = cfg or Config.from_env()
        self.embedder = embedder or make_embedder(self.cfg)
        self._stores: dict[str, Store] = {}
        self._lock = threading.Lock()

    def store(self, collection: str, create: bool = True) -> Store:
        with self._lock:
            if collection not in self._stores:
                path = collection_db(self.cfg, collection)
                if not create and not path.exists():
                    raise KeyError(collection)
                self._stores[collection] = Store(path, self.embedder.name)
            return self._stores[collection]

    def collections(self) -> list[str]:
        d = self.cfg.home / "collections"
        return sorted(p.stem for p in d.glob("*.db")) if d.exists() else []

    # --- ingestion ---------------------------------------------------------------------------
    def ingest(self, collection: str, paths: list[Path], tags: list[str] | None = None) -> IngestStats:
        return ingest_paths(self.cfg, collection, self.store(collection), self.embedder, paths, tags)

    def reindex(self, collection: str) -> IngestStats:
        """Rebuild the index from staged markdown (e.g. after changing the embedding model). No re-parsing."""
        with self._lock:
            old = self._stores.pop(collection, None)
        if old:
            old.close()
        db = collection_db(self.cfg, collection)
        for suffix in ("", "-wal", "-shm"):
            Path(str(db) + suffix).unlink(missing_ok=True)
        return index_stage(self.cfg, collection, self.store(collection), self.embedder)

    # --- retrieval ---------------------------------------------------------------------------
    def search(self, collection: str, query: str, k: int = 5, tags: list[str] | None = None) -> list[Hit]:
        return hybrid_search(self.store(collection, create=False), self.embedder, query, k, tags)

    def fetch(self, collection: str, chunk_id: int):
        return self.store(collection, create=False).get_chunks([chunk_id]).get(chunk_id)
