#!/usr/bin/env python3
"""D4 (amendment 15): cache-size sweep, fractions 0.001 0.005 0.01 0.02 0.05 0.1.

  python3 -B scripts/d4_jobs.py > local_results/d4/jobs.jsonl

Traces (fixed by amendment 15): full Twitter clusters 26, 45, 50; tencent_photo1; wiki_2019u; fiu_webmail; fiu_casa;
msr_prn_0; msr_usr_1. Policies: SIEVE, FIFO, ghost-fp=0.25, S3-FIFO, S3FIFOd, all from the study binary. Capacity =
floor(exact distinct objects x fraction). At 0.001 and 0.1, SIEVE and ghost cells already exist in the study records
and S3-FIFO/S3FIFOd cells in D3, at the same capacities, so they are not re-run; FIFO is run at every fraction.
Jobs are ordered light traces first; the analysis states any cell that had not finished by the paper deadline.
"""
import csv
import glob
import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = "build/sieve-improve/bin/cachesim"
FRACTIONS = ("0.001", "0.005", "0.01", "0.02", "0.05", "0.1")
POL = {"sieve": ("sieve", None), "fifo": ("fifo", None), "fp0.25": ("sieve", "ghost-fp=0.25"),
       "s3fifo": ("s3fifo", None), "s3fifod": ("s3fifod", None)}
EXISTING = {"sieve", "fp0.25", "s3fifo", "s3fifod"}  # at 0.001 and 0.1
RUN_LABEL = {"twitter_cluster26": "twitter_cluster26", "twitter_cluster45": "twitter_cluster45",
             "twitter_cluster50": "twitter_cluster50", "tencent_photo1": "tencent_photo1_sealed",
             "wiki_2019u": "wiki_2019u_sealed"}
PANEL = {"fiu_webmail": "fiu_webmail.cs.fiu.edu-110108-113008", "fiu_casa": "fiu_casa-110108-112108",
         "msr_prn_0": "msr_prn_0", "msr_usr_1": "msr_usr_1"}
ORDER = ["fiu_casa", "fiu_webmail", "msr_prn_0", "twitter_cluster26", "twitter_cluster50", "twitter_cluster45",
         "msr_usr_1", "wiki_2019u", "tencent_photo1"]


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


def main() -> None:
    caps = json.loads((ROOT / "config/improvement_capacities.json").read_text())["by_sha256"]
    run_path = {}
    for p in glob.glob(str(ROOT / "local_results/improvement/runs/*/complete.json")):
        d = json.loads(Path(p).read_text())
        run_path.setdefault(d["spec"]["trace"], (d["command"][1], d.get("trace_sha256")))
    uniq_panel = {r["trace"]: int(r["unique"]) for r in
                  csv.DictReader((ROOT / "local_results/improvement/review_20261206/consistency_corrected.csv").open())}
    traces = {}
    sealed_identity = {  # the records scripts/sealed_cell.py sized the sealed cells from
        "tencent_photo1": ROOT / "local_results/twitter_gated_extension/tencent_photo1_identity.json",
        "wiki_2019u": ROOT / "local_results/twitter_gated_extension/wiki_2019u_identity.json"}
    for name, rl in RUN_LABEL.items():
        path, sha = run_path[rl]
        if name in sealed_identity:
            ident = json.loads(sealed_identity[name].read_text())
            assert ident["sha256"] == sha, name
            traces[name] = (path, sha, int(ident["unique_objects"]))
        else:
            traces[name] = (path, sha, int(caps[sha]["unique_objects"]))
    for name, pl in PANEL.items():
        path, sha = run_path[pl]
        if not os.path.exists(os.path.realpath(path)):
            alt = path.replace("/KINGSTON/", "/KINGSTON1/")
            if sha256(alt) != sha:
                raise SystemExit(f"{alt}: hash differs from the recorded run")
            path = alt
        traces[name] = (path, sha, uniq_panel[pl])
    for name in ORDER:
        path, sha, u = traces[name]
        for f in FRACTIONS:
            for lab, (cli, par) in POL.items():
                if f in ("0.001", "0.1") and lab in EXISTING:
                    continue
                cap = int(u * float(f))
                print(json.dumps(dict(id=f"d4_{name}_{f}_{lab}", study="d4", trace=name, path=path, binary=STUDY,
                                      policy=cli, capacity=cap, params=par, est_gib=round(0.3 + cap * 400 / 2**30, 2),
                                      fraction=f, seed=None, admission=None, trace_sha256=sha,
                                      extra={"label": lab, "unique_objects": u})))


if __name__ == "__main__":
    main()
