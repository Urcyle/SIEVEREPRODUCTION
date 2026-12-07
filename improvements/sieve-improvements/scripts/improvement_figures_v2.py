#!/usr/bin/env python3
"""Figures for the round-two improvement study, built only from saved records.

    python3 -B scripts/improvement_figures_v2.py

Inputs (all saved, none typed): local_results/improvement/runs/*/complete.json (development and sealed cells),
local_results/improvement/headroom.csv, local_results/tencent_full/tencent_full.csv,
local_results/improvement/s3fifo_sweep.csv, local_results/improvement/headtohead.csv,
local_results/improvement/review_20261206/consistency_corrected.csv (panel at exact capacities).

Outputs: local_results/improvement/figures_v2/<name>.pdf|png and figure_data.json, which the deck builder reads so
the slides and the paper show the same numbers. Colours follow the Presentation III deck: FIFO 8A94A6, SIEVE
16325C, exact-ID ghost (SIEVE-G) F7861C, fingerprint ghost 7B4FB0; lighter steps of the same hue for larger
ghosts. Positive values mean fewer misses than SIEVE.
"""
from __future__ import annotations

import csv
import glob
import re
import json
import statistics as st
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
IMP = ROOT / "local_results" / "improvement"
OUT = IMP / "figures_v2"

NAVY, ORANGE, PURPLE, GRAY, INK, GRID = "#16325C", "#F7861C", "#7B4FB0", "#8A94A6", "#1F2937", "#E5E7EB"
PURPLES = {"0.25": "#7B4FB0", "0.5": "#A98AD0", "1.0": "#D5C5E8"}
ORANGES = {"0.25": "#F7861C", "0.5": "#F9B46B", "1.0": "#FCD9B0"}

plt.rcParams.update({
    "font.family": ["Liberation Sans", "DejaVu Sans"], "font.size": 8, "axes.titlesize": 8.5,
    "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7, "legend.fontsize": 7,
    "axes.edgecolor": GRAY, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK, "text.color": INK,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "axes.axisbelow": True,
    "grid.color": GRID, "grid.linewidth": 0.6, "lines.linewidth": 1.4, "savefig.dpi": 220,
    "pdf.fonttype": 42,
})

SEALED = {"twitter_cluster29_sample10": "Twitter 29", "twitter_cluster41_sample10": "Twitter 41",
          "wiki_2019u_sealed": "Wiki 2019u", "tencent_photo1_sealed": "Tencent 1", "tencent_photo2_sealed": "Tencent 2"}
DEV = {"meta_reag": ("CDN reag", "Meta CDN"), "meta_rprn": ("CDN rprn", "Meta CDN"),
       "meta_rnha": ("CDN rnha", "Meta CDN"), "wiki_2019t": ("Wiki 2019t", "Wiki"),
       "twitter_cluster26": ("Twitter 26", "Twitter"), "twitter_cluster45": ("Twitter 45", "Twitter"),
       "twitter_cluster50": ("Twitter 50", "Twitter"), "twitter_cluster53": ("Twitter 53", "Twitter")}
FAMILY_COLOUR = {"Meta CDN": NAVY, "Twitter": GRAY, "Wiki": PURPLE}


def records() -> dict:
    """(trace, fraction, params) -> (capacity, n_req, n_miss) for SIEVE-policy improvement cells."""
    out = {}
    for path in glob.glob(str(IMP / "runs" / "*" / "complete.json")):
        rec = json.loads(Path(path).read_text())
        spec, c = rec.get("spec", {}), rec.get("counters", {})
        if spec.get("study") != "improvement" or rec["command"][3] != "sieve":
            continue
        key = (spec["trace"], str(spec["fraction"]), spec.get("eviction_params") or "base")
        out[key] = (c["cache_size"], c["n_req"], c["n_miss"])
    return out


def rel(base: int, other: int) -> float:
    return 100.0 * (base - other) / base


def sealed_grid(rec: dict) -> dict:
    grid = {}
    for trace, label in SEALED.items():
        for frac in ("0.001", "0.1"):
            b = rec[(trace, frac, "base")]
            grid[f"{label}|{frac}"] = {g: round(rel(b[2], rec[(trace, frac, f"ghost-fp={g}")][2]), 3)
                                       for g in ("0.25", "0.5", "1.0")}
            grid[f"{label}|{frac}"]["sieve_mr"] = round(b[2] / b[1], 6)
    return grid


def dev_curves(rec: dict) -> dict:
    curves = {}
    for trace, (label, fam) in DEV.items():
        for frac in ("0.001", "0.1"):
            b = rec.get((trace, frac, "base"))
            if not b:
                continue
            pts = {}
            for g in ("0.25", "0.5", "1.0", "2.0", "4.0"):
                r = rec.get((trace, frac, f"ghost-fp={g}"))
                if r:
                    pts[g] = round(rel(b[2], r[2]), 3)
            curves[f"{label}|{frac}"] = {"family": fam, "points": pts}
    return curves


def share_of_gap(rec: dict) -> dict:
    """(SIEVE - ghost) / (SIEVE - best online) on the same trace and capacity, at the 0.1% cache."""
    best = {}
    with open(IMP / "headroom.csv") as f:
        for r in csv.DictReader(f):
            # headroom.csv's "capacity" column holds the cache fraction
            if r["capacity"] == "0.001" and r["trace"] in ("twitter_cluster29_sample10", "twitter_cluster41_sample10",
                                                           "wiki_2019u"):
                best[r["trace"]] = (float(r["best_online"]), r["best_online_policy"])
    full = defaultdict(list)
    with open(ROOT / "local_results" / "tencent_full" / "tencent_full.csv") as f:
        for r in csv.DictReader(f):
            if r["family"] == "full" and r["fraction"] == "0.001" and r["policy"] != "sieve":
                full[r["trace"]].append((float(r["miss_ratio"]), r["policy"]))
    for t, v in full.items():
        m = min(v)
        best[t] = (m[0], m[1].upper())
    trace_of = {"Twitter 29": "twitter_cluster29_sample10", "Twitter 41": "twitter_cluster41_sample10",
                "Wiki 2019u": "wiki_2019u", "Tencent 1": "tencent_photo1", "Tencent 2": "tencent_photo2"}
    out = {}
    for label, rt in trace_of.items():
        key = [k for k, v in SEALED.items() if v == label][0]
        b = rec[(key, "0.001", "base")]
        s = b[2] / b[1]
        bm, bp = best[rt]
        row = {"best_policy": bp, "best_mr": bm, "sieve_mr": round(s, 6),
               "deficit_pct_of_sieve": round(100 * (s - bm) / s, 2)}
        for g in ("0.25", "0.5"):
            r = rec[(key, "0.001", f"ghost-fp={g}")]
            row[g] = round(100 * (s - r[2] / r[1]) / (s - bm), 1)
        out[label] = row
    return out


def panel() -> list[dict]:
    rows = []
    with open(IMP / "review_20261206" / "consistency_corrected.csv") as f:
        for r in csv.DictReader(f):
            rows.append(r)
    return rows


def fp_vs_exact(rec: dict, panel_rows: list[dict]) -> list[dict]:
    pts = []
    with open(IMP / "headtohead.csv") as f:
        h = defaultdict(dict)
        for r in csv.DictReader(f):
            h[(r["trace"], r["fraction"])][r["config"]] = float(r["rel_pct"])
    for (t, frac), d in h.items():
        if "sample10" in t:
            continue
        for g in ("0.25", "0.5"):
            if f"ghost-fp={g}" in d and f"ghost-ratio={g}" in d:
                pts.append({"set": "development", "trace": t, "fraction": frac, "ratio": g,
                            "exact": d[f"ghost-ratio={g}"], "fp": d[f"ghost-fp={g}"]})
    for r in panel_rows:
        for g in ("0.25", "0.5"):
            if r[f"ghost-ratio={g}"] != "":
                pts.append({"set": "panel (exact sizes)", "trace": r["trace"], "fraction": r["fraction"], "ratio": g,
                            "exact": float(r[f"ghost-ratio={g}"]), "fp": float(r[f"ghost-fp={g}"])})
    for frac in ("0.001", "0.1"):
        b = rec.get(("wiki_2019u_sealed", frac, "base"))
        for g in ("0.25", "0.5"):
            e = rec.get(("wiki_2019u_sealed", frac, f"ghost-ratio={g}"))
            fpr = rec.get(("wiki_2019u_sealed", frac, f"ghost-fp={g}"))
            if b and e and fpr:
                pts.append({"set": "sealed", "trace": "wiki_2019u", "fraction": frac, "ratio": g,
                            "exact": round(rel(b[2], e[2]), 3), "fp": round(rel(b[2], fpr[2]), 3)})
    return pts


def s3fifo() -> dict:
    out = {}
    with open(IMP / "s3fifo_sweep.csv") as f:
        for r in csv.DictReader(f):
            if not r["s3fifo@0.10"] or "sample10" in r["trace"]:
                continue
            d = float(r["s3fifo@0.10"])
            out[f"{r['trace']}|{r['fraction']}"] = {k.split("@")[1]: round(100 * (d - float(r[k])) / d, 2)
                                                     for k in ("s3fifo@0.10", "s3fifo@0.20", "s3fifo@0.30",
                                                               "s3fifo@0.50") if r[k]}
    return out


def headroom() -> dict:
    out = {"0.001": [], "0.1": []}
    with open(IMP / "headroom.csv") as f:
        for r in csv.DictReader(f):
            if r["degenerate_cache"] == "1":
                continue
            out[r["capacity"]].append(float(r["sieve_relative_to_best"]))
    return out


# ------------------------------------------------------------------ plotting
def spread(labels: list[tuple[float, str]], min_gap: float) -> list[tuple[float, float, str]]:
    """Return (y_label, y_point, text): labels pushed apart symmetrically, as little as possible, by min_gap."""
    items = sorted(labels)
    pos = [y for y, _ in items]
    for _ in range(500):
        moved = False
        for i in range(1, len(pos)):
            d = pos[i] - pos[i - 1]
            if d < min_gap - 1e-9:
                shift = (min_gap - d) / 2
                pos[i - 1] -= shift
                pos[i] += shift
                moved = True
        if not moved:
            break
    return [(p, y, t) for p, (y, t) in zip(pos, items)]


def plain_symlog(ax, ticks: list[float]) -> None:
    ax.set_yticks(ticks, [f"{t:g}" for t in ticks])
    ax.minorticks_off()


def save(fig, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight")
    plt.close(fig)


def fig_sealed(grid: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.5), gridspec_kw={"width_ratios": [1, 1]})
    for ax, frac, title in ((axes[0], "0.001", "0.1% cache"), (axes[1], "0.1", "10% cache")):
        labels = list(SEALED.values())
        w = 0.26
        for i, g in enumerate(("0.25", "0.5", "1.0")):
            vals = [grid[f"{lab}|{frac}"][g] for lab in labels]
            xs = [j + (i - 1) * w for j in range(len(labels))]
            bars = ax.bar(xs, vals, w * 0.9, color=PURPLES[g], label=f"ghost-fp={g}",
                          edgecolor=PURPLE if g != "0.25" else "none", linewidth=0.4)
            if g == "0.25":
                for x, v in zip(xs, vals):
                    ax.annotate(f"{v:+.1f}", (x, v), xytext=(0, 2 if v >= 0 else -8), textcoords="offset points",
                                ha="center", fontsize=6)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_xticks(range(len(labels)), labels)
        ax.set_title(title)
        ax.set_ylabel("% fewer misses than SIEVE")
    axes[0].legend(frameon=False, loc="upper right")
    fig.suptitle("Sealed test set: fingerprint ghost against SIEVE (frozen finalist 0.5; 0.25 labelled)",
                 fontsize=8.5, y=1.02)
    save(fig, "sealed_grid")


def fig_dev(curves: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.5), sharey=False)
    xs_all = ["0.25", "0.5", "1.0", "2.0", "4.0"]
    for ax, frac, title in ((axes[0], "0.001", "0.1% cache"), (axes[1], "0.1", "10% cache")):
        ends: list[tuple[float, float, str]] = []
        every: list[float] = []
        for key, c in curves.items():
            label, f = key.split("|")
            if f != frac or label == "Twitter 50":
                continue
            pts = c["points"]
            xs = [xs_all.index(g) for g in xs_all if g in pts]
            ys = [pts[g] for g in xs_all if g in pts]
            ax.plot(xs, ys, marker="o", markersize=3.5, color=FAMILY_COLOUR[c["family"]],
                    alpha=1.0 if c["family"] == "Wiki" else 0.85)
            ends.append((xs[-1], ys[-1], label))
            every.extend(ys)
        lo, hi = min(every), max(every)
        pad = (hi - lo) * 0.08
        ax.set_ylim(lo - pad, hi + pad)
        # one label line is ~8 pt tall; convert to data units for this axis
        height_pt = ax.get_position().height * fig.get_figheight() * 72
        gap = 8.0 * (hi - lo + 2 * pad) / height_pt
        for x in sorted({e[0] for e in ends}):
            group = [(e[1], e[2]) for e in ends if e[0] == x]
            for yl, yp, t in spread(group, gap):
                moved = abs(yl - yp) > gap * 0.25
                ax.annotate(t, (x, yp), xytext=(x + (0.35 if moved else 0.12), yl), textcoords="data",
                            fontsize=6, va="center",
                            bbox=dict(boxstyle="round,pad=0.12", facecolor="white", edgecolor="none", alpha=0.85),
                            arrowprops=dict(arrowstyle="-", color="#9CA3AF", linewidth=0.5,
                                            shrinkA=0, shrinkB=2) if moved else None)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_xticks(range(5), ["0.25", "0.5", "1", "2", "4"])
        ax.set_xlabel("ghost table size (x cache size)")
        ax.set_title(title)
        ax.set_xlim(-0.3, 5.3)
    axes[0].set_ylabel("% fewer misses than SIEVE")
    handles = [plt.Line2D([], [], color=c, marker="o", markersize=3.5, label=f) for f, c in FAMILY_COLOUR.items()]
    axes[1].legend(handles=handles, frameon=False, loc="lower left")
    fig.suptitle("Development traces: gain against ghost size (Twitter 50 omitted: +16.8% to +16.9% at 0.1%)",
                 fontsize=8.5, y=1.02)
    save(fig, "dev_ghost_size")


def fig_gap(gap: dict) -> None:
    fig, ax = plt.subplots(figsize=(3.4, 2.4))
    labels = list(gap)
    w = 0.36
    for i, (g, col) in enumerate((("0.25", PURPLES["0.25"]), ("0.5", PURPLES["0.5"]))):
        vals = [gap[lab][g] for lab in labels]
        xs = [j + (i - 0.5) * w for j in range(len(labels))]
        ax.bar(xs, vals, w * 0.9, color=col, label=f"ghost-fp={g}", edgecolor=PURPLE, linewidth=0.4)
        for x, v in zip(xs, vals):
            ax.annotate(f"{v:.0f}", (x, v), xytext=(0, 2 if v >= 0 else -8), textcoords="offset points",
                        ha="center", fontsize=6)
    ax.axhline(0, color=INK, linewidth=0.8)
    ax.set_xticks(range(len(labels)), [f"{lab}\n(best: {gap[lab]['best_policy']})" for lab in labels], fontsize=6)
    ax.set_ylabel("% of SIEVE's gap to the best\nonline policy that is closed")
    ax.set_title("Sealed traces, 0.1% cache")
    ax.legend(frameon=False, fontsize=6.5, loc="upper left")
    ax.set_ylim(-30, 100)
    save(fig, "share_of_gap")


def fig_panel(rows: list[dict]) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.6), sharey=True)
    order = sorted({r["trace"] for r in rows}, key=lambda t: (not t.startswith("fiu"), t))
    ypos = {t: i for i, t in enumerate(order)}
    for ax, frac, title in ((axes[0], "0.001", "0.1% of distinct objects"), (axes[1], "0.1", "10% of distinct objects")):
        for r in rows:
            if r["fraction"] != frac:
                continue
            y = ypos[r["trace"]]
            ax.plot([float(r["ghost-ratio=0.25"]), float(r["ghost-fp=0.25"])], [y, y], color=GRID, linewidth=1.2,
                    zorder=1)
            ax.scatter(float(r["ghost-ratio=0.25"]), y, s=16, color=ORANGE, zorder=2, edgecolor="white",
                       linewidth=0.6)
            ax.scatter(float(r["ghost-fp=0.25"]), y, s=16, color=PURPLE, zorder=3, edgecolor="white",
                       linewidth=0.6)
        ax.axvline(0, color=INK, linewidth=0.8)
        ax.set_title(title)
        ax.set_xlabel("% fewer misses than SIEVE (ratio 0.25)")
        ax.set_xscale("symlog", linthresh=1)
        ax.set_xticks([-1, 0, 1, 3, 10, 30], ["-1", "0", "1", "3", "10", "30"])
    names = [re.sub(r"-\d{6}-\d{6}$", "", t).replace("fiu_", "FIU ").replace("msr_", "MSR ")
             .replace(".cs.fiu.edu", "").replace("block_traces_1", "metaStorage block 1") for t in order]
    axes[0].set_yticks(range(len(order)), names, fontsize=6.5)
    axes[0].invert_yaxis()
    handles = [plt.Line2D([], [], color=c, marker="o", linestyle="", markersize=4, label=l)
               for c, l in ((PURPLE, "fingerprint ghost (round two)"), (ORANGE, "exact-ID ghost (SIEVE-G)"))]
    fig.legend(handles=handles, frameon=False, loc="lower center", ncol=2, bbox_to_anchor=(0.55, -0.04))
    fig.suptitle("Consistency panel re-run at exact cache sizes: 21 traces outside the SIEVE paper's families",
                 fontsize=8.5, y=1.0)
    save(fig, "panel_exact_sizes")


def fig_fp_exact(pts: list[dict]) -> None:
    fig, ax = plt.subplots(figsize=(3.4, 3.0))
    style = {"panel (exact sizes)": (PURPLE, "o"), "development": (GRAY, "s"), "sealed": (ORANGE, "D")}
    for s, (col, mk) in style.items():
        sub = [p for p in pts if p["set"] == s]
        ax.scatter([p["exact"] for p in sub], [p["fp"] for p in sub], s=14, color=col, marker=mk, label=s,
                   edgecolor="white", linewidth=0.5, zorder=3)
    lim = max(max(p["exact"] for p in pts), max(p["fp"] for p in pts)) * 1.05
    lo = min(min(p["exact"] for p in pts), min(p["fp"] for p in pts), 0) - 1
    ax.plot([lo, lim], [lo, lim], color=INK, linewidth=0.7, linestyle="--", zorder=1)
    ax.set_xlabel("exact-ID ghost: % fewer misses than SIEVE")
    ax.set_ylabel("fingerprint ghost: % fewer misses")
    ax.set_title("Same table size, same cell: two retention policies")
    ax.legend(frameon=False, fontsize=6.5, loc="lower right")
    far = max(pts, key=lambda p: abs(p["fp"] - p["exact"]))
    ax.annotate(f"{far['trace'].split('.')[0]} {('10%' if far['fraction'] == '0.1' else '0.1%')}, ratio {far['ratio']}",
                (far["exact"], far["fp"]), xytext=(-10, 6), textcoords="offset points", fontsize=6, ha="right")
    save(fig, "fp_vs_exact")


def fig_s3(sweep: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.4), sharey=True)
    xs = ["0.10", "0.20", "0.30", "0.50"]
    for ax, frac, title in ((axes[0], "0.001", "0.1% cache"), (axes[1], "0.1", "10% cache")):
        for key, d in sweep.items():
            t, f = key.split("|")
            if f != frac:
                continue
            hl = t in ("twitter_cluster26", "twitter_cluster53", "wiki_2019t")
            ys = [d.get(x) for x in xs]
            ax.plot(range(4), ys, marker="o", markersize=3, color=PURPLE if hl else GRAY,
                    alpha=1 if hl else 0.6, linewidth=1.4 if hl else 1.0)
            if hl:
                ax.annotate(t.replace("twitter_cluster", "Twitter ").replace("wiki_2019t", "Wiki 2019t"),
                            (3, ys[-1]), xytext=(4, 0), textcoords="offset points", fontsize=6, va="center")
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_xticks(range(4), xs)
        ax.set_xlim(-0.2, 3.9)
        ax.set_xlabel("S3-FIFO small-queue size (default 0.10)")
        ax.set_title(title)
        ax.set_yscale("symlog", linthresh=2)
        plain_symlog(ax, [-20, -5, -1, 0, 1, 5, 20])
    axes[0].set_ylabel("% fewer misses than\nS3-FIFO at its default")
    fig.suptitle("S3-FIFO's best small-queue size differs by trace, in both directions (development traces)",
                 fontsize=8.5, y=1.02)
    save(fig, "s3fifo_sweep")


def fig_headroom(h: dict) -> None:
    fig, ax = plt.subplots(figsize=(3.4, 2.3))
    for i, (frac, label) in enumerate((("0.001", "0.1% cache"), ("0.1", "10% cache"))):
        vals = sorted(h[frac])
        jitter = [i + ((k % 7) - 3) * 0.035 for k in range(len(vals))]
        ax.scatter(jitter, vals, s=8, color=NAVY, alpha=0.55, edgecolor="none")
        med = st.median(vals)
        ax.plot([i - 0.25, i + 0.25], [med, med], color=ORANGE, linewidth=2)
        ax.annotate(f"median {med:+.2f}%\n(n={len(vals)})", (i + 0.27, med), fontsize=6, va="center")
    ax.axhline(0, color=INK, linewidth=0.8)
    ax.set_yscale("symlog", linthresh=2)
    plain_symlog(ax, [-2, 0, 2, 5, 10, 25, 50, 100])
    ax.set_xticks([0, 1], ["0.1% cache", "10% cache"])
    ax.set_xlim(-0.5, 1.9)
    ax.set_ylabel("SIEVE above best of 11 others\n(% of best miss ratio)")
    ax.set_title("Headroom against online policies\n(reproduction data)", fontsize=8)
    save(fig, "headroom")


def main() -> None:
    rec = records()
    data = {"sealed": sealed_grid(rec), "dev": dev_curves(rec), "share_of_gap": share_of_gap(rec)}
    prow = panel()
    data["panel"] = prow
    data["fp_vs_exact"] = fp_vs_exact(rec, prow)
    data["s3fifo"] = s3fifo()
    data["headroom"] = headroom()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "figure_data.json").write_text(json.dumps(data, indent=1))
    fig_sealed(data["sealed"])
    fig_dev(data["dev"])
    fig_gap(data["share_of_gap"])
    fig_panel(prow)
    fig_fp_exact(data["fp_vs_exact"])
    fig_s3(data["s3fifo"])
    fig_headroom(data["headroom"])
    print(json.dumps(data["share_of_gap"], indent=1))
    print("figures:", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
