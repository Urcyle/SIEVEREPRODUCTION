#!/usr/bin/env python3
"""Rule C verdict for sealed set 3 (docs/improvement_protocol.md, amendment 15).

Committed with amendment 15, before any sealed-set-3 trace was downloaded. The amendment text is authoritative.

  python3 -B scripts/sealed3_verdict.py            # verdict from local_results/closing/runs/s3_*.json
  python3 -B scripts/sealed3_verdict.py --selftest # hand-computed examples

Records are those written by scripts/closing_runs.py. A verdict cell is a job with study "sealed3"; the baseline has
params null and policy "sieve", the candidate params "ghost-fp=0.25". Each job carries extra.family. Comparison runs
(study "sealed3cmp") are summarised descriptively and never enter the verdict.
"""
from __future__ import annotations

import argparse
import glob
import json
import statistics
import sys
from math import comb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "local_results/closing/runs"
CANDIDATE = "ghost-fp=0.25"
FRACTIONS = ("0.001", "0.1")
EXPECTED_CELLS = 48


def lower_k(n: int, alpha: float = 0.05) -> int:
    """Largest k with P(Binomial(n, 0.5) <= k-1) <= alpha; the k-th smallest value is the one-sided lower bound."""
    def cdf(j: int) -> float:
        return sum(comb(n, i) for i in range(j + 1)) / 2 ** n
    ks = [k for k in range(1, n + 1) if cdf(k - 1) <= alpha]
    if not ks:
        raise ValueError(f"no distribution-free bound at n={n}")
    return max(ks)


def rule_c(cells: list[dict]) -> dict:
    """cells: dicts with trace, family, fraction (str), rel (percent). Returns conditions and verdict."""
    n = len(cells)
    rels = [c["rel"] for c in cells]
    gains = sum(r > 0 for r in rels)
    out = {"cells": n, "gains": gains, "losses": sum(r < 0 for r in rels), "worst": min(rels)}
    out["c1"] = gains >= 0.8 * n
    out["c2"] = min(rels) >= -3.0
    c3 = True
    out["by_size"] = {}
    for f in FRACTIONS:
        v = sorted(c["rel"] for c in cells if c["fraction"] == f)
        k = lower_k(len(v))
        med = statistics.median(v)
        bound = v[k - 1]
        out["by_size"][f] = {"n": len(v), "median": med, "k": k, "lower_bound": bound}
        c3 = c3 and med > 0 and bound > 0
    out["c3"] = c3
    fam = {}
    for c in cells:
        fam.setdefault((c["family"], c["fraction"]), []).append(c["rel"])
    out["families"] = {f"{k[0]} {k[1]}": statistics.median(v) for k, v in sorted(fam.items())}
    out["c4"] = all(m >= -1.0 for m in out["families"].values())
    out["pass"] = out["c1"] and out["c2"] and out["c3"] and out["c4"]
    return out


def load(study: str) -> dict:
    recs = {}
    for p in glob.glob(str(RUNS / "s3*.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        if j.get("study") != study or d.get("status") != "complete":
            continue
        key = (j["trace"], str(j["fraction"]))
        name = j["params"] if j.get("params") else j["policy"]
        recs.setdefault(key, {"family": j["extra"]["family"]})[name] = d["counters"]["n_miss"]
    return recs


def verdict() -> int:
    recs = load("sealed3")
    cells, missing = [], []
    for (trace, frac), r in sorted(recs.items()):
        if "sieve" not in r or CANDIDATE not in r:
            missing.append((trace, frac))
            continue
        cells.append({"trace": trace, "family": r["family"], "fraction": frac,
                      "rel": 100.0 * (r["sieve"] - r[CANDIDATE]) / r["sieve"]})
    print(f"cells with both runs: {len(cells)} of {EXPECTED_CELLS}; incomplete: {missing}")
    if len(cells) != EXPECTED_CELLS:
        print("VERDICT NOT COMPUTED: the amendment requires all 48 cells")
        return 2
    v = rule_c(cells)
    for c in cells:
        print(f"  {c['family']:12s} {c['trace']:28s} {c['fraction']:6s} {c['rel']:+8.3f}%")
    print(json.dumps({k: v[k] for k in v if k != "pass"}, indent=1))
    print("RULE C:", "PASS" if v["pass"] else "FAIL",
          "(failed: " + ", ".join(c for c in ("c1", "c2", "c3", "c4") if not v[c]) + ")" if not v["pass"] else "")
    cmp_ = load("sealed3cmp")
    if cmp_:
        print("\nComparison policies (descriptive, not part of the verdict): rel against SIEVE")
        pols = sorted({p for r in cmp_.values() for p in r if p != "family"})
        for pol in pols:
            for f in FRACTIONS:
                v2 = [100.0 * (recs[k]["sieve"] - r[pol]) / recs[k]["sieve"]
                      for k, r in cmp_.items() if k[1] == f and pol in r and k in recs and "sieve" in recs[k]]
                if v2:
                    print(f"  {pol:10s} {f:6s} n={len(v2):2d} below SIEVE={sum(x < 0 for x in v2):2d} "
                          f"worst={min(v2):+8.3f}% median={statistics.median(v2):+7.3f}%")
    return 0


def selftest() -> int:
    assert lower_k(24) == 8, lower_k(24)
    fams = ["A"] * 6 + ["B"] * 6 + ["C"] * 6 + ["D"] * 2 + ["E"] * 4

    def mk(vals01, vals10):
        return ([{"trace": f"t{i}", "family": fams[i], "fraction": "0.001", "rel": x} for i, x in enumerate(vals01)] +
                [{"trace": f"t{i}", "family": fams[i], "fraction": "0.1", "rel": x} for i, x in enumerate(vals10)])

    # 1. all gains of 1%: passes everything.
    v = rule_c(mk([1.0] * 24, [1.0] * 24))
    assert v["pass"] and v["gains"] == 48
    # 2. ten losses of -0.5% (38/48 = 79.2% < 80%): fails c1 only. Losses placed one per family where possible.
    a = [1.0] * 24
    b = [1.0] * 24
    for i in (0, 6, 12, 18, 20):
        a[i] = -0.5
        b[i] = -0.5
    v = rule_c(mk(a, b))
    assert v["gains"] == 38 and not v["c1"] and v["c2"] and v["c3"] and v["c4"], v
    # 3. one cell at -3.01%: fails c2 only.
    a = [1.0] * 24
    a[3] = -3.01
    v = rule_c(mk(a, [1.0] * 24))
    assert not v["c2"] and v["c1"] and v["c3"] and v["c4"]
    # 4. exactly -3.0% is allowed by c2.
    a[3] = -3.0
    assert rule_c(mk(a, [1.0] * 24))["c2"]
    # 5. zeros are not gains; 8th smallest at 0.1% equal to 0 fails c3 (bound must be positive).
    a = [0.0] * 8 + [2.0] * 16
    v = rule_c(mk(a, [1.0] * 24))
    assert v["by_size"]["0.001"]["lower_bound"] == 0.0 and not v["c3"]
    # 6. seven non-positive values, 8th positive: c3 holds.
    a = [-0.2] * 7 + [0.1] + [2.0] * 16
    v = rule_c(mk(a, [1.0] * 24))
    assert v["by_size"]["0.001"]["lower_bound"] == 0.1 and v["c3"], v["by_size"]
    # 7. family D (two traces) median -1.5% at 10%: fails c4 only (c1: 46/48 gains).
    b = [1.0] * 24
    b[18] = b[19] = -1.5
    v = rule_c(mk([1.0] * 24, b))
    assert not v["c4"] and v["c1"] and v["c2"] and v["c3"], v
    print("selftest: 7 cases pass")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    sys.exit(selftest() if a.selftest else verdict())
