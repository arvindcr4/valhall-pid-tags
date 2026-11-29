# Valhall P&ID tag detection

Open-ended tag detection for scanned P&IDs, built and scored on Cognite's Open Industrial Data (Aker BP's Valhall platform).

Cognite's diagram parsing links a drawing only to tags already in the asset register, so a tag that appears on the drawing but not in the register is silently dropped. That gap is the signal for an outdated drawing or register. This pipeline reads every tag on the drawing first, then reconciles against the register.

## Results (11 scanned P&IDs)

| | Recall vs Cognite labels (exact) | Recall (ignoring suffix) |
|---|---|---|
| Whole-page OCR + tag grammar | 49% | 54% |
| + bubble-first reading | **74%** | **84%** |

- 475 Cognite labels used as ground truth (approved + suggested asset links).
- About 235 tags found on the drawings that have no register entry, mostly manual valves and equipment references.
- A visual audit of 30 random drawing-only detections: 93% are real tags on the drawing, 60% are read exactly.

## How it works (`pidtags/`)

1. `ocr.py` renders each page and runs Apple Vision OCR over overlapping tiles.
2. `detect.py` extracts full printed tags (`23-PT-92504`) with the grammar in `tags.py`.
3. `bubbles.py` finds instrument bubbles with Hough circles, reads each one in isolation (function code over loop number, area prefix outside the circle), and batches crops into small mosaics for speed.
4. `run.py` merges both sources, scores against Cognite's annotations, and classifies each tag as `in_register`, `variant_in_register` or `drawing_only`.

```
cd pidtags && uv venv -p 3.12 && uv pip install ocrmac pillow pymupdf opencv-python-headless numpy
.venv/bin/python run.py          # writes out/report.json, out/detections.jsonl, out/missed.jsonl
```

macOS only (Apple Vision). OCR results are cached in `out/ocr/`, so `run.py` re-scores without OCR.

## Data (`data/`)

Downloaded from Cognite's public demo projects `publicdata` and `publicdatacdm` on 2026-11-29.

| Path | Contents |
|---|---|
| `publicdata/files/`, `publicdatacdm/files/` | P&IDs (PDF), Cognite's processed SVGs, an equipment manual, a training video, scene thumbnails, Cognite Function source zips |
| `*/assets.jsonl`, `*/timeseries.jsonl`, `*/files.jsonl` | Asset hierarchy and catalogs |
| `publicdata/annotations.jsonl` | 543 classic diagram annotations (tag text, box, approved/suggested/rejected) |
| `publicdatacdm/cdm/` | Core data model instances, including 335 `CogniteDiagramAnnotation` edges |
| `*/hourly/<id>.csv.gz` | Hourly average/min/max/count for every numeric time series, 2012 to 2026 (48M rows). Join `id` to `timeseries.jsonl` for tag names |
| `3d/` | Reveal glTF sector tiles for the Valhall models, a preview GLB, and the node tree (`nodes-json.json.gz`) |

Not included: the 39.9M events, raw (non-aggregated) datapoints, and the point cloud. The Navisworks model (`Valhall_VPH_colored.nwd`, 121 MB) is attached to the GitHub release because it exceeds GitHub's file limit.

One Cognite Function zip (`4553988194171366_file_annotations_valhall.zip`) shipped with a hardcoded client id and secret in `local_testing.py`. Those values are replaced with `REDACTED` here.

`scripts/` holds the download scripts. They run through ego-browser against a signed-in Cognite session and reuse its token, so set `OUT` to your own path.

## 3D viewer (`viewer/`)

A local page on Cognite's open-source [Reveal](https://github.com/cognitedata/reveal) viewer that loads the downloaded models with no Cognite connection.

```
cd viewer && npm install && npm run dev   # http://127.0.0.1:5180
```

## Licensing

The code in `pidtags/`, `scripts/` and `viewer/` is MIT licensed.

The data belongs to Aker BP and Cognite and is not relicensed here. Open Industrial Data is offered free "for your own purposes", but Cognite Hub's terms describe a limited non-commercial license. Check their terms before reusing it.
