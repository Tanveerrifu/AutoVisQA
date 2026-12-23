"""Regenerate every table from experiments/out/units.json alone, with a freeze guard.

    python -m experiments.tables --stage dev     # choose every tuned quantity on dev apps; write selection.json
    python -m experiments.freeze                 # record config + selection hash (the pre-registration point)
    python -m experiments.tables --stage test    # refuses unless the freeze matches; evaluates held-out apps

Tuned quantities and their grids live in experiments/config.json. Everything is synthetic: rates describe
the injected benchmark only. Units without output for a method (for example Playwright on post-hoc file
faults, which it never sees) are reported as not applicable, with their own denominators.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import defaultdict
from pathlib import Path

from evl.capture import evaluate_readiness
from experiments.stats import cluster_bootstrap, macro_average, wilson

ROOT = Path(__file__).resolve().parents[1]
DETECTOR_METHODS = ("structure_only", "provenance_only", "arithmetic_only", "capture_only", "pilot_metadata", "pilot_full")


def gated(unit):
    return unit["status"] != "CONSISTENT_UNDER_CHECKS"


def pixel(diff, tau):
    return "PASS" if diff is None else ("ALARM" if diff > tau else "PASS")


def aa_decision(status):
    return {"EXCEEDS_NOISE": "ALARM", "WITHIN_NOISE": "PASS"}.get(status, "ABSTAIN")


def decide(u, method, sel):
    """ALARM, PASS, ABSTAIN, or NA (method produced nothing for this unit)."""
    tau = sel["pixel_threshold_percent"]
    if method == "pixel_only":
        return pixel(u["diff_percent"], tau)
    if method == "legacy_pipeline":
        return pixel(u["legacy_diff_percent"], sel["legacy_threshold_percent"])
    if method == "ssim_only":
        return "PASS" if u["ssim"] is None else ("ALARM" if u["ssim"] < sel["ssim_alarm_below"] else "PASS")
    if method in ("playwright_default", "playwright_tuned"):
        pw = u["playwright"]
        if pw is None:
            return "NA"
        if method == "playwright_default" or pw["decision"] == "ERROR":
            return {"ERROR": "ABSTAIN"}.get(pw["decision"], pw["decision"])
        if pw["sizeMismatch"]:
            return "ALARM"
        return "ALARM" if (pw["diffPixels"] or 0) > sel["playwright_max_diff_pixels"] else "PASS"
    if method in DETECTOR_METHODS:
        return "ABSTAIN" if u["detectors"][method]["flag"] else pixel(u["diff_percent"], tau)
    if method == "full_evl":
        return "ABSTAIN" if gated(u) else pixel(u["diff_percent"], tau)
    if method == "full_evl_ssim":
        return "ABSTAIN" if gated(u) else ("PASS" if u["ssim"] is None else
                                          ("ALARM" if u["ssim"] < sel["ssim_alarm_below"] else "PASS"))
    if method in ("aa_prespecified", "aa_tuned"):
        key = sel["aa_prespecified"] if method == "aa_prespecified" else sel["aa_selected"]
        return "ABSTAIN" if gated(u) else aa_decision(u["aa"].get(key))
    raise ValueError(method)


def flagged(u, method):
    if method in DETECTOR_METHODS:
        return u["detectors"][method]["flag"]
    if method in ("full_evl", "full_evl_ssim", "aa_prespecified", "aa_tuned"):
        return gated(u)
    return False


METHODS = ("pixel_only", "legacy_pipeline", "ssim_only", "playwright_default", "playwright_tuned", *DETECTOR_METHODS,
           "full_evl", "full_evl_ssim", "aa_prespecified", "aa_tuned")
GATING = (*DETECTOR_METHODS, "full_evl")


def errors(units, method, sel):
    return sum(1 for u in units if (d := decide(u, method, sel)) in ("ALARM", "PASS")
               and (d == "ALARM") != u["truth"]["app_regression"])


def select(dev, config):
    """Smallest grid value with the fewest dev decision errors, per tuned quantity."""
    key = lambda c: f"{c['mode']}-k{c['k']}-r{c['radius']}"
    sel = {"aa_prespecified": key(config["aa_prespecified"])}

    def best(method, name, grid):
        scores = [(errors(dev, method, {**sel, **base, name: v}), i, v) for i, v in enumerate(grid)]
        return min(scores)[2], min(scores)[0]
    base = {"pixel_threshold_percent": 0.0, "legacy_threshold_percent": 0.0, "ssim_alarm_below": 0.99,
            "playwright_max_diff_pixels": 0, "aa_selected": sel["aa_prespecified"]}
    report = {}
    for method, name, grid in (("pixel_only", "pixel_threshold_percent", config["pixel_threshold_percent"]),
                               ("legacy_pipeline", "legacy_threshold_percent", config["pixel_threshold_percent"]),
                               ("ssim_only", "ssim_alarm_below", config["ssim_alarm_below"]),
                               ("playwright_tuned", "playwright_max_diff_pixels", config["playwright_max_diff_pixels"])):
        base[name], report[name] = best(method, name, grid)
    grid = [key({"mode": m, "k": k, "radius": r}) for m in config["aa_grid"]["mode"] for k in config["aa_grid"]["k"]
            for r in config["aa_grid"]["radius"]]
    base["aa_selected"], report["aa_selected"] = best("aa_tuned", "aa_selected", grid)
    sel.update(base)
    return sel, report


def metrics(units, method, sel):
    rows = [(u, decide(u, method, sel), flagged(u, method)) for u in units]
    na = sum(1 for r in rows if r[1] == "NA")
    rows = [r for r in rows if r[1] != "NA"]
    pick = lambda pred: [r for r in rows if pred(r[0])]
    invalid, valid = pick(lambda u: not u["truth"]["evidence_valid"]), pick(lambda u: u["truth"]["evidence_valid"])
    regress, clean = pick(lambda u: u["truth"]["app_regression"]), pick(lambda u: not u["truth"]["app_regression"])
    n = lambda sel_rows, pred: sum(1 for r in sel_rows if pred(r))
    return {"units": len(rows), "not_applicable": na, "invalid_units": len(invalid), "valid_units": len(valid),
            "regression_units": len(regress), "no_regression_units": len(clean),
            "flagged_invalid": n(invalid, lambda r: r[2]), "false_exclusions": n(valid, lambda r: r[2]),
            "incorrect_alarms": n(clean, lambda r: r[1] == "ALARM"),
            "retained_regression_alarms": n(regress, lambda r: r[1] == "ALARM"),
            "incorrect_passes": n(regress, lambda r: r[1] == "PASS"),
            "abstained": n(rows, lambda r: r[1] == "ABSTAIN"),
            "decided_wrong": n(rows, lambda r: r[1] in ("ALARM", "PASS") and (r[1] == "ALARM") != r[0]["truth"]["app_regression"]),
            "silent_no_record_passes": n(rows, lambda r: r[1] == "PASS" and r[0]["diff_percent"] is None and method != "playwright_tuned")}


RATES = {"invalid_flagged": ("flagged_invalid", "invalid_units"), "false_exclusion": ("false_exclusions", "valid_units"),
         "incorrect_alarm": ("incorrect_alarms", "no_regression_units"),
         "regression_recall": ("retained_regression_alarms", "regression_units"),
         "decision_error": ("decided_wrong", "units"), "abstention": ("abstained", "units")}


def fmt(num, den):
    if den == 0:
        return "n/a"
    lo, hi = wilson(num, den)
    return f"{num}/{den} = {num / den:.2f} [{lo:.2f}, {hi:.2f}]"


def main_table(units, sel, boot):
    by_app = defaultdict(list)
    for u in units:
        by_app[u["app"]].append(u)
    lines = ["| method | applicable | " + " | ".join(RATES) + " |", "|" + "---|" * (len(RATES) + 2)]
    detail = {}
    for method in METHODS:
        pooled = metrics(units, method, sel)
        per_app = {a: metrics(us, method, sel) for a, us in by_app.items()}
        entry = {"pooled": pooled, "per_app": per_app, "rates": {}}
        for name, (n, d) in RATES.items():
            pairs = [(m[n], m[d]) for m in per_app.values()]
            entry["rates"][name] = {"pooled": [pooled[n], pooled[d]], "macro": macro_average(pairs),
                                    "bootstrap": cluster_bootstrap(pairs, n_boot=boot["n_boot"], seed=boot["seed"])}
        lines.append(f"| {method} | {pooled['units']} | " + " | ".join(fmt(pooled[n], pooled[d]) for n, d in RATES.values()) + " |")
        detail[method] = entry
    return lines, detail


def mechanism_table(units):
    lines = ["| mechanism | invalid units | " + " | ".join(GATING) + " |", "|" + "---|" * (len(GATING) + 2)]
    for mech in sorted({u["mechanism"] for u in units}):
        us = [u for u in units if u["mechanism"] == mech and not u["truth"]["evidence_valid"]]
        if us:
            lines.append(f"| {mech} | {len(us)} | " + " | ".join(f"{sum(flagged(u, m) for u in us)}/{len(us)}" for m in GATING) + " |")
    return lines


def recapture_table(units, sel):
    """Same capture-level units with and without bounded recapture; validity truth after recapture is
    re-established from the final image, not from the auditor."""
    us = [u for u in units if u["recapture"]]
    tau = sel["pixel_threshold_percent"]
    rows = {"full_evl (single capture)": [], "full_evl + bounded recapture": []}
    for u in us:
        rows["full_evl (single capture)"].append((decide(u, "full_evl", sel), u["truth"]["evidence_valid"], u["truth"]["app_regression"]))
        rc = u["recapture"]
        d = "ABSTAIN" if rc["status"] != "CONSISTENT_UNDER_CHECKS" else pixel(rc["diff_percent"], tau)
        rows["full_evl + bounded recapture"].append((d, rc["evidence_valid_after"], u["truth"]["app_regression"]))
    lines = ["| variant | units | invalid evidence remaining | abstained | incorrect alarms | regression alarms | decision errors |",
             "|---|---|---|---|---|---|---|"]
    for name, rs in rows.items():
        lines.append(f"| {name} | {len(rs)} | {sum(not v for _, v, _ in rs)} | {sum(d == 'ABSTAIN' for d, _, _ in rs)} | "
                     f"{sum(d == 'ALARM' and not r for d, _, r in rs)} | {sum(d == 'ALARM' and r for d, _, r in rs)}/{sum(r for _, _, r in rs)} | "
                     f"{sum(d in ('ALARM', 'PASS') and (d == 'ALARM') != r for d, _, r in rs)} |")
    attempts = [u["recapture"]["superseded"] for u in us]
    lines += ["", f"Superseded attempts kept: {sum(attempts)} over {len(us)} pages "
                  f"(pages recaptured at least once: {sum(a > 0 for a in attempts)})."]
    return lines


def sensitivity(units, config, sel):
    out = ["### Pixel threshold (descriptive; selection used dev only)", "",
           "| threshold % | pixel_only errors | full_evl errors | full_evl regression alarms |", "|---|---|---|---|"]
    for tau in config["pixel_threshold_percent"]:
        s = {**sel, "pixel_threshold_percent": tau}
        reg = sum(1 for u in units if u["truth"]["app_regression"] and decide(u, "full_evl", s) == "ALARM")
        out.append(f"| {tau} | {errors(units, 'pixel_only', s)} | {errors(units, 'full_evl', s)} | {reg} |")
    out += ["", "### Readiness quiet-time limit (network and DOM), current capture evidence only", "",
            "| limit ms | delayed_fetch flagged | delayed_timer flagged | valid units flagged |", "|---|---|---|---|"]
    for q in config["readiness_quiet_ms_sensitivity"]:
        def nr(u):
            ev = u["readiness"]["cur"]
            return ev is not None and evaluate_readiness(ev, q, q)["status"] != "READY"
        sel_units = lambda mech: [u for u in units if u["mechanism"] == mech and not u["truth"]["evidence_valid"]]
        valid = [u for u in units if u["truth"]["evidence_valid"]]
        out.append(f"| {q} | {sum(map(nr, sel_units('delayed_fetch')))}/{len(sel_units('delayed_fetch'))} | "
                   f"{sum(map(nr, sel_units('delayed_timer')))}/{len(sel_units('delayed_timer'))} | {sum(map(nr, valid))}/{len(valid)} |")
    out += ["", "### A/A settings (gated by the full audit)", "",
            "| setting | decision errors | incorrect alarms | regression alarms | abstained |", "|---|---|---|---|---|"]
    keys = sorted({k for u in units for k in u["aa"]})
    for k in keys:
        s = {**sel, "aa_selected": k}
        m = metrics(units, "aa_tuned", s)
        out.append(f"| {k} | {m['decided_wrong']} | {m['incorrect_alarms']} | {m['retained_regression_alarms']}/{m['regression_units']} | {m['abstained']} |")
    return out


def cost_table(units):
    per_case = {}
    for u in units:
        per_case.setdefault(u["case_id"], u["timings_s"])
    lines = ["| stage | cases | median s/page | p95 s/page |", "|---|---|---|---|"]
    stages = [("capture (crawler, whole session)", "capture_cur_session"), ("v5 pixel comparison", "v5_case"),
              ("SSIM comparison", "ssim_case"), ("legacy pipeline", "legacy_case"), ("Playwright compare run", "playwright_case"),
              ("full audit (pixel tier + capture evidence)", "audit_case")]
    for name, key in stages:
        vals = sorted(t[key] / max(1, t["pages_in_case"]) for t in per_case.values() if t.get(key) is not None)
        if vals:
            p95 = vals[min(len(vals) - 1, int(0.95 * (len(vals) - 1) + 0.5))]
            lines.append(f"| {name} | {len(vals)} | {statistics.median(vals):.3f} | {p95:.3f} |")
    return lines + ["", "Capture and Playwright include browser start-up and the fixed settle wait; recapture sessions add their waits."]


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--units", default=str(ROOT / "experiments/out/units.json"))
    ap.add_argument("--out", default=str(ROOT / "experiments/out"))
    ap.add_argument("--config", default=str(ROOT / "experiments/config.json"))
    ap.add_argument("--stage", choices=("dev", "test"), required=True)
    args = ap.parse_args(argv)
    data = json.loads(Path(args.units).read_text())
    config = json.loads(Path(args.config).read_text())
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    if data.get("cohort") != "synthetic-injected":
        print("refusing: these tables are labelled for the synthetic cohort only", file=sys.stderr)
        return 2
    units = data["units"]
    dev = [u for u in units if u["partition"] == "dev"]
    test = [u for u in units if u["partition"] == "test"]
    if not dev or not test or {u["app"] for u in dev} & {u["app"] for u in test}:
        print("need disjoint, nonempty dev and test partitions", file=sys.stderr)
        return 2
    sel, dev_errors = select(dev, config)
    dev_hash = digest(dev)
    if args.stage == "dev":
        (out / "selection.json").write_text(json.dumps({"selection": sel, "dev_errors": dev_errors,
                                                        "config_sha256": digest(config), "dev_units_sha256": dev_hash}, indent=1))
        part, name = dev, "dev (selection only; not for claims)"
    else:
        freeze_path = out / "freeze.json"
        if not freeze_path.exists():
            print("refusing: run `python -m experiments.freeze` after the dev stage first", file=sys.stderr)
            return 2
        freeze = json.loads(freeze_path.read_text())
        current = {"config_sha256": digest(config), "selection_sha256": digest(sel), "dev_units_sha256": dev_hash}
        changed = [k for k, v in current.items() if freeze.get(k) != v]
        if changed:
            print(f"refusing: {', '.join(changed)} changed since the freeze at {freeze.get('frozen_at')}", file=sys.stderr)
            return 2
        part, name = test, "test (held-out applications, frozen selection)"
    boot = config["bootstrap"]
    table, detail = main_table(part, sel, boot)
    md = [f"# Synthetic benchmark results: {name}", "",
          "**Synthetic cohort.** Injected prevalence is a design choice; no rate here describes real applications. "
          "Applications differ only cosmetically. Wilson 95% intervals treat page pairs as independent, which they are not; "
          "results.json holds project-level bootstrap intervals over very few clusters.", "",
          f"Browser: {sorted({u['browser'] for u in part})}. Applications: {sorted({u['app'] for u in part})}. Units: {len(part)}.", "",
          "Selected on dev: " + ", ".join(f"`{k}` = {v}" for k, v in sel.items()), "", "## Decisions", ""] + table
    md += ["", "## Invalid evidence flagged, by mechanism (gating methods)", ""] + mechanism_table(part)
    md += ["", "## Bounded recapture (capture-level cases)", ""] + recapture_table(part, sel)
    md += ["", "## Sensitivity", ""] + sensitivity(part, config, sel)
    md += ["", "## Cost", ""] + cost_table(part)
    (out / f"tables_{args.stage}.md").write_text("\n".join(md) + "\n")
    (out / f"results_{args.stage}.json").write_text(json.dumps({"selection": sel, "methods": detail}, indent=1))
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    sys.exit(main())
