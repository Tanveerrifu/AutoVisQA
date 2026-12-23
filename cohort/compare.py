"""Plan comparisons for a collected cohort, run the comparators and audit, and write blank label sheets.

    python -m cohort.compare --cohort cohort_out/docs-site

Pairs (always within one browser, never across browsers):
  unchanged: session 1 vs session k of the same version (A/A across sessions)
  change:    session 1 of each version vs session 1 of the next version, in spec order
Outputs, in separate folders so reviewers never see detector output:
  results/   v5 records, SSIM records and the full audit per pair (for analysis)
  labels/    one annotation template per reviewer slot, listing case ids only
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from benchmark.annotations import template_for
from evl import audit_sessions

ROOT = Path(__file__).resolve().parents[1]


def plan(record):
    by = {}
    for s in record["sessions"]:
        by.setdefault((s["browser"], s["version"]), []).append(s)
    versions = list(record["spec"]["versions"])
    pairs = []
    for (browser, version), ss in sorted(by.items()):
        ss.sort(key=lambda s: s["session_index"])
        for other in ss[1:]:
            pairs.append({"kind": "unchanged", "browser": browser, "ref": ss[0]["dir"], "cur": other["dir"],
                          "versions": [version, version]})
    for browser in sorted({s["browser"] for s in record["sessions"]}):
        for a, b in zip(versions, versions[1:]):
            ra, rb = by.get((browser, a)), by.get((browser, b))
            if ra and rb:
                pairs.append({"kind": "change", "browser": browser, "ref": ra[0]["dir"], "cur": rb[0]["dir"], "versions": [a, b]})
    for i, p in enumerate(pairs, 1):
        p["pair_id"] = f"{record['app']}__p{i:03d}"
    return pairs


def compare(cohort_dir: Path, reviewers=("reviewer1", "reviewer2")):
    record = json.loads((cohort_dir / "cohort.json").read_text())
    sessions = cohort_dir / "sessions"
    pairs = plan(record)
    results = cohort_dir / "results"
    results.mkdir(exist_ok=True)
    case_ids = []
    for p in pairs:
        for tool in ("visual_diff_v5.js", "ssim_compare.js"):
            subprocess.run(["node", str(ROOT / "analysis" / tool), "--results", str(sessions), "--ref", p["ref"],
                            "--cur", p["cur"], "--out", p["pair_id"]], check=True, capture_output=True)
        records = sessions / "visual_diffs_v5" / p["pair_id"] / "visual_diff_summary.json"
        report = audit_sessions(sessions / p["ref"], sessions / p["cur"], records, capture_evidence=True)
        (results / f"{p['pair_id']}.audit.json").write_text(json.dumps(report, indent=1))
        p["records"] = str(records.relative_to(cohort_dir))
        p["ssim"] = str((sessions / "ssim" / p["pair_id"] / "ssim_summary.json").relative_to(cohort_dir))
        p["audit"] = f"results/{p['pair_id']}.audit.json"
        p["identities"] = [q["identity"] for q in report["pairs"]]
        case_ids += [f"{p['pair_id']}::{ident}" for ident in p["identities"]]
    (results / "pairs.json").write_text(json.dumps(pairs, indent=1))
    labels = cohort_dir / "labels"
    labels.mkdir(exist_ok=True)
    for who in reviewers:
        (labels / f"{who}.json").write_text(json.dumps(template_for(case_ids, who), indent=1))
    return pairs, case_ids


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--cohort", required=True)
    args = ap.parse_args(argv)
    try:
        pairs, case_ids = compare(Path(args.cohort))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"cohort.compare: {exc}", file=sys.stderr)
        return 2
    print(f"{len(pairs)} pairs, {len(case_ids)} page cases; label sheets in {args.cohort}/labels/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
