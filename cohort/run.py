"""Collect a natural cohort: real application versions, explicit states, repeated sessions, several browsers.

    python -m cohort.run --spec apps/docs-site.json --out cohort_out/docs-site

Spec (JSON; every value is the operator's declaration):
{
  "app": "docs-site",
  "repo": "/path/to/git/checkout",            optional: versions are checked out into temporary worktrees
  "versions": {"v1": "<commit>", "v2": "<commit>"},   names -> commits (or {"live": null} without a repo)
  "start": {"cmd": ["python3", "-m", "http.server", "{port}"], "cwd": "{worktree}",
            "ready_url": "http://127.0.0.1:{port}/", "timeout_s": 60},   omit start for an already running app
  "base_url": "http://127.0.0.1:{port}",
  "states": [{"path": "/", "stateLabel": "auth=anon"}, {"path": "/#/settings", "stateLabel": "auth=anon"}],
  "capture": {"sessions": 2, "repeat": 3, "recapture": 2, "recapture_wait_ms": 1500, "wait_ms": 1500,
              "browsers": ["chrome", "firefox"], "viewport": [1366, 768], "identity_policy": "url-v2-hash"}
}

Writes cohort.json listing every session (version, browser, repetition) and its directory. Nothing is
compared or labelled here (see cohort.compare). Only commands written in the spec are executed; capture
only applications you are authorised to test, preferably self-hosted pinned versions.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path

from evl.capture import valid_label

ROOT = Path(__file__).resolve().parents[1]
SPEC_KEYS = {"app", "repo", "versions", "start", "base_url", "states", "capture"}


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fill(value, **subs):
    if isinstance(value, str):
        for k, v in subs.items():
            value = value.replace("{" + k + "}", str(v))
        return value
    if isinstance(value, list):
        return [fill(v, **subs) for v in value]
    if isinstance(value, dict):
        return {k: fill(v, **subs) for k, v in value.items()}
    return value


def validate_spec(spec):
    problems = [f"unknown key {k}" for k in sorted(set(spec) - SPEC_KEYS)]
    for key in ("app", "versions", "base_url", "states", "capture"):
        if key not in spec:
            problems.append(f"missing {key}")
    if problems:
        return problems
    if not valid_label(spec["app"]):
        problems.append("app must match [A-Za-z0-9_.:=-]{1,64}")
    if not isinstance(spec["versions"], dict) or not spec["versions"]:
        problems.append("versions must be a nonempty object")
    elif spec.get("repo") is None and any(v is not None for v in spec["versions"].values()):
        problems.append("versions with commits need a repo")
    if not isinstance(spec["states"], list) or not spec["states"]:
        problems.append("states must be a nonempty list")
    else:
        seen = set()
        for i, st in enumerate(spec["states"]):
            if not isinstance(st, dict) or not isinstance(st.get("path"), str) or not st["path"].startswith("/"):
                problems.append(f"state {i}: path must start with /")
            elif not valid_label(st.get("stateLabel", "default")):
                problems.append(f"state {i}: invalid stateLabel")
            elif (st["path"], st.get("stateLabel", "default")) in seen:
                problems.append(f"state {i}: duplicate")
            else:
                seen.add((st["path"], st.get("stateLabel", "default")))
    cap = spec["capture"]
    if not isinstance(cap.get("sessions", 1), int) or not 1 <= cap.get("sessions", 1) <= 20:
        problems.append("capture.sessions must be an integer 1..20")
    if any(b not in ("chrome", "firefox") for b in cap.get("browsers", ["chrome"])):
        problems.append("capture.browsers may contain chrome and firefox")
    return problems


@contextmanager
def worktree(repo, commit):
    if repo is None or commit is None:
        yield None
        return
    path = Path(tempfile.mkdtemp(prefix="avq-wt-"))
    path.rmdir()
    subprocess.run(["git", "-C", repo, "worktree", "add", "--detach", str(path), commit], check=True, capture_output=True)
    try:
        yield path
    finally:
        subprocess.run(["git", "-C", repo, "worktree", "remove", "--force", str(path)], capture_output=True)
        shutil.rmtree(path, ignore_errors=True)


@contextmanager
def started(start, port, wt):
    if not start:
        yield
        return
    s = fill(start, port=port, worktree=wt or "")
    proc = subprocess.Popen(s["cmd"], cwd=s.get("cwd") or None, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            start_new_session=True)
    try:
        deadline = time.time() + s.get("timeout_s", 60)
        while True:
            try:
                urllib.request.urlopen(s["ready_url"], timeout=2)
                break
            except OSError:
                if proc.poll() is not None or time.time() > deadline:
                    raise RuntimeError(f"application did not become ready at {s['ready_url']}")
                time.sleep(0.3)
        yield
    finally:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.wait(timeout=10)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def crawl(out: Path, label, urls, cap, browser):
    cwd = out / "crawl_cwd" / label
    cwd.mkdir(parents=True, exist_ok=True)
    (cwd / "urls.json").write_text(json.dumps(urls))
    vw, vh = cap.get("viewport", [1366, 768])
    (cwd / "config.json").write_text(json.dumps({"startUrl": urls[0]["url"], "waitTime": cap.get("wait_ms", 1500),
                                                 "maxDepth": 0, "outputDir": "../../sessions", "headless": True,
                                                 "screenshotLimit": len(urls), "savePdf": False,
                                                 "viewport": {"width": vw, "height": vh},
                                                 "identityPolicy": cap.get("identity_policy", "url-v2")}))
    env = {"PATH": os.environ["PATH"], "HOME": os.environ.get("HOME", ""), "RUN_LABEL": label, "URLS_FILE": "urls.json",
           "BROWSER": browser, "REPEAT": str(cap.get("repeat", 1)), "RECAPTURE": str(cap.get("recapture", 0)),
           "RECAPTURE_WAIT": str(cap.get("recapture_wait_ms", 2000))}
    run = subprocess.run(["node", str(ROOT / "crawler/index.js")], cwd=cwd, env=env, capture_output=True, text=True)
    found = sorted((out / "sessions").glob(f"{label}-*"))
    if run.returncode != 0 or len(found) != 1:
        raise RuntimeError(f"crawl {label} failed: {run.stderr[-800:]}")
    return found[0]


def collect(spec, out: Path):
    problems = validate_spec(spec)
    if problems:
        raise ValueError("; ".join(problems))
    out.mkdir(parents=True, exist_ok=True)
    cap = spec["capture"]
    sessions = []
    # One port for every version: the port is part of the page identity, so versions must share it.
    port = free_port()
    for version, commit in spec["versions"].items():
        with worktree(spec.get("repo"), commit) as wt, started(spec.get("start"), port, wt):
            base = fill(spec["base_url"], port=port).rstrip("/")
            urls = [{"url": base + st["path"], "stateLabel": st.get("stateLabel", "default")} for st in spec["states"]]
            for browser in cap.get("browsers", ["chrome"]):
                for rep in range(1, cap.get("sessions", 1) + 1):
                    label = f"{spec['app']}__{version}__{browser}__s{rep}"
                    session = crawl(out, label, urls, cap, browser)
                    sessions.append({"version": version, "commit": commit, "browser": browser, "session_index": rep,
                                     "dir": session.name, "port": port})
                    print(f"captured {label}", flush=True)
    record = {"cohort": "natural", "app": spec["app"], "spec": spec, "sessions": sessions,
              "collected_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    (out / "cohort.json").write_text(json.dumps(record, indent=1))
    return record


def main(argv=None):
    ap = argparse.ArgumentParser(description="Collect natural-cohort captures from a declared application spec")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        record = collect(json.loads(Path(args.spec).read_text()), Path(args.out))
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"cohort.run: {exc}", file=sys.stderr)
        return 2
    print(f"{len(record['sessions'])} sessions -> {args.out}/cohort.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
