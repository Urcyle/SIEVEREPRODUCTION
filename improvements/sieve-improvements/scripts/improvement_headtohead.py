#!/usr/bin/env python3
"""Compare our two improvements and the published baselines on identical cells.

The study has three series that must be judged on the same trace, size and control:

* `ghost-ratio=g` — round one's SIEVE-G: an exact-ID FIFO ghost, 8 bytes plus a hash entry per remembered id
* `ghost-fp=g`    — round two: a 32-bit fingerprint table, 4 bytes plus one flag per entry
* `policy:s3fifo`, `policy:2q` — published policies, run as policies rather than as SIEVE parameters

Every row is read from a saved `complete.json`, and all series are relative to the same plain-SIEVE control
of that trace and size, so the comparison is like for like.

  python3 -B scripts/improvement_headtohead.py table
  python3 -B scripts/improvement_headtohead.py plot
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
from pathlib import Path
import statistics

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/improvement"
FAMILY = {
    "meta_reag": "Meta CDN", "meta_rprn": "Meta CDN", "meta_rnha": "Meta CDN",
    "wiki_2016u": "Wiki", "wiki_2019t": "Wiki", "wiki_2019u": "Wiki",
    "tencent_photo1": "Tencent", "tencent_photo2": "Tencent",
}

LABEL = {
    "ghost-ratio=0.25": "SIEVE-G 0.25 (exact IDs)",
    "ghost-ratio=0.5": "SIEVE-G 0.5 (exact IDs)",
    "ghost-fp=0.25": "ghost-fp 0.25",
    "ghost-fp=0.5": "ghost-fp 0.5",
    "policy:s3fifo": "S3-FIFO (published)",
    "policy:2q": "TwoQ (published)",
    "base": "SIEVE",
}


def load() -> dict[tuple[str, str], dict[str, int]]:
    """{(trace, fraction): {config: n_miss}} from every completed record."""
    cells: dict[tuple[str, str], dict[str, int]] = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        key = (spec["trace"], spec["fraction"])
        config = spec["eviction_params"] or "base"
        # A repeated config on the same cell can only be a re-run; keep the first and never average, so a
        # row always traces to exactly one saved run.
        cells.setdefault(key, {}).setdefault(config, record["counters"]["n_miss"])
    return cells


def table() -> list[dict]:
    cells = load()
    rows = []
    for (trace, fraction), configs in sorted(cells.items()):
        base = configs.get("base")
        if not base:
            continue
        for config, misses in sorted(configs.items()):
            if config == "base":
                continue
            rows.append({"trace": trace, "family": FAMILY.get(trace, "Twitter"),
                         "fraction": fraction, "config": config,
                         "label": LABEL.get(config, config),
                         "n_miss_base": base, "n_miss": misses,
                         "rel_pct": round((base - misses) / base * 100.0, 4)})
    return rows


def write_csv(rows: list[dict]) -> Path:
    path = OUT / "headtohead.csv"
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def summary(rows: list[dict]) -> None:
    groups: dict[tuple[str, str], list[dict]] = {}
    for row in rows:
        groups.setdefault((row["config"], row["fraction"]), []).append(row)
    print(f"{'configuration':30s}{'size':7s}{'n':>3s}{'median':>9s}{'mean':>9s}{'worst':>9s}"
          f"{'wins':>6s}{'losses':>7s}")
    for (config, fraction), group in sorted(groups.items()):
        values = [g["rel_pct"] for g in group]
        wins = sum(1 for v in values if v > 0)
        losses = sum(1 for v in values if v < 0)
        print(f"{LABEL.get(config, config):30s}{fraction:7s}{len(group):3d}"
              f"{statistics.median(values):+9.3f}{statistics.fmean(values):+9.3f}"
              f"{min(values):+9.3f}{wins:6d}{losses:7d}")
    print()
    # Direct comparisons on cells where both ran. This is the question the head-to-head exists for.
    # Round one against round two, round two against the published policies, and round one against the
    # published policies — the last pair matters because judging only round two would under-state what the
    # better of our two ghosts does.
    pairs = [("ghost-ratio=0.25", "ghost-fp=0.25"), ("ghost-ratio=0.5", "ghost-fp=0.5"),
             ("ghost-fp=0.5", "policy:s3fifo"), ("ghost-fp=0.25", "policy:s3fifo"),
             ("ghost-ratio=0.5", "policy:s3fifo"), ("ghost-ratio=0.25", "policy:s3fifo"),
             ("ghost-fp=0.5", "policy:2q"), ("ghost-ratio=0.5", "policy:2q"),
             ("policy:s3fifo", "policy:2q")]
    by_cell: dict[tuple[str, str], dict[str, int]] = {}
    for row in rows:
        by_cell.setdefault((row["trace"], row["fraction"]), {})[row["config"]] = row["n_miss"]
    for first, second in pairs:
        shared = [(cell, values) for cell, values in by_cell.items()
                  if first in values and second in values]
        if not shared:
            continue
        better = sum(1 for _, v in shared if v[first] < v[second])
        worse = sum(1 for _, v in shared if v[first] > v[second])
        deltas = [(v[second] - v[first]) / v[second] * 100.0 for _, v in shared]
        print(f"{LABEL.get(first, first)} vs {LABEL.get(second, second)}: "
              f"{len(shared)} shared cells, better on {better}, worse on {worse}, "
              f"median delta {statistics.median(deltas):+.3f}%")


def where_it_shines(rows: list[dict]) -> None:
    """Per-family and per-trace profile of each series.

    A single pooled median hides the question this study is actually asking: which mechanism wins on which
    workload, and why. Reductions are relative to plain SIEVE on the same cell, so every column is comparable
    across families, and the last two columns say how often the series is the best of everything measured.
    """
    series = [c for c in ("ghost-ratio=0.25", "ghost-ratio=0.5", "ghost-fp=0.25", "ghost-fp=0.5",
                          "policy:s3fifo", "policy:2q") if any(r["config"] == c for r in rows)]
    by_cell: dict[tuple[str, str], dict[str, float]] = {}
    meta: dict[tuple[str, str], str] = {}
    for row in rows:
        by_cell.setdefault((row["trace"], row["fraction"]), {})[row["config"]] = row["rel_pct"]
        meta[(row["trace"], row["fraction"])] = row["family"]

    print(f"{'family':10s}{'series':26s}{'cells':>6s}{'median':>9s}{'mean':>9s}"
          f"{'best-of-all':>12s}")
    for family in ("Meta CDN", "Meta KV", "Wiki", "Twitter", "Tencent"):
        for config in series:
            values = [v[config] for cell, v in by_cell.items()
                      if meta[cell] == family and config in v]
            if not values:
                continue
            best = 0
            for cell, v in by_cell.items():
                if meta[cell] != family or config not in v:
                    continue
                if v[config] >= max(x for x in v.values()):
                    best += 1
            print(f"{family:10s}{LABEL.get(config, config):26s}{len(values):6d}"
                  f"{statistics.median(values):+9.3f}{statistics.fmean(values):+9.3f}"
                  f"{best:>7d}/{len(values):<4d}")
    print()
    print("Per trace (median over the two cache sizes, % reduction vs plain SIEVE):")
    traces = sorted({cell[0] for cell in by_cell})
    print(f"{'trace':24s}" + "".join(f"{LABEL.get(c, c).split()[0][:9]:>11s}" for c in series))
    for trace in traces:
        cells = [cell for cell in by_cell if cell[0] == trace]
        line = f"{trace:24s}"
        for config in series:
            values = [by_cell[cell][config] for cell in cells if config in by_cell[cell]]
            line += f"{statistics.median(values):>10.3f} " if values else f"{'--':>10s} "
        print(line)


def plot(rows: list[dict]) -> list[Path]:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    wanted = ["ghost-ratio=0.25", "ghost-fp=0.25", "ghost-fp=0.5", "policy:s3fifo", "policy:2q"]
    present = [w for w in wanted if any(r["config"] == w for r in rows)]
    if not present:
        return []
    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.6), sharey=True)
    for axis, fraction in zip(axes, ("0.001", "0.1")):
        data = [[r["rel_pct"] for r in rows if r["config"] == config and r["fraction"] == fraction]
                for config in present]
        keep = [(config, values) for config, values in zip(present, data) if values]
        if not keep:
            continue
        axis.boxplot([values for _, values in keep],
                     tick_labels=[LABEL.get(config, config).replace(" (published)", " published")
                                  .replace(" (exact IDs)", " exact IDs") for config, _ in keep],
                     widths=0.6, medianprops={"color": "black"}, flierprops={"markersize": 2})
        axis.axhline(0, color="black", linewidth=0.8, linestyle="--")
        axis.set_title(f"{'0.1%' if fraction == '0.001' else '10%'} cache", fontsize=9)
        axis.tick_params(axis="x", labelrotation=30, labelsize=7)
        axis.tick_params(labelsize=8)
        axis.grid(alpha=0.25, linewidth=0.5, axis="y")
    axes[0].set_ylabel("miss reduction vs SIEVE (%)", fontsize=8)
    fig.suptitle("Our two improvements head to head, against published baselines", fontsize=10)
    fig.tight_layout()
    written = []
    for suffix in ("png", "svg", "pdf"):
        path = OUT / f"fig_headtohead.{suffix}"
        fig.savefig(path, dpi=200)
        written.append(path)
    plt.close(fig)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["table", "plot"])
    args = parser.parse_args()
    rows = table()
    if not rows:
        raise SystemExit("no comparison cells yet")
    print(f"wrote {write_csv(rows).relative_to(ROOT)} ({len(rows)} rows)")
    summary(rows)
    where_it_shines(rows)
    if args.action == "plot":
        for path in plot(rows):
            print(f"wrote {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
