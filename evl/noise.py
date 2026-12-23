"""A/A-calibrated change assessment (research prototype, hypothesis H1-H3 in docs/IDEA_AA_CALIBRATED_VALIDITY.md).

Two captures of the *same* state in the *same* environment should be identical. Where they are
not, the page has benign dynamics (clocks, counters, rotating banners, anti-aliasing noise).
The union of such differences is a per-state noise mask measured from the system itself, not
chosen as a global threshold. A reference/current difference is then split into pixels inside
the mask (unattributable noise) and outside it (candidate change).

This does not establish that the application state is correct and does not replace the audit:
it only says whether a difference exceeds the variation observed in repeated captures. Unequal
image sizes, a missing A/A pair, or A/A captures that are mutually misaligned yield INDETERMINATE.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

STATUSES = ("WITHIN_NOISE", "EXCEEDS_NOISE", "INDETERMINATE")


def load_rgba(path) -> np.ndarray:
    with Image.open(Path(path)) as im:
        return np.array(im.convert("RGBA"))


def diff_mask(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Pixels with any unequal RGBA channel. Arrays must have identical shapes."""
    if a.shape != b.shape:
        raise ValueError("diff_mask requires equal shapes")
    return np.any(a != b, axis=-1)


def dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """Square dilation by `radius` pixels (no SciPy dependency)."""
    if radius < 0:
        raise ValueError("radius must be nonnegative")
    if radius == 0:
        return mask.copy()
    padded = np.pad(mask, radius)
    out = np.zeros_like(mask)
    h, w = mask.shape
    for dy in range(2 * radius + 1):
        for dx in range(2 * radius + 1):
            out |= padded[dy:dy + h, dx:dx + w]
    return out


def components(mask: np.ndarray):
    """8-connected components of a boolean mask as (y0, x0, y1, x1, pixels), y1/x1 exclusive."""
    seen = np.zeros_like(mask, dtype=bool)
    h, w = mask.shape
    boxes = []
    for y, x in zip(*np.nonzero(mask)):
        if seen[y, x]:
            continue
        stack, seen[y, x] = [(y, x)], True
        y0 = y1 = y
        x0 = x1 = x
        count = 0
        while stack:
            cy, cx = stack.pop()
            count += 1
            y0, y1, x0, x1 = min(y0, cy), max(y1, cy), min(x0, cx), max(x1, cx)
            for ny in (cy - 1, cy, cy + 1):
                for nx in (cx - 1, cx, cx + 1):
                    if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not seen[ny, nx]:
                        seen[ny, nx] = True
                        stack.append((ny, nx))
        boxes.append((int(y0), int(x0), int(y1) + 1, int(x1) + 1, count))
    return boxes


MODES = ("pixel", "region")


def noise_mask(captures, radius: int = 2, mode: str = "pixel"):
    """Instability observed across repeat captures of one state.

    pixel:  union of differences between the first capture and each later one, dilated by radius.
    region: the union is dilated by radius (so changes closer than about 2*radius merge), and each
            merged component is replaced by its bounding box. This covers pixels of a changing widget that
            happened not to change during the repeats (for example the next digit of a counter), at the
            cost of also hiding real changes inside that box.
    Returns None unless there are at least two captures with identical shapes.
    """
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if len(captures) < 2 or any(c.shape != captures[0].shape for c in captures):
        return None
    mask = np.zeros(captures[0].shape[:2], dtype=bool)
    for other in captures[1:]:
        mask |= diff_mask(captures[0], other)
    if mode == "pixel":
        return dilate(mask, radius)
    out = np.zeros_like(mask)
    for y0, x0, y1, x1, _ in components(dilate(mask, radius)):
        out[y0:y1, x0:x1] = True
    return out


def session_captures(session_dir):
    """identity -> [primary array, repeat arrays...] from a crawler manifest (repeats need REPEAT>=2)."""
    import json
    session = Path(session_dir)
    groups = {}
    for entry in json.loads((session / "summary.json").read_text()):
        role = entry.get("role", "primary")
        if entry.get("error") or role not in ("primary", "repeat"):
            continue
        name = str(entry.get("screenshotPath", "")).replace("\\", "/").rsplit("/", 1)[-1]
        key = entry.get("normalizedUrl") or entry.get("url")
        groups.setdefault(key, {"primary": [], "repeat": []})[role].append(session / "screenshots" / name)
    return {k: [load_rgba(p) for p in v["primary"][:1] + v["repeat"]] for k, v in groups.items() if v["primary"]}


def assess(ref: np.ndarray, cur: np.ndarray, mask, min_pixels: int = 1) -> dict:
    """Split the ref/cur difference by the A/A noise mask."""
    if not isinstance(min_pixels, int) or isinstance(min_pixels, bool) or min_pixels < 1:
        raise ValueError("min_pixels must be a positive integer")
    if mask is None:
        return {"status": "INDETERMINATE", "reason": "NO_AA_PAIR"}
    if ref.shape != cur.shape:
        return {"status": "INDETERMINATE", "reason": "SIZE_MISMATCH"}
    if mask.shape != ref.shape[:2]:
        return {"status": "INDETERMINATE", "reason": "AA_MISALIGNED"}
    changed = diff_mask(ref, cur)
    outside = int((changed & ~mask).sum())
    inside = int((changed & mask).sum())
    return {"status": "EXCEEDS_NOISE" if outside >= min_pixels else "WITHIN_NOISE", "reason": None,
            "outside_pixels": outside, "inside_pixels": inside, "noise_pixels": int(mask.sum()),
            "min_pixels": min_pixels}
