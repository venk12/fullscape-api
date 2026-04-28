"""Embeddings via Voyage AI — Anthropic's recommended embedding provider.

Voyage uses different `input_type`s for documents vs queries; we expose
two methods so the right type is sent in each case.
"""
from __future__ import annotations

import os

import voyageai


class VoyageEmbedder:
    def __init__(self, model: str | None = None, api_key: str | None = None) -> None:
        api_key = api_key or os.environ.get("VOYAGE_API_KEY")
        if not api_key:
            raise RuntimeError(
                "VOYAGE_API_KEY is not set. Add it to .env. "
                "Get a key at https://www.voyageai.com/"
            )
        self.client = voyageai.Client(api_key=api_key)
        self.model = model or os.environ.get("VOYAGE_MODEL", "voyage-3")

    def embed_documents(self, texts: list[str], batch_size: int = 64) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            res = self.client.embed(batch, model=self.model, input_type="document")
            out.extend(res.embeddings)
        return out

    def embed_query(self, text: str) -> list[float]:
        res = self.client.embed([text], model=self.model, input_type="query")
        return res.embeddings[0]
