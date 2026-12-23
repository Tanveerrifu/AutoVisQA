"""Command line: python -m evl validate --ref <session> --cur <session> [--records file]"""
from __future__ import annotations

import argparse
import json
import sys

from .core import Thresholds, validate_sessions
from .audit import audit_sessions


def audit_markdown(rep: dict) -> str:
    """Short Markdown summary for CI step summaries and pull-request comments."""
    s = rep["summary"]
    lines = ["### Evidence audit", "", f"Complete under checks: **{s['complete']}**  ",
             f"Identities: {s['identities']}, attempts: {s['manifest_attempts']}, records: {s['records']}", "",
             "| state | pairs |", "|---|---|"]
    lines += [f"| {state} | {count} |" for state, count in s["states"].items()]
    flagged = [p for p in rep["pairs"] if p["status"] != "CONSISTENT_UNDER_CHECKS"]
    if flagged:
        lines += ["", "| page | state | reasons |", "|---|---|---|"]
        lines += [f"| {p['identity']} | {p['status']} | {', '.join(sorted({r['code'] for r in p['reasons']}))} |"
                  for p in flagged[:50]]
        if len(flagged) > 50:
            lines.append(f"| ... | {len(flagged) - 50} more | |")
    lines += [f"- run issue: {i['code']}" for i in rep["issues"]]
    return "\n".join(lines) + "\n"


def _run_audit(a):
    try:
        rep = audit_sessions(a.ref, a.cur, a.records, pixel_tier=not a.metadata_only,
                             capture_evidence=a.require_capture_evidence)
        if a.out:
            with open(a.out, "w") as f:
                json.dump(rep, f, indent=2, allow_nan=False)
        if a.markdown:
            with open(a.markdown, "a") as f:
                f.write(audit_markdown(rep))
    except (OSError, ValueError) as exc:
        print(f"evl audit: {exc}", file=sys.stderr)
        return 2
    s = rep["summary"]
    print(f"EVL audit {rep['audit_version']} — {s['identities']} identities, {s['manifest_attempts']} attempts")
    for state, count in s["states"].items():
        print(f"  {state:<30}{count:>6}")
    print(f"  Complete under checks: {s['complete']}")
    for issue in rep["issues"]:
        print(f"  {issue['code']}")
    inconsistent = s["states"]["INCONSISTENT"] or any(i["severity"] == "INCONSISTENT" for i in rep["issues"])
    return int((a.require_complete and not s["complete"]) or (a.fail_on_inconsistent and bool(inconsistent)))


def _print_summary(rep: dict) -> None:
    s = rep["summary"]
    print(f"EVL {rep['evl_version']}  {s['ref_session']}  ->  {s['cur_session']}")
    rows = [("Matched pairs", s["pairs"]), ("No pair (F7)", s["no_pair_F7"]),
            ("Filename-collision tainted (F6)", s["tainted_F6"]),
            ("Metadata invalid (>=2 of H,S,B,T)", s["metadata_invalid"]),
            ("Reached arithmetic gate", s["reached_arithmetic_gate"]),
            ("Impossible records (F8)", s["impossible_F8"]),
            ("Records for different files (F8H)", s["misattributed_F8H"]),
            ("Valid", s["valid"])]
    for k, v in rows:
        print(f"  {k:<36}{v:>6}")
    bad = [p for p in rep["pairs"] if p["verdict"] == "INVALID"]
    if bad:
        print("\n  Invalid pairs:")
        for p in bad:
            extra = ""
            if p.get("d_reported") is not None and p.get("d_raw") is not None:
                extra = f"  reported={p['d_reported']} raw={p['d_raw']}"
            elif p.get("signals"):
                extra = f"  signals={','.join(p['signals'])}"
            print(f"   [{'/'.join(p['reasons'])}] {p['norm_url']}{extra}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="evl", description="Evidence Validation Layer for visual regression testing")
    sub = ap.add_subparsers(dest="cmd", required=True)
    audit = sub.add_parser("audit", help="audit evidence with explicit verification states (recommended)")
    audit.add_argument("--ref", required=True)
    audit.add_argument("--cur", required=True)
    audit.add_argument("--records", help="v5 comparison records with a versioned contract")
    audit.add_argument("--out", help="write the full JSON audit, including all attempts and records")
    audit.add_argument("--markdown", help="append a short Markdown summary to this file (e.g. $GITHUB_STEP_SUMMARY)")
    audit.add_argument("--metadata-only", action="store_true", help="skip digests and arithmetic (never complete)")
    audit.add_argument("--require-capture-evidence", action="store_true",
                       help="make url-v2 identity, state ids, readiness and environment evidence part of completeness")
    audit.add_argument("--fail-on-inconsistent", action="store_true", help="exit 1 for confirmed inconsistencies")
    audit.add_argument("--require-complete", action="store_true", help="exit 1 for any unresolved evidence or empty run")
    nz = sub.add_parser("noise", help="extract A/A noise regions from repeat captures and build a labelling page")
    nz.add_argument("--session", required=True, help="session captured with REPEAT>=2")
    nz.add_argument("--out", required=True)
    nz.add_argument("--mode", choices=("pixel", "region"), default="region")
    nz.add_argument("--radius", type=int, default=2)
    v = sub.add_parser("validate", help="validate two crawl sessions and (optionally) their diff records")
    v.add_argument("--ref", required=True, help="reference session folder (has summary.json, screenshots/)")
    v.add_argument("--cur", required=True, help="current session folder")
    v.add_argument("--records", help="visual_diff_summary.json produced by the diff back-end")
    v.add_argument("--out", help="write the full JSON report here")
    v.add_argument("--metadata-only", action="store_true", help="skip pixel-level checks (fast tier)")
    v.add_argument("--tau-h", type=float, default=2.0)
    v.add_argument("--tau-s", type=float, default=5.0)
    v.add_argument("--tau-b-kb", type=float, default=50.0)
    v.add_argument("--fail-on-invalid", action="store_true", help="exit 1 if any pair is INVALID (for CI gates)")
    a = ap.parse_args(argv)
    if a.cmd == "audit":
        return _run_audit(a)
    if a.cmd == "noise":
        from .noise_regions import extract
        try:
            regions, skipped = extract(a.session, a.out, a.mode, a.radius)
        except (OSError, ValueError) as exc:
            print(f"evl noise: {exc}", file=sys.stderr)
            return 2
        print(f"{len(regions)} unstable regions, {len(skipped)} states skipped -> {a.out}/index.html")
        return 0

    t = Thresholds(tau_h=a.tau_h, tau_s=a.tau_s, tau_b_bytes=int(a.tau_b_kb * 1024))
    rep = validate_sessions(a.ref, a.cur, a.records, t, pixel_tier=not a.metadata_only)
    _print_summary(rep)
    if a.out:
        with open(a.out, "w") as f:
            json.dump(rep, f, indent=2)
        print(f"\nReport written to {a.out}")
    if a.fail_on_invalid and any(p["verdict"] == "INVALID" for p in rep["pairs"]):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
