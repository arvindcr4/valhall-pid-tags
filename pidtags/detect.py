"""OCR words -> tag detections. Two sources: full tags printed inline, and instrument bubbles (function letters over loop number)."""
import re
from collections import Counter

from tags import (FULL_TAG, NUM_ONLY, Box, Detection, Word, canonical, fix_ocr)

INLINE_BUBBLE = re.compile(r"^([A-Z]{1,5})\s+(\d{3,5}[A-Z]?(?:-[A-Z0-9]{1,3})?)$")


def split_tokens(words: list[Word]) -> list[Word]:
    """Vision sometimes joins neighbouring bubbles ("96118-02 96115-03"); split into tokens with proportional boxes."""
    out = []
    for w in words:
        toks = fix_ocr(w.text.upper()).split()
        if len(toks) < 2 or FULL_TAG.search(w.text.upper()) or INLINE_BUBBLE.match(w.text.upper()):
            out.append(Word(fix_ocr(w.text.upper()), w.box, w.conf))
            continue
        total = sum(len(t) for t in toks) + len(toks) - 1
        x = w.box.x0
        width = w.box.x1 - w.box.x0
        for t in toks:
            tw = width * len(t) / total
            out.append(Word(t, Box(x, w.box.y0, x + tw, w.box.y1), w.conf))
            x += tw + width / total
    return out


def drawing_area(words: list[Word], default: str = "23") -> str:
    areas = Counter(m.group(1) for w in words for m in FULL_TAG.finditer(w.text))
    return areas.most_common(1)[0][0] if areas else default


def detect(words: list[Word], func_codes: set[str]) -> list[Detection]:
    """func_codes: vocabulary of function-code types (from the register and ISA 5.1). Bubble halves carry no
    separators, so only known code types are trusted there; full printed tags accept any code."""
    def is_func(t: str) -> bool:
        return t in func_codes

    words = split_tokens(words)
    area = drawing_area(words)
    dets: list[Detection] = []

    for w in words:
        for m in FULL_TAG.finditer(w.text):
            dets.append(Detection(canonical(*m.groups()), w.box, w.conf, "full", [w.text]))
        m = INLINE_BUBBLE.match(w.text)
        if m and is_func(m.group(1)):
            num, _, suf = m.group(2).partition("-")
            dets.append(Detection(canonical(area, m.group(1), num, suf or None), w.box, w.conf, "bubble", [w.text]))

    funcs = [w for w in words if is_func(w.text)]
    nums = [w for w in words if NUM_ONLY.match(w.text)]
    pairs = []
    for f in funcs:
        for n in nums:
            h = max(f.box.h, n.box.h)
            dy = n.box.cy - f.box.cy
            dx = abs(n.box.cx - f.box.cx)
            if 0.3 * h < dy < 2.6 * h and dx < 1.6 * h:
                pairs.append((dy + 2 * dx, f, n))
    used = set()
    for _, f, n in sorted(pairs, key=lambda p: p[0]):
        if id(f) in used or id(n) in used:
            continue
        used |= {id(f), id(n)}
        num, suf = NUM_ONLY.match(n.text).groups()
        dets.append(Detection(canonical(area, f.text, num, suf), f.box.union(n.box), min(f.conf, n.conf), "bubble", [f.text, n.text]))

    return _dedupe(dets)


def _dedupe(dets: list[Detection]) -> list[Detection]:
    kept: list[Detection] = []
    for d in sorted(dets, key=lambda d: (d.method != "full", -d.conf)):
        if not any(k.tag == d.tag and k.box.iou(d.box) > 0.1 for k in kept):
            kept.append(d)
    return kept


def merge_bubble_crops(page_dets: list[Detection], crop_dets: list[Detection]) -> list[Detection]:
    """A bubble read in isolation beats a page-level reading of the same spot."""
    kept = [d for d in page_dets if d.method == "full" or not any(c.box.contains_center(d.box) for c in crop_dets)]
    return _dedupe(kept + crop_dets)
