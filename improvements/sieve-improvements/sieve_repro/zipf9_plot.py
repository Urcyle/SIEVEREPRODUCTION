"""Scaled Figure-9a-style skew plot from saved exact counters only."""

import csv
import json
from collections import defaultdict
from pathlib import Path
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .zipf8_plot import POLICIES, STYLE


ALPHAS = (0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6)
LABEL = re.compile(r"zipf9a_scaled_a(\d+p\d+)_seed(\d+)")


def regenerate_zipf9a(root: Path) -> list[Path]:
    root = Path(root)
    rows = []
    for path in sorted((root / "runs").glob("*/complete.json")):
        item = json.loads(path.read_text())
        spec = item["spec"]
        match = LABEL.fullmatch(spec["workload_label"])
        if item.get("status") != "complete" or match is None:
            continue
        alpha = float(match.group(1).replace("p", "."))
        seed = int(match.group(2))
        if item["n_req"] != 10_000_000 or spec.get("capacity_objects") != 10_000:
            raise ValueError("unexpected skew-sweep run record")
        rows.append({"alpha": alpha, "seed": seed, "run_id": item["run_id"],
                     "trace_sha256": spec["trace_sha256"],
                     "binary_sha256": spec["binary_sha256"], "policy": spec["policy"],
                     "observed_unique_objects": item["unique_objects"],
                     "capacity_objects": item["cache_size"],
                     "requests": item["n_req"], "misses": item["n_miss"],
                     "miss_ratio": item["n_miss"] / item["n_req"],
                     "elapsed_seconds": item["elapsed_seconds"], "peak_rss_kib": item["peak_rss_kib"]})
    if not rows:
        raise ValueError("no completed scaled skew runs")
    seeds = sorted({row["seed"] for row in rows})
    for seed in seeds:
        selected = [row for row in rows if row["seed"] == seed]
        expected = {(a, p) for a in ALPHAS for p in POLICIES}
        if len(selected) != len(expected) or {(r["alpha"], r["policy"]) for r in selected} != expected:
            raise ValueError(f"seed {seed} is incomplete or duplicated")
    rows.sort(key=lambda row: (row["seed"], row["alpha"], POLICIES.index(row["policy"])))
    source = root / "zipf9a_scaled.csv"
    with source.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    grouped = defaultdict(list)
    for row in rows:
        grouped[(row["alpha"], row["policy"])].append(row["miss_ratio"])
    fig, ax = plt.subplots(figsize=(7.5, 5), layout="constrained")
    for policy in POLICIES:
        values = [grouped[(alpha, policy)] for alpha in ALPHAS]
        means = [sum(v) / len(v) for v in values]
        color, marker, line = STYLE[policy]
        ax.plot(ALPHAS, means, label=policy.upper(), color=color, marker=marker,
                linestyle=line, linewidth=1.8, markersize=5)
        if len(seeds) > 1:
            low = [m - min(v) for m, v in zip(means, values)]
            high = [max(v) - m for m, v in zip(means, values)]
            ax.errorbar(ALPHAS, means, yerr=[low, high], fmt="none", ecolor=color,
                        capsize=2, alpha=0.5)
    ax.set(xlim=(0.2, 1.6), ylim=(0, 1), xticks=ALPHAS,
           xlabel="Zipf skew α", ylabel="Object miss ratio",
           title=f"Scaled Zipf skew sweep; 100,000-ID support, 10M requests, {len(seeds)} {'seed' if len(seeds) == 1 else 'seeds'}")
    ax.grid(alpha=0.2)
    ax.legend(title="Policy")
    caption = "Fixed 10,000-object cache; local PCG64 streams; cold start."
    if len(seeds) > 1:
        caption += " Lines are seed means; whiskers show seed ranges."
    fig.supxlabel(caption, fontsize=8)
    exports = [source]
    for extension in ("png", "svg", "pdf"):
        path = root / f"zipf9a_scaled_miss_ratio.{extension}"
        fig.savefig(path, dpi=220, bbox_inches="tight")
        exports.append(path)
    plt.close(fig)
    return exports
