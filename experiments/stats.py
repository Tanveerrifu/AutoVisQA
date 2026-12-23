"""Small, dependency-free statistics used by the experiment tables.

Every function is checked against hand-computable examples in tests/test_stats.py.
With few clusters (applications) a bootstrap interval is a description of the sample, not
a reliable population interval; callers should report the cluster count next to it.
"""
from __future__ import annotations

import math
import random


def wilson(successes: int, total: int, z: float = 1.959964):
    """Wilson score interval for a proportion; None when total is 0."""
    if total < 0 or successes < 0 or successes > total:
        raise ValueError("need 0 <= successes <= total")
    if total == 0:
        return None
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def cohen_kappa(a, b):
    """Cohen's kappa for two equally long label sequences; None if chance agreement is 1."""
    if len(a) != len(b) or not a:
        raise ValueError("label sequences must be nonempty and equally long")
    n = len(a)
    labels = set(a) | set(b)
    observed = sum(x == y for x, y in zip(a, b)) / n
    expected = sum((a.count(l) / n) * (b.count(l) / n) for l in labels)
    if math.isclose(expected, 1.0):
        return None
    return (observed - expected) / (1 - expected)


def ratio(numerator: int, denominator: int):
    return None if denominator == 0 else numerator / denominator


def macro_average(per_cluster):
    """Mean of per-cluster ratios given as (numerator, denominator); clusters with denominator 0
    are excluded and counted. Returns (mean_or_None, used, excluded)."""
    values = [n / d for n, d in per_cluster if d > 0]
    excluded = sum(1 for _, d in per_cluster if d == 0)
    return (sum(values) / len(values) if values else None), len(values), excluded


def cluster_bootstrap(per_cluster, n_boot: int = 2000, seed: int = 0, alpha: float = 0.05):
    """Percentile bootstrap of the pooled ratio sum(n)/sum(d), resampling whole clusters.

    per_cluster: list of (numerator, denominator). Resamples with a zero total denominator are
    dropped and counted. Returns dict(estimate, lo, hi, clusters, dropped_resamples) or estimate None.
    """
    clusters = list(per_cluster)
    total_d = sum(d for _, d in clusters)
    if not clusters or total_d == 0:
        return {"estimate": None, "lo": None, "hi": None, "clusters": len(clusters), "dropped_resamples": 0}
    rng = random.Random(seed)
    stats, dropped = [], 0
    for _ in range(n_boot):
        sample = [clusters[rng.randrange(len(clusters))] for _ in clusters]
        d = sum(x[1] for x in sample)
        if d == 0:
            dropped += 1
            continue
        stats.append(sum(x[0] for x in sample) / d)
    stats.sort()
    if not stats:
        lo = hi = None
    else:
        lo = stats[int((alpha / 2) * (len(stats) - 1))]
        hi = stats[int((1 - alpha / 2) * (len(stats) - 1))]
    return {"estimate": sum(n for n, _ in clusters) / total_d, "lo": lo, "hi": hi,
            "clusters": len(clusters), "dropped_resamples": dropped}
