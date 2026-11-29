"""Page rendering and OCR. Returns text observations as Words in normalized page coordinates."""
import pymupdf as fitz
from PIL import Image

from tags import Box, Word


def render(pdf_path: str, page: int = 0, dpi: int = 300, max_side: int = 7000) -> Image.Image:
    p = fitz.open(pdf_path)[page]
    zoom = min(dpi / 72, max_side / max(p.rect.width, p.rect.height))
    pix = p.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
    return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _vision(img: Image.Image):
    from ocrmac.ocrmac import OCR
    # Vision bbox: (x, y, w, h) normalized, origin bottom-left.
    for text, conf, (x, y, w, h) in OCR(img, recognition_level="accurate", language_preference=["en-US"]).recognize():
        yield text, conf, x, 1 - y - h, x + w, 1 - y


def ocr_page(img: Image.Image, grid: int = 3, overlap: float = 0.12) -> list[Word]:
    """Tile the page so small P&ID text is large relative to each tile, OCR each tile, map back to page coords."""
    W, H = img.size
    step = 1 / grid
    words: list[Word] = []
    for gy in range(grid):
        for gx in range(grid):
            x0, y0 = max(0, gx * step - overlap), max(0, gy * step - overlap)
            x1, y1 = min(1, (gx + 1) * step + overlap), min(1, (gy + 1) * step + overlap)
            tile = img.crop((int(x0 * W), int(y0 * H), int(x1 * W), int(y1 * H)))
            tw, th = x1 - x0, y1 - y0
            for text, conf, a, b, c, d in _vision(tile):
                words.append(Word(text.strip(), Box(x0 + a * tw, y0 + b * th, x0 + c * tw, y0 + d * th), conf))
    return _dedupe(words)


def _dedupe(words: list[Word]) -> list[Word]:
    """Overlapping tiles see the same text twice; keep the higher-confidence copy."""
    kept: list[Word] = []
    for w in sorted(words, key=lambda w: -w.conf):
        if not any(k.text == w.text and k.box.iou(w.box) > 0.3 for k in kept):
            kept.append(w)
    return kept
