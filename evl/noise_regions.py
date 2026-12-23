"""Extract A/A noise regions from a session with repeat captures and build a labelling sheet.

    python -m evl noise --session results/<session> --out noise_review [--mode region --radius 2]

Writes one crop per unstable region, regions.json, an empty labels.json template, and index.html: a
self-contained page where a reviewer assigns a cause to each region and downloads the labels. The page
shows no detector output. Labels are validated by benchmark.annotations.noise_label_errors.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

from PIL import Image

from .noise import components, noise_mask, session_captures

NOISE_CAUSES = ("animation", "carousel_or_rotation", "counter_or_clock", "advertisement", "lazy_or_late_image",
                "font_rendering", "antialiasing", "layout_shift", "personalization", "other", "cannot_tell")
PAD = 12


def extract(session, out, mode="region", radius=2):
    out = Path(out)
    (out / "crops").mkdir(parents=True, exist_ok=True)
    regions, skipped = [], []
    for identity, captures in sorted(session_captures(session).items()):
        if len(captures) < 2:
            skipped.append({"identity": identity, "reason": "no repeat captures"})
            continue
        mask = noise_mask(captures, radius=0, mode="pixel")
        if mask is None:
            skipped.append({"identity": identity, "reason": "repeat captures differ in size"})
            continue
        h, w = mask.shape
        for n, (y0, x0, y1, x1, pixels) in enumerate(components(noise_mask(captures, radius=radius, mode=mode) if mode == "region" else mask)):
            rid = f"r{len(regions) + 1:04d}"
            crop = captures[0][max(0, y0 - PAD):min(h, y1 + PAD), max(0, x0 - PAD):min(w, x1 + PAD)]
            Image.fromarray(crop).save(out / "crops" / f"{rid}.png")
            regions.append({"region_id": rid, "identity": identity, "bbox": [y0, x0, y1, x1],
                            "pixels": pixels, "repeats": len(captures), "crop": f"crops/{rid}.png"})
    (out / "regions.json").write_text(json.dumps({"session": str(session), "mode": mode, "radius": radius,
                                                  "regions": regions, "skipped": skipped}, indent=1))
    template = [{"region_id": r["region_id"], "reviewer_id": "", "noise_cause": None, "confidence": None,
                 "rationale": "", "label_source": "human"} for r in regions]
    (out / "labels.json").write_text(json.dumps(template, indent=1))
    (out / "index.html").write_text(_page(regions))
    return regions, skipped


def _page(regions):
    options = "".join(f"<option>{c}</option>" for c in NOISE_CAUSES)
    rows = "".join(
        f"<tr data-id='{r['region_id']}'><td>{r['region_id']}</td><td>{html.escape(r['identity'])}<br>"
        f"<small>bbox {r['bbox']}, {r['pixels']} px</small></td><td><img src='{r['crop']}' style='max-width:420px'></td>"
        f"<td><select class=cause><option value=''>choose</option>{options}</select><br>"
        f"<select class=conf><option value=''>confidence</option>{''.join(f'<option>{i}</option>' for i in range(1, 6))}</select><br>"
        f"<input class=why placeholder='rationale' size=28></td></tr>" for r in regions)
    return ("<!doctype html><meta charset=utf-8><title>A/A noise regions</title>"
            "<style>body{font:14px sans-serif;margin:20px}td{border-top:1px solid #ccc;padding:6px;vertical-align:top}</style>"
            "<h1>Label unstable regions</h1><p>Each crop is a region that differed between repeat captures of the same state. "
            "Choose the most likely cause. Reviewer id: <input id=who></p>"
            f"<table>{rows}</table><button onclick='save()'>Download labels.json</button>"
            "<script>function save(){const who=document.getElementById('who').value.trim();if(!who){alert('reviewer id');return}"
            "const out=[...document.querySelectorAll('tr[data-id]')].map(t=>({region_id:t.dataset.id,reviewer_id:who,"
            "noise_cause:t.querySelector('.cause').value||null,confidence:Number(t.querySelector('.conf').value)||null,"
            "rationale:t.querySelector('.why').value,label_source:'human'}));"
            "const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(out,null,1)],"
            "{type:'application/json'}));a.download='labels-'+who+'.json';a.click()}</script>")
