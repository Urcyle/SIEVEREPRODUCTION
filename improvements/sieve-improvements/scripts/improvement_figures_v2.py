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


def linear_band(ax, thresh: float, label: bool = True, where: str = "upper right") -> None:
    """Shade the linear part of a symlog y axis, so the change of scale is visible."""
    ax.axhspan(-thresh, thresh, color="#F3F4F6", zorder=0, linewidth=0)
    if label:
        if where == "upper right":
            xy, off, ha, va = (1.0, thresh), (-2, 2), "right", "bottom"
        else:  # inside the band, lower left, clear of the per-test median labels
            xy, off, ha, va = (0.0, -thresh), (3, 2), "left", "bottom"
        ax.annotate(f"linear within ±{thresh:g}%", xy, xycoords=("axes fraction", "data"),
                    xytext=off, textcoords="offset points", ha=ha, va=va, fontsize=5.5, color=GRAY)


def fig_headroom(h: dict) -> None:
    fig, ax = plt.subplots(figsize=(3.4, 2.2))
    top = max(max(h[f]) for f in h)
    for i, (frac, label) in enumerate((("0.001", "0.1% cache"), ("0.1", "10% cache"))):
        vals = sorted(h[frac])
        jitter = [i + ((k % 7) - 3) * 0.035 for k in range(len(vals))]
        ax.scatter(jitter, vals, s=8, color=NAVY, alpha=0.55, edgecolor="none")
        med = st.median(vals)
        ax.plot([i - 0.25, i + 0.25], [med, med], color=ORANGE, linewidth=2)
        ax.annotate(f"median {med:+.2f}%\n(n={len(vals)})", (i + 0.27, med), fontsize=6, va="center")
    ax.annotate(f"{top:.1f}%", (0, top), xytext=(6, 0), textcoords="offset points", fontsize=6, va="center")
    ax.axhline(0, color=INK, linewidth=0.8)
    ax.set_yscale("symlog", linthresh=2)
    linear_band(ax, 2)
    plain_symlog(ax, [-2, 0, 2, 5, 10, 25, 50, 100, 200])
    ax.set_ylim(-3, top * 1.6)  # headroom above the largest point, so it is not pinned to the frame
    ax.set_xticks([0, 1], ["0.1% cache", "10% cache"])
    ax.set_xlim(-0.5, 1.9)
    ax.set_ylabel("SIEVE above best of 11 others\n(% of best miss ratio)")
    save(fig, "headroom")


def fig4_scatter() -> dict:
    """Ours against the nearest tick-calibrated paper dot, and the residual, for the six traces of [1, Fig. 4]."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import replication_for_paper as rp
    paper, ours = rp.paper_points(), rp.our_points()
    odd = {"CACHEUS": ORANGE, "TinyLFU": PURPLE, "LHD": "#B91C1C"}
    pts = []
    for (ds, size, algo), vals in ours.items():
        for v in vals:
            p = min(paper[(ds, size, algo)], key=lambda q: abs(q - v))
            pts.append({"dataset": ds, "size": size, "algo": algo, "paper": p, "ours": v})
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(3.45, 2.0), gridspec_kw={"width_ratios": [1.1, 1]})
    for pt in pts:
        col = NAVY if pt["algo"] == "SIEVE" else odd.get(pt["algo"], GRAY)
        mk = "o" if pt["dataset"] == "metaCDN" else "^"
        a1.scatter(pt["paper"], pt["ours"], s=9 if pt["algo"] == "SIEVE" else 6, marker=mk, color=col,
                   alpha=0.9 if pt["algo"] == "SIEVE" else 0.6, edgecolor="none", zorder=3 if pt["algo"] == "SIEVE" else 2)
    lo = min(min(p["paper"], p["ours"]) for p in pts) - 0.02
    hi = max(max(p["paper"], p["ours"]) for p in pts) + 0.02
    a1.plot([lo, hi], [lo, hi], color=INK, linewidth=0.6, linestyle="--", zorder=1)
    a1.set_xlim(lo, hi)
    a1.set_ylim(lo, hi)
    a1.set_xlabel("paper [1], reduction from FIFO")
    a1.set_ylabel("ours")
    algos = ["SIEVE", "ARC", "LIRS", "TwoQ", "CLOCK", "LRU", "B-LRU", "Hyperbolic", "LHD", "TinyLFU", "CACHEUS"]
    for i, al in enumerate(algos):
        r = [abs(p["ours"] - p["paper"]) for p in pts if p["algo"] == al]
        col = NAVY if al == "SIEVE" else odd.get(al, GRAY)
        a2.scatter([max(x, 1e-5) for x in r], [i] * len(r), s=6, color=col, alpha=0.7, edgecolor="none")
    a2.set_xscale("log")
    a2.set_xlim(1e-5, 0.1)
    a2.set_yticks(range(len(algos)), algos, fontsize=5.5)
    a2.invert_yaxis()
    a2.set_xlabel("|ours − paper|")
    a2.axvline(0.003, color=GRAY, linewidth=0.5, linestyle=":")
    fig.tight_layout(w_pad=0.6)
    save(fig, "fig4_scatter")
    return {"points": len(pts)}


def heldout() -> dict:
    """rel against SIEVE for every cell of the three held-out tests."""
    rec = records()
    out = {"test 1, 0.5": {}, "test 1, 0.25": {}, "test 2": {}, "test 3": {}}
    for t in SEALED:
        for f in ("0.001", "0.1"):
            b = rec[(t, f, "base")][2]
            out["test 1, 0.5"].setdefault(f, []).append(rel(b, rec[(t, f, "ghost-fp=0.5")][2]))
            out["test 1, 0.25"].setdefault(f, []).append(rel(b, rec[(t, f, "ghost-fp=0.25")][2]))
    for study, label, pre in (("sealed2", "test 2", "s2_"), ("sealed3", "test 3", "s3_")):
        cells = {}
        for p in glob.glob(str(ROOT / "local_results/closing/runs" / f"{pre}*.json")):
            d = json.loads(Path(p).read_text())
            j = d["job"]
            if j["study"] != study:
                continue
            cells.setdefault((j["trace"], j["fraction"]), {})["g" if j["params"] else "b"] = d["counters"]["n_miss"]
        for (t, f), v in cells.items():
            out[label].setdefault(f, []).append(rel(v["b"], v["g"]))
    return out


def fig_heldout(h: dict) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 2.0), sharey=True)
    cols = {"test 1, 0.5": PURPLES["0.5"], "test 1, 0.25": PURPLE, "test 2": PURPLE, "test 3": PURPLE}
    for ax, f, label in ((axes[0], "0.001", "0.1% cache"), (axes[1], "0.1", "10% cache")):
        for i, (name, by) in enumerate(h.items()):
            vals = sorted(by[f])
            xs = [i + ((k % 9) - 4) * 0.045 for k in range(len(vals))]
            ax.scatter(xs, vals, s=9, color=cols[name], alpha=0.75, edgecolor="none", zorder=3)
            med = st.median(vals)
            ax.plot([i - 0.28, i + 0.28], [med, med], color=ORANGE, linewidth=1.8, zorder=4)
            ax.annotate(f"{med:+.2f}%", (i + 0.3, med), fontsize=5.5, va="center")
            ax.annotate(f"n={len(vals)}", (i, 0), xytext=(0, -3), textcoords="offset points", xycoords=("data", "axes fraction"),
                        ha="center", va="top", fontsize=5.5, color=GRAY)
        ax.axhline(0, color=INK, linewidth=0.8)
        ax.set_yscale("symlog", linthresh=1)
        linear_band(ax, 1, label=(f == "0.1"), where="lower left")
        plain_symlog(ax, [-5, -1, 0, 1, 5, 20])
        ax.set_xticks(range(len(h)), list(h), fontsize=6.5)
        ax.set_xlim(-0.6, len(h) - 0.2)
        ax.set_xlabel(label, labelpad=8)
    axes[0].set_ylabel("% fewer misses than SIEVE")
    fig.tight_layout(w_pad=1.0)
    save(fig, "heldout_tests")


def fig_sweep() -> dict:
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import descriptive_tables as dt
    rows, mod = dt.d4_rows()
    fr = [float(f) for f in mod.FRACTIONS]
    fig, ax = plt.subplots(figsize=(3.4, 2.1))
    out = {}
    style = {"fp0.25": ("ghost 0.25", PURPLE, "o", 0.0), "s3fifo": ("S3-FIFO", ORANGE, "s", -0.04),
             "s3fifod": ("S3FIFOd", NAVY, "^", 0.04)}
    for lab, (name, col, mk, dx) in style.items():
        xs, med, lo, hi = [], [], [], []
        for f, ff in zip(mod.FRACTIONS, fr):
            vals = [r[lab] for r in rows if r["fraction"] == f and r[lab] is not None]
            if len(vals) < len(mod.ORDER):
                continue  # only fractions where every trace has run
            m, a, b, _ = dt.median_ci(vals)
            xs.append(ff * (1 + dx))
            med.append(m)
            lo.append(m - a)
            hi.append(b - m)
        out[lab] = {"fractions": xs, "median": med}
        if xs:
            ax.errorbar(xs, med, yerr=[lo, hi], color=col, marker=mk, markersize=3.5, linewidth=1.1, capsize=1.5,
                        elinewidth=0.6, label=name)
    ax.axhline(0, color=INK, linewidth=0.8)
    ax.set_xscale("log")
    ax.set_xticks(fr, [f"{100 * x:g}%" for x in fr])
    ax.minorticks_off()
    ax.set_yscale("symlog", linthresh=1)
    linear_band(ax, 1, where="lower left")
    plain_symlog(ax, [-1, 0, 1, 5, 20])
    ax.set_xlabel("cache size (share of distinct objects)")
    ax.set_ylabel("median % fewer misses than SIEVE")
    ax.legend(frameon=False, fontsize=6, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, borderaxespad=0.2)
    save(fig, "size_sweep")
    return out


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
    data["fig4_scatter"] = fig4_scatter()
    data["heldout"] = heldout()
    fig_heldout(data["heldout"])
    data["size_sweep"] = fig_sweep()
    (OUT / "figure_data.json").write_text(json.dumps(data, indent=1))
    print(json.dumps(data["share_of_gap"], indent=1))
    print("figures:", sorted(p.name for p in OUT.glob("*.png")))


if __name__ == "__main__":
    main()
