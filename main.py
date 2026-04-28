"""CLI entry point for the RAG pipeline.

Usage:
    python main.py ingest [--reset]
    python main.py ask "your question here" [-k 5]
    python main.py chat
    python main.py status
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv

from rag import RAGPipeline


HERE = Path(__file__).parent.resolve()
DEFAULT_DATA = HERE / "data"
DEFAULT_PERSIST = HERE / "chroma_db"


def _make_pipeline(args: argparse.Namespace) -> RAGPipeline:
    return RAGPipeline(data_dir=Path(args.data), persist_dir=Path(args.persist))


def cmd_ingest(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)
    print(f"Ingesting from: {args.data}")
    stats = pipeline.ingest(reset=args.reset)
    if stats["files"] == 0:
        print(
            "\nNo supported files found. Drop .pdf / .docx / .xlsx / .txt / .md files "
            f"into {args.data} and try again."
        )
        return 0
    print(f"\nDone. {stats['files']} files -> {stats['chunks']} chunks.")
    print(f"Total chunks in store: {pipeline.store.count()}")
    return 0


def _print_sources(sources: list) -> None:
    if not sources:
        return
    print("\nSources:")
    seen: set[str] = set()
    for s in sources:
        tag = s.get("filename") or "?"
        if s.get("page"):
            tag += f" (p.{s['page']})"
        elif s.get("sheet"):
            tag += f" (sheet: {s['sheet']})"
        if tag in seen:
            continue
        seen.add(tag)
        print(f"  - {tag}")


def cmd_ask(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)
    result = pipeline.answer(args.question, k=args.k)
    print("\n" + "=" * 60)
    print(result["answer"])
    print("=" * 60)
    _print_sources(result["sources"])
    return 0


def cmd_chat(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)
    print("RAG chat. Type your question, or 'exit' to quit.\n")
    while True:
        try:
            q = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not q:
            continue
        if q.lower() in {"exit", "quit", ":q"}:
            return 0
        result = pipeline.answer(q, k=args.k)
        print(f"\nbot> {result['answer']}")
        _print_sources(result["sources"])
        print()


def cmd_notion_ingest(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)
    stats = pipeline.ingest_notion(
        database_id=args.database_id,
        fetch_page_content=not args.no_page_content,
    )
    if stats["pages"] == 0:
        print("No pages found in the Notion database.")
        return 0
    print(f"\nDone. {stats['pages']} pages -> {stats['chunks']} chunks.")
    print(f"Total chunks in store: {pipeline.store.count()}")
    return 0


def cmd_vectorize(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)

    if args.reset:
        pipeline.store.reset()
        print("Vector store cleared.")

    print(f"Ingesting files from: {args.data}")
    file_stats = pipeline.ingest(reset=False)
    if file_stats["files"] == 0:
        print("  No supported files found.")
    else:
        print(f"  {file_stats['files']} files -> {file_stats['chunks']} chunks.")

    try:
        notion_stats = pipeline.ingest_notion()
        if notion_stats["pages"] == 0:
            print("  No pages returned from Notion.")
        else:
            print(f"  {notion_stats['pages']} Notion pages -> {notion_stats['chunks']} chunks.")
    except RuntimeError as exc:
        print(f"  Skipping Notion: {exc}")

    print(f"\nTotal chunks in store: {pipeline.store.count()}")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    pipeline = _make_pipeline(args)
    print(f"Data folder:   {args.data}")
    print(f"Vector store:  {args.persist}")
    print(f"Chat model:    {pipeline.chat_model}")
    print(f"Embed model:   {pipeline.embedder.model}")
    print(f"Chunks stored: {pipeline.store.count()}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="rag",
        description="A simple RAG pipeline using Anthropic + Voyage + ChromaDB.",
    )
    p.add_argument("--data", default=str(DEFAULT_DATA),
                   help="Folder with source documents (default: ./data)")
    p.add_argument("--persist", default=str(DEFAULT_PERSIST),
                   help="Chroma persistence folder (default: ./chroma_db)")

    sub = p.add_subparsers(dest="command", required=True)

    pi = sub.add_parser("ingest", help="Ingest the data folder into the vector store")
    pi.add_argument("--reset", action="store_true", help="Wipe the collection before ingesting")
    pi.set_defaults(func=cmd_ingest)

    pa = sub.add_parser("ask", help="Ask a single question")
    pa.add_argument("question", type=str)
    pa.add_argument("-k", type=int, default=5, help="Number of context chunks to retrieve")
    pa.set_defaults(func=cmd_ask)

    pc = sub.add_parser("chat", help="Interactive Q&A loop")
    pc.add_argument("-k", type=int, default=5)
    pc.set_defaults(func=cmd_chat)

    ps = sub.add_parser("status", help="Show vector-store stats")
    ps.set_defaults(func=cmd_status)

    pn = sub.add_parser("notion-ingest", help="Ingest a Notion database into the vector store")
    pn.add_argument(
        "--database-id",
        default=None,
        dest="database_id",
        help="Notion database ID (default: NOTION_DATABASE_ID env var)",
    )
    pn.add_argument(
        "--no-page-content",
        action="store_true",
        help="Skip fetching page body blocks (properties only)",
    )
    pn.set_defaults(func=cmd_notion_ingest)

    pv = sub.add_parser("vectorize", help="Ingest all sources (files + Notion) into the vector store")
    pv.add_argument("--reset", action="store_true", help="Wipe the vector store before ingesting")
    pv.set_defaults(func=cmd_vectorize)

    return p


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
