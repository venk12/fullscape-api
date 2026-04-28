# RAG Pipeline (Anthropic + Voyage + ChromaDB)

A small, hackable retrieval-augmented-generation pipeline you drive from the
command line. Drop your PDFs, Word docs, and Excel files in `data/`, run
`ingest`, then ask questions.

## What's in the box

| Step       | Tech                                       |
|------------|--------------------------------------------|
| Loaders    | `pypdf`, `python-docx`, `openpyxl`         |
| Chunking   | recursive char splitter w/ overlap         |
| Embeddings | Voyage AI (`voyage-3`) — Anthropic's pick  |
| Vector DB  | ChromaDB (local, persistent on disk)       |
| Generation | Anthropic Claude (`claude-sonnet-4-5`)     |

## Layout

```
rag_pipeline/
├── data/              # drop your .pdf / .docx / .xlsx / .txt / .md here
├── chroma_db/         # auto-created on first ingest
├── main.py            # CLI entry point
├── rag/
│   ├── __init__.py
│   ├── loaders.py     # PDF / DOCX / XLSX -> LoadedDocument
│   ├── chunker.py     # recursive character chunker with overlap
│   ├── embeddings.py  # VoyageEmbedder
│   ├── store.py       # ChromaStore
│   └── pipeline.py    # ties it all together
├── requirements.txt
├── .env.example
└── README.md
```

## Setup

```bash
# 1. create a virtualenv (optional but recommended)
python -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate

# 2. install deps
pip install -r requirements.txt

# 3. add API keys
cp .env.example .env
# then edit .env and set ANTHROPIC_API_KEY and VOYAGE_API_KEY
```

You'll need:
- An Anthropic API key — https://console.anthropic.com/
- A Voyage AI API key — https://www.voyageai.com/ (free tier is generous)

## Usage

Drop files in `data/`, then:

```bash
# Ingest everything in ./data/ into the vector store
python main.py ingest

# Re-ingest from scratch (wipes the collection first)
python main.py ingest --reset

# Ask one question
python main.py ask "What was the Q3 revenue?"

# Interactive REPL
python main.py chat

# See what's in the store
python main.py status
```

You can point at a different folder or persistence dir with `--data` and
`--persist`:

```bash
python main.py --data ~/Documents/specs --persist ./specs_db ingest
```

## How answering works

1. Embed the question with Voyage (`input_type=query`).
2. Pull the top-k closest chunks from Chroma (cosine similarity).
3. Build a context block tagged `[1] (filename, p.3)`, `[2] (...)`, etc.
4. Send that context + the question to Claude with a system prompt that
   forbids unsupported claims and requires inline citations.
5. Print the answer and the deduplicated list of source files.

## Customising

- **Chunk size / overlap** — `RAGPipeline(chunk_size=..., chunk_overlap=...)`
  in `main.py`, or pass through new CLI flags.
- **Models** — set `ANTHROPIC_MODEL` or `VOYAGE_MODEL` in `.env`.
- **Top-k** — `python main.py ask "..." -k 8`.
- **More file types** — add a loader in `rag/loaders.py` and register it
  in the `LOADERS` dict.

## Notes & limitations

- Excel sheets are flattened to pipe-delimited rows. That works fine for
  small tabular data but is not a substitute for a proper SQL query path.
- PDF extraction uses `pypdf`, which struggles with scanned/image PDFs.
  Run them through OCR first if needed.
- Re-ingesting the same file replaces (upserts) its chunks rather than
  duplicating them, but if you *rename* a file the old chunks linger —
  use `--reset` for a clean slate.
