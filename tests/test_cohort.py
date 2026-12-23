"""Natural-cohort harness. Spec validation and pair planning always run; the real browser run needs
AVQ_BROWSER_TESTS=1 (it checks out two commits of a throwaway git repo, serves them, captures, compares)."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from cohort.compare import compare, plan
from cohort.run import collect, fill, validate_spec

PAGE = """<!doctype html><html><head><link rel=stylesheet href=style.css></head><body>
<h1>Docs</h1><div id=view></div><script>
document.getElementById('view').textContent = location.hash === '#/settings' ? 'Settings panel' : 'Home panel';
</script></body></html>"""


def spec(repo=None, versions=None, browsers=("chrome",)):
    return {"app": "tiny-docs", "repo": repo, "versions": versions or {"live": None},
            "start": {"cmd": ["python3", "-m", "http.server", "{port}", "--bind", "127.0.0.1"], "cwd": "{worktree}",
                      "ready_url": "http://127.0.0.1:{port}/", "timeout_s": 30},
            "base_url": "http://127.0.0.1:{port}",
            "states": [{"path": "/", "stateLabel": "auth=anon"}, {"path": "/#/settings", "stateLabel": "auth=anon"}],
            "capture": {"sessions": 2, "repeat": 2, "recapture": 1, "recapture_wait_ms": 500, "wait_ms": 800,
                        "browsers": list(browsers), "viewport": [800, 600], "identity_policy": "url-v2-hash"}}


class SpecTest(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(validate_spec(spec("/r", {"v1": "abc"})), [])
        self.assertIn("versions with commits need a repo", validate_spec(spec(None, {"v1": "abc"})))
        bad = spec()
        bad["states"].append({"path": "/", "stateLabel": "auth=anon"})
        self.assertTrue(any("duplicate" in p for p in validate_spec(bad)))
        bad = spec()
        bad["capture"]["browsers"] = ["safari"]
        self.assertTrue(validate_spec(bad))
        self.assertTrue(validate_spec({**spec(), "extra": 1}))
        self.assertEqual(fill({"a": ["{port}", "x{port}"]}, port=5), {"a": ["5", "x5"]})

    def test_pairs_stay_within_one_browser(self):
        record = {"app": "a", "spec": {"versions": {"v1": "c1", "v2": "c2"}}, "sessions": [
            {"version": v, "browser": b, "session_index": i, "dir": f"{v}-{b}-{i}"}
            for v in ("v1", "v2") for b in ("chrome", "firefox") for i in (1, 2)]}
        pairs = plan(record)
        self.assertEqual(sum(p["kind"] == "unchanged" for p in pairs), 4)
        self.assertEqual(sum(p["kind"] == "change" for p in pairs), 2)
        for p in pairs:
            self.assertEqual(p["ref"].split("-")[1], p["cur"].split("-")[1])


@unittest.skipUnless(os.environ.get("AVQ_BROWSER_TESTS") == "1" and shutil.which("git"), "set AVQ_BROWSER_TESTS=1")
class CohortBrowserTest(unittest.TestCase):
    def test_two_versions_two_browsers(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()
            git("init", "-q")
            (repo / "index.html").write_text(PAGE)
            (repo / "style.css").write_text("body{font:16px sans-serif;margin:24px} h1{color:#234}")
            git("add", "."), git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "v1")
            v1 = git("rev-parse", "HEAD")
            (repo / "style.css").write_text("body{font:16px sans-serif;margin:24px} h1{color:#234;margin-left:200px}")
            git("-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qam", "v2: layout regression")
            v2 = git("rev-parse", "HEAD")
            out = Path(tmp) / "cohort"
            record = collect(spec(str(repo), {"v1": v1, "v2": v2}, ("chrome", "firefox")), out)
            self.assertEqual(len(record["sessions"]), 8)
            self.assertEqual(len({s["port"] for s in record["sessions"]}), 1)  # identity must not depend on the version
            self.assertEqual(git("worktree", "list").count("\n"), 0)          # temporary worktrees removed
            pairs, case_ids = compare(out)
            self.assertEqual(len(case_ids), 2 * len(pairs))                  # both states kept apart by url-v2-hash
            reports = {p["pair_id"]: json.loads((out / p["audit"]).read_text()) for p in pairs}
            for p in pairs:
                rows = {r["normalizedUrl"]: r for r in json.loads((out / p["records"]).read_text())}
                self.assertEqual(len(rows), 2)
                changed = [r["diffPixels"] for r in rows.values()]
                if p["kind"] == "change":
                    self.assertTrue(all(d > 0 for d in changed), p)          # the regression is visible
                states = {q["status"] for q in reports[p["pair_id"]]["pairs"]}
                self.assertNotIn("INCONSISTENT", states, p)
            labels = json.loads((out / "labels" / "reviewer1.json").read_text())
            self.assertEqual(len(labels), len(case_ids))
            self.assertNotIn("status", json.dumps(labels))


if __name__ == "__main__":
    unittest.main()
