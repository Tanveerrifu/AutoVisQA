"""Regenerate every table from experiments/out/units.json (raw rows) alone.

    python -m experiments.tables --units experiments/out/units.json --out experiments/out

The only choice made here is the pixel-difference threshold of the downstream decision, selected
on the development partition (smallest value with the fewest decision errors) and then frozen for
the test partition. Ablations are post-hoc projections of one full audit onto reason-code families,
not separate executions. Everything is synthetic: rates describe the injected benchmark only.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from experiments.stats import cluster_bootstrap, macro_average, wilson

GRID = (0.0, 0.01, 0.05, 0.1, 0.5, 1.0, 2.0, 5.0)
STRUCTURE = {"MISSING_PAIR", "CAPTURE_ERROR", "AMBIGUOUS_IDENTITY", "FILENAME_COLLISION", "UNREADABLE_CAPTURE",
             "UNSUPPORTED_IMAGE_FORMAT", "UNSUPPORTED_PNG_DEPTH", "MISSING_RECORD", "DUPLICATE_RECORD"}
FAMILIES = {
    "provenance_only": {"RECORD_FILE_MISMATCH", "MANIFEST_FILE_MISMATCH", "MANIFEST_METADATA_MISMATCH"},
    "metadata_only": {"METADATA_SIGNALS", "INVALID_TIMING", "PARTIAL_COMPARISON"},
    "arithmetic_only": {"IMPOSSIBLE_COUNT", "RECORD_GEOMETRY_MISMATCH", "RECORD_SCHEMA", "RECORD_IDENTITY_MISMATCH"},
    "capture_evidence_only": {"IDENTITY_POLICY_MISSING", "IDENTITY_POLICY_MISMATCH", "IDENTITY_NOT_REPRODUCIBLE",
                              "STATE_ID_MISMATCH", "STATE_LABEL_MISMATCH", "FINAL_URL_MISSING", "FINAL_URL_INVALID",
                              "REDIRECT_FLAG_MISMATCH", "REDIRECT_DIVERGENCE", "READINESS_MISSING",
                              "READINESS_POLICY_UNSUPPORTED", "READINESS_MALFORMED", "NOT_READY", "ENVIRONMENT_MISSING",
                              "ENVIRONMENT_MALFORMED", "ENVIRONMENT_MISMATCH", "RECORD_STATE_MISSING"},
    "structure_only": STRUCTURE,
}
METHODS = ("pixel_only", *FAMILIES, "full_evl", "aa_gated")


def flagged(unit, method):
    if method == "pixel_only":
        return False
    if method == "full_evl" or method == "aa_gated":
        return unit["status"] != "CONSISTENT_UNDER_CHECKS"
    return bool(FAMILIES[method] & set(unit["codes"]))


def decide(unit, method, tau):
    """ALARM, PASS or ABSTAIN. A missing record is a silent PASS for a pixel-only pipeline."""
    if flagged(unit, method):
        return "ABSTAIN"
    if method == "aa_gated":
        return {"EXCEEDS_NOISE": "ALARM", "WITHIN_NOISE": "PASS"}.get(unit["aa"]["status"], "ABSTAIN")
    if unit["diff_percent"] is None:
        return "PASS"
    return "ALARM" if unit["diff_percent"] > tau else "PASS"


def tune_tau(units):
    def errors(tau):
        return sum((decide(u, "pixel_only", tau) == "ALARM") != u["truth"]["app_regression"] for u in units)
    best = min(errors(t) for t in GRID)
    return next(t for t in GRID if errors(t) == best), best


def metrics(units, method, tau):
    rows = [(u, decide(u, method, tau), flagged(u, method)) for u in units]
    invalid = [r for r in rows if not r[0]["truth"]["evidence_valid"]]
    valid = [r for r in rows if r[0]["truth"]["evidence_valid"]]
    regress = [r for r in rows if r[0]["truth"]["app_regression"]]
    clean = [r for r in rows if not r[0]["truth"]["app_regression"]]
    count = lambda sel, pred: sum(1 for r in sel if pred(r))
    out = {
        "units": len(rows), "invalid_units": len(invalid), "valid_units": len(valid), "regression_units": len(regress),
        "flagged_invalid": count(invalid, lambda r: r[2]), "false_exclusions": count(valid, lambda r: r[2]),
        "incorrect_alarms": count(clean, lambda r: r[1] == "ALARM"), "no_regression_units": len(clean),
        "retained_regression_alarms": count(regress, lambda r: r[1] == "ALARM"),
        "incorrect_passes": count(regress, lambda r: r[1] == "PASS"),
        "regression_abstained": count(regress, lambda r: r[1] == "ABSTAIN"),
        "abstained": count(rows, lambda r: r[1] == "ABSTAIN"),
        "decided_correct": count(rows, lambda r: r[1] != "ABSTAIN" and (r[1] == "ALARM") == r[0]["truth"]["app_regression"]),
        "decided_wrong": count(rows, lambda r: r[1] != "ABSTAIN" and (r[1] == "ALARM") != r[0]["truth"]["app_regression"]),
        "silent_no_record_passes": count(rows, lambda r: r[1] == "PASS" and r[0]["diff_percent"] is None)}
    return out


RATES = {
    "invalid_flagged_rate": ("flagged_invalid", "invalid_units"),
    "false_exclusion_rate": ("false_exclusions", "valid_units"),
    "incorrect_alarm_rate": ("incorrect_alarms", "no_regression_units"),
    "regression_recall": ("retained_regression_alarms", "regression_units"),
    "decision_error_rate": ("decided_wrong", "units"),
    "abstention_rate": ("abstained", "units"),
}


def fmt(num, den):
    if den == 0:
        return "n/a"
    lo, hi = wilson(num, den)
    return f"{num}/{den} = {num / den:.2f} [{lo:.2f}, {hi:.2f}]"


def partition_table(units, tau, seed):
    lines = []
    by_app = defaultdict(list)
    for u in units:
        by_app[u["app"]].append(u)
    header = "| method | " + " | ".join(RATES) + " |"
    lines += [header, "|" + "---|" * (len(RATES) + 1)]
    detail = {}
    for method in METHODS:
        pooled = metrics(units, method, tau)
        per_app = {a: metrics(us, method, tau) for a, us in by_app.items()}
        cells, entry = [], {"pooled": pooled, "per_app": per_app, "rates": {}}
        for name, (n, d) in RATES.items():
            boot = cluster_bootstrap([(m[n], m[d]) for m in per_app.values()], n_boot=2000, seed=seed)
            macro = macro_average([(m[n], m[d]) for m in per_app.values()])
            entry["rates"][name] = {"pooled": [pooled[n], pooled[d]], "bootstrap": boot, "macro": macro[0],
                                    "macro_clusters_used": macro[1], "macro_clusters_excluded": macro[2]}
            cells.append(fmt(pooled[n], pooled[d]))
        lines.append(f"| {method} | " + " | ".join(cells) + " |")
        detail[method] = entry
    return lines, detail


def mechanism_table(units, tau):
    mechs = sorted({u["mechanism"] for u in units})
    lines = ["| mechanism | invalid units | " + " | ".join(m for m in METHODS if m != "pixel_only") + " |",
             "|" + "---|" * (len(METHODS) + 1)]
    for mech in mechs:
        us = [u for u in units if u["mechanism"] == mech and not u["truth"]["evidence_valid"]]
        if not us:
            continue
        cells = [f"{sum(flagged(u, m) for u in us)}/{len(us)}" for m in METHODS if m != "pixel_only"]
        lines.append(f"| {mech} | {len(us)} | " + " | ".join(cells) + " |")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--units", default="experiments/out/units.json")
    ap.add_argument("--out", default="experiments/out")
    ap.add_argument("--seed", type=int, default=20261223)
    args = ap.parse_args(argv)
    data = json.loads(Path(args.units).read_text())
    if data.get("cohort") != "synthetic-injected":
        print("refusing: tables are labelled for the synthetic cohort only", file=sys.stderr)
        return 2
    units = data["units"]
    dev = [u for u in units if u["partition"] == "dev"]
    test = [u for u in units if u["partition"] == "test"]
    if not dev or not test or {u["app"] for u in dev} & {u["app"] for u in test}:
        print("need disjoint, nonempty dev and test partitions", file=sys.stderr)
        return 2
    tau, dev_errors = tune_tau(dev)
    md = ["# Synthetic benchmark results (regenerated from units.json)", "",
          "**Synthetic cohort.** Injected failure prevalence is a design choice; none of these rates describes real applications. "
          f"Ablation rows are post-hoc projections of one audit. `aa_gated` is a prototype of the idea in docs/IDEA_AA_CALIBRATED_VALIDITY.md.", "",
          f"Pixel-difference threshold chosen on the dev partition only: **{tau}%** ({dev_errors} dev decision errors), frozen for test.",
          f"Units: {len(units)} (dev {len(dev)}, test {len(test)}); applications: dev {sorted({u['app'] for u in dev})}, "
          f"test {sorted({u['app'] for u in test})}. Intervals in the tables are Wilson 95% over pooled units and treat units as "
          "independent, which they are not; the JSON also holds a project-level bootstrap, based on very few clusters.", ""]
    results = {"tau": tau, "dev_errors": dev_errors, "partitions": {}}
    for name, part in (("test (held-out applications)", test), ("dev (used to choose the threshold; not for claims)", dev)):
        table, detail = partition_table(part, tau, args.seed)
        md += [f"## {name}", ""] + table + [""]
        results["partitions"][name.split()[0]] = detail
        md += [f"### Flagged share by mechanism, {name.split()[0]} (invalid units only)", ""] + mechanism_table(part, tau) + [""]
    latency = sorted({(u["case_id"], u["case_audit_seconds"]) for u in units})
    secs = sorted(s for _, s in latency)
    p95 = secs[min(len(secs) - 1, int(0.95 * (len(secs) - 1) + 0.5))]
    md += ["## Audit cost (full audit with pixel checks, per case of 3 pages)", "",
           f"median {statistics.median(secs):.3f}s, p95 {p95:.3f}s, over {len(secs)} cases. Capture, comparison and recapture cost are not included.", ""]
    results["audit_seconds"] = {"median": statistics.median(secs), "p95": p95, "cases": len(secs)}
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "tables.md").write_text("\n".join(md))
    (out / "results.json").write_text(json.dumps(results, indent=1))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
