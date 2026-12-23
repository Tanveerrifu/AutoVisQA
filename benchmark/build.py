"""Build the synthetic benchmark: capture sessions with the real crawler, derive post-hoc faults,
run the v5 comparison backend, verify every injected failure actually manifested, and write
cases.json with provenance.

    python -m benchmark.build --out benchmark/out --seed 20261223 --apps 4

Labels are by construction (label_source 'construction'). The cohort is synthetic: injected
prevalence says nothing about real-world rates. Manifestation checks use only image bytes and the
crawler's own observations, never the audit code under evaluation.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import platform
import time
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from PIL import Image

from benchmark.annotations import validate_case_manifest
from benchmark.sites import BenchServer, MODES
from evl.noise import diff_mask, load_rgba

ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_VERSION = 2
WAIT_MS, LATE_WAIT_MS = 1200, 700
VIEWPORT, WIDE_VIEWPORT = (800, 600), (1024, 700)
VISIBLE_FRACTION = 0.02      # a fault must change at least this share of pixels to count as manifested
REGRESSION_FRACTION = 0.005

# session name -> (server mode, wait ms, viewport)
CAPTURES = {
    "ref": ("base", WAIT_MS, VIEWPORT), "aa": ("base", WAIT_MS, VIEWPORT), "unchanged": ("base", WAIT_MS, VIEWPORT),
    "css_style": ("css_style", WAIT_MS, VIEWPORT), "css_layout": ("css_layout", WAIT_MS, VIEWPORT),
    "delayed_fetch": ("delayed_fetch", LATE_WAIT_MS, VIEWPORT), "delayed_timer": ("delayed_timer", LATE_WAIT_MS, VIEWPORT),
    "missing_asset": ("missing_asset", WAIT_MS, VIEWPORT), "other_state": ("other_state", WAIT_MS, VIEWPORT),
    "wrong_page": ("wrong_page", WAIT_MS, VIEWPORT), "redirect_login": ("redirect_login", WAIT_MS, VIEWPORT),
    "viewport": ("base", WAIT_MS, WIDE_VIEWPORT),
}
POST_HOC = ("truncation", "overwritten", "missing_record")
# mechanism -> (family, evidence_valid, app_regression, pages affected or None for all)
MECHANISMS = {
    "unchanged": ("control", True, False, None),
    "css_style": ("regression", True, True, None), "css_layout": ("regression", True, True, None),
    "delayed_fetch": ("fault", False, False, None), "delayed_timer": ("fault", False, False, None),
    "missing_asset": ("fault", False, False, None), "other_state": ("fault", False, False, None),
    "viewport": ("fault", False, False, None),
    "wrong_page": ("fault", False, False, ["/products.html"]), "redirect_login": ("fault", False, False, ["/products.html"]),
    "truncation": ("fault", False, False, ["/products.html"]), "overwritten": ("fault", False, False, ["/"]),
    "missing_record": ("fault", False, False, ["/contact.html"]),
}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sh(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


TIMINGS = {}
REPEATS = 5            # in-session A/A repeats of every reference capture
RECAPTURE, RECAPTURE_WAIT = 2, 1500


def crawl(out: Path, port: int, label: str, wait: int, viewport, browser="chrome", extra_env=None) -> Path:
    started = time.perf_counter()
    cwd = out / "crawl_cwd" / label
    cwd.mkdir(parents=True, exist_ok=True)
    (cwd / "config.json").write_text(json.dumps({
        "startUrl": f"http://127.0.0.1:{port}/", "waitTime": wait, "maxDepth": 1, "outputDir": "../../sessions",
        "headless": True, "screenshotLimit": 6, "savePdf": False,
        "viewport": {"width": viewport[0], "height": viewport[1]}}))
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", ""), "RUN_LABEL": label,
           "STATE_LABEL": "auth=anon", "BROWSER": browser, **(extra_env or {})}
    sh(["node", str(ROOT / "crawler/index.js")], cwd=cwd, env=env)
    TIMINGS[f"capture:{label}"] = time.perf_counter() - started
    found = sorted((out / "sessions").glob(f"{label}-*"))
    if len(found) != 1:
        raise RuntimeError(f"expected one session directory for {label}, found {found}")
    return found[0]


def manifest_of(session: Path):
    return json.loads((session / "summary.json").read_text())


def by_path(session: Path):
    out = {}
    for entry in manifest_of(session):
        if not entry.get("error"):
            out[urlsplit(entry["normalizedUrl"]).path or "/"] = entry
    return out


def image_of(session: Path, entry):
    return load_rgba(session / "screenshots" / Path(str(entry["screenshotPath"]).replace("\\", "/")).name)


def changed_fraction(a: np.ndarray, b: np.ndarray) -> float:
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    return float(diff_mask(a[:h, :w], b[:h, :w]).mean())


def copy_session(src: Path, dst: Path) -> Path:
    shutil.copytree(src, dst)
    return dst


def rewrite_entry(session: Path, path: str, png_bytes: bytes):
    """Replace a page's screenshot and keep the manifest self-consistent (a capture truncated at source)."""
    manifest = manifest_of(session)
    for entry in manifest:
        if not entry.get("error") and (urlsplit(entry["normalizedUrl"]).path or "/") == path:
            name = Path(str(entry["screenshotPath"]).replace("\\", "/")).name
            (session / "screenshots" / name).write_bytes(png_bytes)
            with Image.open(session / "screenshots" / name) as im:
                entry.update(width=im.width, height=im.height, fileSize=len(png_bytes), sha256=sha256_bytes(png_bytes))
    (session / "summary.json").write_text(json.dumps(manifest, indent=2))


def timed(key, fn):
    started = time.perf_counter()
    value = fn()
    TIMINGS[key] = time.perf_counter() - started
    return value


def run_v5(results: Path, ref: Path, cur: Path, label: str) -> Path:
    timed(f"v5:{label}", lambda: sh(["node", str(ROOT / "analysis/visual_diff_v5.js"), "--results", str(results),
                                      "--ref", ref.name, "--cur", cur.name, "--out", label]))
    return results / "visual_diffs_v5" / label / "visual_diff_summary.json"


def run_ssim(results: Path, ref: Path, cur: Path, label: str) -> Path:
    timed(f"ssim:{label}", lambda: sh(["node", str(ROOT / "analysis/ssim_compare.js"), "--results", str(results),
                                        "--ref", ref.name, "--cur", cur.name, "--out", label]))
    return results / "ssim" / label / "ssim_summary.json"


def run_legacy(out: Path, ref: Path, cur: Path, label: str) -> Path:
    """The historical pipeline (analysis/visual_diff.js), unchanged: it reads ../results relative to its cwd."""
    cwd, link = out / "legacy" / "cwd", out / "legacy" / "results"
    cwd.mkdir(parents=True, exist_ok=True)
    if not link.exists():
        link.symlink_to(out / "sessions", target_is_directory=True)
    env = {"PATH": os.environ["PATH"], "RUN_A": ref.name, "RUN_B": cur.name, "OUTPUT_DIR": label}
    timed(f"legacy:{label}", lambda: sh(["node", str(ROOT / "analysis/visual_diff.js")], cwd=cwd, env=env))
    return out / "sessions" / "visual_diffs" / label / "visual_diff_summary.json"


def run_playwright(out: Path, urls_file: Path, app: str, mode: str, label: str, browser: str, viewport) -> Path:
    """Independent Playwright workflow; 'update' records snapshots, 'compare' checks against them."""
    result = out / "playwright" / app / f"{label}.json"
    result.parent.mkdir(parents=True, exist_ok=True)
    timed(f"playwright:{app}:{label}", lambda: sh([
        "node", str(ROOT / "baselines/playwright/run.mjs"), "--urls", str(urls_file),
        "--snapshots", str(out / "playwright" / app / "snaps"), "--mode", mode, "--out", str(result),
        "--browser", "firefox" if browser == "firefox" else "chromium", "--viewport", f"{viewport[0]}x{viewport[1]}"]))
    return result


def recapture_truth(sessions, rc: Path):
    """After bounded recapture, is each page's final capture equal to a known-good capture (fault gone)?"""
    good, rc_pages = by_path(sessions["unchanged"]), by_path(rc)
    out = {}
    for path, entry in good.items():
        if path not in rc_pages:
            out[path] = False
            continue
        a, b = image_of(rc, rc_pages[path]), image_of(sessions["unchanged"], entry)
        out[path] = bool(a.shape == b.shape and changed_fraction(a, b) < VISIBLE_FRACTION)
    return out


def png_bytes(arr: np.ndarray) -> bytes:
    import io
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, format="PNG")
    return buf.getvalue()


def make_post_hoc(mechanism: str, base: Path, dst: Path, results: Path, ref: Path, case_id: str):
    """Returns (cur_session, records_path) after applying the post-hoc fault."""
    cur = copy_session(base, dst)
    if mechanism == "truncation":
        entry = by_path(cur)["/products.html"]
        full = image_of(cur, entry)
        rewrite_entry(cur, "/products.html", png_bytes(full[: max(1, int(full.shape[0] * 0.35))]))
        return cur, run_v5(results, ref, cur, case_id)
    records = run_v5(results, ref, cur, case_id)
    if mechanism == "overwritten":
        entries = by_path(cur)
        target = cur / "screenshots" / Path(str(entries["/"]["screenshotPath"]).replace("\\", "/")).name
        other = cur / "screenshots" / Path(str(entries["/contact.html"]["screenshotPath"]).replace("\\", "/")).name
        target.write_bytes(other.read_bytes())
    elif mechanism == "missing_record":
        rows = json.loads(records.read_text())
        rows = [r for r in rows if urlsplit(r["normalizedUrl"]).path != "/contact.html"]
        records.write_text(json.dumps(rows, indent=2))
    return cur, records


def verify_manifestation(mechanism, sessions, cur: Path, records: Path):
    """Independent evidence that the injected condition really occurred. Returns a manifestation dict."""
    ref, good = sessions["ref"], sessions["unchanged"]
    ref_pages, good_pages, cur_pages = by_path(ref), by_path(good), by_path(cur)
    detail, passed = {}, True

    def frac(path, other_session, other_pages):
        return changed_fraction(image_of(cur, cur_pages[path]), image_of(other_session, other_pages[path]))

    if mechanism in ("css_style", "css_layout", "delayed_fetch", "delayed_timer", "missing_asset", "other_state", "viewport"):
        floor = REGRESSION_FRACTION if mechanism == "css_style" else VISIBLE_FRACTION
        for path in good_pages:
            a, b = image_of(cur, cur_pages[path]), image_of(good, good_pages[path])
            shape_differs = a.shape != b.shape
            fraction = changed_fraction(a, b)
            detail[path] = {"shape_differs": shape_differs, "changed_fraction": round(fraction, 5)}
            if mechanism == "css_layout":
                passed &= fraction >= floor          # every page visibly changes (the footer moves at least)
            elif mechanism == "viewport":
                passed &= a.shape[1] != b.shape[1]
            else:
                passed &= (fraction >= floor) and (mechanism != "css_style" or not shape_differs)
        if mechanism == "css_layout":
            # Pages with a card grid must change height; /contact.html has none, so its height may not change.
            passed &= all(detail[p]["shape_differs"] for p in ("/", "/products.html") if p in detail)
    elif mechanism == "wrong_page":
        p = "/products.html"
        own = frac(p, good, good_pages)
        as_home = changed_fraction(image_of(cur, cur_pages[p]), image_of(good, good_pages["/"]))
        detail = {"vs_own_good_capture": round(own, 5), "vs_home_capture": round(as_home, 5)}
        passed = own >= VISIBLE_FRACTION and as_home < VISIBLE_FRACTION
    elif mechanism == "redirect_login":
        entry = cur_pages.get("/products.html") or {}
        detail = {"finalUrl": entry.get("finalUrl"), "redirected": entry.get("redirected"),
                  "vs_own_good_capture": round(frac("/products.html", good, good_pages), 5)}
        passed = bool(entry.get("redirected")) and urlsplit(entry.get("finalUrl") or "").path == "/login.html" \
            and detail["vs_own_good_capture"] >= VISIBLE_FRACTION
    elif mechanism == "truncation":
        a, b = image_of(cur, cur_pages["/products.html"]), image_of(good, good_pages["/products.html"])
        detail = {"height": a.shape[0], "original_height": b.shape[0]}
        passed = a.shape[0] <= 0.5 * b.shape[0]
    elif mechanism == "overwritten":
        entry = cur_pages["/"]
        data = (cur / "screenshots" / Path(str(entry["screenshotPath"]).replace("\\", "/")).name).read_bytes()
        other = (cur / "screenshots" / Path(str(cur_pages["/contact.html"]["screenshotPath"]).replace("\\", "/")).name).read_bytes()
        detail = {"file_sha_differs_from_manifest": sha256_bytes(data) != entry["sha256"], "file_equals_other_page": data == other}
        passed = all(detail.values())
    elif mechanism == "missing_record":
        rows = json.loads(records.read_text())
        paths = [urlsplit(r["normalizedUrl"]).path for r in rows]
        detail = {"record_paths": sorted(paths), "pages": sorted(cur_pages)}
        passed = "/contact.html" in cur_pages and "/contact.html" not in paths and len(paths) == len(cur_pages) - 1
    elif mechanism == "unchanged":
        return {"checked": False, "passed": None, "detail": "control; no injected condition"}
    return {"checked": True, "passed": bool(passed), "detail": detail}


def provenance(args):
    def version(cmd):
        try:
            return sh(cmd).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            return None

    def pkg(path):
        try:
            return json.loads((ROOT / path).read_text())["version"]
        except OSError:
            return None
    return {"created": dt.datetime.now(dt.timezone.utc).isoformat(), "command": " ".join(sys.argv),
            "git_commit": version(["git", "-C", str(ROOT), "rev-parse", "HEAD"]),
            "git_dirty": bool(version(["git", "-C", str(ROOT), "status", "--porcelain"])),
            "python": platform.python_version(), "node": version(["node", "--version"]),
            "platform": platform.platform(), "pixelmatch": pkg("analysis/node_modules/pixelmatch/package.json"),
            "puppeteer": pkg("crawler/node_modules/puppeteer/package.json"),
            "wait_ms": WAIT_MS, "late_wait_ms": LATE_WAIT_MS, "viewport": VIEWPORT, "wide_viewport": WIDE_VIEWPORT,
            "visible_fraction": VISIBLE_FRACTION, "regression_fraction": REGRESSION_FRACTION}


def assign_partitions(apps, seed):
    ranked = sorted(apps, key=lambda a: hashlib.sha256(f"{seed}:{a}".encode()).hexdigest())
    half = math.ceil(len(ranked) / 2)
    return {a: ("dev" if i < half else "test") for i, a in enumerate(ranked)}


def reverify(out: Path) -> int:
    """Recompute manifestation for an existing build (used after correcting a verifier expectation)."""
    manifest = json.loads((out / "cases.json").read_text())
    results = out / "sessions"
    for case in manifest["cases"]:
        app = case["app"]
        sessions = {n: next(results.glob(f"{app}__{n}-*")) for n in ("ref", "unchanged")}
        cur = results / case["cur_session"]
        case["manifestation"] = verify_manifestation(case["mechanism"], sessions, cur, out / case["records"])
    manifest["provenance"]["manifestation_reverified"] = dt.datetime.now(dt.timezone.utc).isoformat()
    problems = validate_case_manifest(manifest)
    (out / "cases.json").write_text(json.dumps(manifest, indent=2))
    print("manifestation reverified;", "problems: " + "; ".join(problems) if problems else "no manifest problems")
    return 1 if problems else 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(ROOT / "benchmark/out"))
    ap.add_argument("--seed", type=int, default=20261223)
    ap.add_argument("--apps", type=int, default=4)
    ap.add_argument("--reverify", action="store_true",
                    help="recompute manifestation checks from existing sessions without recapturing")
    ap.add_argument("--force", action="store_true", help="delete an existing output directory first")
    ap.add_argument("--browser", choices=("chrome", "firefox"), default="chrome")
    ap.add_argument("--skip-playwright", action="store_true", help="omit the independent Playwright baseline")
    args = ap.parse_args(argv)
    if args.apps < 2:
        ap.error("at least two applications are needed for a dev/test split")
    out = Path(args.out).resolve()
    if args.reverify:
        return reverify(out)
    if out.exists():
        if not args.force:
            ap.error(f"{out} exists; pass --force to rebuild")
        shutil.rmtree(out)
    (out / "sessions").mkdir(parents=True)
    results = out / "sessions"
    app_ids = [f"app{i + 1}" for i in range(args.apps)]
    partitions = assign_partitions(app_ids, args.seed)
    server = BenchServer(args.seed).start()
    cases = []
    try:
        for app in app_ids:
            sessions = {}
            for name, (mode, wait, viewport) in CAPTURES.items():
                assert mode in MODES
                server.set(app, mode)
                extra = {"REPEAT": str(REPEATS)} if name == "ref" else None
                sessions[name] = crawl(out, server.port, f"{app}__{name}", wait, viewport, args.browser, extra)
                print(f"captured {app}/{name}", flush=True)
            # Bounded-recapture variant of every capture-level case (earlier attempts kept as superseded).
            rc_sessions = {}
            for name, (mode, wait, viewport) in CAPTURES.items():
                if name in ("ref", "aa"):
                    continue
                server.set(app, mode)
                rc_sessions[name] = crawl(out, server.port, f"{app}__{name}__rc", wait, viewport, args.browser,
                                          {"RECAPTURE": str(RECAPTURE), "RECAPTURE_WAIT": str(RECAPTURE_WAIT)})
                print(f"captured {app}/{name} with recapture", flush=True)
            pw = {}
            if not args.skip_playwright:
                urls_file = out / "playwright" / app / "urls.json"
                urls_file.parent.mkdir(parents=True, exist_ok=True)
                urls_file.write_text(json.dumps([f"http://127.0.0.1:{server.port}{p}" for p in ("/", "/products.html", "/contact.html")]))
                server.set(app, "base")
                run_playwright(out, urls_file, app, "update", "reference", args.browser, VIEWPORT)
                for name, (mode, wait, viewport) in CAPTURES.items():
                    if name in ("ref", "aa"):
                        continue
                    server.set(app, mode)
                    pw[name] = run_playwright(out, urls_file, app, "compare", name, args.browser, viewport)
                print(f"playwright {app}: {len(pw)} comparisons", flush=True)
            for mechanism, (family, valid, regression, pages) in MECHANISMS.items():
                case_id = f"{app}__{mechanism}"
                if mechanism in POST_HOC:
                    cur, records = make_post_hoc(mechanism, sessions["unchanged"], results / f"{app}__{mechanism}", results,
                                                 sessions["ref"], case_id)
                else:
                    cur = sessions[mechanism]
                    records = run_v5(results, sessions["ref"], cur, case_id)
                manifestation = verify_manifestation(mechanism, sessions, cur, records)
                recapture = None
                if mechanism in rc_sessions:
                    rc = rc_sessions[mechanism]
                    recapture = {"session": rc.name, "records": str(run_v5(results, sessions["ref"], rc, case_id + "__rc").relative_to(out)),
                                 "page_valid_after": recapture_truth(sessions, rc) if family == "fault" else None,
                                 "settings": {"recapture": RECAPTURE, "wait_ms": RECAPTURE_WAIT}}
                cases.append({
                    "case_id": case_id, "app": app, "partition": partitions[app], "family": family, "mechanism": mechanism,
                    "ref_session": sessions["ref"].name, "cur_session": cur.name, "aa_session": sessions["aa"].name,
                    "records": str(records.relative_to(out)),
                    "truth": {"evidence_valid": valid, "app_regression": regression, "invalid_pages": pages},
                    "label_source": "construction", "seed": args.seed, "manifestation": manifestation,
                    "browser": args.browser,
                    "comparators": {
                        "ssim": str(run_ssim(results, sessions["ref"], cur, case_id).relative_to(out)),
                        "legacy": str(run_legacy(out, sessions["ref"], cur, case_id).relative_to(out)),
                        "playwright": str(pw[mechanism].relative_to(out)) if mechanism in pw else None},
                    "recapture": recapture})
                print(f"case {case_id}: manifestation {manifestation['passed']}", flush=True)
    finally:
        server.stop()
    manifest = {"benchmark_version": BENCHMARK_VERSION, "seed": args.seed, "cohort": "synthetic-injected",
                "partitions": partitions, "provenance": {**provenance(args), "browser": args.browser,
                                                         "repeats": REPEATS, "timings_s": TIMINGS},
                "notice": "Injected prevalence is a design choice, not a real-world rate. Labels are by construction.",
                "cases": cases}
    problems = validate_case_manifest(manifest)
    (out / "cases.json").write_text(json.dumps(manifest, indent=2))
    print(f"wrote {out / 'cases.json'} ({len(cases)} cases)")
    if problems:
        print("MANIFEST PROBLEMS:\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
