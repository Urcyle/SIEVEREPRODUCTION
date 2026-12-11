"""Aggregation rules for the three-seed original-scale Figure 8b extension."""

from __future__ import annotations

import math


SEEDS = (42, 43, 44)
POLICIES = ("LRU", "LFU", "ARC", "SIEVE")


def aggregate_seed_means(rows: list[dict]) -> list[dict]:
    """Aggregate each run's snapshot mean across three independent trace seeds."""
    groups: dict[tuple[str, float], dict[int, float]] = {}
    for row in rows:
        seed, policy, fraction, mean = (row.get("seed"), row.get("policy"),
                                        row.get("capacity_fraction"),
                                        row.get("mean_popular_ratio"))
        if (type(seed) is not int or seed not in SEEDS or policy not in POLICIES or
                type(fraction) not in (float, int) or not 0 < fraction <= 1 or
                type(mean) not in (float, int) or not math.isfinite(mean) or not 0 <= mean <= 1):
            raise ValueError("invalid seed retention row")
        key = (policy, float(fraction))
        if seed in groups.setdefault(key, {}):
            raise ValueError("duplicate seed/policy/capacity retention row")
        groups[key][seed] = float(mean)
    if not groups or any(set(values) != set(SEEDS) for values in groups.values()):
        raise ValueError("every policy/capacity cell needs all three seeds exactly once")
    grid = {(policy, fraction) for policy, fraction in groups}
    fractions = {fraction for _, fraction in grid}
    expected = {(policy, fraction) for policy in POLICIES for fraction in fractions}
    if grid != expected:
        raise ValueError("seed aggregation has an incomplete policy/capacity grid")
    output = []
    for policy in POLICIES:
        for fraction in sorted(fractions):
            values = [groups[(policy, fraction)][seed] for seed in SEEDS]
            output.append({"policy": policy, "capacity_fraction": fraction,
                           "seed_count": len(values), "mean_popular_ratio": sum(values) / len(values),
                           "seed_min": min(values), "seed_max": max(values)})
    return output
