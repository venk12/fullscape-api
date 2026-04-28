"""Recursive character-based chunker with overlap.

Tries to break on paragraph -> newline -> sentence -> space, in that
order, to keep chunks semantically coherent. `chunk_size` and `overlap`
are measured in characters; ~4 chars/token is a fine rule of thumb.
"""
from __future__ import annotations


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [text]

    chunks: List[str] = []
    start = 0
    n = len(text)
    while start < n:
        end = min(start + chunk_size, n)
        if end < n:
            # Prefer the latest natural break inside the window.
            for sep in ("\n\n", "\n", ". ", " "):
                idx = text.rfind(sep, start, end)
                if idx != -1 and idx > start + chunk_size // 2:
                    end = idx + len(sep)
                    break
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= n:
            break
        start = max(end - overlap, start + 1)
    return chunks
