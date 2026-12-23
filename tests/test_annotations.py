import copy
import unittest

from benchmark.annotations import (adjudication_errors, agreement, annotation_errors, reconcile,
                                   template_for, validate_case_manifest)


def ann(case, reviewer, validity="valid", regression="absent", **kw):
    base = {"case_id": case, "reviewer_id": reviewer, "evidence_validity": validity, "regression": regression,
            "confidence": 4, "blind_to_evl": True, "rationale": "checked source diff and trace",
            "label_source": "human", "timestamp": "2026-12-23T10:00:00Z"}
    return {**base, **kw}


def adj(case, who, validity, regression, resolves=("r1", "r2")):
    return {"case_id": case, "adjudicator_id": who, "evidence_validity": validity, "regression": regression,
            "resolves": list(resolves), "rationale": "third look", "label_source": "adjudication",
            "timestamp": "2026-12-23T11:00:00Z"}


class AnnotationTest(unittest.TestCase):
    def test_entry_validation_rejects_detector_derived_and_malformed(self):
        self.assertEqual(annotation_errors(ann("c", "r1")), [])
        self.assertIn("forbidden field evl_state", annotation_errors({**ann("c", "r1"), "evl_state": "INCONSISTENT"}))
        self.assertIn("label_source must be 'human'", annotation_errors(ann("c", "r1", label_source="evl")))
        self.assertIn("label_source must be 'human'", annotation_errors(ann("c", "r1", label_source="construction")))
        for field, value in (("confidence", 6), ("confidence", True), ("confidence", 0), ("blind_to_evl", "yes"),
                             ("evidence_validity", "maybe"), ("regression", None), ("timestamp", "yesterday"),
                             ("rationale", "  ")):
            self.assertTrue(annotation_errors(ann("c", "r1", **{field: value})), field)
        missing = ann("c", "r1")
        del missing["confidence"]
        self.assertEqual(annotation_errors(missing), ["missing confidence"])

    def test_agreement_requires_two_reviewers_and_decided_values(self):
        out = reconcile([ann("a", "r1"), ann("a", "r2"), ann("b", "r1"), ann("c", "r1", "cannot_tell"),
                         ann("c", "r2", "cannot_tell")])
        self.assertEqual(out["a"]["status"], {"evidence_validity": "AGREED", "regression": "AGREED"})
        self.assertEqual(out["b"]["status"]["evidence_validity"], "SINGLE_REVIEWER")
        self.assertIsNone(out["b"]["labels"]["evidence_validity"])
        self.assertEqual(out["c"]["status"]["evidence_validity"], "UNRESOLVED")   # cannot_tell is not agreement

    def test_disagreement_needs_an_independent_adjudicator(self):
        a = [ann("a", "r1", "valid"), ann("a", "r2", "invalid")]
        self.assertEqual(reconcile(a)["a"]["status"]["evidence_validity"], "UNRESOLVED")
        out = reconcile(a, [adj("a", "r3", "invalid", "absent")])
        self.assertEqual(out["a"]["labels"]["evidence_validity"], "invalid")
        self.assertEqual(out["a"]["status"]["evidence_validity"], "ADJUDICATED")
        self.assertEqual(out["a"]["status"]["regression"], "AGREED")             # agreed dimension is not overwritten
        out = reconcile(a, [adj("a", "r1", "invalid", "absent")])              # a reviewer cannot adjudicate their own case
        self.assertEqual(out["a"]["status"]["evidence_validity"], "UNRESOLVED")
        out = reconcile(a, [adj("a", "r3", "invalid", "absent", resolves=("r1", "r9"))])
        self.assertEqual(out["a"]["status"]["evidence_validity"], "UNRESOLVED")

    def test_adjudication_must_decide_and_duplicates_are_rejected(self):
        self.assertTrue(adjudication_errors(adj("a", "r3", "cannot_tell", "absent")))
        self.assertTrue(adjudication_errors({**adj("a", "r3", "valid", "absent"), "label_source": "human"}))
        with self.assertRaises(ValueError):
            reconcile([ann("a", "r1"), ann("a", "r1")])
        with self.assertRaises(ValueError):
            reconcile([ann("a", "r1", label_source="evl")])

    def test_kappa_by_dimension(self):
        items = []
        for i in range(10):
            items += [ann(f"c{i}", "r1", "valid"), ann(f"c{i}", "r2", "valid" if i < 8 else "invalid")]
        # r1 always valid, r2 valid 8/10: observed 0.8, expected 0.8*1 + 0.2*0 = 0.8 -> kappa 0
        self.assertAlmostEqual(agreement(items)["r1|r2"]["evidence_validity"], 0.0)
        self.assertIsNone(agreement(items)["r1|r2"]["regression"])             # both always 'absent': undefined

    def test_template_carries_no_prior_labels(self):
        sheet = template_for(["x", "y"], "r1")
        self.assertEqual({e["evidence_validity"] for e in sheet}, {None})
        self.assertFalse(FORBIDDEN & set(sheet[0]))


FORBIDDEN = {"evl_state", "evl_prediction", "predicted_state", "audit_status", "detector_output"}


def case(cid, app="a1", partition="dev", family="control", **kw):
    base = {"case_id": cid, "app": app, "partition": partition, "family": family, "mechanism": "m",
            "ref_session": "r", "cur_session": "c", "aa_session": "a",
            "truth": {"evidence_valid": True, "app_regression": False}, "label_source": "construction",
            "seed": 1, "manifestation": {"checked": True, "passed": True}, "records": "x.json"}
    return {**base, **kw}


def manifest(*cases):
    return {"benchmark_version": 1, "seed": 1, "cohort": "synthetic-injected", "partitions": {},
            "provenance": {}, "cases": list(cases)}


class CaseManifestTest(unittest.TestCase):
    def test_valid_manifest(self):
        self.assertEqual(validate_case_manifest(manifest(case("a"), case("b", "a2", "test", "fault"))), [])

    def test_protocol_violations_are_reported(self):
        self.assertTrue(any("more than one partition" in p for p in validate_case_manifest(
            manifest(case("a"), case("b", partition="test")))))
        self.assertTrue(any("duplicate" in p for p in validate_case_manifest(manifest(case("a"), case("a")))))
        self.assertTrue(any("not verified to manifest" in p for p in validate_case_manifest(
            manifest(case("a", family="fault", manifestation={"checked": True, "passed": False})))))
        self.assertTrue(any("construction" in p for p in validate_case_manifest(
            manifest(case("a", label_source="human")))))
        bad = manifest(case("a"))
        bad["cohort"] = "natural"
        self.assertTrue(any("synthetic-injected" in p for p in validate_case_manifest(bad)))
        self.assertTrue(validate_case_manifest(manifest(case("a", truth={"evidence_valid": "yes", "app_regression": False}))))
        self.assertTrue(validate_case_manifest(manifest(case("a", partition="train"))))
        incomplete = copy.deepcopy(manifest(case("a")))
        del incomplete["cases"][0]["seed"]
        self.assertTrue(any("missing seed" in p for p in validate_case_manifest(incomplete)))


if __name__ == "__main__":
    unittest.main()
