"""Each ablation detector, run on its own against the synthetic archive from AuditTest."""
import json

from experiments.detectors import (arithmetic_only, capture_only, pilot_full, pilot_metadata, provenance_only,
                                   structure_only)

try:
    from tests import test_audit, test_capture_contract
except ImportError:
    import test_audit
    import test_capture_contract


class DetectorTest(test_capture_contract.CaptureAuditTest):
    def run_all(self):
        args = (self.ref, self.cur, self.records)
        return {f.__name__: f(*args)[self.url] for f in (structure_only, provenance_only, arithmetic_only, capture_only,
                                                         pilot_metadata, pilot_full)}

    def test_clean_archive_flags_nothing(self):
        self.assertEqual({k: v["flag"] for k, v in self.run_all().items()}, dict.fromkeys(
            ("structure_only", "provenance_only", "arithmetic_only", "capture_only", "pilot_metadata", "pilot_full"), False))

    def test_each_detector_sees_only_its_own_fault(self):
        self.write(self.records, [dict(self.record, diffPixels=40000, diffPercent=100.0)])
        flags = {k: v["flag"] for k, v in self.run_all().items()}
        self.assertTrue(flags["arithmetic_only"])
        self.assertFalse(flags["provenance_only"])
        self.assertFalse(flags["capture_only"])
        self.write(self.records, [self.record])
        self.entry_for("cur", readiness={**test_capture_contract.FIXTURES["readiness"]["base"], "pendingRequests": 2})
        flags = {k: v["flag"] for k, v in self.run_all().items()}
        self.assertTrue(flags["capture_only"])
        self.assertFalse(flags["arithmetic_only"])
        self.assertEqual(capture_only(self.ref, self.cur)[self.url]["codes"], ["READINESS_NOT_READY_CUR"])

    def test_provenance_and_structure(self):
        rows = json.loads((self.cur / "summary.json").read_text())
        rows[0]["sha256"] = "0" * 64
        self.write(self.cur / "summary.json", rows)
        self.assertEqual(provenance_only(self.ref, self.cur, self.records)[self.url]["codes"], ["MANIFEST_FILE_MISMATCH_CUR"])
        self.write(self.records, [])
        self.assertEqual(structure_only(self.ref, self.cur, self.records)[self.url]["codes"], ["MISSING_RECORD"])
