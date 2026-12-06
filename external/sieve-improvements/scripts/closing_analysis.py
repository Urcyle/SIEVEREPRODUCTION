#!/usr/bin/env python3
"""Analysis of the closing studies and the second sealed test, from the run records only.

  python3 -B scripts/closing_analysis.py            # writes local_results/closing/summary.json and prints it

Sections (docs/closing_studies_protocol.md, docs/improvement_protocol.md amendment 14):
  diag       fate of re-admitted objects, per diagnostic run (study 1)
  sealed2    per-cell rel of ghost-fp=0.25 against SIEVE, Rule A and Rule B as worded in protocol section 5
  cacheus    CACHEUS seed spread against the paper's Fig. 4 dots (study 3)
  sampling   reduction from FIFO on sampled copies against the full trace (study 2)
"""
from __future__ import annotations

import csv
import glob
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "local_results/closing/runs"
OUT = ROOT / "local_results/closing"
SIEVE_BASE = {  # saved study-binary SIEVE cells (first sealed set and development), for the diagnostic runs
    ("wiki_2019u", "0.1"): 241747456, ("wiki_2019u", "0.001"): 1714949915,
    ("wiki_2019t", "0.1"): 38736427, ("wiki_2019t", "0.001"): 149403083,
    ("twitter_cluster41_sample10", "0.001"): 89749224, ("twitter_cluster41_sample10", "0.1"): 27743229}
OTHER = ["fifo", "lru", "clock", "arc", "twoq", "lirs", "lhd", "cacheus", "hyperbolic", "blru", "tinylfu"]


def records() -> list[dict]:
    return [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(RUNS / "*.json")))
            if not f.endswith(".failed.json")]


def diag(recs: list[dict]) -> list[dict]:
    rows = []
    for r in recs:
        j = r["job"]
        if j["study"] != "diag":
            continue
        d, m = r["diag"], r["counters"]["n_miss"]
        base = SIEVE_BASE[(j["trace"], j["fraction"])]
        gained = base - m
        rows.append({"trace": j["trace"], "fraction": j["fraction"], "params": j["params"],
                     "reproduces_study_binary": m == j["extra"]["expect_n_miss"], "sieve_misses": base, "misses": m,
                     "rel_pct": round(100 * gained / base, 3), "readmit": d["readmit"],
                     "readmit_per_miss": round(d["readmit"] / m, 4),
                     "redundant_share": round(d["redundant"] / d["readmit"], 6),
                     "rescued_share": round(d["rescued"] / d["readmit"], 6),
                     "wasted_share": round(d["wasted"] / d["readmit"], 6),
                     "rescued_per_wasted": round(d["rescued"] / d["wasted"], 4),
                     "kappa_other_hits_lost_per_wasted": round((d["rescued"] - gained) / d["wasted"], 3)})
    return rows


def sealed2(recs: list[dict]) -> dict:
    cells, others = {}, {}
    for r in recs:
        j = r["job"]
        if j["study"] == "sealed2":
            cells.setdefault((j["trace"], j["fraction"]), {})["base" if not j["params"] else j["params"]] = r["counters"]["n_miss"]
        if j["study"] == "sealed2_cmp":
            others.setdefault((j["trace"], j["fraction"]), {})[j["extra"]["label"]] = r["counters"]["n_miss"]
    # wiki_2016u comparison policies: the replication's saved runs at the same capacities (amendment 14a)
    for row in csv.DictReader((ROOT / "local_results/wiki_2016u_extension/wiki_2016u_extension.csv").open()):
        lab = {"tinylfu_snapshot": "tinylfu"}.get(row["policy"], row["policy"])
        if lab in OTHER:
            others.setdefault(("wiki_2016u", row["capacity_fraction"]), {})[lab] = int(row["misses"])
    per = []
    for key, c in sorted(cells.items()):
        if "base" not in c or "ghost-fp=0.25" not in c:
            continue
        o = others.get(key, {})
        # SIEVE trails the best other policy if any measured policy beats it; if none of the measured ones does, the
        # answer is known only when all eleven were measured.
        best = min(o.values()) if o else None
        trails = (c["base"] > best) if best is not None and (c["base"] > best or len(o) == len(OTHER)) else None
        per.append({"trace": key[0], "fraction": key[1], "sieve": c["base"], "ghost": c["ghost-fp=0.25"],
                    "rel_pct": round(100 * (c["base"] - c["ghost-fp=0.25"]) / c["base"], 3),
                    "comparison_policies": len(o), "best_other": best,
                    "best_other_policy": min(o, key=o.get) if best is not None else None,
                    "missing_policies": sorted(set(OTHER) - set(o)), "sieve_trails_best": trails})
    out = {"cells": per, "n_cells": len(per)}
    if not per:
        return out
    small = [p["rel_pct"] for p in per if p["fraction"] == "0.001"]
    large = [p["rel_pct"] for p in per if p["fraction"] == "0.1"]
    allc = small + large
    losses = sum(v < 0 for v in allc)
    a = {"1_median_small_ge_2": statistics.median(small) >= 2.0 if small else None,
         "2_median_large_ge_0": statistics.median(large) >= 0.0 if large else None,
         "3_mean_positive_each_size": (statistics.fmean(small) > 0 and statistics.fmean(large) > 0) if small and large else None,
         "4_no_cell_below_minus2": min(allc) >= -2.0,
         "5_losses_at_most_quarter": losses <= len(allc) / 4,
         "6_cost_reported": True}
    trails = [p["sieve_trails_best"] for p in per]
    b4 = None if any(t is None for t in trails) else losses < sum(trails)
    b = {"1_median_small_ge_1": statistics.median(small) >= 1.0 if small else None,
         "2_mean_small_positive": statistics.fmean(small) > 0 if small else None,
         "3_no_cell_below_minus3": min(allc) >= -3.0,
         "4_fewer_losses_than_sieve_trailing_cells": b4}
    out.update({"median_small": round(statistics.median(small), 3) if small else None,
                "median_large": round(statistics.median(large), 3) if large else None,
                "mean_small": round(statistics.fmean(small), 3) if small else None,
                "mean_large": round(statistics.fmean(large), 3) if large else None,
                "worst": round(min(allc), 3), "losses": losses,
                "sieve_trailing_cells": sum(t for t in trails if t) if b4 is not None else None,
                "rule_a": a, "rule_a_pass": all(v is True for v in a.values()),
                "rule_b": b, "rule_b_pass": all(v is True for v in b.values()),
                # incomplete only if no measured condition already fails it
                "rule_b_incomplete": b4 is None and not any(v is False for v in b.values())})
    return out


def cacheus(recs: list[dict]) -> dict:
    fifo = {("wiki_2019t", "0.001"): 169248528, ("wiki_2019t", "0.1"): 55470573,
            ("wiki_2016u", "0.001"): 1623588908, ("wiki_2016u", "0.1"): 304789620}
    ours42 = {("wiki_2019t", "0.001"): 0.0780, ("wiki_2019t", "0.1"): 0.2908, ("wiki_2016u", "0.001"): 0.1330}
    dots: dict = {}
    for r in csv.DictReader((ROOT / "config/paper_fig4_points.csv").open()):
        if r["dataset"] == "wiki" and r["algo"] == "CACHEUS":
            dots.setdefault({"small": "0.001", "large": "0.1"}[r["size_label"]], []).append(float(r["value"]))
    vals: dict = {}
    for r in recs:
        j = r["job"]
        if j["study"] == "cacheus_seeds":
            k = (j["trace"], j["fraction"])
            vals.setdefault(k, {})[j["seed"]] = (fifo[k] - r["counters"]["n_miss"]) / fifo[k]
    out = {}
    for k, v in sorted(vals.items()):
        lo, hi = min(v.values()), max(v.values())
        near = min(dots[k[1]], key=lambda p: max(lo - p, p - hi, 0))
        out[f"{k[0]}|{k[1]}"] = {"seeds": len(v), "per_seed": {s: round(x, 4) for s, x in sorted(v.items())},
                                 "min": round(lo, 4), "max": round(hi, 4), "nearest_paper_dot": near,
                                 "distance_outside_range": round(max(lo - near, near - hi, 0), 4),
                                 "our_seed42_value": ours42.get(k),
                                 "explained_by_seed": lo - 0.002 <= near <= hi + 0.002}
    return out


def full_trace_reductions() -> dict:
    """SIEVE and other policies' reduction from FIFO on the full Twitter traces, from the replication's records."""
    srcs = ["online_baselines_public_extension/public_twelve_subset.csv",
            "online_baselines_cluster26_extension/cluster26_0p1pct_thirteen_policy.csv",
            "online_baselines_cluster45_extension/cluster45_0p1pct_thirteen_policy.csv",
            "online_baselines_cluster53_extension/cluster53_0p1pct_thirteen_policy.csv",
            "twitter_full_remaining/twitter_full_remaining.csv"]
    miss: dict = {}
    for s in srcs:
        for r in csv.DictReader((ROOT / "local_results" / s).open()):
            t = r.get("trace") or r.get("workload")
            if not t or not t.startswith("twitter_cluster"):
                continue
            pol = {"tinylfu_snapshot": "tinylfu"}.get(r["policy"], r["policy"])
            miss.setdefault((t, r["capacity_fraction"]), {}).setdefault(pol, int(r["misses"]))
    return miss


def spearman(a: list[float], b: list[float]) -> float:
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        i = 0
        while i < len(v):
            j = i
            while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
                j += 1
            for k in range(i, j + 1):
                r[order[k]] = (i + j) / 2
            i = j + 1
        return r
    ra, rb = ranks(a), ranks(b)
    ma, mb = statistics.fmean(ra), statistics.fmean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return num / den if den else float("nan")


def sampling(recs: list[dict]) -> dict:
    full = full_trace_reductions()
    samp: dict = {}
    for r in recs:
        j = r["job"]
        if j["study"] == "sampling":
            samp.setdefault((j["extra"]["cluster"], j["extra"]["rate"], j["fraction"]), {})[j["extra"]["label"]] = r["counters"]["n_miss"]
    rows, out = [], {}
    for (c, rate, fr), m in sorted(samp.items()):
        f = full.get((f"twitter_cluster{c}", fr), {})
        if "fifo" not in m or "fifo" not in f:
            continue
        for pol in m:
            if pol == "fifo" or pol not in f:
                continue
            # the paper's metric, (FIFO - policy) / max(FIFO, policy), as the replication's union means use it
            rs = (m["fifo"] - m[pol]) / max(m["fifo"], m[pol])
            rf = (f["fifo"] - f[pol]) / max(f["fifo"], f[pol])
            rows.append({"cluster": c, "rate": rate, "fraction": fr, "policy": pol, "sample": round(rs, 4),
                         "full": round(rf, 4), "diff": round(rs - rf, 4)})
    # sampled clusters in the replication's Twitter union (closing_studies_protocol.md, correction of 10:30 MST)
    union = {"0.1": {"n": 47, "sample100": 8, "sample10": 12}, "0.001": {"n": 48, "sample100": 8, "sample10": 11}}
    for rate in ("sample100", "sample10"):
        for fr in ("0.001", "0.1"):
            sel = [r for r in rows if r["rate"] == rate and r["fraction"] == fr]
            sv = {r["cluster"]: r["diff"] for r in sel if r["policy"] == "sieve"}
            if not sv:
                continue
            rhos = {}
            for c in sorted({r["cluster"] for r in sel}):
                cr = [r for r in sel if r["cluster"] == c]
                if len(cr) >= 5:
                    rhos[c] = round(spearman([r["sample"] for r in cr], [r["full"] for r in cr]), 3)
            mean_sv = statistics.fmean(sv.values())
            out[f"{rate}|{fr}"] = {"clusters": len(sv), "sieve_diff_per_cluster": sv,
                                   "sieve_mean_diff": round(mean_sv, 4),
                                   "all_policies_mean_abs_diff": round(statistics.fmean(abs(r["diff"]) for r in sel), 4),
                                   "spearman_per_cluster": rhos,
                                   "union_mean_shift_if_bias_holds": round(mean_sv * union[fr][rate] / union[fr]["n"], 4)}
    (OUT / "sampling_rows.csv").write_text("")
    with (OUT / "sampling_rows.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=["cluster", "rate", "fraction", "policy", "sample", "full", "diff"])
        w.writeheader()
        w.writerows(rows)
    return out


def main() -> None:
    recs = records()
    out = {"diag": diag(recs), "sealed2": sealed2(recs), "cacheus": cacheus(recs), "sampling": sampling(recs)}
    (OUT / "summary.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
