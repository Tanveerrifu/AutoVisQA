"""Table logic and the freeze guard on tiny hand-built units with known answers."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from experiments import freeze, tables
from experiments.tables import decide, metrics, select

DETS = dict.fromkeys(tables.DETECTOR_METHODS)


def unit(app="a", partition="dev", valid=True, regression=False, status="CONSISTENT_UNDER_CHECKS", diff=0.0,
         ssim=1.0, legacy=0.0, pw=None, aa=None, flags=(), mechanism="m"):
    return {"app": app, "partition": partition, "mechanism": mechanism, "page": "/", "case_id": f"{app}-{mechanism}",
            "browser": "chrome", "status": status, "codes": [], "diff_percent": diff, "ssim": ssim,
            "legacy_diff_percent": legacy, "playwright": pw, "aa": {"pixel-k2-r2": "WITHIN_NOISE"} if aa is None else aa,
            "detectors": {d: {"flag": d in flags, "codes": []} for d in DETS},
            "truth": {"evidence_valid": valid, "app_regression": regression}, "recapture": None,
            "readiness": {"ref": None, "cur": None},
            "timings_s": {"audit_case": 0.1, "pages_in_case": 1}}


SEL = {"pixel_threshold_percent": 1.0, "legacy_threshold_percent": 1.0, "ssim_alarm_below": 0.99,
       "playwright_max_diff_pixels": 10, "aa_prespecified": "pixel-k2-r2", "aa_selected": "pixel-k2-r2"}


class DecisionTest(unittest.TestCase):
    def test_each_method_applies_its_own_rule(self):
        u = unit(diff=2.0, ssim=0.95, legacy=0.5, pw={"decision": "ALARM", "diffPixels": 8, "sizeMismatch": False})
        self.assertEqual(decide(u, "pixel_only", SEL), "ALARM")
        self.assertEqual(decide(u, "legacy_pipeline", SEL), "PASS")
        self.assertEqual(decide(u, "ssim_only", SEL), "ALARM")
        self.assertEqual(decide(u, "playwright_default", SEL), "ALARM")
        self.assertEqual(decide(u, "playwright_tuned", SEL), "PASS")            # 8 <= maxDiffPixels 10
        size = unit(pw={"decision": "ALARM", "diffPixels": 1, "sizeMismatch": True})
        self.assertEqual(decide(size, "playwright_tuned", SEL), "ALARM")        # Playwright fails size mismatch regardless
        err = unit(pw={"decision": "ERROR", "diffPixels": None, "sizeMismatch": False})
        self.assertEqual(decide(err, "playwright_tuned", SEL), "ABSTAIN")
        self.assertEqual(decide(unit(), "playwright_default", SEL), "NA")       # never ran on this unit

    def test_gating_and_aa(self):
        bad = unit(status="SUSPECT", diff=5.0, flags=("capture_only",), aa={"pixel-k2-r2": "EXCEEDS_NOISE"})
        for m in ("full_evl", "full_evl_ssim", "aa_prespecified", "aa_tuned", "capture_only"):
            self.assertEqual(decide(bad, m, SEL), "ABSTAIN", m)
        self.assertEqual(decide(bad, "provenance_only", SEL), "ALARM")
        good = unit(aa={"pixel-k2-r2": "EXCEEDS_NOISE"})
        self.assertEqual(decide(good, "aa_tuned", SEL), "ALARM")
        self.assertEqual(decide(unit(aa={}), "aa_tuned", SEL), "ABSTAIN")      # missing A/A result is never a pass

    def test_metrics_exclude_not_applicable_units_visibly(self):
        units = [unit(regression=True, diff=5, pw={"decision": "ALARM", "diffPixels": 99, "sizeMismatch": False}), unit()]
        m = metrics(units, "playwright_default", SEL)
        self.assertEqual((m["units"], m["not_applicable"], m["retained_regression_alarms"]), (1, 1, 1))
        m = metrics(units, "pixel_only", SEL)
        self.assertEqual(m["decided_wrong"] + m["abstained"] + (m["units"] - m["decided_wrong"] - m["abstained"]), 2)

    def test_selection_uses_smallest_value_with_fewest_errors(self):
        dev = [unit(diff=0.0), unit(diff=0.4), unit(regression=True, diff=3.0)]
        config = {"pixel_threshold_percent": [0.0, 0.1, 0.5, 1.0], "ssim_alarm_below": [0.9, 0.99],
                  "playwright_max_diff_pixels": [0, 10], "aa_grid": {"mode": ["pixel"], "k": [2], "radius": [2]},
                  "aa_prespecified": {"mode": "pixel", "k": 2, "radius": 2}}
        sel, errs = select(dev, config)
        self.assertEqual((sel["pixel_threshold_percent"], errs["pixel_threshold_percent"]), (0.5, 0))


class FreezeTest(unittest.TestCase):
    def test_test_stage_requires_a_matching_freeze(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            units = [unit("d1", "dev", regression=True, diff=3), unit("d1", "dev"),
                     unit("t1", "test", regression=True, diff=3), unit("t1", "test")]
            (out / "units.json").write_text(json.dumps({"cohort": "synthetic-injected", "units": units}))
            cfg = json.loads((tables.ROOT / "experiments/config.json").read_text())
            (out / "config.json").write_text(json.dumps(cfg))
            run = lambda stage: tables.main(["--units", str(out / "units.json"), "--out", str(out), "--config",
                                              str(out / "config.json"), "--stage", stage])
            quiet = contextlib.redirect_stdout(io.StringIO())
            with quiet, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(run("test"), 2)                        # no freeze yet
                self.assertEqual(run("dev"), 0)
                self.assertEqual(freeze.main(["--out", str(out)]), 0)
                self.assertEqual(run("test"), 0)
                cfg["pixel_threshold_percent"].append(9.0)              # change the grid after the freeze
                (out / "config.json").write_text(json.dumps(cfg))
                self.assertEqual(run("test"), 2)
            self.assertTrue((out / "tables_test.md").exists())

    def test_refreeze_keeps_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "selection.json").write_text(json.dumps({"selection": SEL, "config_sha256": "c", "dev_units_sha256": "d"}))
            with contextlib.redirect_stdout(io.StringIO()):
                freeze.main(["--out", str(out)])
                freeze.main(["--out", str(out)])
            self.assertEqual(len(list((out / "freeze_history").iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
