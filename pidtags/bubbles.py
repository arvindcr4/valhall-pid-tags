"""Instrument-bubble reader: find circles, read each one in isolation, assemble AREA-FUNC-NUMBER.

Whole-page OCR merges rows of adjacent bubbles and drops the small bold letter codes. Reading each bubble
alone, enlarged, fixes both. Crops are tiled into one mosaic so OCR runs once per page, not once per bubble.
"""
import cv2
import numpy as np
from PIL import Image

from tags import NUM_ONLY, Box, Detection, canonical, fix_ocr

CELL = 220  # mosaic cell size in px; each bubble is enlarged to fill it
# Crop window around a circle of radius r: [cx-1.6r, cx+1.15r] x [cy-1.5r, cy+1.15r]. Circle centre/radius in crop units:
CU, CV, CR = 1.6 / 2.75, 1.5 / 2.65, 1 / 2.7
COLS, ROWS = 8, 6  # Vision downsamples large images internally, so keep each mosaic small


def find_circles(img: Image.Image, radius_frac: float = 0.009) -> list[tuple[float, float, float]]:
    """Circles as (cx, cy, r) in pixels. radius_frac: expected bubble radius as a fraction of page width."""
    g = cv2.medianBlur(cv2.cvtColor(np.array(img), cv2.COLOR_RGB2GRAY), 3)
    r = radius_frac * img.width
    c = cv2.HoughCircles(g, cv2.HOUGH_GRADIENT, dp=1.2, minDist=r * 1.5, param1=120, param2=24,
                         minRadius=int(r * 0.8), maxRadius=int(r * 1.6))
    return [] if c is None else [tuple(map(float, x)) for x in c[0]]


def read_bubbles(img: Image.Image, circles, func_codes: set[str], area: str, areas: set[str]) -> list[Detection]:
    from ocr import _vision
    if not circles:
        return []
    W, H = img.size
    # Crop includes up-left margin where the area prefix ("23") is printed outside the circle.
    boxes = [(int(cx - 1.6 * r), int(cy - 1.5 * r), int(cx + 1.15 * r), int(cy + 1.15 * r)) for cx, cy, r in circles]
    per = COLS * ROWS
    cells: dict[int, list[tuple[float, str, float]]] = {}
    for start in range(0, len(boxes), per):
        mosaic = Image.new("RGB", (COLS * CELL, ROWS * CELL), "white")
        for j, b in enumerate(boxes[start:start + per]):
            mosaic.paste(img.crop(b).resize((CELL - 20, CELL - 20)), ((j % COLS) * CELL + 10, (j // COLS) * CELL + 10))
        for text, conf, x0, y0, x1, y1 in _vision(mosaic):
            gx, gy = (x0 + x1) / 2 * COLS, (y0 + y1) / 2 * ROWS
            j = int(gy) * COLS + int(gx)
            # position inside the crop, 0..1, so tokens can be tied to the circle rather than its neighbours
            u, v = ((gx % 1) * CELL - 10) / (CELL - 20), ((gy % 1) * CELL - 10) / (CELL - 20)
            cells.setdefault(start + j, []).append((v, u, fix_ocr(text.upper()), conf))

    dets = []
    for i, items in cells.items():
        if i >= len(boxes):
            continue
        inside = [(v, t, c) for v, u, s, c in sorted(items) if (u - CU) ** 2 + (v - CV) ** 2 < (0.9 * CR) ** 2
                  for t in s.replace(",", " ").split()]
        upleft = [t for v, u, s, c in items if u < CU - 0.6 * CR and v < CV + 0.2 * CR for t in s.replace(",", " ").split()]
        func = next(((t, c) for _, t, c in inside if t in func_codes), None)
        num = next(((NUM_ONLY.match(t), c) for _, t, c in inside if NUM_ONLY.match(t)), None)
        if not func or not num:
            continue
        a = next((t for t in upleft if t in areas), area)
        toks = inside
        cx, cy, r = circles[i]
        n, suf = num[0].groups()
        dets.append(Detection(canonical(a, func[0], n, suf), Box((cx - r) / W, (cy - r) / H, (cx + r) / W, (cy + r) / H),
                              min(func[1], num[1]), "bubble-crop", [t for _, t, _ in toks]))
    return dets
