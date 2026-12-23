"""Browser-free checks of benchmark helpers (the full build is run by `python -m benchmark.build`)."""
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from benchmark.build import MECHANISMS, assign_partitions, changed_fraction, png_bytes, rewrite_entry, sha256_bytes
from benchmark.sites import MODES, BenchServer, app_spec, css, page_html


class PartitionTest(unittest.TestCase):
    def test_partition_is_deterministic_disjoint_and_seed_dependent(self):
        apps = [f"app{i}" for i in range(1, 7)]
        a = assign_partitions(apps, 1)
        self.assertEqual(a, assign_partitions(apps, 1))
        self.assertEqual(sorted(set(a.values())), ["dev", "test"])
        self.assertEqual(sum(v == "dev" for v in a.values()), 3)
        self.assertTrue(any(assign_partitions(apps, s) != a for s in range(2, 12)))


class SiteTest(unittest.TestCase):
    def test_apps_are_deterministic_and_distinct(self):
        self.assertEqual(app_spec("app1", 5), app_spec("app1", 5))
        self.assertNotEqual(app_spec("app1", 5), app_spec("app2", 5))

    def test_modes_render_what_they_claim(self):
        spec = app_spec("app1", 5)
        base = page_html(spec, "/products.html", "base", 10)
        self.assertIn("Products", base)
        self.assertNotIn("Loading", base)
        self.assertIn("fetch('/api/data", page_html(spec, "/products.html", "delayed_fetch", 10))
        self.assertIn("setTimeout", page_html(spec, "/products.html", "delayed_timer", 10))
        self.assertIn("Welcome to", page_html(spec, "/products.html", "wrong_page", 10))
        self.assertIn("Signed in as Sam", page_html(spec, "/", "other_state", 10))
        self.assertNotEqual(css(spec, "base"), css(spec, "css_style"))
        self.assertNotEqual(css(spec, "base"), css(spec, "css_layout"))
        self.assertIn("Visitors: 00010", base)

    def test_every_mechanism_has_a_server_mode_or_post_hoc_rule(self):
        capture_modes = set(MODES)
        post_hoc = {"truncation", "overwritten", "missing_record"}
        for mechanism in MECHANISMS:
            self.assertTrue(mechanism in capture_modes or mechanism in post_hoc or mechanism in {"unchanged", "viewport"}, mechanism)

    def test_unknown_mode_is_rejected(self):
        server = BenchServer(1)
        with self.assertRaises(ValueError):
            server.set("app1", "nope")
        server.httpd.server_close()


class ImageHelperTest(unittest.TestCase):
    def test_changed_fraction_uses_overlap_only(self):
        a = np.full((10, 10, 4), 255, dtype=np.uint8)
        b = a.copy()
        b[:5, :, 0] = 0
        self.assertAlmostEqual(changed_fraction(a, b), 0.5)
        self.assertEqual(changed_fraction(a, b[:4]), 1.0)     # 4x10 overlap, all changed

    def test_rewrite_entry_keeps_a_truncated_capture_self_consistent(self):
        with tempfile.TemporaryDirectory() as tmp:
            session = Path(tmp)
            (session / "screenshots").mkdir()
            full = np.full((100, 40, 4), 200, dtype=np.uint8)
            (session / "screenshots/p.png").write_bytes(png_bytes(full))
            (session / "summary.json").write_text(json.dumps([{
                "url": "http://x/p", "normalizedUrl": "http://x/p", "screenshotPath": str(session / "screenshots/p.png"),
                "width": 40, "height": 100, "fileSize": 1, "sha256": "0" * 64}]))
            rewrite_entry(session, "/p", png_bytes(full[:30]))
            entry = json.loads((session / "summary.json").read_text())[0]
            data = (session / "screenshots/p.png").read_bytes()
            self.assertEqual((entry["width"], entry["height"], entry["fileSize"]), (40, 30, len(data)))
            self.assertEqual(entry["sha256"], sha256_bytes(data))
            with Image.open(session / "screenshots/p.png") as im:
                self.assertEqual(im.size, (40, 30))


if __name__ == "__main__":
    unittest.main()
