#!/usr/bin/env python3
"""Two improvement figures for the paper, read only from saved records.

  dev_candidates.{pdf,png}  every candidate against SIEVE on the development traces, one dot per trace
  cost_benefit.{pdf,png}    gain against memory cost (33·g bits per slot) for the fingerprint table:
                            development medians on the traces measured at every size, and sealed means
  sealed2.{pdf,png}         second sealed test (amendment 14): ghost-fp=0.25 against SIEVE on 15 traces, both sizes,
                            from local_results/closing/summary.json (scripts/closing_analysis.py)

Inputs: local_results/improvement/cells.csv (development cells, exact miss counts) and
local_results/improvement/figures_v2/figure_data.json (sealed cells). Output: local_results/improvement/figures_v2/.

  python3 -B scripts/improvement_figures_extra.py
"""
from __future__ import annotations

import csv
import json
import statistics
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IMP = ROOT / "local_results/improvement"
OUT = IMP / "figures_v2"
NAVY, ORANGE, PURPLE, GRAY, INK, GRID = "#16325C", "#F7861C", "#7B4FB0", "#8A94A6", "#1F2937", "#E5E7EB"
FAMILY = {"meta": ("Meta CDN", NAVY, "o"), "twitter": ("Twitter", GRAY, "s"), "wiki": ("Wiki", PURPLE, "D")}
SIZES = {"0.001": "0.1% cache", "0.1": "10% cache"}
CANDIDATES = [("ghost-fp=0.5", "fp 0.5\n(frozen)"),
              ("ghost-fp=0.5,ghost-adapt=0.25:1.0", "adapt\n0.25-1"),
              ("ghost-fp=1.0,ghost-adapt=0.1:2.0", "adapt\n0.1-2"),
              ("ghost-fp=0.5,victim-k=2", "victim\nk=2 (1)"),
              ("probation=0.1", "prob.\n0.1"),
              ("probation=0.25", "prob.\n0.25"),
              ("probation=0.5", "prob.\n0.5")]
TABLES = ["0.25", "0.5", "1.0", "2.0", "4.0"]

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 8, "axes.edgecolor": "#9CA3AF",
                     "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "axes.spines.top": False,
                     "axes.spines.right": False, "savefig.dpi": 220})


def reductions() -> dict:
    rows = list(csv.DictReader((IMP / "cells.csv").open()))
    base = {(r["trace"], r["fraction"]): int(r["n_miss"]) for r in rows if r["config"] == "base"}
    rel: dict = defaultdict(dict)
    for r in rows:
        key = (r["trace"], r["fraction"])
        if r["config"] != "base" and key in base:
            rel[r["config"]][key] = 100.0 * (base[key] - int(r["n_miss"])) / base[key]
    return rel


def family(trace: str) -> str:
    return next(k for k in FAMILY if trace.startswith(k))


def save(fig, name: str) -> None:
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{name}.{ext}", bbox_inches="tight")
    plt.close(fig)


def fig_candidates(rel: dict) -> dict:
    fig, axes = plt.subplots(1, 2, figsize=(7.1, 2.55), sharey=True)
    summary = {}
    for ax, (fraction, label) in zip(axes, SIZES.items()):
        ax.axhline(0, color="#6B7280", lw=0.7)
        for i, (config, _) in enumerate(CANDIDATES):
            cells = {k: v for k, v in rel[config].items() if k[1] == fraction}
            for (trace, _), v in sorted(cells.items()):
                name, colour, marker = FAMILY[family(trace)]
                jitter = (sum(map(ord, trace)) % 7 - 3) * 0.045  # stable across runs
                ax.scatter(i + jitter, v, s=14, color=colour, marker=marker, edgecolor="white", lw=0.4, zorder=3)
            if cells:
                med = statistics.median(cells.values())
                ax.plot([i - 0.3, i + 0.3], [med, med], color=ORANGE, lw=1.6, zorder=4)
                summary[f"{config}|{fraction}"] = {"n": len(cells), "median": round(med, 3),
                                                   "min": round(min(cells.values()), 3),
                                                   "max": round(max(cells.values()), 3)}
        ax.set_yscale("symlog", linthresh=1.0)
        ax.set_yticks([-100, -10, -1, 0, 1, 10])
        ax.set_yticklabels(["−100", "−10", "−1", "0", "1", "10"])
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_xticks(range(len(CANDIDATES)), [c[1] for c in CANDIDATES], fontsize=6.6)
        ax.set_title(label, fontsize=8, color=INK, pad=2)
    axes[0].set_ylabel("% fewer misses than SIEVE")
    handles = [plt.Line2D([], [], ls="", marker=m, color=c, label=n) for n, c, m in FAMILY.values()]
    handles.append(plt.Line2D([], [], color=ORANGE, lw=1.6, label="median"))
    fig.legend(handles=handles, loc="upper center", ncol=4, frameon=False, fontsize=7, bbox_to_anchor=(0.5, 1.04))
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    save(fig, "dev_candidates")
    return summary


def fig_cost(rel: dict) -> dict:
    sealed = json.loads((OUT / "figure_data.json").read_text())["sealed"]
    fig, ax = plt.subplots(figsize=(3.45, 3.1))
    summary = {}
    common = set.intersection(*(set(rel[f"ghost-fp={g}"]) for g in TABLES))
    for fraction, colour in (("0.001", PURPLE), ("0.1", NAVY)):
        keys = sorted(k for k in common if k[1] == fraction)
        meds = [statistics.median(rel[f"ghost-fp={g}"][k] for k in keys) for g in TABLES]
        bits = [33 * float(g) for g in TABLES]
        ax.plot(bits, meds, color=colour, marker="o", ms=4, lw=1.4,
                label=f"development median, {SIZES[fraction]} ({len(keys)} traces)")
        sm = [statistics.mean(sealed[k][g] for k in sealed if k.endswith("|" + fraction)) for g in TABLES[:3]]
        ax.plot(bits[:3], sm, color=colour, marker="D", ms=4, lw=1.0, ls="--", mfc="white",
                label=f"sealed mean, {SIZES[fraction]} (5 traces)")
        summary[fraction] = {"traces": [k[0] for k in keys], "dev_median": dict(zip(TABLES, [round(m, 3) for m in meds])),
                             "sealed_mean": dict(zip(TABLES[:3], [round(m, 3) for m in sm]))}
    ax.axvline(8, color=ORANGE, lw=1.0, ls=":")
    ax.text(8.6, 2.2, "8-bit\nbudget", color=ORANGE, fontsize=7, va="center")
    ax.axhline(0, color="#6B7280", lw=0.7)
    ax.set_xscale("log", base=2)
    ax.set_xticks([8.25, 16.5, 33, 66, 132], ["8.25", "16.5", "33", "66", "132"])
    ax.set_xlabel("extra bits per cache slot (33·g; g = 0.25 to 4)")
    ax.set_ylabel("% fewer misses than SIEVE")
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.legend(fontsize=6.2, frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.24), ncol=1)
    fig.tight_layout()
    save(fig, "cost_benefit")
    return summary


def fig_sealed2() -> dict:
    s2 = json.loads((ROOT / "local_results/closing/summary.json").read_text())["sealed2"]
    cells = {(c["trace"], c["fraction"]): c["rel_pct"] for c in s2["cells"]}
    traces = sorted({t for t, _ in cells}, key=lambda t: (not t.startswith("wiki"), not t.startswith("tw"), t))
    short = lambda t: t.replace("cloudphysics_", "CP ").replace("twitter_cluster", "Twitter ").replace("_sample10", "") \
        .replace("wiki_2016u", "Wiki 2016u")
    colour = lambda t: PURPLE if t.startswith("wiki") else (GRAY if t.startswith("tw") else NAVY)
    fig, axes = plt.subplots(1, 2, figsize=(3.45, 3.3), sharey=True)
    y = list(range(len(traces)))[::-1]
    for ax, (fraction, label) in zip(axes, SIZES.items()):
        vals = [cells[(t, fraction)] for t in traces]
        ax.barh(y, vals, color=[colour(t) for t in traces], height=0.7)
        ax.axvline(0, color="#6B7280", lw=0.7)
        ax.set_xscale("symlog", linthresh=1.0)
        ax.set_title(label, fontsize=8, color=INK, pad=2)
        ax.grid(axis="x", color=GRID, lw=0.6)
        ax.tick_params(axis="x", labelsize=6.5)
    axes[0].set_yticks(y, [short(t) for t in traces], fontsize=6.6)
    fig.supxlabel("% fewer misses than SIEVE (symmetric-log axis)", fontsize=7)
    fig.tight_layout(w_pad=0.4)
    save(fig, "sealed2")
    return {"cells": len(cells)}


def main() -> None:
    rel = reductions()
    out = {"dev_candidates": fig_candidates(rel), "cost_benefit": fig_cost(rel)}
    if (ROOT / "local_results/closing/summary.json").exists():
        out["sealed2"] = fig_sealed2()
    (OUT / "extra_figure_data.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
