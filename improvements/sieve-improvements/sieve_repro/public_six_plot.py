"""Six-policy public-trace comparison from complete saved counters only."""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .core import capacity_for, reduction
from .plot_export import save_figure_exports
from .run import (POLICIES as COUNTER_NAMES, parse_sim_output,
                  validate_sampled_wss_spec)


POLICIES = ("fifo", "lru", "clock", "sieve", "arc", "lfu")
WORKLOADS = ("meta_reag", "twitter_cluster26", "twitter_cluster10", "meta_rprn", "meta_rnha",
             "wiki_2019t", "twitter_cluster50")
FRACTIONS = (0.001, 0.1)
COLORS = {"fifo": "#595959", "lru": "#1f77b4", "clock": "#ff7f0e",
          "sieve": "#2ca02c", "arc": "#d62728", "lfu": "#9467bd"}


NON_BASELINE_SPEC_KEYS = ("rng_seed", "eviction_params")


def select_baseline_records(records, counter_binary_sha256):
    """Keep only the first-slice configuration: no seeded or parameterized variants.

    Later studies reuse the same workload/capacity/policy key with a seeded build or
    explicit eviction parameters; those are separate experiments and must not enter the
    baseline plots. When a binary hash is declared, runs from any other build are
    excluded too, and an empty selection is an error rather than an empty plot.
    """
    kept = [item for item in records
            if not any(name in item["spec"] for name in NON_BASELINE_SPEC_KEYS)
            and (counter_binary_sha256 is None
                 or item["spec"].get("binary_sha256") == counter_binary_sha256)]
    if not kept:
        raise ValueError("no baseline records for the declared counter binary")
    return kept


def coalesce_equivalent_configurations(records):
    """Keep one source row for byte-for-byte-equivalent fractional/absolute runs."""
    selected = {}
    duplicates = []
    exact_fields = ("cache_size", "unique_objects", "n_req", "n_miss",
                    "n_req_byte", "n_miss_byte", "exit_code", "status")
    for item in records:
        spec = item["spec"]
        key = (spec["workload_label"], spec["capacity_fraction"], spec["policy"])
        previous = selected.get(key)
        if previous is None:
            selected[key] = item
            continue
        previous_spec = {name: value for name, value in previous["spec"].items()
                         if name != "capacity_objects"}
        current_spec = {name: value for name, value in spec.items()
                        if name != "capacity_objects"}
        if (previous_spec != current_spec or
                any(previous.get(field) != item.get(field) for field in exact_fields)):
            raise ValueError(f"duplicate public configuration has different identity or counters: {key}")
        previous_absolute = "capacity_objects" in previous["spec"]
        current_absolute = "capacity_objects" in spec
        if previous_absolute and not current_absolute:
            selected[key] = item
            retained, duplicate = item, previous
        else:
            retained, duplicate = previous, item
        duplicates.append({"key": list(key), "retained_run_id": retained["run_id"],
                           "duplicate_run_id": duplicate["run_id"]})
    return selected, duplicates


def regenerate_public_six(root: Path, counter_binary_sha256=None) -> list[Path]:
    root = Path(root)
    candidates = []
    for path in sorted((root / "runs").glob("*/complete.json")):
        item = json.loads(path.read_text())
        spec = item["spec"]
        if item.get("status") != "complete" or spec["workload_label"] not in WORKLOADS:
            continue
        if spec["policy"] not in POLICIES or spec.get("capacity_fraction") not in FRACTIONS:
            continue
        allow_sampled_wss_mismatch = validate_sampled_wss_spec(
            spec, item["unique_objects"], root)
        exact = parse_sim_output(Path(item["log"]).read_text(), COUNTER_NAMES[spec["policy"]],
                                 spec["capacity_fraction"], spec.get("capacity_objects"),
                                 item["unique_objects"],
                                 allow_sampled_wss_mismatch=allow_sampled_wss_mismatch)
        if any(item.get(key) != value for key, value in exact.items()):
            raise ValueError(f"raw log/counter mismatch for {item['run_id']}")
        if ("capacity_objects" in spec and spec["capacity_objects"] !=
                capacity_for(item["unique_objects"], spec["capacity_fraction"])):
            raise ValueError(f"absolute capacity differs from the exact labeled fraction for {item['run_id']}")
        candidates.append(item)
    records, duplicates = coalesce_equivalent_configurations(
        select_baseline_records(candidates, counter_binary_sha256))
    expected = {(w, f, p) for w in WORKLOADS for f in FRACTIONS for p in POLICIES}
    if set(records) != expected:
        raise ValueError(f"six-policy public set incomplete: missing {sorted(expected - set(records))}")

    rows = []
    for workload in WORKLOADS:
        group = [records[(workload, fraction, policy)] for fraction in FRACTIONS
                 for policy in POLICIES]
        if len({r["spec"]["trace_sha256"] for r in group}) != 1:
            raise ValueError(f"trace identity mismatch for {workload}")
        if len({r["spec"]["binary_sha256"] for r in group}) != 1:
            raise ValueError(f"binary identity mismatch for {workload}")
        if len({r["n_req"] for r in group}) != 1 or len({r["unique_objects"] for r in group}) != 1:
            raise ValueError(f"request or unique-object count mismatch for {workload}")
        for fraction in FRACTIONS:
            if len({records[(workload, fraction, p)]["cache_size"] for p in POLICIES}) != 1:
                raise ValueError(f"capacity mismatch for {workload} {fraction}")
            fifo = records[(workload, fraction, "fifo")]
            for policy in POLICIES:
                item = records[(workload, fraction, policy)]
                rows.append({"workload": workload, "capacity_fraction": fraction,
                             "policy": policy, "run_id": item["run_id"],
                             "trace_sha256": item["spec"]["trace_sha256"],
                             "binary_sha256": item["spec"]["binary_sha256"],
                             "unique_objects": item["unique_objects"],
                             "capacity_objects": item["cache_size"],
                             "requests": item["n_req"], "misses": item["n_miss"],
                             "miss_ratio": item["n_miss"] / item["n_req"],
                             "reduction_from_fifo": reduction(fifo["n_miss"], fifo["n_req"],
                                                               item["n_miss"]),
                             "elapsed_seconds": item["elapsed_seconds"],
                             "peak_rss_kib": item["peak_rss_kib"]})
    source = root / "public_six.csv"
    with source.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    verification = root / "verification"
    verification.mkdir(parents=True, exist_ok=True)
    (verification / "public_six_duplicate_configurations.json").write_text(
        json.dumps({"status": "passed", "coalesced_equivalent_records": duplicates,
                    "source_rows": len(rows)}, indent=2, sort_keys=True) + "\n")

    exports = [source]
    for workload in WORKLOADS:
        selected = [r for r in rows if r["workload"] == workload]
        upper = min(1.0, max(r["miss_ratio"] for r in selected) * 1.2)
        fig, axes = plt.subplots(1, 2, figsize=(12, 4.5), layout="constrained")
        for ax, fraction in zip(axes, FRACTIONS):
            group = {r["policy"]: r for r in selected if r["capacity_fraction"] == fraction}
            bars = ax.bar(POLICIES, [group[p]["miss_ratio"] for p in POLICIES],
                          color=[COLORS[p] for p in POLICIES])
            ax.bar_label(bars, labels=[f"{group[p]['miss_ratio']:.4f}" for p in POLICIES],
                         padding=3, fontsize=8)
            ax.set_ylim(0, upper)
            ax.set_ylabel("Object miss ratio")
            ax.set_title(f"{100 * fraction:g}% of unique objects ({group['fifo']['capacity_objects']:,} slots)")
            ax.grid(axis="y", alpha=0.2)
            ax.set_axisbelow(True)
        fig.suptitle(f"{workload}: six-policy local public-trace subset; full-trace cold start")
        fig.supxlabel("Source: complete saved exact counters. Published values are separate.",
                      fontsize=8)
        exports.extend(save_figure_exports(fig, root, f"{workload}_six_policy_miss_ratio"))
        plt.close(fig)
    return exports
