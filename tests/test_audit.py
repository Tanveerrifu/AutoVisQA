"""Regression cases for evidence coverage, data loss, and backend interoperability."""
import contextlib
import copy
import io
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import numpy as np
from PIL import Image

from evl import audit_sessions, sha256_file
from evl.audit import CONTRACT
from evl.cli import main

ROOT = Path(__file__).resolve().parents[1]


class AuditTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ref, self.cur = self.root / "ref", self.root / "cur"
        self.url = "https://example.org/page"
        pixels = np.random.default_rng(42).integers(0, 256, (200, 200, 4), dtype=np.uint8)
        pixels[:, :, 3] = 255
        self.entries = [{"url": self.url, "normalizedUrl": self.url, "screenshotPath": "screenshots/page.png", "timeTaken": "1"}]
        for folder in (self.ref, self.cur):
            (folder / "screenshots").mkdir(parents=True)
            Image.fromarray(pixels).save(folder / "screenshots/page.png")
            self.write(folder / "summary.json", self.entries)
        self.record = {
            "normalizedUrl": self.url, "page": "page.png", "refFile": "page.png", "curFile": "page.png",
            "refSession": "ref", "curSession": "cur", "refSize": [200, 200], "curSize": [200, 200],
            "width": 200, "height": 200, "totalPixels": 40000, "cropped": False,
            "diffPixels": 0, "diffPercent": 0,
            "refSha256": sha256_file(str(self.ref / "screenshots/page.png")),
            "curSha256": sha256_file(str(self.cur / "screenshots/page.png")),
            "comparisonContract": dict(CONTRACT, threshold=0.1, includeAA=True)}
        self.records = self.root / "records.json"
        self.write(self.records, [self.record])

    def write(self, path, data):
        path.write_text(json.dumps(data))

    def audit(self, **kwargs):
        return audit_sessions(self.ref, self.cur, self.records, **kwargs)

    def codes(self, report):
        return {r["code"] for p in report["pairs"] for r in p["reasons"]}

    def cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return main(["audit", "--ref", str(self.ref), "--cur", str(self.cur), *args])

    def test_consistent_and_complete_is_explicit(self):
        rep = self.audit()
        self.assertTrue(rep["summary"]["complete"])
        self.assertEqual(rep["pairs"][0]["status"], "CONSISTENT_UNDER_CHECKS")
        self.assertEqual(set(rep["pairs"][0]["checks"].values()), {"PASS"})
        self.assertEqual(self.cli("--records", str(self.records), "--require-complete"), 0)

    def test_missing_record_and_disabled_checks_never_complete(self):
        self.write(self.records, [])
        rep = self.audit()
        self.assertEqual(rep["pairs"][0]["status"], "UNVERIFIED")
        self.assertIn("MISSING_RECORD", self.codes(rep))
        self.write(self.records, [self.record])
        rep = self.audit(pixel_tier=False)
        self.assertFalse(rep["summary"]["complete"])
        self.assertEqual(rep["pairs"][0]["checks"]["provenance"], "SKIPPED")
        self.assertEqual(self.cli("--require-complete"), 1)

    def test_reject_bad_numeric_fields_without_coercion(self):
        for field, value in (("diffPixels", -1), ("diffPixels", 0.5), ("diffPixels", True),
                             ("diffPixels", "0"), ("width", 0), ("height", True),
                             ("totalPixels", 39999), ("diffPixels", 40001), ("diffPercent", 1),
                             ("diffPixels", 10**1000)):
            with self.subTest(field=field, value=value):
                record = dict(self.record, **{field: value})
                self.write(self.records, [record])
                rep = self.audit()
                self.assertEqual(rep["pairs"][0]["status"], "INCONSISTENT")
                self.assertIn("RECORD_SCHEMA", self.codes(rep))

    def test_nonfinite_and_malformed_json_are_input_errors(self):
        for content in ('[{"diffPixels": NaN}]', '[{"diffPercent":1e400}]', '{}', '[3]', '{',
                        '[{"diffPixels":0,"diffPixels":1}]'):
            self.records.write_text(content)
            self.assertEqual(self.cli("--records", str(self.records)), 2)

    def test_malformed_orphan_identity_is_reported_without_crashing(self):
        self.write(self.records, [{"page": ["bad"], "normalizedUrl": {"bad": "url"}}])
        self.assertEqual(self.audit()["summary"]["orphan_records"], 1)
        self.assertEqual(self.cli("--records", str(self.records), "--require-complete"), 1)

    def test_unknown_contract_is_not_arithmetically_checked(self):
        record = copy.deepcopy(self.record)
        record["comparisonContract"]["backend"] = "ssim"
        record.update(diffPixels=10, diffPercent=0.025)
        self.write(self.records, [record])
        rep = self.audit()
        self.assertEqual(rep["pairs"][0]["status"], "UNVERIFIED")
        self.assertIsNone(rep["pairs"][0]["d_raw"])
        self.assertIn("UNSUPPORTED_CONTRACT", self.codes(rep))

    def test_missing_contract_and_extra_transform_are_unverified(self):
        for contract in (None, dict(self.record["comparisonContract"], resize=True)):
            self.write(self.records, [dict(self.record, comparisonContract=contract)])
            self.assertIn("UNSUPPORTED_CONTRACT", self.codes(self.audit()))

    def test_impossible_count_and_digest_mismatch(self):
        self.write(self.records, [dict(self.record, diffPixels=10, diffPercent=0.025)])
        self.assertIn("IMPOSSIBLE_COUNT", self.codes(self.audit()))
        self.write(self.records, [dict(self.record, refSha256="0" * 64)])
        rep = self.audit()
        self.assertIn("RECORD_FILE_MISMATCH", self.codes(rep))
        self.assertEqual(rep["pairs"][0]["checks"]["arithmetic"], "SKIPPED")

    def test_wrong_session_is_inconsistent_even_with_matching_files(self):
        self.write(self.records, [dict(self.record, refSession="other")])
        self.assertIn("RECORD_IDENTITY_MISMATCH", self.codes(self.audit()))

    def test_manifest_metadata_and_digest_are_checked(self):
        entries = [dict(self.entries[0], width=199, sha256="0" * 64)]
        self.write(self.ref / "summary.json", entries)
        codes = self.codes(self.audit())
        self.assertIn("MANIFEST_METADATA_MISMATCH", codes)
        self.assertIn("MANIFEST_FILE_MISMATCH", codes)
        self.assertEqual(self.audit()["pairs"][0]["checks"]["metadata"], "FAIL")

    def test_error_attempts_are_preserved(self):
        failed = dict(self.entries[0], error="Navigation timed out")
        self.write(self.cur / "summary.json", [failed])
        rep = self.audit()
        self.assertEqual(rep["summary"]["capture_errors"], 1)
        self.assertEqual(rep["attempts"]["cur"], [failed])
        self.assertIn("CAPTURE_ERROR", self.codes(rep))
        self.assertEqual(rep["pairs"][0]["status"], "UNVERIFIED")

    def test_duplicate_attempts_do_not_overwrite(self):
        self.write(self.cur / "summary.json", self.entries * 2)
        rep = self.audit()
        self.assertEqual(rep["summary"]["manifest_attempts"], 3)
        self.assertEqual(rep["pairs"][0]["attempt_indices"]["cur"], [0, 1])
        self.assertIn("AMBIGUOUS_IDENTITY", self.codes(rep))

    def test_filename_collision_and_record_duplicates(self):
        other = dict(self.entries[0], url="https://example.org/other", normalizedUrl="https://example.org/other")
        self.write(self.cur / "summary.json", self.entries + [other])
        self.assertIn("FILENAME_COLLISION", self.codes(self.audit()))
        self.write(self.cur / "summary.json", self.entries)
        self.write(self.records, [self.record, self.record])
        self.assertIn("DUPLICATE_RECORD", self.codes(self.audit()))

    def test_missing_pair_empty_run_and_orphans_block_completeness(self):
        self.write(self.cur / "summary.json", [])
        self.assertIn("MISSING_PAIR", self.codes(self.audit()))
        self.assertEqual(self.cli("--records", str(self.records), "--require-complete"), 1)
        self.write(self.ref / "summary.json", [])
        self.write(self.records, [])
        self.assertEqual(self.audit()["issues"][0]["code"], "EMPTY_RUN")
        self.assertEqual(self.cli("--require-complete"), 1)
        self.write(self.records, [self.record])
        rep = self.audit()
        self.assertEqual(rep["summary"]["orphan_records"], 1)
        self.assertEqual(self.cli("--records", str(self.records), "--fail-on-inconsistent"), 1)

    def test_missing_and_corrupt_capture_remain_unverified(self):
        path = self.cur / "screenshots/page.png"
        path.unlink()
        self.assertIn("UNREADABLE_CAPTURE", self.codes(self.audit()))
        path.write_bytes(b"invalid png")
        self.assertIn("UNREADABLE_CAPTURE", self.codes(self.audit()))

    def test_sixteen_bit_png_is_outside_supported_decoder_contract(self):
        Image.fromarray(np.zeros((200, 200), dtype=np.uint16)).save(self.cur / "screenshots/page.png")
        self.assertIn("UNSUPPORTED_PNG_DEPTH", self.codes(self.audit()))

    def test_geometry_coverage_and_metadata_suspicion(self):
        path = self.cur / "screenshots/page.png"
        Image.new("RGBA", (250, 600), (255, 255, 255, 255)).save(path)
        record = dict(self.record, curSize=[250, 600], cropped=True, curSha256=sha256_file(str(path)))
        self.write(self.records, [record])
        rep = self.audit()
        pair = rep["pairs"][0]
        self.assertEqual(pair["status"], "SUSPECT")
        self.assertIn("PARTIAL_COMPARISON", self.codes(rep))
        self.assertLess(pair["coverage"]["cur_fraction"], 1)
        self.assertEqual(pair["checks"]["arithmetic"], "PASS")
        self.write(self.records, [dict(record, width=201, totalPixels=40200)])
        self.assertIn("RECORD_GEOMETRY_MISMATCH", self.codes(self.audit()))

    def test_alpha_only_difference_is_in_raw_upper_bound(self):
        for folder, alpha in ((self.ref, 255), (self.cur, 0)):
            Image.new("RGBA", (200, 200), (0, 0, 0, alpha)).save(folder / "screenshots/page.png")
        record = dict(self.record, diffPixels=40000, diffPercent=100,
                      refSha256=sha256_file(str(self.ref / "screenshots/page.png")),
                      curSha256=sha256_file(str(self.cur / "screenshots/page.png")))
        self.write(self.records, [record])
        pair = self.audit()["pairs"][0]
        self.assertEqual(pair["d_raw"], 40000)
        self.assertEqual(pair["checks"]["arithmetic"], "PASS")

    @unittest.skipUnless(shutil.which("node") and (ROOT / "analysis/node_modules/pixelmatch").exists(),
                         "Node and analysis dependencies required for backend interoperability")
    def test_actual_v5_backend_to_python_audit(self):
        proc = subprocess.run(["node", str(ROOT / "analysis/visual_diff_v5.js"),
                               "--results", str(self.root), "--ref", "ref", "--cur", "cur", "--out", "integration"],
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        records = self.root / "visual_diffs_v5/integration/visual_diff_summary.json"
        rep = audit_sessions(self.ref, self.cur, records)
        self.assertTrue(rep["summary"]["complete"], rep)
        self.assertEqual(self.cli("--records", str(records), "--require-complete"), 0)


if __name__ == "__main__":
    unittest.main()
