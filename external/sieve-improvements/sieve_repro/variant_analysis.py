"""Selection, summary and decision rules for the SIEVE variant study (section 5-6 of the protocol)."""

from __future__ import annotations

from math import comb
from statistics import mean, median

from .core import reduction
from .variants import FAMILIES


def relative_reduction(base_misses: int, variant_misses: int) -> float:
    """(m_SIEVE - m_variant) / m_SIEVE; positive means the variant has fewer misses."""
    if base_misses <= 0:
        raise ValueError("baseline has no misses; relative change is undefined")
    return (base_misses - variant_misses) / base_misses


def dev_scores(rows: list[dict]) -> dict[str, float]:
    """Mean relative reduction per configuration over (workload, seed, capacity) cells.

    ``rows`` carry ``config``, ``cell`` (any hashable id) , ``misses`` and ``base_misses``.
    Every configuration must cover exactly the same cells; anything else is an error.
    """
    cells: dict[str, dict] = {}
    for row in rows:
        if row["config"] == "base":
            continue
        slot = cells.setdefault(row["config"], {})
        if row["cell"] in slot:
            raise ValueError(f"duplicate development cell {row['cell']} for {row['config']}")
        slot[row["cell"]] = relative_reduction(row["base_misses"], row["misses"])
    reference = None
    for config, slot in cells.items():
        if reference is None:
            reference = set(slot)
        elif set(slot) != reference:
            raise ValueError(f"{config} does not cover the same development cells")
    return {config: mean(slot.values()) for config, slot in cells.items()}


def select_primary(scores: dict[str, float]) -> dict[str, str | None]:
    """Highest score per family, ties to the smaller (earlier) parameter; None if not above zero."""
    primary: dict[str, str | None] = {}
    for family, members in FAMILIES.items():
        best, best_score = None, 0.0
        for name, _ in members:
            if name in scores and scores[name] > best_score:
                best, best_score = name, scores[name]
        primary[family] = best
    return primary


def sign_test_p(wins: int, losses: int) -> float:
    """Two-sided exact binomial sign test, ties excluded. Descriptive only."""
    n = wins + losses
    if n == 0:
        return 1.0
    k = min(wins, losses)
    tail = sum(comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def summarize(rel_by_trace: dict[str, float], miss_pairs: dict[str, tuple[int, int]]) -> dict:
    """Per-capacity summary: mean/median rel, win/tie/loss by exact integer miss counts."""
    if set(rel_by_trace) != set(miss_pairs):
        raise ValueError("relative values and miss pairs cover different traces")
    wins = sum(1 for b, v in miss_pairs.values() if v < b)
    losses = sum(1 for b, v in miss_pairs.values() if v > b)
    ties = len(miss_pairs) - wins - losses
    values = list(rel_by_trace.values())
    return {"n": len(values), "mean_rel": mean(values), "median_rel": median(values),
            "wins": wins, "ties": ties, "losses": losses, "sign_test_p": sign_test_p(wins, losses),
            "worst_rel": min(values), "best_rel": max(values)}


def decision(real_summaries: dict[str, dict], synthetic_seed_means: list[float]) -> dict:
    """Section 6 decision rule. ``real_summaries`` maps capacity label to :func:`summarize`."""
    checks = {}
    for label, s in sorted(real_summaries.items()):
        checks[f"{label}: mean_rel > 0"] = s["mean_rel"] > 0
        checks[f"{label}: median_rel >= 0"] = s["median_rel"] >= 0
        checks[f"{label}: losses <= n/4"] = s["losses"] * 4 <= s["n"]
    if len(synthetic_seed_means) < 3:
        raise ValueError("decision rule needs the three held-out synthetic seeds")
    positive = [m > 0 for m in synthetic_seed_means]
    negative = [m < 0 for m in synthetic_seed_means]
    checks["synthetic seeds agree in sign"] = all(positive) or all(negative)
    checks["synthetic seeds improve"] = all(positive)
    passed = all(checks.values())
    return {"checks": checks, "robust_improvement": passed,
            "statement": ("improves on SIEVE in this test" if passed
                          else "no robust improvement over SIEVE in this test")}
