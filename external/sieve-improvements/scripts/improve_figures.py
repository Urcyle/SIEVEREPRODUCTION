#!/usr/bin/env python3
"""Turn the saved improvement run records into the tables and figures the report, paper and deck use.

Every number and every plotted point comes from a `complete.json` written by `scripts/sieve_improve.py`;
nothing is typed by hand and nothing is re-simulated here. That is what lets the deck and the paper be
regenerated after the test run with one command, and it is why a figure can always be traced to a file.

Outputs (all under local_results/improvement/):
  cells.csv            one row per completed cell: trace, family, size, config, counters, cost
  summary.csv          per config per size: n, median/mean/worst rel vs SIEVE, wins/ties/losses
  fig_dev_ghost.(png|svg|pdf)   ghost size vs relative reduction, per trace and pooled, both sizes
  fig_dev_box.(png|svg|pdf)     pooled distribution of relative reduction per candidate
  fig_cost.(png|svg|pdf)        measured peak RSS and wall time against SIEVE

  python3 -B scripts/improve_figures.py            # build everything
  python3 -B scripts/improve_figures.py --table    # only the CSVs
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
from pathlib import Path
import statistics
import sys

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/improvement"

# Which family each trace belongs to, for grouping and for the family-level claim. Kept beside the split
# so a reader can see the grouping without opening a notebook.
FAMILY = {
    "meta_reag": "Meta CDN", "meta_rprn": "Meta CDN", "meta_rnha": "Meta CDN",
    "metakv_trace1": "Meta KV", "metakv_trace2": "Meta KV", "metakv_trace3": "Meta KV",
    "metakv_trace4": "Meta KV", "metakv_trace5": "Meta KV",
    "wiki_2016u": "Wiki", "wiki_2019t": "Wiki", "wiki_2019u": "Wiki",
    "tencent_photo1": "Tencent", "tencent_photo2": "Tencent",
    "twitter_cluster3": "Twitter", "twitter_cluster7": "Twitter", "twitter_cluster8": "Twitter",
    "twitter_cluster10": "Twitter", "twitter_cluster13": "Twitter", "twitter_cluster21": "Twitter",
    "twitter_cluster25_sample10": "Twitter", "twitter_cluster26": "Twitter",
    "twitter_cluster29_sample10": "Twitter", "twitter_cluster31": "Twitter",
    "twitter_cluster35": "Twitter", "twitter_cluster37_sample100": "Twitter",
    "twitter_cluster38": "Twitter", "twitter_cluster39": "Twitter",
    "twitter_cluster40_sample100": "Twitter", "twitter_cluster41_sample10": "Twitter",
    "twitter_cluster43_sample100": "Twitter", "twitter_cluster45": "Twitter",
    "twitter_cluster46_sample100": "Twitter", "twitter_cluster48": "Twitter",
    "twitter_cluster49": "Twitter", "twitter_cluster50": "Twitter",
    "twitter_cluster52_sample100": "Twitter", "twitter_cluster53": "Twitter",
    "twitter_cluster54_sample100": "Twitter",
}

LABEL = {
    "base": "SIEVE",
    "ghost-fp=0.25": "gf 0.25", "ghost-fp=0.5": "gf 0.5", "ghost-fp=1.0": "gf 1.0",
    "ghost-fp=0.5,ghost-adapt=0.25:1.0": "gfa 0.5",
    "ghost-fp=1.0,ghost-adapt=0.1:2.0": "gfa 1.0",
    "ghost-fp=0.5,victim-k=2": "gf 0.5 + k2",
    "probation=0.1": "pf 0.1", "probation=0.25": "pf 0.25", "probation=0.5": "pf 0.5",
    "probation=0.25,ghost-fp=0.5": "pf 0.25 + gf 0.5",
}


def load() -> list[dict]:
    rows = []
    for path in sorted(glob.glob(str(OUT / "runs/*/complete.json"))):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        counters = record["counters"]
        rows.append({
            "trace": spec["trace"],
            "family": FAMILY.get(spec["trace"], "other"),
            "fraction": spec["fraction"],
            "config": spec["eviction_params"] or "base",
            "capacity": spec["capacity"],
            "n_req": counters["n_req"],
            "n_miss": counters["n_miss"],
            "miss_ratio": record["miss_ratio"],
            "wall_seconds": record["wall_seconds"],
            "peak_rss_mib": round(record["peak_rss_bytes"] / 2 ** 20, 1),
            "run_id": record["run_id"],
            "binary": spec["binary"],
        })
    return rows


def write_cells(rows: list[dict]) -> Path:
    path = OUT / "cells.csv"
    fields = ["trace", "family", "fraction", "config", "capacity", "n_req", "n_miss",
              "miss_ratio", "wall_seconds", "peak_rss_mib", "run_id", "binary"]
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda r: (r["trace"], r["fraction"], r["config"])))
    return path


def baseline_map(rows: list[dict]) -> dict:
    return {(r["trace"], r["fraction"]): r for r in rows if r["config"] == "base"}


def relative_rows(rows: list[dict]) -> list[dict]:
    base = baseline_map(rows)
    out = []
    for row in rows:
        if row["config"] == "base":
            continue
        reference = base.get((row["trace"], row["fraction"]))
        if reference is None:
            continue
        out.append({**row,
                    "rel_pct": (reference["n_miss"] - row["n_miss"]) / reference["n_miss"] * 100.0,
                    "d_miss": reference["n_miss"] - row["n_miss"],
                    "base_miss": reference["n_miss"]})
    return out


def write_summary(rows: list[dict]) -> Path:
    rel = relative_rows(rows)
    cells: dict[tuple[str, str], list[dict]] = {}
    for row in rel:
        cells.setdefault((row["config"], row["fraction"]), []).append(row)
    path = OUT / "summary.csv"
    with path.open("w", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["config", "fraction", "n", "median_rel_pct", "mean_rel_pct",
                         "worst_rel_pct", "worst_trace", "wins", "ties", "losses",
                         "n_families_positive"])
        for (config, fraction), group in sorted(cells.items()):
            values = [g["rel_pct"] for g in group]
            wins = sum(1 for g in group if g["d_miss"] > 0)
            losses = sum(1 for g in group if g["d_miss"] < 0)
            by_family: dict[str, list[float]] = {}
            for g in group:
                by_family.setdefault(g["family"], []).append(g["rel_pct"])
            positive = sum(1 for family, vals in by_family.items()
                           if statistics.fmean(vals) > 0)
            worst = min(group, key=lambda g: g["rel_pct"])
            writer.writerow([config, fraction, len(group),
                             f"{statistics.median(values):+.3f}",
                             f"{statistics.fmean(values):+.3f}",
                             f"{worst['rel_pct']:+.3f}", worst["trace"],
                             wins, len(group) - wins - losses, losses,
                             f"{positive}/{len(by_family)}"])
    return path


def plots(rows: list[dict]) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    rel = relative_rows(rows)
    if not rel:
        raise SystemExit("no candidate cells yet; run the grids first")
    written = []

    # 1. ghost size against relative reduction, one line per trace, per cache size
    ghost = [r for r in rel if r["config"] in ("ghost-fp=0.25", "ghost-fp=0.5", "ghost-fp=1.0")]
    if ghost:
        sizes = {"ghost-fp=0.25": 0.25, "ghost-fp=0.5": 0.5, "ghost-fp=1.0": 1.0}
        fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
        for axis, fraction in zip(axes, ("0.001", "0.1")):
            traces = sorted({r["trace"] for r in ghost if r["fraction"] == fraction})
            for trace in traces:
                points = sorted((sizes[r["config"]], r["rel_pct"]) for r in ghost
                                if r["trace"] == trace and r["fraction"] == fraction)
                if len(points) < 2:
                    continue
                axis.plot([p[0] for p in points], [p[1] for p in points], marker="o",
                          linewidth=1.2, markersize=3.5, label=trace)
            axis.axhline(0, color="black", linewidth=0.8, linestyle="--")
            axis.set_title(f"{'0.1%' if fraction == '0.001' else '10%'} cache", fontsize=9)
            axis.set_xlabel("ghost size (fraction of cache)", fontsize=8)
            axis.tick_params(labelsize=8)
            axis.grid(alpha=0.25, linewidth=0.5)
        axes[0].set_ylabel("miss reduction vs SIEVE (%)", fontsize=8)
        axes[1].legend(fontsize=6, ncol=1, frameon=False, loc="best")
        fig.suptitle("Fingerprint ghost: gain rises with ghost size on CDN-like traces",
                     fontsize=10)
        fig.tight_layout()
        for suffix in ("png", "svg", "pdf"):
            path = OUT / f"fig_dev_ghost.{suffix}"
            fig.savefig(path, dpi=200)
            written.append(path)
        plt.close(fig)

    # 2. pooled distribution per candidate, per size
    configs = sorted({r["config"] for r in rel})
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4), sharey=True)
    for axis, fraction in zip(axes, ("0.001", "0.1")):
        data = [[r["rel_pct"] for r in rel if r["config"] == c and r["fraction"] == fraction]
                for c in configs]
        keep = [(c, d) for c, d in zip(configs, data) if d]
        if not keep:
            continue
        labels = [LABEL.get(c, c) for c, _ in keep]
        axis.boxplot([d for _, d in keep], tick_labels=labels, widths=0.55,
                     medianprops={"color": "black"}, flierprops={"markersize": 2})
        axis.axhline(0, color="black", linewidth=0.8, linestyle="--")
        axis.set_title(f"{'0.1%' if fraction == '0.001' else '10%'} cache", fontsize=9)
        axis.tick_params(axis="x", labelrotation=35, labelsize=7)
        axis.tick_params(labelsize=8)
        axis.grid(alpha=0.25, linewidth=0.5, axis="y")
    axes[0].set_ylabel("miss reduction vs SIEVE (%)", fontsize=8)
    fig.suptitle("Every candidate against plain SIEVE on the development traces", fontsize=10)
    fig.tight_layout()
    for suffix in ("png", "svg", "pdf"):
        path = OUT / f"fig_dev_box.{suffix}"
        fig.savefig(path, dpi=200)
        written.append(path)
    plt.close(fig)

    # 3. cost: peak RSS and wall time, candidate against its own SIEVE control
    base = baseline_map(rows)
    cost = []
    for row in rel:
        reference = base.get((row["trace"], row["fraction"]))
        if reference is None:
            continue
        cost.append({"config": row["config"],
                     "rss_ratio": row["peak_rss_mib"] / reference["peak_rss_mib"]
                     if reference["peak_rss_mib"] else 0.0,
                     "time_ratio": row["wall_seconds"] / reference["wall_seconds"]
                     if reference["wall_seconds"] else 0.0})
    if cost:
        fig, axes = plt.subplots(1, 2, figsize=(9, 3.2))
        for axis, key, title in ((axes[0], "rss_ratio", "peak RSS / SIEVE"),
                                 (axes[1], "time_ratio", "wall time / SIEVE")):
            keep = [(c, [x[key] for x in cost if x["config"] == c])
                    for c in sorted({x["config"] for x in cost})]
            keep = [(c, v) for c, v in keep if v]
            axis.boxplot([v for _, v in keep], tick_labels=[LABEL.get(c, c) for c, _ in keep],
                         widths=0.55, medianprops={"color": "black"},
                         flierprops={"markersize": 2})
            axis.axhline(1.0, color="black", linewidth=0.8, linestyle="--")
            axis.set_title(title, fontsize=9)
            axis.tick_params(axis="x", labelrotation=35, labelsize=7)
            axis.tick_params(labelsize=8)
            axis.grid(alpha=0.25, linewidth=0.5, axis="y")
        fig.suptitle("What the candidates cost, measured in the same runs", fontsize=10)
        fig.tight_layout()
        for suffix in ("png", "svg", "pdf"):
            path = OUT / f"fig_cost.{suffix}"
            fig.savefig(path, dpi=200)
            written.append(path)
        plt.close(fig)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--table", action="store_true", help="only write the CSVs")
    args = parser.parse_args()
    rows = load()
    if not rows:
        raise SystemExit("no completed runs yet")
    cells = write_cells(rows)
    summary = write_summary(rows)
    print(f"wrote {cells.relative_to(ROOT)} ({len(rows)} cells)")
    print(f"wrote {summary.relative_to(ROOT)}")
    if not args.table:
        for path in plots(rows):
            print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
