"""ChromaDB persistent vector store wrapper.

We store our own embeddings (we control them via Voyage), so this just
treats Chroma as a typed K/V + ANN index over fixed-size float vectors.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import chromadb
from chromadb.config import Settings


def chunk_id(source: str, chunk_index: int, text: str) -> str:
    """Deterministic ID so re-ingesting the same content upserts cleanly."""
    h = hashlib.sha1(f"{source}:{chunk_index}:{text[:64]}".encode("utf-8")).hexdigest()[:16]
    return f"{Path(source).stem}-{chunk_index}-{h}"


class ChromaStore:
    def __init__(self, persist_dir: Path, collection: str = "rag_docs") -> None:
        persist_dir = Path(persist_dir)
        persist_dir.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            name=collection,
            metadata={"hnsw:space": "cosine"},
        )

    def add(
        self,
        ids: list[str],
        documents: list[str],
        embeddings: list[list[float]],
        metadatas: list[dict],
    ) -> None:
        if not ids:
            return
        # Upsert: re-ingesting a file replaces its old chunks rather than duplicating.
        self.collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    def query(self, embedding: list[float], n_results: int = 5) -> dict:
        return self.collection.query(
            query_embeddings=[embedding],
            n_results=n_results,
        )

    def count(self) -> int:
        return self.collection.count()

    def reset(self) -> None:
        name = self.collection.name
        self.client.delete_collection(name)
        self.collection = self.client.get_or_create_collection(
            name=name,
            metadata={"hnsw:space": "cosine"},
        )
