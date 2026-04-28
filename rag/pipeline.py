"""High-level RAG pipeline: load -> chunk -> embed -> store -> retrieve -> answer."""
from __future__ import annotations

import csv
import os
from pathlib import Path

from anthropic import Anthropic

from .chunker import chunk_text
from .embeddings import VoyageEmbedder
from .loaders import LoadedDocument, discover_files, load_file
from .prompts import load as load_prompt
from .store import ChromaStore, chunk_id

_STORE_BATCH = 256


class RAGPipeline:
    def __init__(
        self,
        data_dir: Path,
        persist_dir: Path,
        embed_model: str | None = None,
        chat_model: str | None = None,
        chunk_size: int = 800,
        chunk_overlap: int = 100,
        prompt_name: str | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.persist_dir = Path(persist_dir)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

        self.embedder = VoyageEmbedder(model=embed_model)
        self.store = ChromaStore(self.persist_dir)

        api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Add it to .env.")
        self.anthropic = Anthropic(api_key=api_key)
        self.chat_model = chat_model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-5")
        self.prompt_name = prompt_name or os.environ.get("ANTHROPIC_PROMPT", "answer")

    # ---------- ingestion ----------

    def _embed_and_store(self, docs: list[LoadedDocument]) -> int:
        """Chunk, embed, and upsert a list of LoadedDocuments. Returns chunk count."""
        all_ids: list[str] = []
        all_texts: list[str] = []
        all_metas: list[dict] = []

        for doc in docs:
            chunks = chunk_text(doc.text, self.chunk_size, self.chunk_overlap)
            meta_base = doc.metadata()
            for i, chunk in enumerate(chunks):
                all_ids.append(chunk_id(meta_base["source"], i, chunk))
                all_texts.append(chunk)
                meta = dict(meta_base)
                meta["chunk_index"] = i
                all_metas.append(meta)

        if not all_texts:
            return 0

        print(f"  - Embedding {len(all_texts)} chunks via Voyage ({self.embedder.model})...")
        embeddings = self.embedder.embed_documents(all_texts)

        print("  - Writing to vector store...")
        for i in range(0, len(all_texts), _STORE_BATCH):
            self.store.add(
                ids=all_ids[i : i + _STORE_BATCH],
                documents=all_texts[i : i + _STORE_BATCH],
                embeddings=embeddings[i : i + _STORE_BATCH],
                metadatas=all_metas[i : i + _STORE_BATCH],
            )

        return len(all_texts)

    def ingest(self, reset: bool = False) -> dict:
        if reset:
            self.store.reset()

        files = discover_files(self.data_dir)
        if not files:
            return {"files": 0, "chunks": 0}

        docs: list[LoadedDocument] = []
        for path in files:
            try:
                rel = path.relative_to(self.data_dir)
            except ValueError:
                rel = path
            print(f"  - Loading {rel}")
            docs.extend(load_file(path))

        return {"files": len(files), "chunks": self._embed_and_store(docs)}

    def ingest_notion(
        self,
        database_id: str | None = None,
        fetch_page_content: bool = True,
    ) -> dict:
        """Fetch a Notion database and ingest its pages into the vector store."""
        from .notion_loader import load_notion_database

        database_id = (database_id or os.environ.get("NOTION_DATABASE_ID", "notion")).replace("-", "")

        print("Fetching pages from Notion...")
        docs = list(
            load_notion_database(
                database_id=database_id,
                fetch_page_content=fetch_page_content,
            )
        )

        if not docs:
            print("No pages returned from Notion.")
            return {"pages": 0, "chunks": 0}

        csv_path = self.data_dir / f"{database_id}.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=["source", "title", "text"])
            writer.writeheader()
            for doc in docs:
                writer.writerow({
                    "source": str(doc.source),
                    "title": doc.sheet or "",
                    "text": doc.text,
                })
        print(f"  - Saved {len(docs)} pages to {csv_path.relative_to(self.data_dir.parent)}")

        return {"pages": len(docs), "chunks": self._embed_and_store(docs)}

    # ---------- retrieval ----------

    def retrieve(self, question: str, k: int = 5) -> list[tuple[str, dict, float]]:
        q_emb = self.embedder.embed_query(question)
        res = self.store.query(q_emb, n_results=k)
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]
        return list(zip(docs, metas, dists))

    @staticmethod
    def _format_context(hits: list[tuple[str, dict, float]]) -> str:
        blocks: list[str] = []
        for i, (doc, meta, _dist) in enumerate(hits, start=1):
            tag = meta.get("filename", "doc")
            if meta.get("page") is not None:
                tag += f", p.{meta['page']}"
            elif meta.get("sheet"):
                tag += f", sheet:{meta['sheet']}"
            blocks.append(f"[{i}] ({tag})\n{doc}")
        return "\n\n---\n\n".join(blocks)

    # ---------- answering ----------

    def answer(self, question: str, k: int = 5, max_tokens: int = 1024) -> dict:
        if self.store.count() == 0:
            return {
                "answer": "The vector store is empty. Run `python main.py ingest` first.",
                "sources": [],
                "hits": [],
            }
        hits = self.retrieve(question, k=k)
        context = self._format_context(hits)
        user_msg = (
            f"Context:\n{context}\n\n"
            f"Question: {question}\n\n"
            "Answer using only the context above. Cite sources inline as [filename] "
            "or [filename, p.N]."
        )
        resp = self.anthropic.messages.create(
            model=self.chat_model,
            max_tokens=max_tokens,
            system=load_prompt(self.prompt_name),
            messages=[{"role": "user", "content": user_msg}],
        )
        text = "".join(getattr(b, "text", "") for b in resp.content)
        sources = [
            {
                "filename": meta.get("filename"),
                "page": meta.get("page"),
                "sheet": meta.get("sheet"),
            }
            for _, meta, _ in hits
        ]
        return {"answer": text.strip(), "sources": sources, "hits": hits}
