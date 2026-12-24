"""Document parsing -> markdown blocks.

PDFs are read with pypdf. A page with no text on it, and a photo, is read as a picture (ocr.py). Set GENCANVAS_PARSER=docling, with the docling package installed, for scanned or complicated layouts.
Docling is imported only when it is used, because it is large.
"""
from __future__ import annotations

import html
import re
from dataclasses import dataclass
from pathlib import Path

from .ocr import IMAGE_EXT, read_image, read_pdf_page

TEXT_EXT = {".md", ".markdown", ".txt", ".rst"}
HTML_EXT = {".html", ".htm"}
PDF_EXT = {".pdf"}
DOCLING_EXT = {".docx", ".pptx", ".xlsx"}
SUPPORTED = TEXT_EXT | HTML_EXT | PDF_EXT | IMAGE_EXT | DOCLING_EXT


@dataclass
class Block:
    text: str            # markdown
    page: int | None = None


def read_text(path: Path) -> str:
    """The file's text. UTF-8 first, then the encodings older Windows programs save in."""
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("utf-8-sig", errors="replace")
    # a few damaged bytes in a UTF-8 file must not turn all its other letters into nonsense
    if sum(c > "\x7f" and c != "\ufffd" for c in text) > text.count("\ufffd"):
        return text
    return raw.decode("cp1252", errors="replace")


def _html_to_text(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
    for n in range(1, 7):
        raw = re.sub(rf"(?is)<h{n}[^>]*>(.*?)</h{n}>", lambda m: "\n\n" + "#" * n + " " + m.group(1) + "\n\n", raw)
    raw = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</tr>", "\n", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    raw = html.unescape(raw)
    return re.sub(r"[ \t]+", " ", raw)


def _parse_pdf_basic(path: Path) -> list[Block]:
    from pypdf import PdfReader

    reader = PdfReader(str(path))
    blocks = []
    for number, p in enumerate(reader.pages, 1):
        text = p.extract_text() or ""
        if not text.strip() and "/XObject" in (p.get("/Resources") or {}):  # no text, but something is drawn: a scan
            text = read_pdf_page(path, number)
        blocks.append(Block(text=text, page=number))
    return blocks


def _parse_docling(path: Path) -> list[Block]:
    from docling.document_converter import DocumentConverter  # lazy: heavy import

    result = DocumentConverter().convert(str(path))
    return [Block(text=result.document.export_to_markdown(), page=None)]


def parse(path: Path, parser: str = "auto") -> list[Block]:
    ext = path.suffix.lower()
    if ext in IMAGE_EXT:
        return [Block(read_image(path), page=1)]
    if ext in TEXT_EXT:
        return [Block(read_text(path))]
    if ext in HTML_EXT:
        return [Block(_html_to_text(read_text(path)))]
    use_docling = parser == "docling" or (parser == "auto" and ext in DOCLING_EXT)
    if use_docling:
        try:
            return _parse_docling(path)
        except ImportError:
            if ext in DOCLING_EXT:
                raise RuntimeError(f"{ext} needs docling: install the docling package")
    if ext in PDF_EXT:
        return _parse_pdf_basic(path)
    raise ValueError(f"unsupported file type: {ext}")
