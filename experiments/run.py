"""Run every method over the synthetic benchmark and write raw per-unit rows (experiments/out/units.json).

    python -m experiments.run --bench benchmark/out --out experiments/out

One unit is one (case, page). Each row holds ground truth by construction and every method's raw output:
full audit, standalone ablation detectors, the pilot pipeline, the legacy comparison pipeline, v5 pixel
difference, SSIM, the independent Playwright workflow, A/A assessments over a grid of settings, bounded
recapture, raw readiness evidence and stage timings. No threshold is chosen here (see tables.py).
"""
from __future__ import annotations

import argparse
import itertools
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from benchmark.annotations import load_json, validate_case_manifest
from evl import audit_sessions
from evl.capture import normalize_url_v2
from evl.noise import assess, load_rgba, noise_mask, session_captures
from experiments.detectors import DETECTORS

ROOT = Path(__file__).resolve().parents[1]


def page_of(identity):
    return urlsplit(identity).path or "/"


def primary_files(session: Path):
    out = {}
    for r in json.loads((session / "summary.json").read_text()):
        if not r.get("error") and r.get("role", "primary") == "primary":
            out[page_of(r["normalizedUrl"])] = session / "screenshots" / Path(str(r["screenshotPath"]).replace("\\", "/")).name
    return out


def primary_entries(session: Path):
    return {page_of(r["normalizedUrl"]): r for r in json.loads((session / "summary.json").read_text())
            if r.get("role", "primary") == "primary" and not r.get("error")}


def by_page(path: Path, key="normalizedUrl"):
    if not path or not path.exists():
        return {}
    return {page_of(r[key]): r for r in json.loads(path.read_text())}


def legacy_base(name):
    return re.sub(r"_\d+\.(png|jpg)$", ".png", name, flags=re.I)   # the legacy pipeline's own pairing key


class AAMasks:
    """Noise masks from the reference session's primary + repeat captures, cached per setting."""

    def __init__(self, grid):
        self.grid, self.cache = grid, {}

    def masks(self, ref: Path):
        if ref not in self.cache:
            caps = {page_of(k): v for k, v in session_captures(ref).items()}
            self.cache[ref] = {(page, m, k, r): noise_mask(c[:k], radius=r, mode=m) if len(c) >= k else None
                               for page, c in caps.items()
                               for m, k, r in itertools.product(self.grid["mode"], self.grid["k"], self.grid["radius"])}
            self.cache[ref]["_ref"] = {page: c[0] for page, c in caps.items()}
        return self.cache[ref]


def unit_truth(case, page):
    truth = case["truth"]
    invalid_pages = truth.get("invalid_pages")
    invalid = (not truth["evidence_valid"]) and (invalid_pages is None or page in invalid_pages)
    return {"evidence_valid": not invalid, "app_regression": truth["app_regression"]}


def run_case(bench: Path, case: dict, aa: AAMasks, timings: dict) -> list:
    S = bench / "sessions"
    ref, cur = S / case["ref_session"], S / case["cur_session"]
    records = bench / case["records"]
    t0 = time.perf_counter()
    report = audit_sessions(ref, cur, records, capture_evidence=True)
    audit_s = time.perf_counter() - t0
    detector_flags, detector_s = {}, {}
    for name, fn in DETECTORS.items():
        t0 = time.perf_counter()
        detector_flags[name] = {page_of(k): v for k, v in fn(ref, cur, records).items()}
        detector_s[name] = time.perf_counter() - t0
    v5 = by_page(records)
    comp = case.get("comparators") or {}
    ssim = by_page(bench / comp["ssim"]) if comp.get("ssim") else {}
    legacy_rows = {r["page"]: r for r in json.loads((bench / comp["legacy"]).read_text())} if comp.get("legacy") else {}
    pw = {}
    if comp.get("playwright"):
        for row in json.loads((bench / comp["playwright"]).read_text())["rows"]:
            pw[page_of(normalize_url_v2(row["url"]))] = row
    rc_status, rc_v5, rc_valid = {}, {}, {}
    if case.get("recapture"):
        rc = case["recapture"]
        rc_report = audit_sessions(ref, S / rc["session"], bench / rc["records"], capture_evidence=True)
        rc_status = {page_of(p["identity"]): (p["status"], sorted({r["code"] for r in p["reasons"]}),
                                              sum(a["role"] == "superseded" for a in p["other_attempts"]["cur"]))
                     for p in rc_report["pairs"]}
        rc_v5 = by_page(bench / rc["records"])
        rc_valid = rc.get("page_valid_after") or {}
    masks = aa.masks(ref)
    cur_files, cur_entries, ref_entries = primary_files(cur), primary_entries(cur), primary_entries(ref)
    pages_cur = {page_of(k) for k in cur_files}
    t = lambda key: timings.get(key)
    units = []
    for pair in report["pairs"]:
        page = page_of(pair["identity"])
        truth = unit_truth(case, page)
        aa_results = {}
        if page in cur_files and page in masks["_ref"]:
            cur_img = load_rgba(cur_files[page])
            for (p, m, k, r), mask in masks.items():
                if p == page:
                    aa_results[f"{m}-k{k}-r{r}"] = assess(masks["_ref"][page], cur_img, mask)["status"]
        record = v5.get(page)
        cur_file = cur_files.get(page)
        legacy = legacy_rows.get(legacy_base(cur_file.name)) if cur_file else None
        try:
            legacy_pct = float(legacy["diffPercent"]) if legacy and "skipped" not in str(legacy["diffPercent"]) else None
        except (TypeError, ValueError):
            legacy_pct = None
        units.append({
            "case_id": case["case_id"], "app": case["app"], "partition": case["partition"], "mechanism": case["mechanism"],
            "family": case["family"], "browser": case.get("browser", "chrome"), "page": page, "truth": truth,
            "status": pair["status"], "codes": sorted({r["code"] for r in pair["reasons"]}),
            "coverage_full": bool(pair["coverage"] and pair["coverage"]["full_images"]),
            "record_present": record is not None, "diff_percent": record["diffPercent"] if record else None,
            "detectors": {n: f.get(page, {"flag": False, "codes": []}) for n, f in detector_flags.items()},
            "ssim": ssim[page]["mssim"] if page in ssim else None,
            "legacy_diff_percent": legacy_pct,
            "playwright": ({k: pw[page][k] for k in ("decision", "diffPixels", "sizeMismatch")} if page in pw else None),
            "aa": aa_results,
            "recapture": ({"status": rc_status[page][0], "codes": rc_status[page][1], "superseded": rc_status[page][2],
                           "diff_percent": rc_v5[page]["diffPercent"] if page in rc_v5 else None,
                           "evidence_valid_after": rc_valid.get(page, truth["evidence_valid"]) if case["family"] == "fault"
                           else truth["evidence_valid"]} if page in rc_status else None),
            "readiness": {"ref": (ref_entries.get(page) or {}).get("readiness"), "cur": (cur_entries.get(page) or {}).get("readiness")},
            "timings_s": {"audit_case": audit_s, "detectors_case": detector_s,
                          "capture_cur_session": t(f"capture:{case['cur_session'].rsplit('-', 4)[0]}"),
                          "v5_case": t(f"v5:{case['case_id']}"), "ssim_case": t(f"ssim:{case['case_id']}"),
                          "legacy_case": t(f"legacy:{case['case_id']}"),
                          "playwright_case": t(f"playwright:{case['app']}:{case['mechanism']}"),
                          "pages_in_case": len(pages_cur)},
        })
    return units


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=str(ROOT / "benchmark/out"))
    ap.add_argument("--out", default=str(ROOT / "experiments/out"))
    ap.add_argument("--config", default=str(ROOT / "experiments/config.json"))
    args = ap.parse_args(argv)
    bench = Path(args.bench).resolve()
    manifest = load_json(bench / "cases.json")
    problems = validate_case_manifest(manifest)
    if problems:
        print("invalid benchmark manifest:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    config = json.loads(Path(args.config).read_text())
    aa = AAMasks(config["aa_grid"])
    timings = manifest["provenance"].get("timings_s", {})
    units = []
    for case in manifest["cases"]:
        units += run_case(bench, case, aa, timings)
        print(f"{case['case_id']}: {len(units)} units", flush=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "units.json").write_text(json.dumps({
        "cohort": manifest["cohort"], "benchmark_version": manifest["benchmark_version"], "benchmark_seed": manifest["seed"],
        "benchmark_provenance": manifest["provenance"], "partitions": manifest["partitions"], "cases": len(manifest["cases"]),
        "units": units}, indent=1))
    print(f"{len(units)} units from {len(manifest['cases'])} cases -> {out / 'units.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
