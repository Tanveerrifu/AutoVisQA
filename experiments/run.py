"""Run the full audit and the A/A prototype over the synthetic benchmark; write raw per-unit rows.

    python -m experiments.run --bench benchmark/out --out experiments/out

One unit is one (case, page) pair. units.json holds everything the tables need: ground truth by
construction, the full audit status and reason codes, record presence and diff percentage, the A/A
assessment, and audit latency. Tables are regenerated from this file alone (experiments/tables.py).
No threshold is tuned here.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

from benchmark.annotations import load_json, validate_case_manifest
from evl import audit_sessions
from evl.noise import assess, load_rgba, noise_mask

ROOT = Path(__file__).resolve().parents[1]
AA_RADIUS, AA_MIN_PIXELS = 2, 1     # fixed a priori, not tuned


def page_files(session: Path):
    rows = json.loads((session / "summary.json").read_text())
    return {(urlsplit(r["normalizedUrl"]).path or "/"): session / "screenshots" / Path(str(r["screenshotPath"]).replace("\\", "/")).name
            for r in rows if not r.get("error")}


def unit_truth(case, path):
    truth = case["truth"]
    invalid_pages = truth.get("invalid_pages")
    invalid = (not truth["evidence_valid"]) and (invalid_pages is None or path in invalid_pages)
    return {"evidence_valid": not invalid, "app_regression": truth["app_regression"]}


def run_case(bench: Path, case: dict) -> list:
    ref, cur, aa = (bench / "sessions" / case[k] for k in ("ref_session", "cur_session", "aa_session"))
    start = time.perf_counter()
    report = audit_sessions(ref, cur, bench / case["records"], capture_evidence=True)
    seconds = time.perf_counter() - start
    records = {urlsplit(r["normalizedUrl"]).path or "/": r for r in json.loads((bench / case["records"]).read_text())}
    ref_files, cur_files, aa_files = page_files(ref), page_files(cur), page_files(aa)
    units = []
    for pair in report["pairs"]:
        path = urlsplit(pair["identity"]).path or "/"
        record = records.get(path)
        aa_result = {"status": "INDETERMINATE", "reason": "NO_FILE"}
        try:
            ref_img = load_rgba(ref_files[path])
            mask = noise_mask([ref_img, load_rgba(aa_files[path])], radius=AA_RADIUS)
            aa_result = assess(ref_img, load_rgba(cur_files[path]), mask, AA_MIN_PIXELS)
        except (KeyError, OSError):
            pass
        units.append({
            "case_id": case["case_id"], "app": case["app"], "partition": case["partition"], "mechanism": case["mechanism"],
            "family": case["family"], "page": path, "truth": unit_truth(case, path),
            "status": pair["status"], "codes": sorted({r["code"] for r in pair["reasons"]}),
            "coverage_full": bool(pair["coverage"] and pair["coverage"]["full_images"]),
            "record_present": record is not None, "diff_percent": record["diffPercent"] if record else None,
            "aa": {k: v for k, v in aa_result.items() if k in ("status", "reason", "outside_pixels", "inside_pixels")},
            "case_audit_seconds": seconds})
    return units


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--bench", default=str(ROOT / "benchmark/out"))
    ap.add_argument("--out", default=str(ROOT / "experiments/out"))
    args = ap.parse_args(argv)
    bench = Path(args.bench).resolve()
    manifest = load_json(bench / "cases.json")
    problems = validate_case_manifest(manifest)
    if problems:
        print("invalid benchmark manifest:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 2
    units = []
    for case in manifest["cases"]:
        units += run_case(bench, case)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "units.json").write_text(json.dumps({
        "cohort": manifest["cohort"], "benchmark_seed": manifest["seed"], "benchmark_provenance": manifest["provenance"],
        "partitions": manifest["partitions"], "aa": {"radius": AA_RADIUS, "min_pixels": AA_MIN_PIXELS},
        "cases": len(manifest["cases"]), "units": units}, indent=1))
    print(f"{len(units)} units from {len(manifest['cases'])} cases -> {out / 'units.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
