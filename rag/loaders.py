"""Document loaders for PDF, DOCX, XLSX, and plain-text files.

Each loader yields one or more `LoadedDocument` objects: a piece of text
plus the metadata (source path, page number, sheet name) needed for
later citation.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

from pypdf import PdfReader
from docx import Document as DocxDocument
from openpyxl import load_workbook


SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".xls", ".txt", ".md"}


class LoadedDocument:
    """A unit of loaded text + its source metadata."""

    def __init__(
        self,
        source: Path,
        text: str,
        page: int | None = None,
        sheet: str | None = None,
    ) -> None:
        self.source = source
        self.text = text
        self.page = page
        self.sheet = sheet

    def metadata(self) -> dict:
        meta: dict = {"source": str(self.source), "filename": self.source.name}
        if self.page is not None:
            meta["page"] = self.page
        if self.sheet is not None:
            meta["sheet"] = self.sheet
        return meta


def load_pdf(path: Path) -> Iterator[LoadedDocument]:
    """Yield one LoadedDocument per non-empty PDF page."""
    reader = PdfReader(str(path))
    for i, page in enumerate(reader.pages, start=1):
        text = (page.extract_text() or "").strip()
        if text:
            yield LoadedDocument(path, text, page=i)


def load_docx(path: Path) -> Iterator[LoadedDocument]:
    """Concatenate paragraphs and table rows into a single LoadedDocument."""
    doc = DocxDocument(str(path))
    parts: list[str] = []
    for para in doc.paragraphs:
        if para.text.strip():
            parts.append(para.text)
    for table in doc.tables:
        for row in table.rows:
            row_text = " | ".join(cell.text.strip() for cell in row.cells)
            if row_text.strip():
                parts.append(row_text)
    text = "\n".join(parts).strip()
    if text:
        yield LoadedDocument(path, text)


def load_xlsx(path: Path) -> Iterator[LoadedDocument]:
    """Yield one LoadedDocument per non-empty sheet, rendered as pipe-delimited rows."""
    wb = load_workbook(str(path), data_only=True, read_only=True)
    try:
        for sheet_name in wb.sheetnames:
            sheet = wb[sheet_name]
            rows: list[str] = []
            for row in sheet.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                if any(c.strip() for c in cells):
                    rows.append(" | ".join(cells))
            text = "\n".join(rows).strip()
            if text:
                yield LoadedDocument(path, text, sheet=sheet_name)
    finally:
        wb.close()


def load_text(path: Path) -> Iterator[LoadedDocument]:
    text = path.read_text(encoding="utf-8", errors="ignore").strip()
    if text:
        yield LoadedDocument(path, text)


LOADERS = {
    ".pdf": load_pdf,
    ".docx": load_docx,
    ".xlsx": load_xlsx,
    ".xls": load_xlsx,
    ".txt": load_text,
    ".md": load_text,
}


def discover_files(folder: Path) -> list[Path]:
    """Recursively list all supported files under `folder`."""
    if not folder.exists():
        return []
    return sorted(
        p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def load_file(path: Path) -> Iterator[LoadedDocument]:
    """Dispatch to the right loader. Errors are caught and reported."""
    loader = LOADERS.get(path.suffix.lower())
    if loader is None:
        return
    try:
        yield from loader(path)
    except Exception as e:  # pragma: no cover — best-effort loader
        print(f"  ! Failed to load {path.name}: {e}")
