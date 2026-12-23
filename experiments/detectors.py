"""Ablation detectors, each executed on its own (not projections of one audit).

Each detector reads the session manifests, image files and v5 records independently and returns
{identity: {"flag": bool, "codes": [...]}} for every primary identity in either session. They share
only the capture-contract rule functions in evl.capture (the thing being ablated is *which* checks run,
not how a rule is written). The pilot detectors run the historical ICCIT pipeline unchanged.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image

from evl.capture import environment_mismatches, environment_problems, evaluate_readiness
from evl.core import Thresholds, validate_sessions


def _primary(session: Path):
    out = {}
    for e in json.loads((session / "summary.json").read_text()):
        if e.get("role", "primary") == "primary":
            out.setdefault(e.get("normalizedUrl") or e.get("url"), []).append(e)
    return out


def _file(session: Path, entry):
    return session / "screenshots" / str(entry.get("screenshotPath", "")).replace("\\", "/").rsplit("/", 1)[-1]


def _records(path):
    rows = json.loads(Path(path).read_text()) if path and Path(path).exists() else []
    out = {}
    for r in rows:
        out.setdefault(r.get("normalizedUrl"), []).append(r)
    return out


def _identities(ref, cur):
    return sorted(set(ref) | set(cur))


def structure_only(ref_dir, cur_dir, records_path):
    ref, cur, recs = _primary(Path(ref_dir)), _primary(Path(cur_dir)), _records(records_path)
    out = {}
    for ident in _identities(ref, cur):
        codes = []
        for side, group in (("ref", ref.get(ident, [])), ("cur", cur.get(ident, []))):
            if not group:
                codes.append(f"MISSING_{side.upper()}")
            elif len(group) > 1:
                codes.append(f"DUPLICATE_{side.upper()}")
            elif group[0].get("error"):
                codes.append(f"CAPTURE_ERROR_{side.upper()}")
        n = len(recs.get(ident, []))
        if n == 0:
            codes.append("MISSING_RECORD")
        elif n > 1:
            codes.append("DUPLICATE_RECORD")
        out[ident] = {"flag": bool(codes), "codes": codes}
    return out


def provenance_only(ref_dir, cur_dir, records_path):
    ref_dir, cur_dir = Path(ref_dir), Path(cur_dir)
    ref, cur, recs = _primary(ref_dir), _primary(cur_dir), _records(records_path)
    out = {}
    for ident in _identities(ref, cur):
        codes = []
        record = (recs.get(ident) or [None])[0]
        for side, session, group in (("ref", ref_dir, ref.get(ident, [])), ("cur", cur_dir, cur.get(ident, []))):
            if len(group) != 1 or group[0].get("error"):
                continue
            path = _file(session, group[0])
            if not path.exists():
                codes.append(f"FILE_MISSING_{side.upper()}")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if "sha256" in group[0] and group[0]["sha256"] != digest:
                codes.append(f"MANIFEST_FILE_MISMATCH_{side.upper()}")
            if record and record.get(f"{side}Sha256") != digest:
                codes.append(f"RECORD_FILE_MISMATCH_{side.upper()}")
        out[ident] = {"flag": bool(codes), "codes": codes}
    return out


def arithmetic_only(ref_dir, cur_dir, records_path):
    """Reported count must not exceed unequal RGBA pixels of the files the record names, on the same overlap."""
    ref_dir, cur_dir = Path(ref_dir), Path(cur_dir)
    out = {ident: {"flag": False, "codes": []} for ident in _identities(_primary(ref_dir), _primary(cur_dir))}
    for ident, rows in _records(records_path).items():
        codes = []
        for r in rows:
            try:
                with Image.open(ref_dir / "screenshots" / r["refFile"]) as a_im, Image.open(cur_dir / "screenshots" / r["curFile"]) as b_im:
                    a, b = np.array(a_im.convert("RGBA")), np.array(b_im.convert("RGBA"))
            except (KeyError, OSError):
                codes.append("RECORD_INPUT_UNREADABLE")
                continue
            h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
            if (r.get("width"), r.get("height")) != (w, h) or r.get("totalPixels") != w * h:
                codes.append("GEOMETRY_MISMATCH")
            raw = int(np.any(a[:h, :w] != b[:h, :w], axis=-1).sum())
            if not isinstance(r.get("diffPixels"), int) or r["diffPixels"] > raw:
                codes.append("IMPOSSIBLE_COUNT")
        out.setdefault(ident, {"flag": False, "codes": []})
        out[ident] = {"flag": bool(codes), "codes": codes}
    return out


def capture_only(ref_dir, cur_dir, records_path=None):
    """Readiness, environment and redirect evidence only."""
    ref, cur = _primary(Path(ref_dir)), _primary(Path(cur_dir))
    out = {}
    for ident in _identities(ref, cur):
        codes = []
        pair = [g[0] for g in (ref.get(ident, []), cur.get(ident, [])) if len(g) == 1 and not g[0].get("error")]
        for side, e in zip(("ref", "cur"), pair):
            v = evaluate_readiness(e.get("readiness"))
            if v["status"] != "READY":
                codes.append(f"READINESS_{v['status']}_{side.upper()}")
        if len(pair) == 2:
            envs = [e.get("environment") for e in pair]
            if any(env is None or environment_problems(env) for env in envs):
                codes.append("ENVIRONMENT_UNUSABLE")
            elif environment_mismatches(*envs):
                codes.append("ENVIRONMENT_MISMATCH")
            finals = [e.get("finalUrl") for e in pair]
            if finals[0] != finals[1] and any(e.get("redirected") for e in pair):
                codes.append("REDIRECT_DIVERGENCE")
        out[ident] = {"flag": bool(codes), "codes": codes}
    return out


def _pilot(ref_dir, cur_dir, records_path, pixel_tier):
    report = validate_sessions(str(ref_dir), str(cur_dir), str(records_path) if records_path else None,
                               Thresholds(), pixel_tier=pixel_tier)
    return {p["norm_url"]: {"flag": p["verdict"] != "VALID", "codes": list(p.get("reasons") or [])}
            for p in report["pairs"]}


def pilot_metadata(ref_dir, cur_dir, records_path):
    """The ICCIT pilot pipeline with its pixel tier disabled (metadata heuristics only)."""
    return _pilot(ref_dir, cur_dir, records_path, False)


def pilot_full(ref_dir, cur_dir, records_path):
    """The ICCIT pilot pipeline exactly as published (legacy `evl validate`)."""
    return _pilot(ref_dir, cur_dir, records_path, True)


DETECTORS = {"structure_only": structure_only, "provenance_only": provenance_only, "arithmetic_only": arithmetic_only,
             "capture_only": capture_only, "pilot_metadata": pilot_metadata, "pilot_full": pilot_full}
