"""Detect tags on every annotated Valhall P&ID, score against Cognite's annotations, reconcile against the register.

Usage: .venv/bin/python run.py [--grid N] [--no-cache]
"""
import argparse
import glob
import json
import os
from collections import Counter, defaultdict
from dataclasses import asdict

from detect import detect, drawing_area, merge_bubble_crops, split_tokens
from tags import ISA_CODES, Box, Detection, Word, base, normalize

DATA = os.path.join(os.path.dirname(__file__), "..", "data", "publicdata")
OUT = os.path.join(os.path.dirname(__file__), "out")
AREAS: set[str] = set()  # plant areas seen in the register; filled in main()
NEAR = 0.03  # normalized page distance within which a detection and a label are the same spot


def jsonl(path):
    return [json.loads(l) for l in open(path)]


def load_register() -> set[str]:
    """Asset master plus time-series tags (the DCS view). Normalized to canonical tags."""
    names = [a["name"] for a in jsonl(f"{DATA}/assets.jsonl")]
    names += [t.get("externalId") or "" for t in jsonl(f"{DATA}/timeseries.jsonl")]
    return {n for n in map(normalize, names) if n}


def func_codes(register: set[str]) -> set[str]:
    return {t.split("-")[1] for t in register} | ISA_CODES


def load_labels() -> dict[int, list[dict]]:
    """Cognite's asset-link annotations per file, normalized; rejected and non-tag text dropped."""
    out = defaultdict(list)
    for a in jsonl(f"{DATA}/annotations.jsonl"):
        tag = normalize(a["data"]["text"])
        if a["annotationType"] != "diagrams.AssetLink" or a["status"] == "rejected" or not tag:
            continue
        r = a["data"]["textRegion"]
        out[a["annotatedResourceId"]].append({"tag": tag, "status": a["status"], "box": Box(r["xMin"], r["yMin"], r["xMax"], r["yMax"])})
    return out


def words_for(fid: int, pdf: str, grid: int, use_cache: bool) -> list[Word]:
    cache = f"{OUT}/ocr/{fid}_g{grid}.json"
    if use_cache and os.path.exists(cache):
        return [Word(t, Box(**b), c) for t, c, b in json.load(open(cache))]
    from ocr import ocr_page, render
    words = ocr_page(render(pdf), grid=grid)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    json.dump([[w.text, w.conf, asdict(w.box)] for w in words], open(cache, "w"))
    return words


def crop_detections(fid, pdf, codes, area, use_cache) -> list[Detection]:
    cache = f"{OUT}/ocr/{fid}_bubbles.json"
    if use_cache and os.path.exists(cache):
        return [Detection(d["tag"], Box(**d["box"]), d["conf"], d["method"], d["raw"]) for d in json.load(open(cache))]
    from bubbles import find_circles, read_bubbles
    from ocr import render
    img = render(pdf)
    dets = read_bubbles(img, find_circles(img), codes, area, AREAS)
    json.dump([asdict(d) for d in dets], open(cache, "w"))
    return dets


def near(a: Box, b: Box) -> bool:
    return a.iou(b) > 0 or (abs(a.cx - b.cx) < NEAR and abs(a.cy - b.cy) < NEAR)


def status(tag: str, register: set[str], register_bases: set[str]) -> str:
    if tag in register:
        return "in_register"
    if base(tag) in register_bases:
        return "variant_in_register"
    return "drawing_only"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", type=int, default=4)
    ap.add_argument("--no-cache", action="store_true")
    args = ap.parse_args()

    files = {f["id"]: f["name"] for f in jsonl(f"{DATA}/files.jsonl") if f["name"].endswith(".pdf")}
    labels = load_labels()
    register = load_register()
    register_bases = {base(t) for t in register}
    codes = func_codes(register)
    AREAS.update(t.split('-')[0] for t in register)
    os.makedirs(OUT, exist_ok=True)

    totals = Counter()
    per_drawing, all_rows, missed_all = [], [], []
    for fid, name in sorted(files.items(), key=lambda kv: kv[1]):
        if fid not in labels:
            continue
        pdf = glob.glob(f"{DATA}/files/{fid}_*")[0]
        words = words_for(fid, pdf, args.grid, not args.no_cache)
        dets = merge_bubble_crops(detect(words, codes), crop_detections(fid, pdf, codes, drawing_area(split_tokens(words)), not args.no_cache))
        gt = labels[fid]

        hit_exact = [g for g in gt if any(d.tag == g["tag"] and near(d.box, g["box"]) for d in dets)]
        hit_any = [g for g in gt if any(base(d.tag) == base(g["tag"]) and near(d.box, g["box"]) for d in dets)]
        missed = [g for g in gt if g not in hit_any]
        missed_all += [{"drawing": name, "tag": g["tag"], "status": g["status"]} for g in missed]

        st = Counter()
        for d in dets:
            s = status(d.tag, register, register_bases)
            labeled = any(base(d.tag) == base(g["tag"]) and near(d.box, g["box"]) for g in gt)
            st[s] += 1
            if not labeled:
                st["new_vs_cognite"] += 1
            all_rows.append({"drawing": name, **asdict(d), "register": s, "cognite_labeled": labeled})

        row = {"drawing": name, "labels": len(gt), "exact": len(hit_exact), "suffix_ok": len(hit_any),
               "detections": len(dets), **st}
        per_drawing.append(row)
        totals.update({k: v for k, v in row.items() if isinstance(v, int)})

    report = {
        "recall_exact": round(totals["exact"] / totals["labels"], 3),
        "recall_ignoring_suffix": round(totals["suffix_ok"] / totals["labels"], 3),
        "totals": dict(totals),
        "per_drawing": per_drawing,
    }
    json.dump(report, open(f"{OUT}/report.json", "w"), indent=1)
    with open(f"{OUT}/detections.jsonl", "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in all_rows)
    with open(f"{OUT}/missed.jsonl", "w") as f:
        f.writelines(json.dumps(r) + "\n" for r in missed_all)

    print(f"{'drawing':30} labels exact sfx  dets  in_reg variant drw_only new")
    for r in per_drawing:
        print(f"{r['drawing']:30} {r['labels']:6} {r['exact']:5} {r['suffix_ok']:4} {r['detections']:5} "
              f"{r.get('in_register', 0):6} {r.get('variant_in_register', 0):7} {r.get('drawing_only', 0):8} {r.get('new_vs_cognite', 0):4}")
    print(json.dumps({k: report[k] for k in ("recall_exact", "recall_ignoring_suffix")}), dict(totals))


if __name__ == "__main__":
    main()
