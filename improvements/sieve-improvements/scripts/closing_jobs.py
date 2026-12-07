#!/usr/bin/env python3
"""Build the job list for sealed set 2 (amendment 14) and closing studies 2 and 3, from the exact distinct counts.

  TRACES_KINGSTON=... TRACES_KINGSTON1=... python3 -B scripts/closing_jobs.py > local_results/closing/jobs_B.jsonl

Order is priority order: the 28 remaining verdict cells, then Rule B's comparison runs, then the sampling study,
then CACHEUS on wiki_2016u.
"""
import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# The two drives that hold the traces (the paths the downloads were written to; see identity/downloads.log).
K = os.environ["TRACES_KINGSTON"]
K1 = os.environ["TRACES_KINGSTON1"]
CP_ORDER = ["w106", "w80", "w59", "w39", "w76", "w86", "w18", "w74", "w48", "w77", "w45", "w22", "w68", "w15"]
TW = [20, 22, 24, 2, 19, 14]
CALIB = [10, 26, 45, 50, 53]
STUDY = "build/sieve-improve/bin/cachesim"
SEEDED = "build/seeded-baselines/bin/cachesim"
# the eleven comparison policies (protocol section 5 / amendment 14), as the replication ran them
POL = {"fifo": ("fifo", None, None), "lru": ("lru", None, None), "clock": ("clock", None, None),
       "arc": ("arc", None, None), "twoq": ("2q", "Ain-size-ratio=0.25,Aout-size-ratio=0.5", None),
       "lirs": ("lirs", None, None), "lhd": ("lhd", None, None), "cacheus": ("cacheus", None, None),
       "hyperbolic": ("hyperbolic", "n-sample=64", None), "blru": ("lru", None, "bloom-filter"),
       "tinylfu": ("wtinylfu", "main-cache=SLRU,window-size=0.01", None)}


def counts() -> dict:
    out = {}
    for row in csv.reader((ROOT / "local_results/closing/identity/unique_counts.csv").open()):
        out[row[0]] = (int(row[1]), int(row[2]))
    return out


def downloads() -> dict:
    sha = {}
    for line in (ROOT / "local_results/closing/identity/downloads.log").read_text().splitlines():
        if line.startswith("OK "):
            _, _, h, path = line.split()
            sha[path] = h
    return sha


def main() -> None:
    cnt, sha = counts(), downloads()
    jobs, skipped = [], []

    def add(**j):
        j.setdefault("seed", None)
        j.setdefault("admission", None)
        j.setdefault("params", None)
        j.setdefault("extra", {})
        j["trace_sha256"] = sha[j["path"]]
        jobs.append(j)

    # sealed set 2: CloudPhysics, first eight in the declared order with >= 100,000 distinct objects
    cp = []
    for w in CP_ORDER:
        n_req, uniq = cnt[f"{w}.oracleGeneral.bin.zst"]
        (cp if uniq >= 100_000 else skipped).append((w, n_req, uniq))
        if len(cp) == 8:
            break
    traces = [(f"cloudphysics_{w}", f"{K1}/cloudphysics/{w}.oracleGeneral.bin.zst", u) for w, _, u in cp]
    traces += [(f"twitter_cluster{c}_sample10", f"{K}/twitter_sample10/cluster{c}.oracleGeneral.sample10.zst",
                cnt[f"cluster{c}.oracleGeneral.sample10.zst"][1]) for c in TW]
    est = lambda u, fr: round(0.15 + u * float(fr) * 110 / 2**30, 2)
    for label, path, u in traces:
        for fr in ("0.001", "0.1"):
            for par in (None, "ghost-fp=0.25"):
                add(id=f"s2_{label}_{fr}_{'base' if not par else 'fp0.25'}", study="sealed2", trace=label, path=path,
                    binary=STUDY, policy="sieve", capacity=int(u * float(fr)), params=par, est_gib=est(u, fr),
                    fraction=fr, extra={"unique_objects": u})
    for label, path, u in traces:
        for fr in ("0.001", "0.1"):
            for lab, (cli, par, adm) in POL.items():
                add(id=f"s2cmp_{label}_{fr}_{lab}", study="sealed2_cmp", trace=label, path=path, binary=SEEDED,
                    policy=cli, params=par, admission=adm, seed=42, capacity=int(u * float(fr)),
                    est_gib=round(est(u, fr) * (3 if lab in ("cacheus", "lhd") else 1.3) + (u * 64 / 2**30 if lab == "blru" else 0), 2), fraction=fr,
                    extra={"label": lab, "unique_objects": u})
    # study 2: sampled copies of the five clusters we hold in full
    for rate, d in (("sample100", "twitter_sample100_calib"), ("sample10", "twitter_sample10")):
        for c in CALIB:
            path = f"{K}/{d}/cluster{c}.oracleGeneral.{rate}.zst"
            u = cnt[f"cluster{c}.oracleGeneral.{rate}.zst"][1]
            for fr in ("0.001", "0.1"):
                for lab, (cli, par, adm) in {"sieve": ("sieve", None, None), **POL}.items():
                    add(id=f"samp_{rate}_c{c}_{fr}_{lab}", study="sampling", trace=f"twitter_cluster{c}_{rate}",
                        path=path, binary=SEEDED, policy=cli, params=par, admission=adm, seed=42,
                        capacity=max(1, int(u * float(fr))), est_gib=round(est(u, fr) * 3 + (u * 64 / 2**30 if lab == "blru" else 0), 2), fraction=fr,
                        extra={"label": lab, "cluster": c, "rate": rate, "unique_objects": u})
    # study 3: CACHEUS on wiki_2016u, 0.1% cache, seeds in order
    for seed in range(1, 9):
        jobs.append(dict(id=f"cacheus_wiki_2016u_0.001_seed{seed}", study="cacheus_seeds", trace="wiki_2016u",
                         path=f"{K}/wiki/wiki_2016u.oracleGeneral.zst",
                         trace_sha256="25d50ca53c22dfca70691d3abbaa5df57c9a86aa88dfc9223ca701dd418c3c38",
                         binary=SEEDED, policy="cacheus", capacity=37197, params=None, seed=seed, admission=None,
                         est_gib=3.2, fraction="0.001", extra={}))
    for j in jobs:
        print(json.dumps(j))
    print(json.dumps({"cloudphysics_used": [w for w, _, _ in cp], "cloudphysics_skipped_below_floor": skipped}),
          file=sys.stderr)


if __name__ == "__main__":
    main()
