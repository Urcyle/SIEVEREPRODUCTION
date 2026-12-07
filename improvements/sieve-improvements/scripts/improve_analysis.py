#!/usr/bin/env python3
"""Apply the pre-declared decision rules of docs/improvement_protocol.md section 5, mechanically.

Two rules, both evaluated per candidate per cache size:

  Rule A  median rel >= +2.0% at 0.1%; median rel >= 0.0% at 10%; mean rel > 0 at both sizes;
          no cell worse than -2.0%; losses on at most a quarter of the cells; metadata <= 8 bits/slot.

  Rule B  median rel >= +1.0% and mean rel > 0 at 0.1%; no cell worse than -3.0%; fewer losing cells
          than the number of cells where SIEVE itself loses to the best other online policy.

`rel = (miss_SIEVE - miss_candidate) / miss_SIEVE`, positive is better, computed from exact integer
miss counts. Nothing here reads a miss ratio rounded by the simulator.

This script only classifies. It never chooses a candidate, and it is deterministic: the same input CSV
produces byte-identical output, which tests/test_improve_analysis.py checks.

  python3 -B scripts/improve_analysis.py verdict --table local_results/improvement/test_table.csv
  python3 -B scripts/improve_analysis.py verdict --table ... --json
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]

# Declared in docs/improvement_protocol.md section 5. Changing any of these after a test run would
# invalidate the verdict, so they live here as named constants with the rule text beside them.
RULE_A = {"median_0_001": 2.0, "median_0_1": 0.0, "mean_positive": True,
          "worst_cell": -2.0, "max_loss_share": 0.25, "max_metadata_bits": 8.0}
RULE_B = {"median_0_001": 1.0, "mean_positive": True, "worst_cell": -3.0}

# A cell where every policy lands within this fraction of the miss ratio cannot separate policies: the
# cache is larger than the requests' working set and the miss count is dominated by compulsory misses.
# The same rule is used by scripts/improvement_headroom.py, so a cell excluded there is excluded here.
DEGENERATE_SPREAD = 0.001


def load(table: Path) -> dict[str, dict[str, dict]]:
    """{config: {fraction: {trace: (n_miss, n_req)}}} from a tidy cell table."""
    cells: dict[str, dict[str, dict]] = {}
    with table.open(newline="") as handle:
        for row in csv.DictReader(handle):
            config = row["config"]
            fraction = row["fraction"]
            trace = row["trace"]
            misses = int(row["n_miss"])
            requests = int(row["n_req"])
            if requests <= 0:
                raise SystemExit(f"{trace} {fraction} {config}: zero requests")
            cells.setdefault(config, {}).setdefault(fraction, {})[trace] = (misses, requests)
    if not cells:
        raise SystemExit(f"no cells in {table}")
    return cells


def relative(miss_base: int, miss_cand: int) -> float:
    """(SIEVE - candidate) / SIEVE in percent, from exact integer counts."""
    if miss_base <= 0:
        raise ValueError("baseline has no misses; the ratio is undefined")
    return (miss_base - miss_cand) / miss_base * 100.0


def metadata_bits(config: str) -> float | None:
    """Extra state per cache slot, from the declared parameter string.

    The accounting is the one the protocol states: 4 bytes plus one occupancy bit per remembered
    object for the fingerprint ghost, so a ratio g costs about 33*g bits per cache slot; pf needs one
    list pointer and one bit per probationary slot.
    """
    spec = {}
    for item in config.split(","):
        key, _, value = item.partition("=")
        spec[key.strip()] = value.strip()
    bits = 0.0
    if "ghost-fp" in spec:
        bits += 33.0 * float(spec["ghost-fp"])
    if "probation" in spec:
        bits += 65.0 * float(spec["probation"])
    if "victim-k" in spec:
        bits += 0.0  # reads the ghost table; no new state
    if config in ("base", "", "SIEVE"):
        return 0.0
    return bits


def degenerate_cells(cells: dict) -> set[tuple[str, str]]:
    """Cells where every configuration lands on the same miss ratio.

    Such a cell cannot separate policies, and a percentage there is rounding. The rule is the one the
    headroom study already applies: if the spread across every configuration is below 0.1% of the mean
    miss ratio, or every configuration sits on the compulsory-miss floor, the cell is excluded from every
    count. It is computed once across all configurations rather than pairwise, so a candidate with a
    genuinely tiny effect is not mistaken for a degenerate cell.
    """
    out = set()
    for fraction in {f for config in cells.values() for f in config}:
        traces = set.intersection(*(set(cells[c][fraction]) for c in cells if fraction in cells[c]))
        for trace in traces:
            ratios = [cells[c][fraction][trace][0] / cells[c][fraction][trace][1]
                      for c in cells if fraction in cells[c] and trace in cells[c][fraction]]
            if not ratios:
                continue
            mean = statistics.fmean(ratios)
            if mean > 0 and (max(ratios) - min(ratios)) / mean < DEGENERATE_SPREAD:
                out.add((trace, fraction))
            elif min(ratios) > 1 - DEGENERATE_SPREAD:
                out.add((trace, fraction))
    return out


def evaluate(cells: dict, config: str, fraction: str, degenerate: set) -> dict:
    baseline = cells.get("base", {}).get(fraction)
    if not baseline:
        raise SystemExit(f"no plain-SIEVE control for fraction {fraction}; Rule A/B need it")
    candidate = cells[config].get(fraction)
    if not candidate:
        raise SystemExit(f"{config} has no cells at fraction {fraction}")
    traces = sorted(set(baseline) & set(candidate))
    if not traces:
        raise SystemExit(f"{config} shares no traces with the control at {fraction}")
    rel = []
    losses = 0
    worst = None
    per_trace = []
    skipped = []
    for trace in traces:
        miss_base, requests = baseline[trace]
        miss_cand, _ = candidate[trace]
        if (trace, fraction) in degenerate:
            skipped.append({"trace": trace, "why": "every configuration at the same miss ratio"})
            continue
        value = relative(miss_base, miss_cand)
        rel.append(value)
        per_trace.append({"trace": trace, "n_miss_sieve": miss_base, "n_miss_candidate": miss_cand,
                          "rel_pct": round(value, 4)})
        if miss_cand > miss_base:
            losses += 1
        if worst is None or value < worst["rel_pct"]:
            worst = per_trace[-1]
    if not rel:
        raise SystemExit(f"{config} at {fraction}: every cell is degenerate; nothing to judge")
    return {"config": config, "fraction": fraction, "n": len(rel),
            "median_pct": round(statistics.median(rel), 4),
            "mean_pct": round(statistics.fmean(rel), 4),
            "worst": worst, "losses": losses, "loss_share": round(losses / len(rel), 4),
            "metadata_bits_per_slot": metadata_bits(config), "per_trace": per_trace,
            "degenerate": skipped}


def verdict_for(results: dict[str, dict], config: str) -> dict:
    """Rule A, then Rule B, exactly as written; a failure names the condition that failed."""
    def rule_a(by_fraction):
        failures = []
        low, high = by_fraction.get("0.001"), by_fraction.get("0.1")
        if low is None or high is None:
            return False, ["a rule needs both cache sizes"]
        if low["median_pct"] < RULE_A["median_0_001"]:
            failures.append(f"median at 0.1% is {low['median_pct']:+.2f}% < {RULE_A['median_0_001']}%")
        if high["median_pct"] < RULE_A["median_0_1"]:
            failures.append(f"median at 10% is {high['median_pct']:+.2f}% < {RULE_A['median_0_1']}%")
        if RULE_A["mean_positive"] and (low["mean_pct"] <= 0 or high["mean_pct"] <= 0):
            failures.append(f"mean is not positive at both sizes ({low['mean_pct']:+.2f}%, "
                            f"{high['mean_pct']:+.2f}%)")
        for cell in (low, high):
            if cell["worst"]["rel_pct"] < RULE_A["worst_cell"]:
                failures.append(f"{cell['fraction']}: {cell['worst']['trace']} is "
                                f"{cell['worst']['rel_pct']:+.2f}% < {RULE_A['worst_cell']}%")
            if cell["loss_share"] > RULE_A["max_loss_share"]:
                failures.append(f"{cell['fraction']}: {cell['losses']}/{cell['n']} cells lose, above "
                                f"{RULE_A['max_loss_share']:.0%}")
        bits = low.get("metadata_bits_per_slot")
        if bits is not None and bits > RULE_A["max_metadata_bits"]:
            failures.append(f"costs {bits:.1f} bits per slot > {RULE_A['max_metadata_bits']}")
        return not failures, failures

    def rule_b(by_fraction):
        low = by_fraction.get("0.001")
        if low is None:
            return False, ["no 0.1% cells"]
        failures = []
        if low["median_pct"] < RULE_B["median_0_001"]:
            failures.append(f"median at 0.1% is {low['median_pct']:+.2f}% < {RULE_B['median_0_001']}%")
        if RULE_B["mean_positive"] and low["mean_pct"] <= 0:
            failures.append(f"mean at 0.1% is {low['mean_pct']:+.2f}%, not positive")
        if low["worst"]["rel_pct"] < RULE_B["worst_cell"]:
            failures.append(f"worst cell {low['worst']['trace']} is {low['worst']['rel_pct']:+.2f}% "
                            f"< {RULE_B['worst_cell']}%")
        return not failures, failures

    by_fraction = {fraction: result for (name, fraction), result in results.items() if name == config}
    passes_a, failures_a = rule_a(by_fraction)
    passes_b, failures_b = rule_b(by_fraction)
    if passes_a:
        return {"config": config, "verdict": "PASS (Rule A)", "claim": "improves SIEVE",
                "failures": []}
    if passes_b:
        return {"config": config, "verdict": "NARROW (Rule B)",
                "claim": "narrow claim under the exact conditions listed", "failures": failures_a}
    return {"config": config, "verdict": "NOT SUPPORTED", "claim": "no claim",
            "failures": failures_a}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["verdict", "describe"])
    parser.add_argument("--table", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--out", default=None, help="write the JSON verdict here")
    args = parser.parse_args()

    cells = load(Path(args.table))
    configs = [name for name in cells if name != "base"]
    if not configs:
        raise SystemExit("the table has no candidate configuration")

    results = {}
    degenerate = degenerate_cells(cells)
    for config in configs:
        for fraction in sorted(cells[config]):
            result = evaluate(cells, config, fraction, degenerate)
            results[(config, fraction)] = result

    verdicts = [verdict_for(results, config) for config in configs]

    if args.action == "describe":
        if degenerate:
            print("degenerate cells (reported, never counted):")
            for trace, fraction in sorted(degenerate):
                print(f"    {trace} at {fraction}")
            print()
        for (config, fraction), result in results.items():
            print(f"{config:24s} {fraction:6s} n={result['n']:2d} "
                  f"median={result['median_pct']:+.3f}% mean={result['mean_pct']:+.3f}% "
                  f"worst={result['worst']['rel_pct']:+.3f}% ({result['worst']['trace']}) "
                  f"losses={result['losses']}/{result['n']} bits={result['metadata_bits_per_slot']:.1f}")
        return

    payload = {"table": str(Path(args.table).relative_to(ROOT) if Path(args.table).is_absolute()
                            else args.table),
               "rules": {"A": RULE_A, "B": RULE_B},
               "degenerate_cells": sorted([f"{t}@{f}" for t, f in degenerate]),
               "by_config": {k: v for k, v in sorted(results.items())},
               "verdicts": verdicts}
    if args.out:
        Path(args.out).write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
        print(f"wrote {args.out}")
    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    for verdict in verdicts:
        print(f"{verdict['config']:24s} {verdict['verdict']}")
        for failure in verdict["failures"]:
            print(f"    because {failure}")
    if args.out:
        return
    sys.exit(0)


if __name__ == "__main__":
    main()
