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


def noise_mask(captures, radius: int = 2):
    """Union of pairwise differences between the first capture and each later one, dilated.

    Returns None unless there are at least two captures with identical shapes.
    """
    if len(captures) < 2 or any(c.shape != captures[0].shape for c in captures):
        return None
    mask = np.zeros(captures[0].shape[:2], dtype=bool)
    for other in captures[1:]:
        mask |= diff_mask(captures[0], other)
    return dilate(mask, radius)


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
