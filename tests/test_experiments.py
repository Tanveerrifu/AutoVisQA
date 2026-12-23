"""Table logic on a tiny hand-built unit set whose answers are known."""
import unittest

from experiments.tables import decide, flagged, metrics, tune_tau


def unit(app="a", valid=True, regression=False, status="CONSISTENT_UNDER_CHECKS", codes=(), diff=0.0, aa="WITHIN_NOISE"):
    return {"app": app, "partition": "dev", "mechanism": "m", "page": "/", "status": status, "codes": list(codes),
            "diff_percent": diff, "aa": {"status": aa}, "truth": {"evidence_valid": valid, "app_regression": regression},
            "case_id": "c", "case_audit_seconds": 0.1}


class TableTest(unittest.TestCase):
    def test_decisions_and_abstention(self):
        self.assertEqual(decide(unit(diff=0.2), "pixel_only", 0.1), "ALARM")
        self.assertEqual(decide(unit(diff=0.1), "pixel_only", 0.1), "PASS")          # strictly greater than the threshold
        self.assertEqual(decide(unit(diff=None), "pixel_only", 0.1), "PASS")         # silent pass without a record
        bad = unit(status="UNVERIFIED", codes=["MISSING_RECORD"], diff=None)
        self.assertEqual(decide(bad, "full_evl", 0.1), "ABSTAIN")
        self.assertEqual(decide(bad, "structure_only", 0.1), "ABSTAIN")
        self.assertEqual(decide(bad, "provenance_only", 0.1), "PASS")                # family does not cover this code
        self.assertFalse(flagged(bad, "pixel_only"))

    def test_aa_gating(self):
        self.assertEqual(decide(unit(diff=9, aa="EXCEEDS_NOISE"), "aa_gated", 5), "ALARM")
        self.assertEqual(decide(unit(diff=9, aa="WITHIN_NOISE"), "aa_gated", 5), "PASS")
        self.assertEqual(decide(unit(diff=9, aa="INDETERMINATE"), "aa_gated", 5), "ABSTAIN")

    def test_metrics_denominators_reconcile(self):
        units = [unit(regression=True, diff=9), unit(regression=True, diff=0.0), unit(diff=9),
                 unit(valid=False, status="SUSPECT", codes=["NOT_READY"], diff=9), unit(diff=0.0)]
        m = metrics(units, "full_evl", 1.0)
        self.assertEqual((m["units"], m["invalid_units"], m["valid_units"]), (5, 1, 4))
        self.assertEqual((m["regression_units"], m["no_regression_units"]), (2, 3))
        self.assertEqual((m["flagged_invalid"], m["false_exclusions"], m["abstained"]), (1, 0, 1))
        self.assertEqual((m["retained_regression_alarms"], m["incorrect_passes"], m["incorrect_alarms"]), (1, 1, 1))
        self.assertEqual(m["decided_correct"] + m["decided_wrong"] + m["abstained"], m["units"])
        p = metrics(units, "pixel_only", 1.0)
        self.assertEqual(p["incorrect_alarms"], 2)   # the clean unit and the invalid-evidence unit both alarm

    def test_threshold_is_the_smallest_with_fewest_errors(self):
        units = [unit(diff=0.0), unit(diff=0.5), unit(regression=True, diff=3.0), unit(regression=True, diff=8.0)]
        tau, errors = tune_tau(units)
        self.assertEqual((tau, errors), (0.5, 0))
        self.assertEqual(tune_tau([unit(diff=0.0)])[0], 0.0)


if __name__ == "__main__":
    unittest.main()
