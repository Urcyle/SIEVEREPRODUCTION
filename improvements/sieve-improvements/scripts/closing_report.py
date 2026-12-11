#!/usr/bin/env python3
"""Write docs/closing_studies_results.md from local_results/closing/summary.json (run closing_analysis.py first).

  python3 -B scripts/closing_analysis.py > /dev/null && python3 -B scripts/closing_report.py

Every number in the document comes from summary.json; the prose states only what those numbers show.
"""
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
S = json.loads((ROOT / "local_results/closing/summary.json").read_text())
FR = {"0.001": "0.1%", "0.1": "10%"}


def sealed2() -> list[str]:
    s = S["sealed2"]
    a_fail = [k.split("_")[0] for k, v in s["rule_a"].items() if v is False]
    b_fail = [k.split("_")[0] for k, v in s["rule_b"].items() if v is False]
    out = ["## Second sealed test of `ghost-fp=0.25` (improvement protocol, amendments 14, 14a, 14b)", "",
           f"{s['n_cells']} cells. Median {s['median_small']:+.3f}% at 0.1% and {s['median_large']:+.3f}% at 10%; mean "
           f"{s['mean_small']:+.3f}% and {s['mean_large']:+.3f}%; worst cell {s['worst']:+.3f}%; {s['losses']} losing "
           f"cell(s). **Rule A: {'PASS' if s['rule_a_pass'] else 'FAIL'}** (fails condition {', '.join(a_fail) or '-'}). "
           f"**Rule B: {'PASS' if s['rule_b_pass'] else 'FAIL'}** (fails condition {', '.join(b_fail) or '-'}; condition 4 "
           "not evaluated because condition 1 already decides it, amendment 14b).", "",
           "`best other` is the best of the eleven comparison policies run on that cell (seed 42); `SIEVE behind` is "
           "(SIEVE − best) / SIEVE, so a negative value means SIEVE beats every policy run. Blank where the comparison "
           "runs were not made (Twitter, amendment 14b) or are incomplete.", "",
           "| trace | cache | SIEVE misses | ghost misses | rel | policies run | best other | SIEVE behind |",
           "|---|---|---|---|---|---|---|---|"]
    for c in sorted(s["cells"], key=lambda c: (c["trace"], c["fraction"])):
        full = c["comparison_policies"] == 11
        behind = f"{100 * (c['sieve'] - c['best_other']) / c['sieve']:+.2f}%" if full else ""
        out.append(f"| `{c['trace']}` | {FR[c['fraction']]} | {c['sieve']:,} | {c['ghost']:,} | {c['rel_pct']:+.3f}% | "
                   f"{c['comparison_policies']} | {c['best_other_policy'] if full else ''} | {behind} |")
    return out + [""]


def diag() -> list[str]:
    out = ["## Study 1: fate of re-admitted objects", "",
           "Every run must reproduce the study binary's miss count exactly; the column says whether it did.", "",
           "| trace | cache | table | reproduces | rel | re-admits / miss | redundant | rescued | wasted | rescued / wasted | κ |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for d in sorted(S["diag"], key=lambda d: (d["trace"], d["fraction"], d["params"])):
        out.append(f"| `{d['trace']}` | {FR[d['fraction']]} | {d['params'].split('=')[1]} | "
                   f"{'yes' if d['reproduces_study_binary'] else '**no**'} | {d['rel_pct']:+.3f}% | {d['readmit_per_miss']} | "
                   f"{100 * d['redundant_share']:.1f}% | {100 * d['rescued_share']:.1f}% | {100 * d['wasted_share']:.1f}% | "
                   f"{d['rescued_per_wasted']} | {d['kappa_other_hits_lost_per_wasted']} |")
    get = {(d["trace"], d["fraction"], d["params"]): d for d in S["diag"]}
    u = get[("wiki_2019u", "0.1", "ghost-fp=0.5")]["rescued_per_wasted"]
    t = get[("wiki_2019t", "0.1", "ghost-fp=0.5")]["rescued_per_wasted"]
    tw = get[("twitter_cluster41_sample10", "0.001", "ghost-fp=0.5")]["rescued_per_wasted"]
    ok = u < t and u < tw
    out += ["", f"**Pre-stated hypothesis: {'supported' if ok else 'not supported'}.** Rescued per wasted at `0.5`: "
            f"`wiki_2019u` 10% {u}, `wiki_2019t` 10% {t}, `twitter_cluster41_sample10` 0.1% {tw}. The hypothesis needed "
            "the first to be lower than both others.", ""]
    return out


def sampling() -> list[str]:
    out = ["## Study 2: sampled copies against the full Twitter traces", "",
           "Reduction from FIFO is the paper's metric, (FIFO − policy) / max(FIFO, policy), as in the replication's union means. "
           "Difference = reduction on the sampled copy minus on the full trace (positive: the sample makes the "
           "policy look better against FIFO). Union shift = mean SIEVE difference × sampled clusters at that rate in the "
           "replication's union / clusters in the union (8 of 47/48 at 1-in-100; 12 of 47 and 11 of 48 at 1-in-10).", "",
           "| rate | cache | clusters | SIEVE difference per cluster | SIEVE mean | all policies mean abs. | mean rank corr. | union shift |",
           "|---|---|---|---|---|---|---|---|"]
    for k, v in S["sampling"].items():
        rate, fr = k.split("|")
        per = ", ".join(f"{c}: {d:+.4f}" for c, d in v["sieve_diff_per_cluster"].items())
        rho = statistics.fmean(v["spearman_per_cluster"].values())
        out.append(f"| {rate} | {FR[fr]} | {v['clusters']} | {per} | {v['sieve_mean_diff']:+.4f} | "
                   f"{v['all_policies_mean_abs_diff']:.4f} | {rho:.2f} | {v['union_mean_shift_if_bias_holds']:+.4f} |")
    return out + [""]


def cacheus() -> list[str]:
    out = ["## Study 3: CACHEUS seed spread against the paper's Fig. 4 dots", "",
           "Explained by seed if the paper's nearest dot lies within the seeds' min-max widened by 0.002 on each side.", "",
           "| trace | cache | seeds | per-seed reduction from FIFO | min-max | nearest paper dot | outside range by | our seed 42 | verdict |",
           "|---|---|---|---|---|---|---|---|---|"]
    for k, v in S["cacheus"].items():
        tr, fr = k.split("|")
        per = ", ".join(f"{x:.4f}" for x in v["per_seed"].values())
        out.append(f"| `{tr}` | {FR[fr]} | {v['seeds']} | {per} | {v['min']:.4f}-{v['max']:.4f} | {v['nearest_paper_dot']} | "
                   f"{v['distance_outside_range']:.4f} | {v['our_seed42_value']} | "
                   f"{'explained by seed' if v['explained_by_seed'] else '**not explained**'} |")
    have = {k.replace("|", " ") for k in S["cacheus"]}
    for cell in ("wiki_2019t 0.1", "wiki_2016u 0.001"):
        if cell not in have:
            tr, fr = cell.split()
            out.append(f"| `{tr}` | {FR[fr]} | 0 | not run (see the protocol's note of 12:30 MST) | | | | | untested |")
    return out + [""]


doc = ["# Closing studies and the second sealed test: results", "",
       "Generated by `scripts/closing_report.py` from `local_results/closing/summary.json`, which "
       "`scripts/closing_analysis.py` computes from the run records in `local_results/closing/runs/`. Protocols: "
       "[closing_studies_protocol.md](closing_studies_protocol.md) and [improvement_protocol.md](improvement_protocol.md) "
       "amendments 14-14b, each committed before its runs.", ""]
doc += sealed2() + diag() + sampling() + cacheus()
(ROOT / "docs/closing_studies_results.md").write_text("\n".join(doc))
print("wrote docs/closing_studies_results.md")
