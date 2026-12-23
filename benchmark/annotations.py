"""Annotation format, reconciliation and case-manifest validation.

Two labels are kept apart on purpose:
  evidence_validity: was the captured evidence (capture + record) a faithful basis for a decision?
  regression:        did the application genuinely change in a user-visible, unintended way?

Human labels never come from detector output: entries with another label_source, or with any
detector-derived field, are rejected. Synthetic cases carry construction labels instead and live in
a separate manifest (see validate_case_manifest); the two label kinds are never mixed.
"""
from __future__ import annotations

import datetime as dt
import json
import math
from collections import defaultdict

from experiments.stats import cohen_kappa

VALIDITY = ("valid", "invalid", "cannot_tell")
REGRESSION = ("present", "absent", "cannot_tell")
FORBIDDEN_FIELDS = {"evl_state", "evl_prediction", "predicted_state", "audit_status", "detector_output"}
ANNOTATION_KEYS = {"case_id", "reviewer_id", "evidence_validity", "regression", "confidence",
                   "blind_to_evl", "rationale", "label_source", "timestamp"}
ADJUDICATION_KEYS = {"case_id", "adjudicator_id", "evidence_validity", "regression", "resolves",
                     "rationale", "label_source", "timestamp"}


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _timestamp(value):
    try:
        dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return True
    except (AttributeError, ValueError):
        return False


def annotation_errors(entry):
    if not isinstance(entry, dict):
        return ["entry"]
    errors = [f"forbidden field {k}" for k in sorted(FORBIDDEN_FIELDS & set(entry))]
    errors += [f"unknown field {k}" for k in sorted(set(entry) - ANNOTATION_KEYS - FORBIDDEN_FIELDS)]
    errors += [f"missing {k}" for k in sorted(ANNOTATION_KEYS - set(entry))]
    if errors:
        return errors
    for key in ("case_id", "reviewer_id", "rationale"):
        if not _text(entry[key]):
            errors.append(key)
    if entry["evidence_validity"] not in VALIDITY:
        errors.append("evidence_validity")
    if entry["regression"] not in REGRESSION:
        errors.append("regression")
    if type(entry["confidence"]) is not int or not 1 <= entry["confidence"] <= 5:
        errors.append("confidence")
    if type(entry["blind_to_evl"]) is not bool:
        errors.append("blind_to_evl")
    if entry["label_source"] != "human":
        errors.append("label_source must be 'human'")
    if not _timestamp(entry["timestamp"]):
        errors.append("timestamp")
    return errors


def adjudication_errors(entry):
    if not isinstance(entry, dict):
        return ["entry"]
    errors = [f"forbidden field {k}" for k in sorted(FORBIDDEN_FIELDS & set(entry))]
    errors += [f"unknown field {k}" for k in sorted(set(entry) - ADJUDICATION_KEYS - FORBIDDEN_FIELDS)]
    errors += [f"missing {k}" for k in sorted(ADJUDICATION_KEYS - set(entry))]
    if errors:
        return errors
    for key in ("case_id", "adjudicator_id", "rationale"):
        if not _text(entry[key]):
            errors.append(key)
    if entry["evidence_validity"] not in VALIDITY[:2]:
        errors.append("evidence_validity (adjudication must decide; cannot_tell stays unresolved)")
    if entry["regression"] not in REGRESSION[:2]:
        errors.append("regression (adjudication must decide; cannot_tell stays unresolved)")
    if not isinstance(entry["resolves"], list) or len(entry["resolves"]) < 2 or not all(_text(x) for x in entry["resolves"]):
        errors.append("resolves (list of at least two reviewer ids)")
    if entry["label_source"] != "adjudication":
        errors.append("label_source must be 'adjudication'")
    if not _timestamp(entry["timestamp"]):
        errors.append("timestamp")
    return errors


def reconcile(annotations, adjudications=()):
    """Final labels per case with explicit disagreement and unresolved states.

    A dimension is final when two independent reviewers agree on a decided value, or when an
    adjudicator who is not one of the reviewers decides it. 'cannot_tell' never counts as agreement.
    """
    bad = [(i, annotation_errors(a)) for i, a in enumerate(annotations) if annotation_errors(a)]
    bad += [("adj", i, adjudication_errors(a)) for i, a in enumerate(adjudications) if adjudication_errors(a)]
    if bad:
        raise ValueError(f"invalid annotation entries: {bad}")
    by_case = defaultdict(list)
    for a in annotations:
        by_case[a["case_id"]].append(a)
    adj_by_case = defaultdict(list)
    for a in adjudications:
        adj_by_case[a["case_id"]].append(a)
    cases = {}
    for case_id, entries in sorted(by_case.items()):
        reviewers = [e["reviewer_id"] for e in entries]
        if len(set(reviewers)) != len(reviewers):
            raise ValueError(f"{case_id}: a reviewer labelled the case more than once")
        result = {"reviewers": sorted(reviewers), "labels": {}, "status": {}}
        for dim in ("evidence_validity", "regression"):
            values = [e[dim] for e in entries]
            decided = [v for v in values if v != "cannot_tell"]
            if len(entries) >= 2 and len(decided) == len(values) and len(set(decided)) == 1:
                result["labels"][dim], result["status"][dim] = decided[0], "AGREED"
                continue
            adj = [a for a in adj_by_case.get(case_id, []) if not set(a["resolves"]) - set(reviewers)
                   and a["adjudicator_id"] not in reviewers]
            if adj:
                result["labels"][dim], result["status"][dim] = adj[-1][dim], "ADJUDICATED"
            else:
                result["labels"][dim] = None
                result["status"][dim] = "UNRESOLVED" if len(entries) >= 2 else "SINGLE_REVIEWER"
        cases[case_id] = result
    return cases


def agreement(annotations):
    """Cohen's kappa per dimension over cases labelled by exactly the same two reviewers (first two found)."""
    by_case = defaultdict(dict)
    for a in annotations:
        by_case[a["case_id"]][a["reviewer_id"]] = a
    pairs = defaultdict(list)
    for entries in by_case.values():
        if len(entries) >= 2:
            first, second = sorted(entries)[:2]
            pairs[(first, second)].append((entries[first], entries[second]))
    out = {}
    for (r1, r2), items in pairs.items():
        out[f"{r1}|{r2}"] = {"cases": len(items)} | {
            dim: cohen_kappa([x[dim] for x, _ in items], [y[dim] for _, y in items])
            for dim in ("evidence_validity", "regression")}
    return out


def template_for(case_ids, reviewer_id):
    """Blank annotation sheet. It deliberately contains no detector output or prior labels."""
    return [{"case_id": c, "reviewer_id": reviewer_id, "evidence_validity": None, "regression": None,
             "confidence": None, "blind_to_evl": None, "rationale": "", "label_source": "human",
             "timestamp": None} for c in case_ids]


CASE_KEYS = {"case_id", "app", "partition", "family", "mechanism", "ref_session", "cur_session",
             "aa_session", "truth", "label_source", "seed", "manifestation", "records"}


def validate_case_manifest(manifest):
    """Structural and protocol checks for the synthetic benchmark manifest. Returns a list of problems."""
    problems = []
    if not isinstance(manifest, dict) or not isinstance(manifest.get("cases"), list):
        return ["manifest must be an object with a cases array"]
    for key in ("benchmark_version", "seed", "cohort", "partitions", "provenance"):
        if key not in manifest:
            problems.append(f"missing {key}")
    if manifest.get("cohort") != "synthetic-injected":
        problems.append("cohort must be 'synthetic-injected' (injected prevalence is not a real-world rate)")
    seen, app_partition = set(), {}
    for case in manifest["cases"]:
        cid = case.get("case_id")
        if cid in seen:
            problems.append(f"duplicate case_id {cid}")
        seen.add(cid)
        problems += [f"{cid}: missing {k}" for k in sorted(CASE_KEYS - set(case))]
        if case.get("label_source") != "construction":
            problems.append(f"{cid}: synthetic labels must have label_source 'construction'")
        truth = case.get("truth") or {}
        if type(truth.get("evidence_valid")) is not bool or type(truth.get("app_regression")) is not bool:
            problems.append(f"{cid}: truth needs boolean evidence_valid and app_regression")
        if case.get("partition") not in ("dev", "test"):
            problems.append(f"{cid}: partition must be dev or test")
        if app_partition.setdefault(case.get("app"), case.get("partition")) != case.get("partition"):
            problems.append(f"{cid}: application {case.get('app')} appears in more than one partition")
        manifestation = case.get("manifestation") or {}
        injected = case.get("family") != "control"
        if injected and not (manifestation.get("checked") is True and manifestation.get("passed") is True):
            problems.append(f"{cid}: injected failure was not verified to manifest")
    return problems


def load_json(path):
    def reject(value):
        raise ValueError(f"nonfinite JSON number {value}")
    with open(path) as f:
        return json.load(f, parse_constant=reject)


NOISE_LABEL_KEYS = {"region_id", "reviewer_id", "noise_cause", "confidence", "rationale", "label_source"}


def noise_label_errors(entry):
    """Validate one noise-cause label written by evl/noise_regions.py's labelling page."""
    from evl.noise_regions import NOISE_CAUSES
    if not isinstance(entry, dict):
        return ["entry"]
    errors = [f"forbidden field {k}" for k in sorted(FORBIDDEN_FIELDS & set(entry))]
    errors += [f"unknown field {k}" for k in sorted(set(entry) - NOISE_LABEL_KEYS - FORBIDDEN_FIELDS)]
    errors += [f"missing {k}" for k in sorted(NOISE_LABEL_KEYS - set(entry))]
    if errors:
        return errors
    if not _text(entry["region_id"]) or not _text(entry["reviewer_id"]):
        errors.append("region_id/reviewer_id")
    if entry["noise_cause"] not in NOISE_CAUSES:
        errors.append("noise_cause")
    if type(entry["confidence"]) is not int or not 1 <= entry["confidence"] <= 5:
        errors.append("confidence")
    if entry["label_source"] != "human":
        errors.append("label_source must be 'human'")
    return errors
