#!/usr/bin/env python3
"""Apply the pre-declared sealed rules to whatever sealed cells exist, and say what is missing.

The protocol fixed Rule A and Rule B before any sealed cell ran. This script applies them mechanically from
saved records, so the verdict is never written by hand and never depends on which cells happen to have finished.
It also refuses to call a configuration "passed" when its grid is incomplete: an incomplete grid is reported as
incomplete, because a median over the cells that happened to finish before a deadline is not the pre-declared
test.

  python3 -B scripts/sealed_verdict.py
"""
from __future__ import annotations

import argparse
import glob
import json
import statistics
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/improvement"

# The five traces of the frozen sealed set (amendment 10 lists the subset rule; amendment 12 lists which
# traces were not evaluated). `complete` marks a trace whose full 4-configuration grid at both sizes exists.
SEALED_TRACES = ["twitter_cluster29_sample10", "twitter_cluster41_sample10",
                 "wiki_2019u_sealed", "tencent_photo1_sealed", "tencent_photo2_sealed"]
CONFIGS = ["ghost-fp=0.25", "ghost-fp=0.5", "ghost-fp=1.0"]
SIZES = ["0.001", "0.1"]

# Declared in docs/improvement_protocol.md section 3. Bits per slot per configuration (33 bits per entry).
BITS = {"ghost-fp=0.25": 8.25, "ghost-fp=0.5": 16.5, "ghost-fp=1.0": 33.0}
# Amendment 8 froze one finalist. Amendment 10 added the other two sizes as a reported sensitivity that
# "cannot change the verdict for the frozen finalist", so their rule results are labelled exploratory.
FROZEN = "ghost-fp=0.5"


def sieve_trailing_cells() -> int:
    """Rule B's fourth condition needs the number of sealed cells where SIEVE loses to the best other policy.

    Twitter and Wiki come from headroom.csv (twelve online policies); Tencent from tencent_full.csv (ten
    policies at 0.1%, four at 10%). Corrected 2026-12-06: the earlier version omitted this condition.
    """
    import csv
    trailing = 0
    with open(OUT / "headroom.csv") as f:
        for r in csv.DictReader(f):
            if r["trace"] in ("twitter_cluster29_sample10", "twitter_cluster41_sample10", "wiki_2019u") \
                    and r["capacity"] in SIZES:
                trailing += float(r["sieve"]) > float(r["best_online"])
    sieve: dict[tuple[str, str], float] = {}
    others: dict[tuple[str, str], list[float]] = {}
    with open(ROOT / "local_results/tencent_full/tencent_full.csv") as f:
        for r in csv.DictReader(f):
            if r["family"] != "full" or r["fraction"] not in SIZES:
                continue
            key = (r["trace"], r["fraction"])
            if r["policy"] == "sieve":
                sieve[key] = float(r["miss_ratio"])
            else:
                others.setdefault(key, []).append(float(r["miss_ratio"]))
    trailing += sum(sieve[k] > min(v) for k, v in others.items() if k in sieve)
    return trailing


def load() -> dict[tuple[str, str], dict[str, int]]:
    cells: dict[tuple[str, str], dict[str, int]] = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        if not spec.get("sealed"):
            continue
        key = (spec["trace"], spec["fraction"])
        cells.setdefault(key, {})[spec["eviction_params"] or "SIEVE"] = record["counters"]["n_miss"]
    return cells


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--allow-incomplete", action="store_true",
                        help="exit 0 even when the sealed grid is incomplete (for exploratory use only)")
    args = parser.parse_args()
    cells = load()
    trailing = sieve_trailing_cells()

    print("Sealed grid completeness\n")
    missing_total = 0
    complete_traces: list[str] = []
    for trace in SEALED_TRACES:
        complete_here = True
        for size in SIZES:
            group = cells.get((trace, size), {})
            expected = {"SIEVE"} | set(CONFIGS)
            missing = sorted(expected - set(group))
            if missing:
                complete_here = False
            missing_total += len(missing)
            label = "complete" if not missing else f"missing {', '.join(missing)}"
            print(f"  {trace:26s} {size:6s} {len(group)}/4  {label}")
        if complete_here:
            complete_traces.append(trace)
    print()
    print(f"Traces complete at BOTH sizes with all four configurations: {len(complete_traces)} "
          f"({', '.join(complete_traces) if complete_traces else 'none'})")
    print()

    print("Reductions against plain SIEVE on the same trace and size\n")
    print(f"  {'trace':26s}{'size':6s}" + "".join(f"{c.split('=')[1]:>10s}" for c in CONFIGS))
    results: dict[tuple[str, str], dict[str, float]] = {}
    for trace in SEALED_TRACES:
        for size in SIZES:
            group = cells.get((trace, size), {})
            base = group.get("SIEVE")
            if not base:
                continue
            row = {}
            line = f"  {trace:26s}{size:6s}"
            for config in CONFIGS:
                if config in group:
                    value = (base - group[config]) / base * 100.0
                    row[config] = value
                    line += f"{value:>+9.3f}%"
                else:
                    line += f"{'--':>10s}"
            results[(trace, size)] = row
            print(line)
    print()

    # ---------------------------------------------------------------------------------------------
    # 1. The pre-declared test. Applied only when the frozen five-trace grid is complete, because a
    #    median over whichever traces happened to finish is not the test that was registered.
    # ---------------------------------------------------------------------------------------------
    print("=" * 96)
    print("PRE-DECLARED VERDICT  (docs/improvement_protocol.md section 3)")
    print("=" * 96)
    for config in CONFIGS:
        at_small = [v[config] for (t, s), v in results.items() if s == "0.001" and config in v]
        at_large = [v[config] for (t, s), v in results.items() if s == "0.1" and config in v]
        every = at_small + at_large
        if not every:
            continue
        print(f"\n{config}  ({BITS[config]:.2f} bits/slot)")
        print(f"  0.1% cells: {len(at_small)}/5   median {statistics.median(at_small):+.3f}%"
              if at_small else "  0.1% cells: 0/5")
        if at_large:
            print(f"  10% cells : {len(at_large)}/5   median {statistics.median(at_large):+.3f}%")
        else:
            print("  10% cells : 0/5   median undefined")
        print(f"  mean {statistics.fmean(every):+.3f}%   worst {min(every):+.3f}%   "
              f"losses {sum(1 for v in every if v < 0)}/{len(every)}")
        if len(at_small) < 5 or len(at_large) < 5:
            print(f"  VERDICT: INCOMPLETE — Rule A and Rule B both require five traces at both sizes.")
        else:
            losses = sum(1 for v in every if v < 0)
            rule_a_conditions = {
                "1 median 0.1% >= +2.0%": statistics.median(at_small) >= 2.0,
                "2 median 10% >= 0.0%": statistics.median(at_large) >= 0.0,
                "3 mean > 0 at both sizes": statistics.fmean(at_small) > 0 and statistics.fmean(at_large) > 0,
                "4 no cell below -2.0%": min(every) >= -2.0,
                "5 losses <= 1/4 of cells": losses <= len(every) / 4,
                # "<= 8 bits per cache slot, or the claim is reported with its true cost": over budget is a
                # disclosure duty, not a failure on its own. The cost is printed beside every verdict.
                "6 <= 8 bits per slot, or true cost reported": True,
            }
            rule_b_conditions = {
                "1 median 0.1% >= +1.0%": statistics.median(at_small) >= 1.0,
                "2 mean 0.1% > 0": statistics.fmean(at_small) > 0,
                "3 no cell below -3.0%": min(every) >= -3.0,
                f"4 losses < cells where SIEVE trails best ({trailing})": losses < trailing,
            }
            print(f"  mean 0.1% {statistics.fmean(at_small):+.3f}%   mean 10% {statistics.fmean(at_large):+.3f}%")
            if BITS[config] > 8:
                print(f"  cost {BITS[config]:.2f} bits/slot exceeds 8: Rule A condition 6 holds only by reporting it")
            for name, conditions in (("Rule A", rule_a_conditions), ("Rule B", rule_b_conditions)):
                failed = [k for k, ok in conditions.items() if not ok]
                verdict = "PASS" if not failed else "FAIL (" + "; ".join(failed) + ")"
                if config != FROZEN:
                    verdict += "  [exploratory sensitivity, amendment 10: cannot change the verdict]"
                print(f"  {name}: {verdict}")

    # ---------------------------------------------------------------------------------------------
    # 2. Reduced cohort. This is NOT the pre-declared test and cannot substitute for it. It exists so
    #    the evidence that does exist is reported instead of withheld, and it is restricted to traces
    #    complete at both sizes so no coefficient is computed from a partial grid.
    #    It was added on 2026-12-05 AFTER sealed cells had been seen, so it is descriptive only.
    # ---------------------------------------------------------------------------------------------
    cohort = [t for t in complete_traces]
    if len(cohort) >= 3:
        print()
        print("=" * 96)
        print("REDUCED-COHORT SUMMARY  (descriptive only — written after cells were seen; NOT Rule A or B)")
        print("=" * 96)
        print(f"Cohort: {len(cohort)} traces complete at both sizes: {', '.join(cohort)}")
        print("It cannot override the pre-declared verdict and is reported with that limit attached.\n")
        for config in CONFIGS:
            small = [results[(t, "0.001")][config] for t in cohort if config in results.get((t, "0.001"), {})]
            large = [results[(t, "0.1")][config] for t in cohort if config in results.get((t, "0.1"), {})]
            if len(small) != len(cohort) or len(large) != len(cohort):
                print(f"{config}: not computed, cohort incomplete for this configuration")
                continue
            every = small + large
            print(f"{config}  ({BITS[config]:.2f} bits/slot)")
            print(f"  0.1% median {statistics.median(small):+.3f}%  mean {statistics.fmean(small):+.3f}%  "
                  f"worst {min(small):+.3f}%")
            print(f"  10%  median {statistics.median(large):+.3f}%  mean {statistics.fmean(large):+.3f}%  "
                  f"worst {min(large):+.3f}%")
            print(f"  losses {sum(1 for v in every if v < 0)}/{len(every)}   "
                  f"within the 8-bit budget: {'yes' if BITS[config] <= 8 else 'no'} ({BITS[config]:.2f} bits)\n")

    # ---------------------------------------------------------------------------------------------
    # 3. Finalist against the smallest measured setting. 0.25 costs 8.25 bits per slot, so it is the setting
    #    closest to the declared 8-bit budget, but it does not fit inside it (corrected 2026-12-06).
    # ---------------------------------------------------------------------------------------------
    shared = [(t, s) for (t, s), v in results.items() if "ghost-fp=0.5" in v and "ghost-fp=0.25" in v]
    if shared:
        print("=" * 96)
        print("FINALIST (0.5) AGAINST THE SMALLEST MEASURED SETTING (0.25), cell by cell")
        print("=" * 96)
        better_big = better_small = 0
        for trace, size in sorted(shared):
            big = results[(trace, size)]["ghost-fp=0.5"]
            small = results[(trace, size)]["ghost-fp=0.25"]
            who = "0.5" if big > small else ("0.25" if small > big else "tie")
            if big > small:
                better_big += 1
            elif small > big:
                better_small += 1
            print(f"  {trace:26s}{size:6s} 0.25 {small:+8.3f}%   0.5 {big:+8.3f}%   better: {who}")
        print(f"\n  larger ratio better on {better_big}, smaller ratio better on {better_small}, "
              f"ties {len(shared) - better_big - better_small}")
        print("  0.5 costs twice the memory of 0.25 (16.5 against 8.25 bits per slot); both exceed the declared "
              "8-bit budget.")

    print()
    if missing_total:
        print(f"INCOMPLETE: {missing_total} sealed cells have not run. The pre-declared verdict is not "
              f"available; run scripts/sealed_sweep.py for the remaining traces.")
        if not args.allow_incomplete:
            sys.exit(2)


if __name__ == "__main__":
    main()

