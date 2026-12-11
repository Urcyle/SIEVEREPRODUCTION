#!/usr/bin/env python3
"""D3 (amendment 15): S3-FIFO, S3FIFOd and TwoQ at matched capacity on every earlier cell.

  python3 -B scripts/d3_jobs.py > local_results/d3/jobs.jsonl

Cells: development (18) and sealed set 1 (10) from local_results/improvement/runs (the SIEVE record's capacity and
path), sealed set 2 (30) from local_results/closing/runs/s2_*_base.json, and the generalization panel (42) at the
corrected exact capacities of local_results/improvement/review_20261206/consistency_corrected.csv (path from the
panel's own run records). The SIEVE miss count of each cell is copied into extra.sieve_n_miss so rel can be computed
without re-running SIEVE. Descriptive only: nothing here enters a verdict.
"""
import csv
import glob
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = "build/sieve-improve/bin/cachesim"
POL = {"s3fifo": ("s3fifo", None), "s3fifod": ("s3fifod", None),
       "twoq": ("2q", "Ain-size-ratio=0.25,Aout-size-ratio=0.5")}
DEV = {"meta_reag", "meta_rprn", "meta_rnha", "wiki_2019t", "twitter_cluster10", "twitter_cluster26",
       "twitter_cluster50", "twitter_cluster53", "twitter_cluster45"}
S1 = {"twitter_cluster41_sample10", "twitter_cluster29_sample10", "tencent_photo1_sealed", "tencent_photo2_sealed",
      "wiki_2019u_sealed"}


def main() -> None:
    cells = []  # (set, trace, fraction, capacity, path, sha, sieve_n_miss, base_wall)
    paths = {}
    for p in glob.glob(str(ROOT / "local_results/improvement/runs/*/complete.json")):
        d = json.loads(Path(p).read_text())
        s = d["spec"]
        cmd = d["command"]
        paths.setdefault(s["trace"], (cmd[1], d.get("trace_sha256")))
        if s.get("eviction_params"):
            continue
        t, f = s["trace"], str(s["fraction"])
        if t in DEV or t in S1:
            cells.append(("dev" if t in DEV else "sealed1", t, f, int(s["capacity"]), cmd[1], d.get("trace_sha256"),
                          d["counters"]["n_miss"], d.get("wall_seconds", 60)))
    for p in glob.glob(str(ROOT / "local_results/closing/runs/s2_*_base.json")):
        d = json.loads(Path(p).read_text())
        j = d["job"]
        cells.append(("sealed2", j["trace"], j["fraction"], j["capacity"], j["path"], j["trace_sha256"],
                      d["counters"]["n_miss"], d["wall_seconds"]))
    for r in csv.DictReader((ROOT / "local_results/improvement/review_20261206/consistency_corrected.csv").open()):
        path, sha = paths[r["trace"]]
        cells.append(("panel", r["trace"], r["fraction"], int(r["capacity"]), path, sha, int(r["sieve_miss"]), 120))
    counts = {}
    for c in cells:
        counts[c[0]] = counts.get(c[0], 0) + 1
    assert counts == {"dev": 18, "sealed1": 10, "sealed2": 30, "panel": 42}, counts
    # Some panel files moved from the KINGSTON to the KINGSTON1 drive after their runs; use the moved copy only if
    # its SHA-256 equals the one recorded with the original run.
    import hashlib
    import os

    def resolve(path, sha):
        if os.path.exists(os.path.realpath(path)):
            return path
        alt = path.replace("/KINGSTON/", "/KINGSTON1/")
        h = hashlib.sha256()
        with open(alt, "rb") as f:
            while b := f.read(1 << 22):
                h.update(b)
        if h.hexdigest() != sha:
            raise SystemExit(f"{alt}: hash differs from the recorded run")
        return alt
    cells = [(c[0], c[1], c[2], c[3], resolve(c[4], c[5]), *c[5:]) for c in cells]
    cells.sort(key=lambda c: c[7])  # fast cells first, so most of the table exists early
    for st, t, f, cap, path, sha, sieve_miss, wall in cells:
        for lab, (cli, par) in POL.items():
            print(json.dumps(dict(id=f"d3_{st}_{t}_{f}_{lab}", study="d3", trace=t, path=path, binary=STUDY,
                                  policy=cli, capacity=cap, params=par, est_gib=round(0.3 + cap * 400 / 2**30, 2),
                                  fraction=f, seed=None, admission=None, trace_sha256=sha,
                                  extra={"set": st, "label": lab, "sieve_n_miss": sieve_miss})))


if __name__ == "__main__":
    main()
