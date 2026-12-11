"""Plan, analysis and plots for the concurrent throughput adaptation (docs/throughput_protocol.md)."""

from __future__ import annotations

import csv
import json
import random
from pathlib import Path
from statistics import median

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .plot_export import save_figure_exports

POLICIES = ("lru_strict", "lru_trylock", "sieve")
# label -> (harness policy, shards); round 2 (docs/throughput_protocol.md amendment 1)
POLICY_SPECS = {"lru_strict": ("lru_strict", 1), "lru_trylock": ("lru_trylock", 1), "sieve": ("sieve", 1),
                "lru_sharded16": ("lru_strict", 16), "sieve_sharded16": ("sieve", 16)}
POLICIES_R2 = tuple(POLICY_SPECS)
# round 3 (improvement protocol amendment 15, D1; throughput_protocol.md amendment 2): SIEVE, SIEVE with the
# 0.25-C fingerprint ghost, and S3-FIFO, each behind one queue lock.
POLICY_SPECS.update({"sieve_ghost": ("sieve_ghost", 1), "s3fifo": ("s3fifo", 1)})
POLICIES_R3 = ("sieve", "sieve_ghost", "s3fifo")
RATIO_PAIRS_R3 = (("sieve_ghost", "sieve"), ("sieve_ghost", "s3fifo"), ("s3fifo", "sieve"))
# Single-thread cost workloads: (capacity, objects, alpha). Both draw uniformly from the same 1M keys, so the key
# generator is identical; only the cache size differs. "hit" holds every key (misses are first touches only), "miss"
# holds 1,000 (nearly every request misses). Per-hit and per-miss times come from solving
# seconds = hits * t_hit + misses * t_miss over the pair, pass by pass. The two caches differ in size, so memory
# locality of the cache itself is not separated from the hit/miss path; this is stated with the result.
COST_WORKLOADS = {"hit": (1_000_000, 1_000_000, 0.0), "miss": (1_000, 1_000_000, 0.0)}
RATIO_PAIRS = (("sieve", "lru_strict"), ("sieve", "lru_trylock"))
RATIO_PAIRS_R2 = (("sieve_sharded16", "lru_sharded16"), ("sieve_sharded16", "sieve"),
                  ("sieve_sharded16", "lru_strict"), ("sieve", "lru_strict"))
THREADS = (1, 2, 4, 8)
CAPACITIES = {"small": 10_000, "large": 100_000}  # objects per thread; 1% and 10% of 1M
PIN_ORDER = (0, 2, 4, 6, 1, 3, 5, 7)  # physical cores first, then SMT siblings
QUIET_BUSY_LIMIT = 0.25
COLORS = {"lru_strict": "#CC79A7", "lru_trylock": "#E69F00", "sieve": "#0072B2",
          "lru_sharded16": "#8E3B6B", "sieve_sharded16": "#003A63", "sieve_ghost": "#009E73", "s3fifo": "#D55E00"}
PAIR_COLORS = ("#0072B2", "#D55E00", "#009E73", "#CC79A7")  # one colour per comparison
PAIR_MARKERS = ("o", "s", "^", "D")
MARKERS = {"lru_strict": "s", "lru_trylock": "^", "sieve": "o", "lru_sharded16": "D", "sieve_sharded16": "v",
           "sieve_ghost": "P", "s3fifo": "X"}


def make_plan(passes: int, seed: int = 20261019, policies=POLICIES) -> list[dict]:
    """Passes x blocks; within a block the policy order is shuffled with a fixed seed."""
    rng = random.Random(seed)
    plan = []
    for rep in range(1, passes + 1):
        for threads in THREADS:
            for cap_name in CAPACITIES:
                order = list(policies)
                rng.shuffle(order)
                for position, policy in enumerate(order):
                    plan.append({"rep": rep, "threads": threads, "capacity": cap_name,
                                 "policy": policy, "position": position})
    return plan


def plan_key(item: dict) -> tuple:
    return (item["rep"], item["threads"], item["capacity"], item["policy"])


def stats_by_cell(runs: list[dict]) -> dict[tuple, dict]:
    cells: dict[tuple, list[dict]] = {}
    for run in runs:
        cells.setdefault((run["capacity"], run["threads"], run["policy"]), []).append(run)
    out = {}
    for key, items in cells.items():
        values = [r["mops"] for r in items]
        out[key] = {"n": len(values), "median_mops": median(values), "min_mops": min(values),
                    "max_mops": max(values),
                    "median_miss_ratio": median(r["timed_misses"] / r["timed_requests"] for r in items)}
    return out


def scaling_efficiency(stats: dict[tuple, dict]) -> dict[tuple, float]:
    out = {}
    for (capacity, threads, policy), cell in stats.items():
        base = stats.get((capacity, 1, policy))
        if base:
            out[(capacity, threads, policy)] = cell["median_mops"] / (threads * base["median_mops"])
    return out


def paired_ratios(runs: list[dict], numerator: str, denominator: str) -> dict[tuple, dict]:
    """Per (capacity, threads): ratio of medians and the range of per-pass ratios."""
    by_pass: dict[tuple, dict[str, float]] = {}
    for run in runs:
        by_pass.setdefault((run["capacity"], run["threads"], run["rep"]), {})[run["policy"]] = run["mops"]
    grouped: dict[tuple, list[float]] = {}
    for (capacity, threads, _), policies in by_pass.items():
        if numerator in policies and denominator in policies:
            grouped.setdefault((capacity, threads), []).append(policies[numerator] / policies[denominator])
    out = {}
    stats = stats_by_cell(runs)
    for key, ratios in grouped.items():
        num, den = stats[(key[0], key[1], numerator)], stats[(key[0], key[1], denominator)]
        out[key] = {"n_pairs": len(ratios), "ratio_of_medians": num["median_mops"] / den["median_mops"],
                    "min_pass_ratio": min(ratios), "max_pass_ratio": max(ratios)}
    return out


def quiet_runs(runs: list[dict], limit: float = QUIET_BUSY_LIMIT) -> list[dict]:
    return [r for r in runs if r["context"]["background_busy_before"] < limit]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)


def stats_rows(runs: list[dict], scope: str, policies=POLICIES) -> list[dict]:
    stats = stats_by_cell(runs)
    efficiency = scaling_efficiency(stats)
    rows = []
    for key in sorted(stats, key=lambda k: (k[0], k[1], policies.index(k[2]))):
        cell = stats[key]
        rows.append({"scope": scope, "capacity": key[0], "threads": key[1], "policy": key[2],
                     "n_runs": cell["n"], "median_mops": round(cell["median_mops"], 4),
                     "min_mops": round(cell["min_mops"], 4), "max_mops": round(cell["max_mops"], 4),
                     "median_miss_ratio": round(cell["median_miss_ratio"], 5),
                     "scaling_efficiency": round(efficiency.get(key, float("nan")), 4)})
    return rows


def ratio_rows(runs: list[dict], scope: str, pairs=RATIO_PAIRS) -> list[dict]:
    rows = []
    for numerator, denominator in pairs:
        for key, r in sorted(paired_ratios(runs, numerator, denominator).items()):
            rows.append({"scope": scope, "comparison": f"{numerator} / {denominator}", "capacity": key[0],
                         "threads": key[1], "n_pairs": r["n_pairs"],
                         "ratio_of_medians": round(r["ratio_of_medians"], 4),
                         "min_pass_ratio": round(r["min_pass_ratio"], 4),
                         "max_pass_ratio": round(r["max_pass_ratio"], 4)})
    return rows


def plot_throughput(runs: list[dict], root: Path, basename: str, title_suffix: str,
                    policies=POLICIES) -> list[Path]:
    stats = stats_by_cell(runs)
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=False)
    for ax, capacity in zip(axes, CAPACITIES):
        if not any(key[0] == capacity for key in stats):
            ax.text(0.5, 0.5, f"no {capacity}-cache runs in this subset", ha="center", va="center")
            ax.set_axis_off()
            continue
        for policy in policies:
            xs = [t for t in THREADS if (capacity, t, policy) in stats]
            med = [stats[(capacity, t, policy)]["median_mops"] for t in xs]
            lo = [stats[(capacity, t, policy)]["median_mops"] - stats[(capacity, t, policy)]["min_mops"] for t in xs]
            hi = [stats[(capacity, t, policy)]["max_mops"] - stats[(capacity, t, policy)]["median_mops"] for t in xs]
            ax.errorbar(xs, med, yerr=[lo, hi], color=COLORS[policy], marker=MARKERS[policy],
                        capsize=3, label=policy)
        ax.axvspan(4.5, 8.5, color="grey", alpha=0.12)
        ax.text(6.5, ax.get_ylim()[1] * 0.97, "SMT\n(2 threads/core)", ha="center", va="top", fontsize=8)
        ax.set_xscale("log", base=2)
        ax.set_xticks(THREADS, [str(t) for t in THREADS])
        ax.set_xlabel("threads (one per physical core up to 4)")
        ax.set_ylabel("throughput (million requests/s)")
        ax.set_title(f"{capacity} cache ({CAPACITIES[capacity]:,} objects/thread)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle(f"Laptop adaptation, own harness, median and min-max of repetitions {title_suffix}", fontsize=10)
    fig.tight_layout()
    paths = save_figure_exports(fig, root, basename)
    plt.close(fig)
    return paths


def plot_ratio(runs: list[dict], root: Path, basename: str, title_suffix: str,
               pairs=RATIO_PAIRS) -> list[Path]:
    fig, axes = plt.subplots(1, 2, figsize=(10, 4))
    for ax, capacity in zip(axes, CAPACITIES):
        if not any(key[0] == capacity for key in stats_by_cell(runs)):
            ax.text(0.5, 0.5, f"no {capacity}-cache runs in this subset", ha="center", va="center")
            ax.set_axis_off()
            continue
        for index, (numerator, denominator) in enumerate(pairs):
            ratios = paired_ratios(runs, numerator, denominator)
            xs = [t for t in THREADS if (capacity, t) in ratios]
            med = [ratios[(capacity, t)]["ratio_of_medians"] for t in xs]
            # The bar is the range of per-pass paired ratios. With unpaired runs the ratio of
            # medians can fall outside it, so the bar is clipped at the point rather than negative.
            lo = [max(0.0, m - ratios[(capacity, t)]["min_pass_ratio"]) for m, t in zip(med, xs)]
            hi = [max(0.0, ratios[(capacity, t)]["max_pass_ratio"] - m) for m, t in zip(med, xs)]
            ax.errorbar(xs, med, yerr=[lo, hi], color=PAIR_COLORS[index % len(PAIR_COLORS)],
                        marker=PAIR_MARKERS[index % len(PAIR_MARKERS)], capsize=3,
                        label=f"{numerator} / {denominator}")
        ax.axhline(1.0, color="black", linewidth=0.8)
        ax.set_xscale("log", base=2)
        ax.set_xticks(THREADS, [str(t) for t in THREADS])
        ax.set_xlabel("threads")
        ax.set_ylabel("throughput ratio (above 1: numerator faster)")
        ax.set_title(f"{capacity} cache")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=7)
    fig.suptitle(f"Per-pass paired throughput ratios {title_suffix}", fontsize=10)
    fig.tight_layout()
    paths = save_figure_exports(fig, root, basename)
    plt.close(fig)
    return paths


def load_runs(path: Path) -> list[dict]:
    runs = []
    if Path(path).exists():
        for line in Path(path).read_text().splitlines():
            if line.strip():
                runs.append(json.loads(line))
    return runs
