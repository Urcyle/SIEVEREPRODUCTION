"""Scaled Figure-8-style capacity sweep from saved exact run records."""

import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


POLICIES = ("lru", "lfu", "arc", "sieve")
FRACTIONS = (0.001, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.4, 0.8)
STYLE = {"lru": ("#1f77b4", "o", "-"), "lfu": ("#9467bd", "s", "--"),
         "arc": ("#ff7f0e", "^", "-."), "sieve": ("#2ca02c", "D", "-")}


def regenerate_zipf8(root: Path) -> list[Path]:
    root = Path(root)
    rows = []
    for path in sorted((root / "runs").glob("*/complete.json")):
        item = json.loads(path.read_text())
        spec = item["spec"]
        label = spec["workload_label"]
        if item.get("status") != "complete" or not label.startswith("zipf8_scaled_seed"):
            continue
        seed = int(label.removeprefix("zipf8_scaled_seed"))
        if item["n_req"] != 10_000_000 or spec["policy"] not in POLICIES:
            raise ValueError("unexpected scaled Zipf run record")
        rows.append({"seed": seed, "run_id": item["run_id"],
                     "trace_sha256": spec["trace_sha256"],
                     "binary_sha256": spec["binary_sha256"],
                     "policy": spec["policy"], "capacity_fraction": spec["capacity_fraction"],
                     "unique_objects": item["unique_objects"], "capacity_objects": item["cache_size"],
                     "requests": item["n_req"], "misses": item["n_miss"],
                     "miss_ratio": item["n_miss"] / item["n_req"],
                     "elapsed_seconds": item["elapsed_seconds"], "peak_rss_kib": item["peak_rss_kib"]})
    if not rows:
        raise ValueError("no completed scaled Zipf runs")
    seeds = sorted({row["seed"] for row in rows})
    for seed in seeds:
        observed = {(row["policy"], row["capacity_fraction"]) for row in rows if row["seed"] == seed}
        expected = {(policy, fraction) for policy in POLICIES for fraction in FRACTIONS}
        if observed != expected or len([row for row in rows if row["seed"] == seed]) != len(expected):
            raise ValueError(f"seed {seed} is incomplete or has duplicate configurations")
    rows.sort(key=lambda row: (row["seed"], POLICIES.index(row["policy"]), row["capacity_fraction"]))
    source = root / "zipf8_scaled.csv"
    with source.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["policy"], row["capacity_fraction"])].append(row["miss_ratio"])
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.5), layout="constrained")
    for ax, (upper, title) in zip(axes, ((10, "Detail: 0–10%"), (80, "Full sweep: 0–80%"))):
        for policy in POLICIES:
            x = [f * 100 for f in FRACTIONS if f * 100 <= upper]
            values = [grouped[(policy, f)] for f in FRACTIONS if f * 100 <= upper]
            y = [sum(v) / len(v) for v in values]
            color, marker, line = STYLE[policy]
            ax.plot(x, y, color=color, marker=marker, linestyle=line, linewidth=1.8,
                    markersize=5, label=policy.upper())
            if len(seeds) > 1:
                low = [m - min(v) for m, v in zip(y, values)]
                high = [max(v) - m for m, v in zip(y, values)]
                ax.errorbar(x, y, yerr=[low, high], fmt="none", ecolor=color,
                            capsize=2, alpha=0.5)
        ax.set_xlim(0, upper)
        ax.set_ylim(0, 1)
        ax.set_xlabel("Cache size (% of observed unique objects)")
        ax.set_ylabel("Object miss ratio")
        ax.set_title(title)
        ax.grid(alpha=0.2)
    axes[1].legend(title="Policy", loc="upper right")
    fig.suptitle(f"Scaled Zipf α=1 capacity sweep; 100,000-ID support, 10M requests, {len(seeds)} seed(s)")
    fig.supxlabel("Local finite-support PCG64 streams; full-trace cold start. Lines are seed means; whiskers show seed ranges.", fontsize=8)
    exports = [source]
    for extension in ("png", "svg", "pdf"):
        path = root / f"zipf8_scaled_miss_ratio.{extension}"
        fig.savefig(path, dpi=220, bbox_inches="tight")
        exports.append(path)
    plt.close(fig)
    return exports
