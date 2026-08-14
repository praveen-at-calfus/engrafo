"""PDF bounding-box extraction and highlighted-page rendering (PyMuPDF only).

Bounding boxes are captured once at ingestion time. Highlighted page images are
rendered lazily on first request and cached under ``data/highlighted/``.
"""

from __future__ import annotations

import io
import re
from typing import List, Optional

import fitz  # PyMuPDF
from PIL import Image

from app.core.config import settings

DPI_ZOOM = 150 / 72  # render at ~150 DPI
HIGHLIGHT_FILL = (1, 1, 0)  # yellow, 0-1 RGB (fitz convention)
HIGHLIGHT_OPACITY = 0.35
CROP_PAD_PTS = 180  # vertical context (in PDF points) kept around the highlight


def _strip_markdown(text: str) -> str:
    """Drop Markdown structural tokens so the needle matches the PDF's rendered
    text. Chunks are now Markdown (headings, emphasis, tables), but ``search_for``
    matches the plain glyphs on the page — so ``## Leave`` must search as ``Leave``."""
    text = re.sub(r"[`*_#>|]", " ", text)          # emphasis / headings / tables
    text = re.sub(r"^\s*[-+]\s+", " ", text, flags=re.MULTILINE)  # list bullets
    return text


def _needles(chunk_text: str) -> List[str]:
    """Progressively shorter search strings, most specific first.

    Tolerates whitespace/line-wrap differences between the chunker's text and
    the PDF's raw layout by falling back to a prefix, then the first sentence.
    """
    normalized = " ".join(_strip_markdown(chunk_text).split())
    if not normalized:
        return []
    candidates = [normalized, normalized[:120]]
    first_sentence = re.split(r"(?<=[.!?])\s", normalized, maxsplit=1)[0]
    candidates.append(first_sentence)

    seen = set()
    ordered = []
    for candidate in candidates:
        candidate = candidate.strip()
        if candidate and candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)
    return ordered


def extract_chunk_bbox(pdf_path: str, page_number: int, chunk_text: str) -> Optional[dict]:
    """Locate ``chunk_text`` on its page and return the union bbox in PDF points.

    Returns ``None`` (caller stores NULL, viewer falls back to an un-highlighted
    page) if the file can't be opened or the text can't be located.
    """
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None
    try:
        if page_number < 1 or page_number > doc.page_count:
            return None
        page = doc[page_number - 1]
        rects: list = []
        for needle in _needles(chunk_text):
            try:
                rects = page.search_for(needle)
            except Exception:
                rects = []
            if rects:
                break
        if not rects:
            return None
        union = rects[0]
        for rect in rects[1:]:
            union |= rect
        return {"x0": union.x0, "y0": union.y0, "x1": union.x1, "y1": union.y1}
    finally:
        doc.close()


def render_highlighted_page(
    document_id: str,
    chunk_id: str,
    pdf_path: str,
    page_number: int,
    bbox: Optional[dict],
) -> str:
    """Render the page as PNG with the bbox highlighted; cache and return its path.

    Idempotent: a cached file is returned untouched. The source PDF is opened but
    never saved back, so it is never mutated.
    """
    out_dir = settings.highlighted_dir / str(document_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{chunk_id}.png"
    if out_path.exists():
        return str(out_path)

    doc = fitz.open(pdf_path)
    try:
        page = doc[page_number - 1]
        if bbox:
            rect = fitz.Rect(bbox["x0"], bbox["y0"], bbox["x1"], bbox["y1"])
            shape = page.new_shape()
            shape.draw_rect(rect)
            shape.finish(fill=HIGHLIGHT_FILL, fill_opacity=HIGHLIGHT_OPACITY, color=None)
            shape.commit()
        pixmap = page.get_pixmap(matrix=fitz.Matrix(DPI_ZOOM, DPI_ZOOM))
        pixmap.save(str(out_path))
    finally:
        doc.close()
    return str(out_path)


def crop_to_highlight(png_path: str, pdf_path: str, page_number: int, bbox: dict) -> bytes:
    """Crop the cached page image to a vertical band around the highlight."""
    doc = fitz.open(pdf_path)
    try:
        page_height_pts = doc[page_number - 1].rect.height
    finally:
        doc.close()

    with Image.open(png_path) as img:
        width, height = img.size
        top = int(max(0.0, bbox["y0"] - CROP_PAD_PTS) * DPI_ZOOM)
        bottom = int(min(page_height_pts, bbox["y1"] + CROP_PAD_PTS) * DPI_ZOOM)
        top = max(0, min(top, height - 1))
        bottom = max(top + 1, min(bottom, height))
        cropped = img.crop((0, top, width, bottom))
        buffer = io.BytesIO()
        cropped.save(buffer, format="PNG")
        return buffer.getvalue()
