#!/usr/bin/env python3
"""Replication material for the paper's "Replication results" section, read only from saved records.

Paper values and reproduction values are kept apart, as the study's rules require: two separate figures (the
paper's Figure 4 points, and our own runs on the overlapping public traces, drawn on identical axes), and one JSON
of summary values that the paper's two tables and the number verifier read.

Inputs
  config/paper_fig4_points.csv                     points extracted from the SIEVE paper's Figure 4
  config/paper_values.csv                          values read off or printed in the SIEVE paper
  local_results/online_baselines_public_extension/public_twelve_subset.csv   our runs, 11 policies + FIFO
  local_results/wiki_2016u_extension/, wiki_2019u_extension/                  our full-trace Wiki runs, same policies
  local_results/independent_replication/fig3_twitter_means.csv, summary.json comparison records
  local_results/instructions/figure11_printed_miss_ratio_check.csv

Outputs (local_results/improvement/figures_v2/)
  paper_fig4_points.{pdf,png}   paper values only
  repro_fig4_points.{pdf,png}   reproduction values only
  replication_summary.json

  python3 -B scripts/replication_for_paper.py
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/improvement/figures_v2"
NAVY, ORANGE, PURPLE, INK, GRID = "#16325C", "#F7861C", "#7B4FB0", "#1F2937", "#E5E7EB"
ALGOS = ["SIEVE", "ARC", "LIRS", "CACHEUS", "LHD", "TwoQ", "CLOCK", "LRU", "TinyLFU", "B-LRU", "Hyperbolic"]
OURS = {"SIEVE": "sieve", "ARC": "arc", "LIRS": "lirs", "CACHEUS": "cacheus", "LHD": "lhd", "TwoQ": "twoq",
        "CLOCK": "clock", "LRU": "lru", "TinyLFU": "tinylfu_snapshot", "B-LRU": "blru", "Hyperbolic": "hyperbolic"}
DATASETS = {"metaCDN": ("Meta CDN", NAVY, "o", ("meta_reag", "meta_rprn", "meta_rnha")),
            "wiki": ("Wiki", PURPLE, "D", ("wiki_2016u", "wiki_2019t", "wiki_2019u"))}
SIZES = {"large": ("0.1", "10% cache"), "small": ("0.001", "0.1% cache")}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": "#9CA3AF",
                     "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "savefig.dpi": 220})


def tick_shift() -> dict:
    """Label-calibrated minus tick-calibrated value per panel (config/paper_fig4_digitization.json, measured by
    scripts/measure_fig4_digitization.py): the extracted values sit this much too high."""
    d = json.loads((ROOT / "config/paper_fig4_digitization.json").read_text())["panels"]
    return {size: d[size]["label_minus_tick_value_shift"] for size in d}


def paper_points(tick_calibrated: bool = True) -> dict:
    """The paper's Fig. 4 dots. By default corrected to the drawn tick marks (the extraction calibrated on the tick
    labels' centres, which sit a constant 0.17 pt below the ticks)."""
    shift = tick_shift() if tick_calibrated else {}
    pts: dict = {}
    for r in csv.DictReader((ROOT / "config/paper_fig4_points.csv").open()):
        if r["dataset"] in DATASETS:
            v = float(r["value"]) - shift.get(r["size_label"], 0.0)
            pts.setdefault((r["dataset"], r["size_label"], r["algo"]), []).append(v)
    return pts


RUNS = ["local_results/online_baselines_public_extension/public_twelve_subset.csv",
        "local_results/wiki_2016u_extension/wiki_2016u_extension.csv",
        "local_results/wiki_2019u_extension/wiki_2019u_extension.csv"]


def our_points() -> dict:
    rows = [r for f in RUNS for r in csv.DictReader((ROOT / f).open())]
    pts: dict = {}
    for ds, (_, _, _, traces) in DATASETS.items():
        for size, (fraction, _) in SIZES.items():
            for algo, policy in OURS.items():
                vals = [float(r["reduction_from_fifo"]) for r in rows if r["trace"] in traces
                        and r["capacity_fraction"] == fraction and r["policy"] == policy]
                assert len(vals) == len(traces), (ds, size, algo, len(vals))
                pts[(ds, size, algo)] = vals
    return pts


def draw(pts: dict, name: str, title: str, ylim: tuple[float, float]) -> None:
    fig, axes = plt.subplots(2, 1, figsize=(3.45, 3.9), sharex=True)
    for ax, (size, (_, label)) in zip(axes, SIZES.items()):
        ax.axvspan(-0.45, 0.45, color=ORANGE, alpha=0.13, lw=0)
        ax.axhline(0, color="#6B7280", lw=0.7)
        for k, (ds, (dlabel, colour, marker, _)) in enumerate(DATASETS.items()):
            for i, algo in enumerate(ALGOS):
                vals = pts.get((ds, size, algo), [])
                ax.scatter([i + (k - 0.5) * 0.22] * len(vals), vals, s=13, color=colour, marker=marker,
                           edgecolor="white", linewidth=0.4, zorder=3, label=dlabel if i == 0 else None)
        ax.set_ylim(*ylim)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_title(label, fontsize=8, color=INK, pad=2)
        ax.set_ylabel("reduction from FIFO", fontsize=7.5)
    axes[1].set_xticks(range(len(ALGOS)), ALGOS, rotation=55, ha="right", fontsize=7)
    fig.suptitle(title, fontsize=8.5, color=NAVY, y=0.995)
    fig.tight_layout(h_pad=0.6, rect=(0, 0, 1, 0.94))
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper center", bbox_to_anchor=(0.55, 0.955), ncol=2, fontsize=7,
               frameon=False, handletextpad=0.2, columnspacing=1.2)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{name}.{ext}", bbox_inches="tight")
    plt.close(fig)


def main() -> None:
    paper, ours = paper_points(), our_points()
    every = [v for p in (paper, ours) for vals in p.values() for v in vals]
    ylim = (min(every) - 0.03, max(every) + 0.04)
    draw(paper, "paper_fig4_points", "Paper values: Fig. 4 of [1], same six traces", ylim)
    draw(ours, "repro_fig4_points", "Our reproduction: the same six traces, own runs", ylim)

    # Distance from each of our points to the nearest paper dot of the same dataset, size and algorithm.
    dist = {algo: max(min(abs(v - p) for p in paper[(ds, size, algo)]) for ds in DATASETS for size in SIZES
                      for v in ours[(ds, size, algo)]) for algo in ALGOS}
    label = paper_points(tick_calibrated=False)
    dist_label = {algo: max(min(abs(v - p) for p in label[(ds, size, algo)]) for ds in DATASETS for size in SIZES
                            for v in ours[(ds, size, algo)]) for algo in ALGOS}
    means = {r["size"]: r for r in csv.DictReader(
        (ROOT / "local_results/independent_replication/fig3_twitter_means.csv").open()) if r["algo"] == "SIEVE"}
    summ = json.loads((ROOT / "local_results/independent_replication/summary.json").read_text())
    pv = {(r["figure"], r["size_label"], r["algo"], r["metric"]): r for r in
          csv.DictReader((ROOT / "config/paper_values.csv").open())}
    f11 = list(csv.DictReader((ROOT / "local_results/instructions/figure11_printed_miss_ratio_check.csv").open()))
    out = {
        "fig4_own_traces": {ds: list(v[3]) for ds, v in DATASETS.items()},
        "fig4_own_max_distance_to_nearest_paper_dot": {a: round(d, 4) for a, d in dist.items()},
        "fig4_own_max_distance_label_calibrated": {a: round(d, 4) for a, d in dist_label.items()},
        "fig4_digitization_shift": tick_shift(),
        "fig4_snapshot_sieve_cells": summ["fig4_theirs_sieve_cells"],
        "fig4_snapshot_sieve_max_distance": summ["fig4_theirs_sieve_max_distance_to_nearest_dot"],
        "fig4_snapshot_deterministic_within_0.0005": [summ["fig4_theirs_deterministic_cells_within_0.0005"],
                                                       summ["fig4_theirs_deterministic_cells"]],
        "fig3_sieve_paper_mean_readoff": {"large": float(pv[("fig3c", "large", "SIEVE", "mean")]["value"]),
                                          "small": float(pv[("fig3f", "small", "SIEVE", "mean")]["value"])},
        "fig3_sieve_paper_mean_in_comparison": {s: float(means[s]["paper_mean"]) for s in ("large", "small")},
        "fig3_sieve_union_mean": {s: float(means[s]["union_mean"]) for s in ("large", "small")},
        "fig3_union_clusters": {s: int(means[s]["union_n"]) for s in ("large", "small")},
        "fig3_spearman_union": {s: summ["fig3_spearman_of_means_vs_paper"][f"{s}/union_mean"]
                                for s in ("large", "small")},
        "fig8a_max_abs_difference": round(summ["fig8a_max_abs_ours10k_minus_paper_excluding_LFU"], 4),
        "fig9a_max_abs_difference": summ["fig9a_max_abs_ours_minus_paper"],
        "fig11_printed_equal": [sum(r["equal_at_two_decimals"] == "True" for r in f11), len(f11)],
        "fig1_paper_sieve_mean_reduction": float(pv[("fig1", "large", "SIEVE", "mean")]["value"]),
    }
    (OUT / "replication_summary.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
