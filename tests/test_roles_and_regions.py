"""Attempt roles (recapture / repeat), region noise masks and the noise-labelling tool."""
import contextlib
import copy
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from benchmark.annotations import noise_label_errors
from evl import audit_sessions
from evl.cli import main as cli_main
from evl.noise import assess, components, noise_mask, session_captures
from evl.noise_regions import extract

try:
    from tests import test_audit
except ImportError:
    import test_audit

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


def img(h=30, w=40, patches=()):
    a = np.full((h, w, 4), 255, dtype=np.uint8)
    for y, x, size, v in patches:
        a[y:y + size, x:x + size, :3] = v
    return a


class RegionTest(unittest.TestCase):
    def test_components_are_8_connected_with_exclusive_bounds(self):
        m = np.zeros((10, 10), dtype=bool)
        m[1, 1] = m[2, 2] = True      # diagonal neighbours: one component
        m[7, 7:9] = True
        boxes = sorted(components(m))
        self.assertEqual(boxes, [(1, 1, 3, 3, 2), (7, 7, 8, 9, 2)])
        self.assertEqual(components(np.zeros((3, 3), dtype=bool)), [])

    def test_region_radius_is_a_merge_distance(self):
        # Two changing cells 7 px apart (x 10..13 and 20..23), like two digits of a counter.
        ref = img(patches=[(5, 10, 3, 0), (5, 20, 3, 0)])
        rep = img(patches=[(5, 10, 3, 90), (5, 20, 3, 90)])
        self.assertEqual(int(noise_mask([ref, rep], radius=0, mode="region").sum()), 18)   # two separate 3x3 boxes
        merged = noise_mask([ref, rep], radius=4, mode="region")
        self.assertEqual(int(merged.sum()), 11 * 21)            # one box: rows 1..12, cols 6..27
        cur = img(patches=[(5, 15, 3, 0)])                       # a change in the gap between the cells
        self.assertEqual(assess(ref, cur, noise_mask([ref, rep], radius=0, mode="pixel"))["status"], "EXCEEDS_NOISE")
        self.assertEqual(assess(ref, cur, merged)["status"], "WITHIN_NOISE")   # covered, and therefore hidden
        with self.assertRaises(ValueError):
            noise_mask([ref, rep], mode="blob")

    def test_region_box_covers_unchanged_interior_of_one_component(self):
        ref, rep = img(), img()
        rep[4, 4:12, :3] = 0                                     # an L-shaped change
        rep[4:12, 4, :3] = 0
        box = noise_mask([ref, rep], radius=0, mode="region")
        self.assertEqual(int(box.sum()), 64)                     # 8x8 box, interior included

    def test_region_mode_still_exposes_change_elsewhere(self):
        ref = img(patches=[(5, 10, 3, 0)])
        rep = img(patches=[(5, 10, 3, 90)])
        mask = noise_mask([ref, rep], radius=1, mode="region")
        self.assertEqual(assess(ref, img(patches=[(5, 10, 3, 40), (20, 30, 4, 0)]), mask)["outside_pixels"], 16)
        self.assertEqual(int(mask.sum()), 25)                    # dilated 3x3 cell -> 5x5 box


def write_session(folder, items):
    """items: (role, name, array, url) -> crawler-like manifest."""
    (folder / "screenshots").mkdir(parents=True)
    rows = []
    for role, name, arr, url in items:
        Image.fromarray(arr).save(folder / "screenshots" / name)
        rows.append({"url": url, "normalizedUrl": url, "screenshotPath": f"screenshots/{name}", "role": role})
    (folder / "summary.json").write_text(json.dumps(rows))


class SessionNoiseTest(unittest.TestCase):
    def test_session_captures_and_labelling_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = Path(tmp) / "s"
            write_session(s, [("primary", "a.png", img(patches=[(2, 2, 3, 0)]), "https://x.org/a"),
                              ("repeat", "a__r2.png", img(patches=[(2, 2, 3, 99)]), "https://x.org/a"),
                              ("superseded", "a__a1.png", img(patches=[(9, 9, 9, 0)]), "https://x.org/a"),
                              ("primary", "b.png", img(), "https://x.org/b")])
            caps = session_captures(s)
            self.assertEqual(len(caps["https://x.org/a"]), 2)   # primary first, superseded excluded
            self.assertEqual(len(caps["https://x.org/b"]), 1)
            out = Path(tmp) / "review"
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli_main(["noise", "--session", str(s), "--out", str(out)]), 0)
            meta = json.loads((out / "regions.json").read_text())
            self.assertEqual(len(meta["regions"]), 1)
            self.assertEqual(meta["skipped"], [{"identity": "https://x.org/b", "reason": "no repeat captures"}])
            self.assertTrue((out / meta["regions"][0]["crop"]).exists())
            page = (out / "index.html").read_text()
            self.assertIn("counter_or_clock", page)
            self.assertNotIn("CONSISTENT", page)                 # no detector output shown to reviewers
            label = json.loads((out / "labels.json").read_text())[0]
            self.assertTrue(noise_label_errors(label))          # template is not a valid label yet
            label.update(reviewer_id="r1", noise_cause="counter_or_clock", confidence=4)
            self.assertEqual(noise_label_errors(label), [])
            self.assertIn("noise_cause", noise_label_errors({**label, "noise_cause": "gremlins"}))
            self.assertTrue(noise_label_errors({**label, "evl_state": "SUSPECT"}))


class RoleAuditTest(test_audit.AuditTest):
    def add(self, folder, role, name="page__a1.png"):
        shutil.copy(folder / "screenshots/page.png", folder / "screenshots" / name)
        rows = json.loads((folder / "summary.json").read_text())
        rows.append({"url": self.url, "normalizedUrl": self.url, "screenshotPath": f"screenshots/{name}", "role": role})
        self.write(folder / "summary.json", rows)

    def test_superseded_and_repeat_entries_are_kept_but_not_paired(self):
        self.add(self.cur, "superseded")
        self.add(self.ref, "repeat", "page__r2.png")
        rep = self.audit()
        self.assertTrue(rep["summary"]["complete"])
        self.assertEqual((rep["summary"]["superseded_attempts"], rep["summary"]["repeat_captures"]), (1, 1))
        pair = rep["pairs"][0]
        self.assertEqual([a["role"] for a in pair["other_attempts"]["cur"]], ["superseded"])
        self.assertEqual(len(rep["attempts"]["cur"]), 2)        # nothing dropped from the report

    def test_unknown_role_is_an_input_error_and_orphan_attempts_surface(self):
        self.add(self.cur, "draft")
        with self.assertRaises(ValueError):
            self.audit()
        rows = json.loads((self.cur / "summary.json").read_text())[:1]
        rows[0]["role"] = "superseded"                           # no primary left for this page
        self.write(self.cur / "summary.json", rows)
        pair = self.audit()["pairs"][0]
        self.assertIn("MISSING_PAIR", {r["code"] for r in pair["reasons"]})


@unittest.skipUnless(NODE, "node required")
class BackendRoleTest(unittest.TestCase):
    def test_v5_compares_only_primary_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("a", "b"):
                write_session(root / name, [("primary", "p.png", img(), "https://x.org/p"),
                                            ("repeat", "p__r2.png", img(patches=[(1, 1, 5, 0)]), "https://x.org/p")])
            subprocess.run([NODE, "analysis/visual_diff_v5.js", "--results", str(root), "--ref", "a", "--cur", "b", "--out", "o"],
                           cwd=ROOT, check=True, capture_output=True)
            rows = json.loads((root / "visual_diffs_v5/o/visual_diff_summary.json").read_text())
            self.assertEqual([(r["refFile"], r["diffPixels"]) for r in rows], [("p.png", 0)])


if __name__ == "__main__":
    unittest.main()
