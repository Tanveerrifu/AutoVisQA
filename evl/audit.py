"""Explicit evidence audit. Legacy paper semantics remain in core.py.

Consistency is relative to the declared checks, never semantic page correctness.
The supported arithmetic contract counts unequal RGBA pixels in the same top-left
overlap as pixelmatch 5.3.0, without image transformations or masks.
"""
from __future__ import annotations

import collections
import hashlib
import io
import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image

from .capture import (IDENTITY_POLICIES, environment_mismatches, environment_problems,
                      evaluate_readiness, normalize_url_v2, state_id, valid_label)
from .core import Thresholds, normalize_url

CONTRACT = {
    "version": 1,
    "backend": "pixelmatch",
    "backendVersion": "5.3.0",
    "representation": "rgba8",
    "domain": "top-left-overlap",
    "preprocessing": "none",
    "mask": "none",
    "metric": "changed-pixel-count",
}
CHECKS = ("identity", "captures", "metadata", "record_schema", "record_identity",
          "provenance", "contract", "geometry", "arithmetic")
CAPTURE_CHECKS = ("state_identity", "readiness", "environment")
ROLES = ("primary", "superseded", "repeat")
STATES = ("CONSISTENT_UNDER_CHECKS", "UNVERIFIED", "SUSPECT", "INCONSISTENT")


def _read_list(path):
    def reject_constant(value):
        raise ValueError(f"Nonfinite JSON number: {value}")
    def finite_float(value):
        parsed = float(value)
        if not math.isfinite(parsed):
            raise ValueError(f"Nonfinite JSON number: {value}")
        return parsed
    def unique_object(items):
        out = {}
        for key, value in items:
            if key in out:
                raise ValueError(f"Duplicate JSON object key: {key}")
            out[key] = value
        return out
    with open(path) as f:
        value = json.load(f, parse_constant=reject_constant, parse_float=finite_float, object_pairs_hook=unique_object)
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"{path}: expected an array of objects")
    return value


def _number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


def _integer(value, minimum=0):
    return type(value) is int and minimum <= value <= 2**53 - 1


def _basename(entry):
    value = entry.get("screenshotPath")
    return value.replace("\\", "/").rsplit("/", 1)[-1] if isinstance(value, str) else ""


def _identity(entry):
    url = entry.get("url")
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Manifest entry requires a nonempty url")
    value = entry.get("normalizedUrl") or normalize_url(url)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Manifest normalizedUrl must be a nonempty string")
    return value


def _session(folder, thresholds):
    folder = Path(folder)
    entries = _read_list(folder / "summary.json")
    groups = collections.defaultdict(list)
    extras = collections.defaultdict(list)   # superseded recapture attempts and A/A repeats, never paired
    counts = collections.Counter(_basename(e) for e in entries if _basename(e))
    loads = []
    for index, entry in enumerate(entries):
        role = entry.get("role", "primary")
        if role not in ROLES:
            raise ValueError(f"Manifest entry {index} has unknown role {role!r}")
        if role != "primary":
            extras[_identity(entry)].append((index, entry))
            continue
        groups[_identity(entry)].append((index, entry))
        try:
            load = float(entry["timeTaken"])
            if math.isfinite(load) and load >= 0 and not entry.get("error"):
                loads.append(load)
        except (KeyError, TypeError, ValueError, OverflowError):
            pass
    fence = None
    if len(loads) >= thresholds.min_loads_for_fence:
        q1, q3 = np.percentile(loads, [25, 75])
        fence = float(q3 + thresholds.tukey_k * (q3 - q1))
    return {"path": folder, "entries": entries, "groups": groups, "extras": extras, "counts": counts, "fence": fence}


def _record_errors(record):
    errors = []
    for key in ("diffPixels", "width", "height", "totalPixels"):
        if not _integer(record.get(key), 0 if key == "diffPixels" else 1):
            errors.append(key)
    for key in ("refSize", "curSize"):
        size = record.get(key)
        if not isinstance(size, list) or len(size) != 2 or not all(_integer(x, 1) for x in size):
            errors.append(key)
    if type(record.get("cropped")) is not bool:
        errors.append("cropped")
    for key in ("refSha256", "curSha256"):
        if not isinstance(record.get(key), str) or not re.fullmatch(r"[0-9a-f]{64}", record[key]):
            errors.append(key)
    for key in ("normalizedUrl", "refFile", "curFile", "refSession", "curSession"):
        if not isinstance(record.get(key), str) or not record[key].strip():
            errors.append(key)
    if not _number(record.get("diffPercent")) or not 0 <= record["diffPercent"] <= 100:
        errors.append("diffPercent")
    if not any(key in errors for key in ("width", "height", "totalPixels", "diffPixels")):
        if record["totalPixels"] != record["width"] * record["height"]:
            errors.append("totalPixels inconsistent with dimensions")
        if record["diffPixels"] > record["totalPixels"]:
            errors.append("diffPixels exceeds area")
        if "diffPercent" not in errors:
            expected = 100 * record["diffPixels"] / record["totalPixels"]
            if abs(record["diffPercent"] - expected) > 0.000050001:
                errors.append("diffPercent inconsistent with count")
    return errors


def _new_pair(identity, capture_evidence=False):
    keys = CHECKS + CAPTURE_CHECKS if capture_evidence else CHECKS
    return {"identity": identity, "status": "UNVERIFIED", "reasons": [], "signals": [],
            "checks": {key: "SKIPPED" for key in keys}, "record_indices": [],
            "attempt_indices": {}, "coverage": None, "d_raw": None, "d_reported": None,
            "state_id": None}


def _issue(pair, code, severity, detail=None):
    item = {"code": code, "severity": severity}
    if detail is not None:
        item["detail"] = detail
    pair["reasons"].append(item)


def _finish(pair):
    severity = {r["severity"] for r in pair["reasons"]}
    if "INCONSISTENT" in severity:
        pair["status"] = "INCONSISTENT"
    elif "SUSPECT" in severity:
        pair["status"] = "SUSPECT"
    elif "UNVERIFIED" in severity or any(v != "PASS" for v in pair["checks"].values()):
        pair["status"] = "UNVERIFIED"
    else:
        pair["status"] = "CONSISTENT_UNDER_CHECKS"
    return pair


def _audit_capture_evidence(pair, identity, entries):
    """Explicit state identity, readiness and environment checks. Absent evidence is
    unverified, malformed or self-contradicting evidence is inconsistent, and recorded
    signs of an unready or incomparable capture are suspicions, never ground truth."""
    sides = ("ref", "cur")
    ok = True

    def fail(code, severity, detail=None):
        nonlocal ok
        ok = False
        _issue(pair, code, severity, detail)

    policies = [entry.get("identityPolicy") for entry in entries]
    labels, finals = [], []
    if any(p not in IDENTITY_POLICIES for p in policies):
        fail("IDENTITY_POLICY_MISSING", "UNVERIFIED",
             {side: p for side, p in zip(sides, policies) if p not in IDENTITY_POLICIES})
    elif policies[0] != policies[1]:
        fail("IDENTITY_POLICY_MISMATCH", "UNVERIFIED", dict(zip(sides, policies)))
    else:
        for side, entry in zip(sides, entries):
            label = entry.get("stateLabel")
            labels.append(label)
            try:
                reproduced = normalize_url_v2(entry.get("url"), policies[0])
            except ValueError as exc:
                fail("IDENTITY_NOT_REPRODUCIBLE", "INCONSISTENT", {"side": side, "error": str(exc)})
                continue
            if reproduced != entry.get("normalizedUrl") or reproduced != identity:
                fail("IDENTITY_NOT_REPRODUCIBLE", "INCONSISTENT", {"side": side, "recomputed": reproduced})
            if not valid_label(label) or entry.get("stateId") != state_id(policies[0], reproduced, label):
                fail("STATE_ID_MISMATCH", "INCONSISTENT", side)
            final = entry.get("finalUrl")
            if not isinstance(final, str):
                fail("FINAL_URL_MISSING", "UNVERIFIED", side)
                continue
            try:
                final_norm = normalize_url_v2(final, policies[0])
            except ValueError as exc:
                fail("FINAL_URL_INVALID", "SUSPECT", {"side": side, "error": str(exc)})
                continue
            finals.append(final_norm)
            if entry.get("redirected") is not (final_norm != reproduced):
                fail("REDIRECT_FLAG_MISMATCH", "INCONSISTENT", side)
        if len(labels) == 2 and labels[0] != labels[1]:
            fail("STATE_LABEL_MISMATCH", "INCONSISTENT", dict(zip(sides, labels)))
        if len(finals) == 2 and finals[0] != finals[1]:
            fail("REDIRECT_DIVERGENCE", "SUSPECT", dict(zip(sides, finals)))
    if ok:
        pair["state_id"] = entries[0]["stateId"]
    pair["checks"]["state_identity"] = "PASS" if ok else "FAIL" if any(
        r["severity"] != "UNVERIFIED" for r in pair["reasons"]) else "SKIPPED"

    verdicts = [evaluate_readiness(entry.get("readiness")) for entry in entries]
    ready = True
    for side, verdict in zip(sides, verdicts):
        if verdict["status"] == "UNKNOWN":
            _issue(pair, verdict["codes"][0], "UNVERIFIED", side)
            ready = False
        elif verdict["status"] == "MALFORMED":
            _issue(pair, "READINESS_MALFORMED", "INCONSISTENT", {"side": side, "fields": verdict["codes"]})
            ready = False
        elif verdict["status"] == "NOT_READY":
            _issue(pair, "NOT_READY", "SUSPECT", {"side": side, "reasons": verdict["codes"]})
            ready = False
    pair["checks"]["readiness"] = "PASS" if ready else "FAIL" if any(
        v["status"] in ("MALFORMED", "NOT_READY") for v in verdicts) else "SKIPPED"

    envs = [entry.get("environment") for entry in entries]
    if any(env is None for env in envs):
        _issue(pair, "ENVIRONMENT_MISSING", "UNVERIFIED", [s for s, e in zip(sides, envs) if e is None])
        pair["checks"]["environment"] = "SKIPPED"
        return
    problems = {side: environment_problems(env) for side, env in zip(sides, envs)}
    if any(problems.values()):
        _issue(pair, "ENVIRONMENT_MALFORMED", "INCONSISTENT", {k: v for k, v in problems.items() if v})
        pair["checks"]["environment"] = "FAIL"
        return
    mismatches = environment_mismatches(*envs)
    if mismatches:
        _issue(pair, "ENVIRONMENT_MISMATCH", "SUSPECT", mismatches)
    pair["checks"]["environment"] = "FAIL" if mismatches else "PASS"


def _audit_pair(identity, ref, cur, records, indices, thresholds, pixel_tier, capture_evidence=False):
    pair = _new_pair(identity, capture_evidence)
    pair["record_indices"] = indices
    pair["attempt_indices"] = {
        side: [i for i, _ in session["groups"].get(identity, [])]
        for side, session in (("ref", ref), ("cur", cur))}
    pair["other_attempts"] = {
        side: [{"index": i, "role": e.get("role"), "readiness": evaluate_readiness(e.get("readiness"))["codes"]}
               for i, e in session["extras"].get(identity, [])]
        for side, session in (("ref", ref), ("cur", cur))}
    entries, paths, arrays, sizes, digests = [], [], [], [], []
    for side, session in (("ref", ref), ("cur", cur)):
        group = session["groups"].get(identity, [])
        if not group:
            _issue(pair, "MISSING_PAIR", "UNVERIFIED", side)
        elif len(group) > 1:
            _issue(pair, "AMBIGUOUS_IDENTITY", "INCONSISTENT", side)
            pair["checks"]["identity"] = "FAIL"
        for _, entry in group:
            if entry.get("error"):
                _issue(pair, "CAPTURE_ERROR", "UNVERIFIED", {"side": side, "error": entry["error"]})
        if len(group) != 1:
            continue
        entry = group[0][1]
        base = _basename(entry)
        if base and session["counts"][base] > 1:
            _issue(pair, "FILENAME_COLLISION", "INCONSISTENT", side)
            pair["checks"]["identity"] = "FAIL"
        entries.append(entry)
        paths.append(session["path"] / "screenshots" / base)
    if len(entries) != 2 or pair["reasons"]:
        return _finish(pair)
    pair["checks"]["identity"] = "PASS"
    if capture_evidence:
        _audit_capture_evidence(pair, identity, entries)
    for side, entry, path in zip(("ref", "cur"), entries, paths):
        try:
            content = path.read_bytes()
            with Image.open(io.BytesIO(content)) as im:
                if im.format != "PNG":
                    _issue(pair, "UNSUPPORTED_IMAGE_FORMAT", "UNVERIFIED", side)
                    return _finish(pair)
                if content[24] != 8:
                    _issue(pair, "UNSUPPORTED_PNG_DEPTH", "UNVERIFIED", side)
                    return _finish(pair)
                arrays.append(np.array(im.convert("RGBA")))
            sizes.append(len(content))
            digests.append(hashlib.sha256(content).hexdigest() if pixel_tier else None)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            _issue(pair, "UNREADABLE_CAPTURE", "UNVERIFIED", {"side": side, "error": str(exc)})
            return _finish(pair)
        actual = {"width": arrays[-1].shape[1], "height": arrays[-1].shape[0], "fileSize": sizes[-1]}
        for key, value in actual.items():
            if key in entry and (type(entry[key]) is not int or entry[key] != value):
                _issue(pair, "MANIFEST_METADATA_MISMATCH", "INCONSISTENT", f"{side}.{key}")
    pair["checks"]["captures"] = "PASS"
    a, b = arrays
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    area = w * h
    cropped = a.shape != b.shape
    pair["coverage"] = {"width": w, "height": h, "pixels": area, "full_images": not cropped,
                        "ref_fraction": area / (a.shape[0] * a.shape[1]),
                        "cur_fraction": area / (b.shape[0] * b.shape[1])}
    if cropped:
        _issue(pair, "PARTIAL_COMPARISON", "UNVERIFIED")
    signals = {"H": max(a.shape[0], b.shape[0]) / h >= thresholds.tau_h,
               "S": max(sizes) / min(sizes) >= thresholds.tau_s,
               "B": min(sizes) < thresholds.tau_b_bytes, "T": False}
    for entry, session in zip(entries, (ref, cur)):
        value = entry.get("timeTaken")
        if value is not None:
            try:
                value = float(value)
                if not math.isfinite(value) or value < 0:
                    raise ValueError("invalid timing")
                signals["T"] |= session["fence"] is not None and value > session["fence"]
            except (TypeError, ValueError, OverflowError):
                _issue(pair, "INVALID_TIMING", "SUSPECT")
    pair["signals"] = [key for key, on in signals.items() if on]
    if len(pair["signals"]) >= thresholds.min_signals:
        _issue(pair, "METADATA_SIGNALS", "SUSPECT")
    pair["checks"]["metadata"] = "FAIL" if any(
        r["code"] == "MANIFEST_METADATA_MISMATCH" for r in pair["reasons"]) else "PASS"
    if not indices:
        _issue(pair, "MISSING_RECORD", "UNVERIFIED")
        return _finish(pair)
    if len(indices) > 1:
        _issue(pair, "DUPLICATE_RECORD", "INCONSISTENT")
        return _finish(pair)
    record = records[indices[0]]
    errors = _record_errors(record)
    if errors:
        _issue(pair, "RECORD_SCHEMA", "INCONSISTENT", errors)
        pair["checks"]["record_schema"] = "FAIL"
        return _finish(pair)
    pair["checks"]["record_schema"] = "PASS"
    pair["d_reported"] = record["diffPixels"]
    expected = {"normalizedUrl": identity, "refFile": paths[0].name, "curFile": paths[1].name,
                "refSession": ref["path"].resolve().name, "curSession": cur["path"].resolve().name}
    if capture_evidence and pair["state_id"] is not None:
        if "stateId" not in record:
            _issue(pair, "RECORD_STATE_MISSING", "UNVERIFIED")
            pair["checks"]["record_identity"] = "FAIL"
        else:
            expected["stateId"] = pair["state_id"]
    mismatches = [key for key, value in expected.items() if record.get(key) != value]
    if mismatches:
        pair["checks"]["record_identity"] = "FAIL"
    elif pair["checks"]["record_identity"] == "SKIPPED":
        pair["checks"]["record_identity"] = "PASS"
    if mismatches:
        _issue(pair, "RECORD_IDENTITY_MISMATCH", "INCONSISTENT", mismatches)
    dimensions = {"width": w, "height": h, "totalPixels": area, "cropped": cropped,
                  "refSize": [a.shape[1], a.shape[0]], "curSize": [b.shape[1], b.shape[0]]}
    geometry_ok = all(record[key] == value for key, value in dimensions.items())
    pair["checks"]["geometry"] = "PASS" if geometry_ok else "FAIL"
    if not geometry_ok:
        _issue(pair, "RECORD_GEOMETRY_MISMATCH", "INCONSISTENT")
    contract = record.get("comparisonContract")
    supported = (isinstance(contract, dict) and set(contract) == set(CONTRACT) | {"threshold", "includeAA"}
                 and all(type(contract.get(k)) is type(v) and contract[k] == v for k, v in CONTRACT.items())
                 and _number(contract.get("threshold")) and 0 <= contract["threshold"] <= 1
                 and type(contract.get("includeAA")) is bool)
    if supported:
        pair["checks"]["contract"] = "PASS"
    else:
        _issue(pair, "UNSUPPORTED_CONTRACT", "UNVERIFIED")
    if not pixel_tier:
        _issue(pair, "PIXEL_CHECKS_DISABLED", "UNVERIFIED")
        return _finish(pair)
    provenance_ok = True
    for side, entry, digest in zip(("ref", "cur"), entries, digests):
        if record[side + "Sha256"] != digest:
            provenance_ok = False
            _issue(pair, "RECORD_FILE_MISMATCH", "INCONSISTENT", side)
        if "sha256" in entry and entry["sha256"] != digest:
            provenance_ok = False
            _issue(pair, "MANIFEST_FILE_MISMATCH", "INCONSISTENT", side)
    pair["checks"]["provenance"] = "PASS" if provenance_ok else "FAIL"
    if supported and geometry_ok and provenance_ok and not mismatches:
        pair["d_raw"] = int(np.any(a[:h, :w] != b[:h, :w], axis=-1).sum())
        possible = record["diffPixels"] <= pair["d_raw"]
        pair["checks"]["arithmetic"] = "PASS" if possible else "FAIL"
        if not possible:
            _issue(pair, "IMPOSSIBLE_COUNT", "INCONSISTENT")
    return _finish(pair)


def audit_sessions(ref_dir, cur_dir, records_path=None, thresholds=None, pixel_tier=True,
                   capture_evidence=False):
    """Audit manifests and versioned records, preserving all attempts and records.

    Input/IO failures raise ValueError/OSError. Policy failures are represented in
    the report. Identity currently uses declared normalizedUrl or legacy fallback;
    it does not verify application state or infer a route policy. With
    capture_evidence=True the capture contract (url-v2 identity, state ids, capture-time
    readiness and environment evidence) becomes part of completeness.
    """
    t = thresholds or Thresholds()
    if any(not _number(x) or x <= 0 for x in (t.tau_h, t.tau_s, t.tau_b_bytes, t.tukey_k)):
        raise ValueError("Audit thresholds must be finite and positive")
    if not _integer(t.min_signals, 1) or t.min_signals > 4 or not _integer(t.min_loads_for_fence, 1):
        raise ValueError("Invalid signal count or timing sample minimum")
    ref, cur = _session(ref_dir, t), _session(cur_dir, t)
    records = _read_list(records_path) if records_path else []
    identities = sorted(set(ref["groups"]) | set(cur["groups"]) | set(ref["extras"]) | set(cur["extras"]))
    pairs, used = [], set()
    for identity in identities:
        bases = {_basename(e) for _, e in cur["groups"].get(identity, [])} - {""}
        indices = []
        for i, record in enumerate(records):
            filename = record.get("page") or record.get("curFile")
            if record.get("normalizedUrl") == identity or (
                    not record.get("normalizedUrl") and isinstance(filename, str) and filename in bases):
                indices.append(i)
        used.update(indices)
        pairs.append(_audit_pair(identity, ref, cur, records, indices, t, pixel_tier, capture_evidence))
    orphan = sorted(set(range(len(records))) - used)
    issues = []
    if not identities:
        issues.append({"code": "EMPTY_RUN", "severity": "UNVERIFIED"})
    if orphan:
        issues.append({"code": "ORPHAN_RECORDS", "severity": "INCONSISTENT", "record_indices": orphan})
    counts = dict(collections.Counter(p["status"] for p in pairs))
    complete = bool(pairs) and not issues and all(p["status"] == STATES[0] for p in pairs)
    return {"audit_version": "1.1.0", "identity_policy": "declared-normalized-url-or-legacy-fallback",
            "capture_evidence_required": bool(capture_evidence),
            "thresholds": {k: getattr(t, k) for k in t.__dataclass_fields__},
            "scope": "Record consistency under declared checks; not semantic capture correctness",
            "summary": {"identities": len(identities), "matched_pairs": sum(
                identity in ref["groups"] and identity in cur["groups"] for identity in identities),
                "manifest_attempts": len(ref["entries"]) + len(cur["entries"]),
                "superseded_attempts": sum(e.get("role") == "superseded" for e in ref["entries"] + cur["entries"]),
                "repeat_captures": sum(e.get("role") == "repeat" for e in ref["entries"] + cur["entries"]),
                "capture_errors": sum(bool(e.get("error")) for e in ref["entries"] + cur["entries"]),
                "records": len(records), "associated_records": len(used), "orphan_records": len(orphan),
                "states": {state: counts.get(state, 0) for state in STATES}, "complete": complete},
            "issues": issues, "pairs": pairs,
            "attempts": {"ref": ref["entries"], "cur": cur["entries"]}, "records": records}
