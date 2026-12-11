#!/usr/bin/env python3
"""Descriptive tables for amendment 15: D3 (S3-FIFO, S3FIFOd, TwoQ on every earlier cell), D4 (cache-size sweep),
with D6 intervals on every median.

  python3 -B scripts/descriptive_tables.py d3|d4 [--csv OUT]

All values are rel = (SIEVE misses - policy misses) / SIEVE misses x 100, so positive means fewer misses than SIEVE,
and "ghost better than P" means rel(ghost) > rel(P) on the same cell. The ghost's rel on the panel comes from
local_results/improvement/review_20261206/consistency_corrected.csv, rounded there to 0.001 percentage points; the
other sets use miss counts. Nothing here enters a verdict.
"""
import csv
import glob
import importlib.util
import json
import math
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "local_results/closing/runs"


def median_ci(xs: list, conf: float = 0.95):
    """D6: two-sided order-statistic interval for the median (distribution-free). n < 6 gives min-max, labelled."""
    xs = sorted(xs)
    n = len(xs)
    if n == 0:
        return None
    if n < 6:
        return st.median(xs), xs[0], xs[-1], "min-max"
    alpha = (1 - conf) / 2
    k = 0
    cdf = 0.0
    while True:  # largest k with P(B < k) <= alpha, B ~ Binomial(n, 1/2); interval is [x_(k), x_(n-k+1)], 1-based
        p = math.comb(n, k) / 2**n
        if cdf + p > alpha:
            break
        cdf += p
        k += 1
    k = max(k, 1)
    return st.median(xs), xs[k - 1], xs[n - k], f"{100 * (1 - 2 * cdf):.1f}%"


def rel(sieve: float, x: float) -> float:
    return (sieve - x) / sieve * 100


def fmt(ci) -> str:
    if ci is None:
        return "n/a"
    m, lo, hi, lab = ci
    return f"{m:+.2f}% [{lo:+.2f}, {hi:+.2f}] ({lab})"


def ghost_rel_by_cell() -> dict:
    """(set, trace, fraction) -> ghost-fp=0.25 rel, for every earlier cell."""
    out = {}
    base, ghost = {}, {}
    for p in glob.glob(str(ROOT / "local_results/improvement/runs/*/complete.json")):
        d = json.loads(Path(p).read_text())
        s = d["spec"]
        key = (s["trace"], str(s["fraction"]))
        if not s.get("eviction_params"):
            base[key] = d["counters"]["n_miss"]
        elif s["eviction_params"] == "ghost-fp=0.25":
            ghost[key] = d["counters"]["n_miss"]
    for k in ghost:
        if k in base:
            out[k] = rel(base[k], ghost[k])
    for p in glob.glob(str(RUNS / "s2_*_base.json")):
        b = json.loads(Path(p).read_text())
        g = json.loads(Path(p.replace("_base.json", "_fp0.25.json")).read_text())
        out[(b["job"]["trace"], b["job"]["fraction"])] = rel(b["counters"]["n_miss"], g["counters"]["n_miss"])
    for r in csv.DictReader((ROOT / "local_results/improvement/review_20261206/consistency_corrected.csv").open()):
        out[("panel:" + r["trace"], r["fraction"])] = float(r["ghost-fp=0.25"])
    return out


def d3_rows() -> tuple[list, int]:
    """One row per (earlier cell, comparison policy): its reduction against SIEVE and the ghost's on that cell."""
    ghost = ghost_rel_by_cell()
    cells = {}
    for p in glob.glob(str(RUNS / "d3_*.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        e = j["extra"]
        key = (e["set"], j["trace"], j["fraction"])
        cells.setdefault(key, {})[e["label"]] = rel(e["sieve_n_miss"], d["counters"]["n_miss"])
    rows = []
    for (s, t, f), pol in cells.items():
        g = ghost.get(("panel:" + t if s == "panel" else t, f))
        for lab, r in pol.items():
            rows.append(dict(set=s, trace=t, fraction=f, policy=lab, rel=r, ghost_rel=g))
    return rows, len(cells)


def d3(csv_out=None) -> None:
    rows, n_cells = d3_rows()
    print(f"D3: {len(rows)} policy cells over {n_cells} earlier cells (of 100)")
    for s in ("dev", "sealed1", "sealed2", "panel", "all"):
        for f in ("0.001", "0.1"):
            for lab in ("s3fifo", "s3fifod", "twoq"):
                sel = [r for r in rows if (s == "all" or r["set"] == s) and r["fraction"] == f and r["policy"] == lab]
                if not sel:
                    continue
                xs = [r["rel"] for r in sel]
                pairs = [r for r in sel if r["ghost_rel"] is not None]
                gb = sum(1 for r in pairs if r["ghost_rel"] > r["rel"])
                gap = [r["ghost_rel"] - r["rel"] for r in pairs]
                print(f"  {s:8s} {f:6s} {lab:8s} n={len(xs):3d} vs SIEVE {fmt(median_ci(xs))} worst {min(xs):+.2f}%"
                      f" | ghost better {gb}/{len(pairs)}, ghost-minus-policy {fmt(median_ci(gap))}")
    if csv_out:
        with open(csv_out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(sorted(rows, key=lambda r: (r["set"], r["trace"], r["fraction"], r["policy"])))


def d4_module():
    spec = importlib.util.spec_from_file_location("d4_jobs", ROOT / "scripts/d4_jobs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def d4(csv_out=None) -> None:
    rows, mod = d4_rows()
    _d4_print(rows, mod, csv_out)


def d4_rows():
    """One row per (trace, fraction): rel against SIEVE for fifo, fp0.25, s3fifo, s3fifod (None if not yet run)."""
    spec = importlib.util.spec_from_file_location("d4_jobs", ROOT / "scripts/d4_jobs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    miss = {}  # (trace, fraction, label) -> misses or ("rel", value)
    for p in glob.glob(str(RUNS / "d4_*.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        miss[(j["trace"], j["fraction"], j["extra"]["label"])] = d["counters"]["n_miss"]
    # existing cells at 0.001 and 0.1 (amendment 15: not re-run)
    imp = {}
    for p in glob.glob(str(ROOT / "local_results/improvement/runs/*/complete.json")):
        d = json.loads(Path(p).read_text())
        s = d["spec"]
        lab = {None: "sieve", "": "sieve", "ghost-fp=0.25": "fp0.25"}.get(s.get("eviction_params"))
        if lab:
            imp[(s["trace"], str(s["fraction"]), lab)] = d["counters"]["n_miss"]
    d3m = {}
    for p in glob.glob(str(RUNS / "d3_*.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        d3m[(j["trace"], j["fraction"], j["extra"]["label"])] = d["counters"]["n_miss"]
        d3m[(j["trace"], j["fraction"], "sieve")] = j["extra"]["sieve_n_miss"]
    panel = {(r["trace"], r["fraction"]): r for r in
             csv.DictReader((ROOT / "local_results/improvement/review_20261206/consistency_corrected.csv").open())}
    rows = []
    for name in mod.ORDER:
        src = mod.RUN_LABEL.get(name) or mod.PANEL[name]
        for f in mod.FRACTIONS:
            def get(lab):
                if (name, f, lab) in miss:
                    return miss[(name, f, lab)]
                # The panel's own run records are at the original, uncorrected capacities; panel SIEVE and ghost
                # values come only from consistency_corrected.csv (below), and its S3-FIFO cells from D3.
                if lab in ("sieve", "fp0.25") and name not in mod.PANEL and (src, f, lab) in imp:
                    return imp[(src, f, lab)]
                if (src, f, lab) in d3m:
                    return d3m[(src, f, lab)]
                return None
            sv = get("sieve")
            if sv is None and name in mod.PANEL and (src, f) in panel:
                sv = int(panel[(src, f)]["sieve_miss"])
            row = dict(trace=name, fraction=f, sieve_miss=sv)
            for lab in ("fifo", "fp0.25", "s3fifo", "s3fifod"):
                m = get(lab)
                if lab == "fp0.25" and m is None and name in mod.PANEL and (src, f) in panel:
                    row[lab] = float(panel[(src, f)]["ghost-fp=0.25"])
                else:
                    row[lab] = None if (m is None or sv is None) else rel(sv, m)
            rows.append(row)
    return rows, mod


def _d4_print(rows, mod, csv_out=None) -> None:
    print("D4: rel vs SIEVE (%), '-' = not yet run")
    print(f"  {'trace':20s} {'frac':6s} " + " ".join(f"{x:>8s}" for x in ("fifo", "fp0.25", "s3fifo", "s3fifod")))
    for r in rows:
        print(f"  {r['trace']:20s} {r['fraction']:6s} " +
              " ".join(f"{r[x]:+8.2f}" if r[x] is not None else f"{'-':>8s}"
                       for x in ("fifo", "fp0.25", "s3fifo", "s3fifod")))
    for f in mod.FRACTIONS:
        for lab in ("fp0.25", "s3fifo", "s3fifod"):
            xs = [r[lab] for r in rows if r["fraction"] == f and r[lab] is not None]
            if xs:
                print(f"  median over traces {f:6s} {lab:8s} n={len(xs)} {fmt(median_ci(xs))}")
    if csv_out:
        with open(csv_out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def d5(csv_out=None) -> None:
    """D5: where the hand evicts. Shares are of all evictions; rank is the victim's position from the head over the
    number of cached objects (0 = newest)."""
    rows = []
    for p in sorted(glob.glob(str(RUNS / "d5_*.json"))):
        d = json.loads(Path(p).read_text())
        j, h = d["job"], d["hand_rank"]
        e = h["evictions"]
        rows.append(dict(trace=j["trace"], fraction=j["fraction"], policy="ghost" if j.get("params") else "sieve",
                         n_miss=d["counters"]["n_miss"], evictions=int(e),
                         young1=round(100 * h["young1"] / e, 2), young5=round(100 * h["young5"] / e, 2),
                         young10=round(100 * h["young10"] / e, 2), young50=round(100 * h["young50"] / e, 2),
                         mean_rank=round(h["rank_sum"] / e, 3), never_hit=round(100 * h["nohit"] / e, 1)))
    print(f"D5: {len(rows)} of 10 runs")
    print(f"  {'trace':30s} {'frac':6s} {'policy':6s} {'young1%':>8s} {'young10%':>9s} {'rank':>6s} {'no-hit%':>8s}")
    for r in rows:
        print(f"  {r['trace']:30s} {r['fraction']:6s} {r['policy']:6s} {r['young1']:8.2f} {r['young10']:9.2f}"
              f" {r['mean_rank']:6.3f} {r['never_hit']:8.1f}")
    if csv_out:
        with open(csv_out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def d2(csv_out=None) -> None:
    """D2: sized runs. rel against sized SIEVE on byte misses and on object misses, per trace and cache size
    (B = 0.1% and 10% of footprint bytes). Meta CDN rows are listed but flagged: their size field saturates."""
    cells = {}
    for p in glob.glob(str(RUNS / "d2_*.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        cells.setdefault((j["trace"], j["fraction"]), {})[j["extra"]["label"]] = (
            d["counters"]["n_miss_byte"], d["counters"]["n_miss"], j["extra"].get("saturated_requests", 0),
            j["extra"].get("group", ""))
    rows = []
    for (t, f), v in sorted(cells.items()):
        if "sieve" not in v:
            continue
        sb, so = v["sieve"][0], v["sieve"][1]
        row = dict(trace=t, fraction=f, group=v["sieve"][3], saturated_requests=v["sieve"][2])
        for lab in ("fp0.25", "s3fifo", "s3fifod"):
            row[f"{lab}_byte"] = round(rel(sb, v[lab][0]), 3) if lab in v else None
            row[f"{lab}_obj"] = round(rel(so, v[lab][1]), 3) if lab in v else None
        rows.append(row)
    print(f"D2: {len(rows)} cells with a SIEVE run; rel vs sized SIEVE (%), byte / object")
    for r in rows:
        print(f"  {r['trace']:22s} {r['fraction']:6s} {r['group']:8s} sat={r['saturated_requests']:<8} " + "  ".join(
            f"{lab} {r[lab + '_byte']:+.2f}/{r[lab + '_obj']:+.2f}" if r[lab + "_byte"] is not None else f"{lab} -"
            for lab in ("fp0.25", "s3fifo", "s3fifod")))
    if csv_out and rows:
        with open(csv_out, "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)


def selftest(_=None) -> None:
    m, lo, hi, lab = median_ci(list(range(1, 25)))  # n=24: P(B<=6)=0.0113, so k=7 and coverage 97.7%
    assert (lo, hi) == (7, 18) and lab == "97.7%", (lo, hi, lab)
    m, lo, hi, lab = median_ci([1, 2, 3])
    assert (lo, hi, lab) == (1, 3, "min-max")
    print("selftest ok")


if __name__ == "__main__":
    out = sys.argv[sys.argv.index("--csv") + 1] if "--csv" in sys.argv else None
    {"d2": d2, "d3": d3, "d4": d4, "d5": d5, "selftest": selftest}[sys.argv[1]](out)
