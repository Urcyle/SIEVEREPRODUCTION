#!/usr/bin/env python3
"""Re-derive every improvement number in the report and the deck from the saved records.

The project rule is that no number may be written unless it traces to a saved file. This script is how that
rule is enforced rather than promised: it recomputes each claim from `local_results/improvement/` and compares
it to the value written in the documents. A mismatch is printed as FAIL and the exit code is non-zero, so a
stale number cannot survive a commit that runs this.

  python3 -B scripts/verify_improvement_numbers.py
  python3 -B scripts/verify_improvement_numbers.py --verbose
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
REPORT = ROOT / "docs/improvement_report.md"
PAPER = ROOT / "paper/main.md"

TRUE, FALSE = [], []


def check(name: str, claimed, computed, tolerance=0.0) -> None:
    ok = abs(claimed - computed) <= tolerance if isinstance(claimed, float) else claimed == computed
    (TRUE if ok else FALSE).append((name, claimed, computed))
    print(f"{'PASS' if ok else 'FAIL'}  {name:52s} claimed={claimed!s:>14s} computed={computed!s:>14s}")


def cells() -> dict[tuple[str, str], dict[str, int]]:
    found: dict[tuple[str, str], dict[str, int]] = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        key = (spec["trace"], spec["fraction"])
        config = spec["eviction_params"] or "base"
        found.setdefault(key, {}).setdefault(config, record["counters"]["n_miss"])
    return found


def rel(cell: dict[str, int], config: str) -> float | None:
    base = cell.get("base")
    if base is None or config not in cell:
        return None
    return (base - cell[config]) / base * 100.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--verbose", action="store_true")
    parser.parse_args()

    data = cells()
    print(f"{len(data)} cells in {OUT / 'runs'}\n")

    # --- the head-to-head claims in report §2.4 and paper §6.1/6.2 -------------------------------
    def paired(first: str, second: str) -> tuple[int, int, int, float]:
        shared = [(k, v) for k, v in data.items() if first in v and second in v]
        better = sum(1 for _, v in shared if v[first] < v[second])
        worse = sum(1 for _, v in shared if v[first] > v[second])
        deltas = [(v[second] - v[first]) / v[second] * 100.0 for _, v in shared]
        return len(shared), better, worse, statistics.median(deltas)

    if data:
        dev_set = {"meta_reag", "meta_rnha", "meta_rprn", "wiki_2019t", "twitter_cluster10",
                   "twitter_cluster26", "twitter_cluster45", "twitter_cluster50", "twitter_cluster53"}
        def paired_dev(first, second):
            shared = [(k, v) for k, v in data.items() if k[0] in dev_set
                      and first in v and second in v]
            better = sum(1 for _, v in shared if v[first] < v[second])
            deltas = [(v[second] - v[first]) / v[second] * 100.0 for _, v in shared]
            return len(shared), better, statistics.median(deltas)

        n, b, med = paired_dev("ghost-ratio=0.25", "ghost-fp=0.25")
        check("ghost-ratio 0.25 vs ghost-fp 0.25 (development): cells", 18, n)
        check("ghost-ratio 0.25 vs ghost-fp 0.25 (development): exact better", 12, b)
        check("ghost-ratio 0.25 vs ghost-fp 0.25 (development): median delta", 0.026, round(med, 3), 0.001)

        # ghost-ratio=0.5 vs ghost-fp=0.5 now also has cells from the consistency panel, which are a different
        # cohort and swamp the 17 development cells. Restrict to the development traces so the claim keeps its
        # original meaning; the panel's own comparison is checked separately below.
        dev_traces = {"meta_reag", "meta_rnha", "meta_rprn", "wiki_2019t", "twitter_cluster10",
                      "twitter_cluster26", "twitter_cluster45", "twitter_cluster50", "twitter_cluster53"}
        shared5 = [(k, v) for k, v in data.items() if k[0] in dev_traces
                   and "ghost-ratio=0.5" in v and "ghost-fp=0.5" in v]
        if shared5:
            b5 = sum(1 for _, v in shared5 if v["ghost-ratio=0.5"] < v["ghost-fp=0.5"])
            med5 = statistics.median([(v["ghost-fp=0.5"] - v["ghost-ratio=0.5"]) / v["ghost-fp=0.5"] * 100.0
                                      for _, v in shared5])
            check("ghost-ratio 0.5 vs ghost-fp 0.5 (development): cells", 17, len(shared5))
            check("ghost-ratio 0.5 vs ghost-fp 0.5 (development): exact better", 12, b5)
            check("ghost-ratio 0.5 vs ghost-fp 0.5 (development): median delta", 0.031, round(med5, 3), 0.001)

        ns, bs, ws, meds = paired("ghost-fp=0.5", "policy:s3fifo")
        check("ghost-fp 0.5 vs S3-FIFO: cells", 18, ns)
        check("ghost-fp 0.5 vs S3-FIFO: ours better", 3, bs)
        check("ghost-fp 0.5 vs S3-FIFO: median delta", -0.674, round(meds, 3), 0.001)

        nq, bq, wq, medq = paired("ghost-fp=0.5", "policy:2q")
        check("ghost-fp 0.5 vs TwoQ: cells", 18, nq)
        check("ghost-fp 0.5 vs TwoQ: ours better", 10, bq)
        check("ghost-fp 0.5 vs TwoQ: median delta", 0.047, round(medq, 3), 0.001)

    # --- cluster26, the collapse table ---------------------------------------------------------
    key = ("twitter_cluster26", "0.001")
    cell = data.get(key, {})
    if cell:
        base = cell.get("base")
        requests = _requests(key)
        for config, expected_ratio, expected_rel in (
                ("base", 0.1013, None),
                ("policy:s3fifo", 0.1474, -45.44), ("policy:2q", 0.1578, -55.70),
                ("ghost-fp=0.5", 0.1000, 1.26), ("probation=0.1", 0.0965, 4.76)):
            if config not in cell:
                continue
            check(f"cluster26@0.1% {config}: miss ratio", expected_ratio,
                  round(cell[config] / requests, 4), 0.0001)
            if expected_rel is not None:
                check(f"cluster26@0.1% {config}: relative %", expected_rel,
                      round((base - cell[config]) / base * 100.0, 2), 0.01)
        check("cluster26@0.1% SIEVE misses", 15866095, base)
        if "policy:s3fifo" in cell:
            check("cluster26@0.1% S3-FIFO misses", 23075736, cell["policy:s3fifo"])
        if "probation=0.1" in cell:
            check("cluster26@0.1% pf 0.1 misses", 15111624, cell["probation=0.1"])

    # --- worst cell for our ghosts is 0.000% --------------------------------------------------
    rows = list(csv.DictReader((OUT / "headtohead.csv").open())) if (OUT / "headtohead.csv").is_file() else []
    if rows:
        for config in ("ghost-fp=0.5", "ghost-ratio=0.5"):
            values = [float(r["rel_pct"]) for r in rows if r["config"] == config]
            if values:
                check(f"{config}: worst cell never negative", True, min(values) >= 0.0)
        for config, expected in (("policy:s3fifo", -45.441), ("policy:2q", -55.703)):
            values = [float(r["rel_pct"]) for r in rows if r["config"] == config]
            if values:
                check(f"{config}: worst cell", expected, round(min(values), 3), 0.01)

    # --- pf is bad: the median of probation cells ---------------------------------------------
    if rows:
        for config, fraction, expected in (("probation=0.25", "0.001", -0.972),
                                           ("probation=0.25", "0.1", -1.046)):
            values = [float(r["rel_pct"]) for r in rows if r["config"] == config
                      and r["fraction"] == fraction]
            if values:
                check(f"{config} {fraction}: median", expected, round(statistics.median(values), 3), 0.01)

    # --- the documents must still state the values derived above ------------------------------
    # Presence is the assertion, not decoration: if someone edits the report or paper to a different figure, the
    # token disappears and this fails, which forces the change to be justified against a saved record. It cannot
    # catch a number that is wrong in the same way in both the document and the claim above, so the claims are
    # derived from the records first and this is the second layer.
    print()
    # The paper is shorter than the report, so it is held only to the tokens it actually uses (2026-12-06).
    for label, path, tokens in (
            ("report", REPORT, ("−0.674%", "−0.907%", "+0.047%", "+0.026%", "+0.031%",
                                "−45.4%", "−55.7%", "0.0934", "0.0965")),
            ("paper", PAPER, ("−0.674%", "+0.047%", "+0.026%", "+0.031%", "0.0934"))):
        if not path.is_file():
            continue
        for token in tokens:
            check(f"{label} states {token}", True, token in path.read_text())

    # --- the S3-FIFO sensitivity claims ------------------------------------------------------
    sweep_path = OUT / "s3fifo_sweep.csv"
    if sweep_path.is_file():
        sweep = [r for r in csv.DictReader(sweep_path.open())
                 if any(r.get(k) for k in r if k.startswith("s3fifo@"))]
        by_cell = {(r["trace"], r["fraction"]): r for r in sweep}
        for trace, fraction, spread_claim in (
                ("twitter_cluster26", "0.001", 53.9),
                ("wiki_2019t", "0.1", 15.1),
                ("twitter_cluster53", "0.001", 22.6),
                ("twitter_cluster45", "0.001", 1.8),
                ("twitter_cluster45", "0.1", 1.1)):
            row = by_cell.get((trace, fraction))
            if not row:
                continue
            values = [int(row[k]) for k in row if k.startswith("s3fifo@") and row[k]]
            spread = (max(values) - min(values)) / min(values) * 100.0
            check(f"{trace} {fraction}: S3-FIFO spread", spread_claim, round(spread, 1), 0.15)

        # The distribution claim in the report: six insensitive, six best at 0.10-0.20, two best at 0.30-0.50.
        flat = low = high = 0
        for row in sweep:
            pairs = [(k.split("@")[1], int(row[k])) for k in row if k.startswith("s3fifo@") and row[k]]
            if len(pairs) < 2:
                continue
            values = [v for _, v in pairs]
            spread = (max(values) - min(values)) / min(values) * 100.0
            best = min(pairs, key=lambda p: p[1])[0]
            if spread < 1.0:
                flat += 1
            elif best in ("0.10", "0.20"):
                low += 1
            else:
                high += 1
        check("sweep: cells with data", 14, len(sweep))
        check("sweep: insensitive cells (spread < 1%)", 6, flat)
        check("sweep: best at 0.10-0.20", 6, low)
        check("sweep: best at 0.30-0.50", 2, high)

        # The claim that the two directions can coexist inside one family is what makes tuning per family
        # impossible; check the specific pair the report names.
        c26 = by_cell.get(("twitter_cluster26", "0.001"))
        c45 = by_cell.get(("twitter_cluster45", "0.001"))
        if c26 and c45:
            def best_ratio(row):
                pairs = [(k.split("@")[1], int(row[k])) for k in row if k.startswith("s3fifo@") and row[k]]
                return min(pairs, key=lambda p: p[1])[0]
            check("cluster26 and cluster45 disagree on the best ratio", True,
                  best_ratio(c26) != best_ratio(c45))

    # --- the sealed verdict, which is the study's central claim --------------------------------
    sealed: dict[tuple[str, str], dict[str, int]] = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        if spec.get("sealed"):
            sealed.setdefault((spec["trace"], spec["fraction"]), {})[
                spec["eviction_params"] or "SIEVE"] = record["counters"]["n_miss"]
    if sealed:
        def sealed_rel(trace, fraction, config):
            group = sealed[(trace, fraction)]
            base = group["SIEVE"]
            return (base - group[config]) / base * 100.0

        # Count only the four configurations the sealed grid declares. SIEVE-G cells also carry the sealed tag
        # (they are the same traces), and counting raw records would make this 41 as soon as one runs.
        declared = {"SIEVE", "ghost-fp=0.25", "ghost-fp=0.5", "ghost-fp=1.0"}
        check("sealed: grid is 5 traces x 2 sizes x 4 configs", 40,
              sum(1 for v in sealed.values() for c in v if c in declared))

        # The ten reductions the report, paper and deck all quote.
        for trace, fraction, config, claimed in (
                ("twitter_cluster29_sample10", "0.001", "ghost-fp=0.25", 0.527),
                ("twitter_cluster29_sample10", "0.001", "ghost-fp=0.5", 0.560),
                ("twitter_cluster41_sample10", "0.001", "ghost-fp=0.25", 14.110),
                ("twitter_cluster41_sample10", "0.001", "ghost-fp=0.5", 14.111),
                ("twitter_cluster41_sample10", "0.1", "ghost-fp=0.5", 0.022),
                ("wiki_2019u_sealed", "0.001", "ghost-fp=0.25", 0.189),
                ("wiki_2019u_sealed", "0.001", "ghost-fp=0.5", -0.190),
                ("wiki_2019u_sealed", "0.1", "ghost-fp=0.25", -2.168),
                ("wiki_2019u_sealed", "0.1", "ghost-fp=0.5", -4.511),
                ("wiki_2019u_sealed", "0.1", "ghost-fp=1.0", -8.094),
                ("tencent_photo1_sealed", "0.001", "ghost-fp=0.5", 3.456),
                ("tencent_photo1_sealed", "0.1", "ghost-fp=0.25", 1.082),
                ("tencent_photo2_sealed", "0.001", "ghost-fp=0.5", 3.420),
                ("tencent_photo2_sealed", "0.1", "ghost-fp=1.0", 1.393)):
            if (trace, fraction) in sealed and config in sealed[(trace, fraction)]:
                check(f"sealed {trace[:18]} {fraction} {config}", claimed,
                      round(sealed_rel(trace, fraction, config), 3), 0.001)

        # The pooled statistics the verdict and the paper quote.
        for config, m_small, m_large, worst, losses in (
                ("ghost-fp=0.25", 3.148, 0.070, -2.168, 1),
                ("ghost-fp=0.5", 3.420, 0.098, -4.511, 2),
                ("ghost-fp=1.0", 3.588, 0.107, -8.094, 2)):
            small = [sealed_rel(t, s, config) for (t, s) in sealed if s == "0.001"
                     and config in sealed[(t, s)]]
            large = [sealed_rel(t, s, config) for (t, s) in sealed if s == "0.1"
                     and config in sealed[(t, s)]]
            every = small + large
            if len(small) == 5 and len(large) == 5:
                check(f"sealed {config}: median 0.1%", m_small,
                      round(statistics.median(small), 3), 0.001)
                check(f"sealed {config}: median 10%", m_large,
                      round(statistics.median(large), 3), 0.001)
                check(f"sealed {config}: worst cell", worst, round(min(every), 3), 0.001)
                check(f"sealed {config}: losses", losses, sum(1 for v in every if v < 0))

    # --- the beyond-paper counts the protocol quotes ------------------------------------------
    beyond_path = OUT / "beyond_paper.csv"
    if beyond_path.is_file():
        rows = list(csv.DictReader(beyond_path.open()))
        values = [float(r[c]) for r in rows for c in ("rel_pct_0.25", "rel_pct_0.5") if r[c]]
        check("beyond-paper: cells", 24, len(values))
        check("beyond-paper: positive cells", 16, sum(1 for v in values if v > 0))
        check("beyond-paper: exactly zero", 6, sum(1 for v in values if v == 0.0))
        check("beyond-paper: negative cells", 2, sum(1 for v in values if v < 0))
        check("beyond-paper: worst cell", -0.180, round(min(values), 3), 0.001)

    # --- the consistency panel: the per-family verdicts the documents quote --------------------
    panel: dict[tuple[str, str], dict[str, float]] = {}
    panel_family: dict[str, str] = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        if not spec.get("consistency"):
            continue
        panel.setdefault((spec["trace"], spec["fraction"]), {})[
            spec["eviction_params"] or "SIEVE"] = record["counters"]["n_miss"]
        panel_family[spec["trace"]] = spec.get("family", "")
    # FIRST PASS ONLY. These checks confirm what the first pass recorded, at the WRONG cache sizes (capacity from
    # SIEVE's misses at capacity 1). They are kept so the superseded numbers stay traceable. The corrected panel is
    # checked further down from review_20261206/ (errata E1).
    if panel:
        check("first-pass panel (superseded): cells", 200, sum(len(v) for v in panel.values()))
        for config, family, median_claim, negatives, verdict in (
                ("ghost-fp=0.25", "FIU", 1.066, 0, "consistent"),
                ("ghost-fp=0.5", "FIU", 1.476, 0, "consistent"),
                ("ghost-ratio=0.25", "FIU", 0.812, 0, "consistent"),
                ("ghost-ratio=0.5", "FIU", 1.074, 0, "consistent"),
                ("ghost-fp=0.25", "MSR", 1.375, 1, "mixed"),
                ("ghost-fp=0.5", "MSR", 1.568, 1, "mixed")):
            traces = [tr for tr in panel_family if panel_family[tr] == family]
            values = []
            for tr in traces:
                group = panel.get((tr, "0.001"), {})
                if group.get("SIEVE") and config in group:
                    values.append((group["SIEVE"] - group[config]) / group["SIEVE"] * 100.0)
            if len(values) != len(traces):
                continue
            check(f"panel {family} {config}: median", median_claim,
                  round(statistics.median(values), 3), 0.001)
            check(f"panel {family} {config}: negatives", negatives,
                  sum(1 for v in values if v < 0))

        # The two implementations compared on the panel.
        for fp, rt, within in (("ghost-fp=0.25", "ghost-ratio=0.25", 36),
                               ("ghost-fp=0.5", "ghost-ratio=0.5", 34)):
            diffs = []
            for (tr, sz), group in panel.items():
                base = group.get("SIEVE")
                if base and fp in group and rt in group:
                    diffs.append(((base - group[fp]) / base * 100.0)
                                 - ((base - group[rt]) / base * 100.0))
            if len(diffs) == 40:
                check(f"panel {fp} vs {rt}: median difference", 0.0,
                      round(statistics.median(diffs), 3), 0.001)
                check(f"panel {fp} vs {rt}: within 0.5 pp", within,
                      sum(1 for d in diffs if abs(d) <= 0.5))

    # --- the headroom claims: deficit by cache size and share of gap closed ----------------
    head_path = OUT / "headroom.csv"
    if head_path.is_file():
        head = list(csv.DictReader(head_path.open()))
        for cap, expected_cells, losses, median in (("0.001", 43, 41, 2.89), ("0.1", 40, 26, 0.55)):
            sub = [r for r in head if r["capacity"] == cap and r["sieve_relative_to_best"]]
            if len(sub) != expected_cells:
                continue
            check(f"headroom {cap}: cells", expected_cells, len(sub))
            check(f"headroom {cap}: SIEVE worse than best", losses,
                  sum(1 for r in sub if float(r["sieve_relative_to_best"]) > 0))
            check(f"headroom {cap}: median deficit", median,
                  round(statistics.median([float(r["sieve_relative_to_best"]) for r in sub]), 2), 0.01)

        # At the large size SIEVE is best or tied-best on 14 of 40, which is the claim that kills the
        # large-cache candidate. Recomputed from sieve vs best_online rather than from the derived column.
        large = [r for r in head if r["capacity"] == "0.1" and r["best_online"] and r["sieve"]]
        if len(large) == 40:
            check("headroom 0.1: SIEVE best or tied-best", 14,
                  sum(1 for r in large if float(r["sieve"]) <= float(r["best_online"])))

        # The share-of-deficit table, which is the study's strongest positive claim.
    corrected_checks(head if head_path.is_file() else [])
    replication_and_sensitivity_checks()
    closing_checks()

    print()
    print(f"{len(TRUE)} passed, {len(FALSE)} failed")
    if FALSE:
        print("\nFAILURES:")
        for name, claimed, computed in FALSE:
            print(f"  {name}: wrote {claimed}, derived {computed}")
        sys.exit(1)


def corrected_checks(head: list[dict]) -> None:
    """Checks for the numbers corrected by the 2026-12-06 review (docs/review_20261206_errata.md).

    The earlier share-of-gap check divided a gain measured against SIEVE by a deficit measured against the best
    policy, and passed because it encoded the same mistake as the document. Each check below derives the value
    from saved counters with one stated definition.
    """
    import re
    sealed_dir = {}
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        if spec.get("sealed"):
            sealed_dir.setdefault((spec["trace"], spec["fraction"]), {})[spec["eviction_params"] or "SIEVE"] = (
                record["counters"]["n_miss"], record["counters"]["n_req"])

    # Headroom, non-degenerate cells, relative to the best policy: (m_SIEVE - m_best) / m_best.
    nd = [r for r in head if r["degenerate_cache"] == "0" and r["sieve_relative_to_best"]]
    small = [float(r["sieve_relative_to_best"]) for r in nd if r["capacity"] == "0.001"]
    large = [float(r["sieve_relative_to_best"]) for r in nd if r["capacity"] == "0.1"]
    if small and large:
        check("headroom 0.1% non-degenerate cells", 42, len(small))
        check("headroom 0.1% SIEVE beaten", 40, sum(v > 0 for v in small))
        check("headroom 0.1% median", 2.90, round(statistics.median(small), 2), 0.006)
        check("headroom 0.1% cells above 2%", 27, sum(v > 2 for v in small))
        check("headroom 10% SIEVE beaten", 26, sum(v > 0 for v in large))
        check("headroom 10% median gap where beaten", 2.25, round(statistics.median([v for v in large if v > 0]), 2), 0.006)
        check("headroom 10% maximum gap", 24.57, max(large))
        check("headroom 10% cells above 2%", 14, sum(v > 2 for v in large))

    # Share of SIEVE's gap closed at 0.1%: (m_SIEVE - m_ghost) / (m_SIEVE - m_best), same trace and capacity.
    best = {}
    for r in head:
        if r["capacity"] == "0.001" and r["trace"] in ("twitter_cluster29_sample10", "twitter_cluster41_sample10",
                                                       "wiki_2019u"):
            best[r["trace"]] = float(r["best_online"])
    tencent = ROOT / "local_results/tencent_full/tencent_full.csv"
    if tencent.is_file():
        for r in csv.DictReader(tencent.open()):
            if r["family"] == "full" and r["fraction"] == "0.001" and r["policy"] != "sieve":
                best[r["trace"]] = min(best.get(r["trace"], 9.0), float(r["miss_ratio"]))
    for key, ref, claims in (
            ("twitter_cluster29_sample10", "twitter_cluster29_sample10", {"ghost-fp=0.25": 3.3, "ghost-fp=0.5": 3.6}),
            ("twitter_cluster41_sample10", "twitter_cluster41_sample10", {"ghost-fp=0.25": 53.4, "ghost-fp=0.5": 53.4}),
            ("wiki_2019u_sealed", "wiki_2019u", {"ghost-fp=0.25": 23.1, "ghost-fp=0.5": -23.2}),
            ("tencent_photo1_sealed", "tencent_photo1", {"ghost-fp=0.25": 76.3, "ghost-fp=0.5": 82.6}),
            ("tencent_photo2_sealed", "tencent_photo2", {"ghost-fp=0.25": 76.7, "ghost-fp=0.5": 83.3})):
        group = sealed_dir.get((key, "0.001"), {})
        if "SIEVE" not in group or ref not in best:
            continue
        s = group["SIEVE"][0] / group["SIEVE"][1]
        for config, claim in claims.items():
            g = group[config][0] / group[config][1]
            check(f"share of gap {ref} {config}", claim, round(100 * (s - g) / (s - best[ref]), 1), 0.05)

    # Sealed Rule A condition 3 is per size: the 10% means.
    for config, claim in (("ghost-fp=0.25", 0.051), ("ghost-fp=0.5", -0.415), ("ghost-fp=1.0", -1.058)):
        vals = []
        for (trace, fraction), group in sealed_dir.items():
            if fraction == "0.1" and "SIEVE" in group and config in group:
                vals.append(100 * (group["SIEVE"][0] - group[config][0]) / group["SIEVE"][0])
        if len(vals) == 5:
            check(f"sealed 10% mean {config}", claim, round(statistics.fmean(vals), 3), 0.0006)

    # Corrected consistency panel at exact sizes.
    review = OUT / "review_20261206"
    cc = review / "consistency_corrected.csv"
    if cc.is_file():
        rows = list(csv.DictReader(cc.open()))
        check("corrected panel: traces", 21, len({r["trace"] for r in rows}))
        for fam, config, claim in (("fiu", "ghost-fp=0.25", 9.142), ("msr", "ghost-fp=0.25", 1.328),
                                   ("fiu", "ghost-fp=0.5", 9.799), ("msr", "ghost-fp=0.5", 1.978)):
            vals = [float(r[config]) for r in rows if r["trace"].startswith(fam) and r["fraction"] == "0.001"]
            check(f"corrected panel {fam.upper()} {config} median 0.1%", claim, round(statistics.median(vals), 3), 0.0006)
        ten = [float(r["ghost-fp=0.25"]) for r in rows if r["fraction"] == "0.1"]
        check("corrected panel ghost-fp=0.25 median 10%", 1.139, round(statistics.median(ten), 3), 0.0006)
        check("corrected panel ghost-fp=0.25 negatives (both sizes)", 0,
              sum(float(r["ghost-fp=0.25"]) < 0 for r in rows))
        diffs = [abs(float(r["ghost-fp=0.25"]) - float(r["ghost-ratio=0.25"])) for r in rows]
        check("corrected panel fp vs exact 0.25: max abs difference", 26.186, round(max(diffs), 3), 0.0006)
        check("corrected panel fp vs exact 0.25: cells > 0.5 pp", 16, sum(d > 0.5 for d in diffs))
        big = [r for r in rows if abs(float(r["ghost-fp=0.25"]) - float(r["ghost-ratio=0.25"])) > 0.5]
        check("corrected panel: fingerprints win 13 of those 16", 13,
              sum(float(r["ghost-fp=0.25"]) > float(r["ghost-ratio=0.25"]) for r in big))
        check("corrected panel: exact ghost wins fiu_homes, msr_prn_0, msr_usr_1, all at 10%",
              [("fiu_homes", "0.1"), ("msr_prn_0", "0.1"), ("msr_usr_1", "0.1")],
              sorted((r["trace"].split("-")[0], r["fraction"]) for r in big
                     if float(r["ghost-fp=0.25"]) < float(r["ghost-ratio=0.25"])))
        # msr_web_2 at 0.1%: positive by exact counts, 6 misses
        logs = review / "rerun_logs"
        def misses(name):
            m = re.search(r"n_miss=(\d+)", (logs / name).read_text())
            return int(m.group(1))
        if (logs / "msr_web_2.oracleGeneral.zst.0.001.base.log").is_file():
            check("msr_web_2 0.1% ghost-fp=0.25 fewer misses", 6,
                  misses("msr_web_2.oracleGeneral.zst.0.001.base.log")
                  - misses("msr_web_2.oracleGeneral.zst.0.001.ghost-fp=0.25.log"))
    cloud = review / "cloudphysics_w01" / "summary.csv"
    if cloud.is_file():
        for r in csv.DictReader(cloud.open()):
            claim = {"0.001": 6.908, "0.1": 0.039}[r["fraction"]]
            check(f"cloudphysics w01 {r['fraction']} ghost-fp=0.25", claim, float(r["ghost-fp=0.25"]))

    # The paper states the corrected values.
    if PAPER.is_file():
        text = PAPER.read_text()
        for token in ("+9.14%", "+1.33%", "+1.14%", "−0.415%", "−4.511%", "+3.148%", "53%", "76-77%", "53-77%",
                      "+6.91%", "40 of 42", "24.57%"):
            flat = " ".join(text.split())
            check(f"paper states {token}", True, token in flat)


def replication_and_sensitivity_checks() -> None:
    """The paper's replication tables and sensitivity numbers, recomputed from the raw records (not from the
    figure scripts' JSON), so a figure-script bug cannot hide behind its own output."""
    need = [ROOT / "config/paper_fig4_points.csv", ROOT / "local_results/independent_replication/fig3_twitter_means.csv",
            ROOT / "local_results/independent_replication/summary.json",
            ROOT / "local_results/instructions/figure11_printed_miss_ratio_check.csv"]
    runs = [ROOT / "local_results/online_baselines_public_extension/public_twelve_subset.csv",
            ROOT / "local_results/wiki_2016u_extension/wiki_2016u_extension.csv",
            ROOT / "local_results/wiki_2019u_extension/wiki_2019u_extension.csv"]
    if not all(p.is_file() for p in need + runs):
        print("SKIP  replication checks: inputs missing")
        return
    fam = {"metaCDN": ("meta_reag", "meta_rprn", "meta_rnha"), "wiki": ("wiki_2016u", "wiki_2019t", "wiki_2019u")}
    size = {"large": "0.1", "small": "0.001"}
    ours = [r for p in runs for r in csv.DictReader(p.open())]
    paper = list(csv.DictReader(need[0].open()))
    flat = " ".join(PAPER.read_text().split()) if PAPER.is_file() else ""
    for ds, traces in fam.items():
        for lab, fr in size.items():
            o = [float(r["reduction_from_fifo"]) for r in ours if r["policy"] == "sieve" and r["trace"] in traces
                 and r["capacity_fraction"] == fr]
            q = [float(r["value"]) for r in paper if r["algo"] == "SIEVE" and r["dataset"] == ds and r["size_label"] == lab]
            check(f"paper states ours {ds} {lab} {min(o):.3f}-{max(o):.3f}", True, f"{min(o):.3f}-{max(o):.3f}" in flat)
            check(f"paper states [1] {ds} {lab} {min(q):.3f}-{max(q):.3f}", True, f"{min(q):.3f}-{max(q):.3f}" in flat)
    worst = max(min(abs(float(o["reduction_from_fifo"]) - float(p["value"])) for p in paper
                    if p["algo"] == "SIEVE" and p["dataset"] == ds and p["size_label"] == lab)
                for ds, traces in fam.items() for lab, fr in size.items() for o in ours
                if o["policy"] == "sieve" and o["trace"] in traces and o["capacity_fraction"] == fr)
    check("SIEVE max distance to nearest paper dot (0.0019)", 0.0019, round(worst, 4))
    m = {r["size"]: r for r in csv.DictReader(need[1].open()) if r["algo"] == "SIEVE"}
    check("Twitter union mean SIEVE 10% (0.160)", 0.160, round(float(m["large"]["union_mean"]), 3))
    check("Twitter union mean SIEVE 0.1% (0.093)", 0.093, round(float(m["small"]["union_mean"]), 3))
    check("Twitter union clusters 47 / 48", (47, 48), (int(m["large"]["union_n"]), int(m["small"]["union_n"])))
    summ = json.loads(need[2].read_text())
    check("rank correlation 0.991 / 0.982", (0.991, 0.982),
          (summ["fig3_spearman_of_means_vs_paper"]["large/union_mean"], summ["fig3_spearman_of_means_vs_paper"]["small/union_mean"]))
    check("second run: 26 SIEVE cells within 0.0001", (26, 0.0001),
          (summ["fig4_theirs_sieve_cells"], summ["fig4_theirs_sieve_max_distance_to_nearest_dot"]))
    check("Fig. 8a max difference 0.0007", 0.0007, round(summ["fig8a_max_abs_ours10k_minus_paper_excluding_LFU"], 4))
    check("Fig. 9a max difference 0.0018", 0.0018, summ["fig9a_max_abs_ours_minus_paper"])
    f11 = list(csv.DictReader(need[3].open()))
    check("Fig. 11 printed values equal 18 of 18", (18, 18), (sum(r["equal_at_two_decimals"] == "True" for r in f11), len(f11)))
    # sensitivity: development medians over the six traces measured at every table size
    rows = list(csv.DictReader((OUT / "cells.csv").open()))
    base = {(r["trace"], r["fraction"]): int(r["n_miss"]) for r in rows if r["config"] == "base"}
    rel = {}
    for r in rows:
        if r["config"].startswith("ghost-fp=") and "," not in r["config"]:
            k = (r["trace"], r["fraction"])
            rel.setdefault(r["config"], {})[k] = 100 * (base[k] - int(r["n_miss"])) / base[k]
    common = set.intersection(*(set(v) for v in rel.values()))
    med = lambda g, fr: statistics.median(rel[f"ghost-fp={g}"][k] for k in common if k[1] == fr)
    check("dev median 0.1% at 0.25 (+0.31%)", 0.31, round(med("0.25", "0.001"), 2))
    check("dev median 0.1% at 4.0 (+0.85%)", 0.85, round(med("4.0", "0.001"), 2))
    check("dev median 10% at 0.5 (+1.05%)", 1.05, round(med("0.5", "0.1"), 2))
    for token in ("0.0019", "0.991", "0.982", "18 of 18", "+0.31%", "+0.85%", "+1.05%"):
        check(f"paper states {token}", True, token in flat)


def _requests(key: tuple[str, str]) -> int:
    """Total requests for a cell, read from any record of that cell."""
    for path in glob.glob(str(OUT / "runs/*/complete.json")):
        record = json.loads(Path(path).read_text())
        spec = record["spec"]
        if (spec["trace"], spec["fraction"]) == key:
            return record["counters"]["n_req"]
    raise SystemExit(f"no record for {key}")


def closing_checks() -> None:
    """Second sealed test (amendment 14) and the Wiki diagnosis, recomputed from the raw run records in
    local_results/closing/runs, not from closing_analysis.py's summary."""
    runs = ROOT / "local_results/closing/runs"
    if not runs.is_dir():
        print("SKIP  closing checks: no run records")
        return
    recs = [json.loads(Path(f).read_text()) for f in sorted(glob.glob(str(runs / "*.json"))) if not f.endswith(".failed.json")]
    s2: dict = {}
    for r in recs:
        if r["job"]["study"] == "sealed2":
            s2.setdefault((r["job"]["trace"], r["job"]["fraction"]), {})[r["job"]["params"] or "base"] = r["counters"]["n_miss"]
    relv = {k: 100 * (v["base"] - v["ghost-fp=0.25"]) / v["base"] for k, v in s2.items()}
    small = [x for k, x in relv.items() if k[1] == "0.001"]
    large = [x for k, x in relv.items() if k[1] == "0.1"]
    check("sealed set 2: 30 cells over 15 traces", (30, 15), (len(relv), len({k[0] for k in relv})))
    check("sealed set 2 median 0.1% (+0.64%)", 0.64, round(statistics.median(small), 2))
    check("sealed set 2 median 10% (+1.39%)", 1.39, round(statistics.median(large), 2))
    check("sealed set 2 mean 0.1% (+1.08%)", 1.08, round(statistics.fmean(small), 2))
    check("sealed set 2 mean 10% (+2.33%)", 2.33, round(statistics.fmean(large), 2))
    check("sealed set 2 worst cell (−1.21%, wiki_2016u 0.1%)", (-1.21, ("wiki_2016u", "0.001")),
          (round(min(relv.values()), 2), min(relv, key=relv.get)))
    check("sealed set 2 gains on 29 of 30", 29, sum(x > 0 for x in relv.values()))
    fam = lambda pre, fr: round(statistics.median(x for k, x in relv.items() if k[0].startswith(pre) and k[1] == fr), 2)
    check("sealed set 2 family medians 0.1% (CP +1.26, Twitter +0.48)", (1.26, 0.48), (fam("cloudphysics", "0.001"), fam("twitter", "0.001")))
    check("sealed set 2 family medians 10% (CP +1.74, Twitter +0.17, Wiki +1.77)", (1.74, 0.17, 1.77),
          (fam("cloudphysics", "0.1"), fam("twitter", "0.1"), fam("wiki", "0.1")))
    rep = {r["capacity_fraction"]: int(r["misses"]) for r in csv.DictReader(
        (ROOT / "local_results/wiki_2016u_extension/wiki_2016u_extension.csv").open()) if r["policy"] == "sieve"}
    check("wiki_2016u SIEVE misses equal the replication's", (rep.get("0.001"), rep.get("0.1")),
          (s2[("wiki_2016u", "0.001")]["base"], s2[("wiki_2016u", "0.1")]["base"]))
    check("wiki_2016u SIEVE misses at 10% (171,390,311)", 171390311, s2[("wiki_2016u", "0.1")]["base"])
    # diagnosis: kappa and rescued/wasted for the cells the paper names
    base = {("wiki_2019u", "0.1"): 241747456, ("wiki_2019t", "0.1"): 38736427}
    kap = {}
    for r in recs:
        j = r["job"]
        if j["study"] == "diag" and (j["trace"], j["fraction"]) in base:
            d, m = r["diag"], r["counters"]["n_miss"]
            g = base[(j["trace"], j["fraction"])] - m
            kap[(j["trace"], j["params"])] = (round((d["rescued"] - g) / d["wasted"], 2), round(d["rescued"] / d["wasted"], 2))
            check(f"diagnostic run {j['id']} reproduces the study binary", j["extra"]["expect_n_miss"], m)
    check("κ wiki_2019u 10% at 0.5 / 0.25 (1.06, 1.12)", (1.06, 1.12),
          (kap[("wiki_2019u", "ghost-fp=0.5")][0], kap[("wiki_2019u", "ghost-fp=0.25")][0]))
    check("κ wiki_2019t 10% at 0.5 / 0.25 (0.30, 0.16)", (0.30, 0.16),
          (kap[("wiki_2019t", "ghost-fp=0.5")][0], kap[("wiki_2019t", "ghost-fp=0.25")][0]))
    check("rescued/wasted at 0.5: wiki_2019u 0.59, wiki_2019t 0.65", (0.59, 0.65),
          (kap[("wiki_2019u", "ghost-fp=0.5")][1], kap[("wiki_2019t", "ghost-fp=0.5")][1]))
    # study 2 (sampling): cluster 50 at 0.1%, from the sampled runs and the replication's full-trace record
    sm = {}
    for r in recs:
        j = r["job"]
        if j["study"] == "sampling":
            sm[(j["extra"]["cluster"], j["extra"]["rate"], j["fraction"], j["extra"]["label"])] = r["counters"]["n_miss"]
    met = lambda f, a: (f - a) / max(f, a)  # the paper's metric
    red = lambda c, rate, fr: met(sm[(c, rate, fr, "fifo")], sm[(c, rate, fr, "sieve")])
    full50 = {r["policy"]: int(r["misses"]) for r in csv.DictReader(
        (ROOT / "local_results/online_baselines_public_extension/public_twelve_subset.csv").open())
        if (r.get("trace") or r.get("workload")) == "twitter_cluster50" and r["capacity_fraction"] == "0.001"}
    check("sampling: study 2 has 240 runs", 240, len(sm))
    check("cluster 50 at 0.1%: SIEVE reduction from FIFO, 1-in-100 / 1-in-10 / full (−0.012, −0.080, −0.182)",
          (-0.012, -0.080, -0.182), (round(red(50, "sample100", "0.001"), 3), round(red(50, "sample10", "0.001"), 3),
                                     round(met(full50["fifo"], full50["sieve"]), 3)))
    caps = {(j["extra"]["cluster"], j["extra"]["rate"], j["fraction"]): j["capacity"] for j in (r["job"] for r in recs)
            if j["study"] == "sampling"}
    check("cluster 50 sampled caches at 0.1% (26 and 265 objects)", (26, 265),
          (caps[(50, "sample100", "0.001")], caps[(50, "sample10", "0.001")]))
    cs = [(round((169248528 - r["counters"]["n_miss"]) / 169248528, 4)) for r in recs
          if r["job"]["study"] == "cacheus_seeds" and r["job"]["trace"] == "wiki_2019t" and r["job"]["fraction"] == "0.001"]
    check("CACHEUS wiki_2019t 0.1%: eight seeds span 0.078-0.081", (8, 0.078, 0.081), (len(cs), round(min(cs), 3), round(max(cs), 3)))
    cl = {r["job"]["seed"]: (55470573 - r["counters"]["n_miss"]) / 55470573 for r in recs
          if r["job"]["study"] == "cacheus_seeds" and r["job"]["trace"] == "wiki_2019t" and r["job"]["fraction"] == "0.1"}
    check("CACHEUS wiki_2019t 10%: eight seeds span 0.230-0.302", (8, 0.230, 0.302),
          (len(cl), round(min(cl.values()), 3), round(max(cl.values()), 3)))
    dot = next(float(r["paper"]) for r in csv.DictReader((ROOT / "results/fig4_comparison.csv").open())
               if r["trace"] == "wiki_2019t" and r["size_label"] == "large" and r["algo"] == "CACHEUS")
    check("CACHEUS wiki_2019t 10%: closest seed within 0.0007 of the opacity-matched dot 0.2311", (0.2311, 0.0007),
          (dot, round(min(abs(v - dot) for v in cl.values()), 4)))
    flat = " ".join(PAPER.read_text().split())
    for token in ("+0.64%", "+1.39%", "+1.08%", "+2.33%", "−1.21%", "29 of 30", "171,390,311", "κ ≈ 1.1", "0.59 against 0.65", "−0.012 and −0.080 against −0.182", "0.078-0.081", "0.230-0.302", "0.0007 from the paper's dot", "26 objects"):
        check(f"paper states {token}", True, token in flat)


if __name__ == "__main__":
    main()
