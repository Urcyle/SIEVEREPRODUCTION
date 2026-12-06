"""Regenerate local first-slice plots strictly from completed run records."""

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .core import reduction
from .plot_export import save_figure_exports
from .public_six_plot import coalesce_equivalent_configurations, select_baseline_records


POLICY_ORDER = ["fifo", "lru", "clock", "sieve"]
COLORS = {"fifo": "#595959", "lru": "#1f77b4", "clock": "#ff7f0e", "sieve": "#2ca02c"}


def regenerate(output_root: Path, counter_binary_sha256=None) -> list[Path]:
    output_root = Path(output_root)
    runs = []
    for path in sorted((output_root / "runs").glob("*/complete.json")):
        record = json.loads(path.read_text())
        if (record.get("status") == "complete" and
                record["spec"]["workload_label"] in ("meta_reag", "zipf_smoke", "twitter_cluster26",
                                                        "twitter_cluster10", "meta_rprn", "meta_rnha") and
                record["spec"]["policy"] in POLICY_ORDER):
            runs.append(record)
    if not runs:
        raise ValueError("no completed local runs")
    selected, duplicates = coalesce_equivalent_configurations(
        select_baseline_records(runs, counter_binary_sha256))
    runs = list(selected.values())
    verification = output_root / "verification"
    verification.mkdir(parents=True, exist_ok=True)
    (verification / "first_slice_duplicate_configurations.json").write_text(
        json.dumps({"status": "passed", "coalesced_equivalent_records": duplicates,
                    "source_rows": len(runs)}, indent=2, sort_keys=True) + "\n")
    rows = []
    for item in runs:
        spec = item["spec"]
        rows.append({"run_id": item["run_id"], "workload": spec["workload_label"],
                     "trace_sha256": spec["trace_sha256"], "binary_sha256": spec["binary_sha256"],
                     "policy": spec["policy"], "capacity_fraction": spec["capacity_fraction"],
                     "capacity_objects": item["cache_size"], "unique_objects": item["unique_objects"],
                     "requests": item["n_req"], "misses": item["n_miss"],
                     "miss_ratio": item["n_miss"] / item["n_req"],
                     "elapsed_seconds": item["elapsed_seconds"], "peak_rss_kib": item["peak_rss_kib"]})
    rows.sort(key=lambda x: (x["workload"], x["capacity_fraction"], POLICY_ORDER.index(x["policy"])))
    for workload in {row["workload"] for row in rows}:
        for fraction in {row["capacity_fraction"] for row in rows if row["workload"] == workload}:
            group = [row for row in rows if row["workload"] == workload and row["capacity_fraction"] == fraction]
            fifo = next((row for row in group if row["policy"] == "fifo"), None)
            for row in group:
                row["reduction_from_fifo"] = (
                    reduction(fifo["misses"], fifo["requests"], row["misses"])
                    if fifo is not None else ""
                )
    table = output_root / "first_slice.csv"
    with table.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    exports = [table]
    for workload in sorted({r["workload"] for r in rows}):
        selected = [r for r in rows if r["workload"] == workload]
        fractions = sorted({r["capacity_fraction"] for r in selected})
        upper = min(1.0, max(r["miss_ratio"] for r in selected) * 1.2)
        fig, axes = plt.subplots(1, len(fractions), figsize=(5.3 * len(fractions), 4),
                                 squeeze=False, layout="constrained")
        for ax, fraction in zip(axes[0], fractions):
            group = {r["policy"]: r for r in selected if r["capacity_fraction"] == fraction}
            policies = [p for p in POLICY_ORDER if p in group]
            ratios = [group[p]["miss_ratio"] for p in policies]
            bars = ax.bar(policies, ratios, color=[COLORS[p] for p in policies])
            ax.bar_label(bars, labels=[f"{value:.4f}" for value in ratios], padding=3,
                         fontsize=8)
            ax.set_ylim(0, upper)
            ax.set_ylabel("Object miss ratio")
            ax.set_title(f"{100 * fraction:g}% of unique objects ({next(iter(group.values()))['capacity_objects']:,} slots)")
            ax.grid(axis="y", alpha=0.2)
            ax.set_axisbelow(True)
        full = "complete four-policy subset" if len(selected) == len(fractions) * 4 else "partial four-policy subset"
        fig.suptitle(f"{workload}: local {full}; one trace/seed; cold start")
        fig.supxlabel("Source: saved exact simulator counters. No published values plotted.", fontsize=8)
        exports.extend(save_figure_exports(fig, output_root, f"{workload}_miss_ratio"))
        plt.close(fig)
    return exports
