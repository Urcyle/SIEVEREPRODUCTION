#!/usr/bin/env python3
"""Job list for sealed set 3 (docs/improvement_protocol.md, amendment 15), from exact distinct counts.

  TRACES_KINGSTON1=... python3 -B scripts/sealed3_jobs.py > local_results/sealed3/jobs.jsonl

Order: the 48 verdict cells (SIEVE and ghost-fp=0.25), then the descriptive comparison runs (S3-FIFO, S3FIFOd, TwoQ,
FIFO). Alibaba and Tencent: the first six files in the declared draw order with at least 100,000 distinct objects;
skips are printed to stderr and must be recorded. Every path must be logged OK with its SHA-256 before it is used.
"""
import csv
import json
import os
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "local_results/provenance_sources/figure7_cache_dataset/public_s3_key_inventory_oracleGeneral_20261018.json"
TRACES = os.environ["TRACES_KINGSTON1"]  # the trace drive's traces/ folder, as in scripts/closing_jobs.py
S3DIR = f"{TRACES}/sealed3"
CPDIR = f"{TRACES}/cloudphysics"
STUDY = "build/sieve-improve/bin/cachesim"
FLOOR = 100_000
CP_RESERVES = ["w48", "w77", "w45", "w22", "w68", "w15"]
CMP = {"s3fifo": ("s3fifo", None), "s3fifod": ("s3fifod", None),
       "twoq": ("2q", "Ain-size-ratio=0.25,Aout-size-ratio=0.5"), "fifo": ("fifo", None)}


def read_counts(path: Path) -> dict:
    return {r[0]: (int(r[1]), int(r[2])) for r in csv.reader(path.open()) if r}


def read_sha(path: Path) -> dict:
    out = {}
    for line in path.read_text().splitlines():
        if line.startswith("OK "):
            _, _, h, p = line.split()
            out[p] = h
    return out


def draw(objects: list, family: str) -> list:
    xs = sorted((o["key"], o["size_bytes"]) for o in objects
                if o["key"].split("/")[1] == family and o["key"].count("/") == 2)
    elig = [x for x in xs if 10e6 <= x[1] <= 1.5e9]
    random.Random(20261207).shuffle(elig)
    return [k.split("/")[-1] for k, _ in elig]


def main() -> None:
    cnt = read_counts(ROOT / "local_results/sealed3/identity/unique_counts.csv")
    cnt_cp = read_counts(ROOT / "local_results/closing/identity/unique_counts.csv")
    sha = read_sha(ROOT / "local_results/sealed3/identity/downloads.log")
    sha.update(read_sha(ROOT / "local_results/closing/identity/downloads.log"))
    objs = json.loads(INV.read_text())["objects"]
    traces, skipped = [], []
    for w in CP_RESERVES:
        n_req, u = cnt_cp[f"{w}.oracleGeneral.bin.zst"]
        assert u >= FLOOR, w
        traces.append(("CloudPhysics", f"cloudphysics_{w}", f"{CPDIR}/{w}.oracleGeneral.bin.zst", u))
    for fam, label, short in (("2020_alibabaBlock", "Alibaba block", "alibaba"),
                              ("2020_tencentBlock", "Tencent block", "tencentblock")):
        kept = 0
        for name in draw(objs, fam):
            if kept == 6:
                break
            if name not in cnt:
                raise SystemExit(f"{name} is next in the draw but was not downloaded/counted")
            u = cnt[name][1]
            if u < FLOOR:
                skipped.append((name, u))
                continue
            stem = name.split(".")[0]
            traces.append((label, f"{short}_{stem.split('_')[-1]}", f"{S3DIR}/{fam}/{name}", u))
            kept += 1
    for c in (4, 11):
        name = f"cluster{c}.oracleGeneral.sample10.zst"
        traces.append(("Twitter", f"twitter_cluster{c}_sample10", f"{S3DIR}/2020_twitter/{name}", cnt[name][1]))
    for i in (2, 3, 4, 5):
        name = f"block_traces_{i}.oracleGeneral.bin.zst"
        u = cnt[name][1]
        assert u >= FLOOR, name
        traces.append(("metaStorage", f"metastorage_block_traces_{i}", f"{S3DIR}/2022_metaStorage/{name}", u))
    assert len(traces) == 24, len(traces)

    est = lambda u, fr: round(0.15 + u * float(fr) * 110 / 2**30, 2)
    jobs = []
    for fam, label, path, u in traces:
        if path not in sha:
            raise SystemExit(f"no logged SHA-256 for {path}")
        for fr in ("0.001", "0.1"):
            for par in (None, "ghost-fp=0.25"):
                jobs.append(dict(id=f"s3_{label}_{fr}_{'base' if not par else 'fp0.25'}", study="sealed3", trace=label,
                                 path=path, binary=STUDY, policy="sieve", capacity=int(u * float(fr)), params=par,
                                 est_gib=est(u, fr), fraction=fr, seed=None, admission=None, trace_sha256=sha[path],
                                 extra={"family": fam, "unique_objects": u}))
    for fam, label, path, u in traces:
        for fr in ("0.001", "0.1"):
            for lab, (cli, par) in CMP.items():
                jobs.append(dict(id=f"s3cmp_{label}_{fr}_{lab}", study="sealed3cmp", trace=label, path=path,
                                 binary=STUDY, policy=cli, capacity=int(u * float(fr)), params=par,
                                 est_gib=round(est(u, fr) * 1.5, 2), fraction=fr, seed=None, admission=None,
                                 trace_sha256=sha[path], extra={"family": fam, "label": lab, "unique_objects": u}))
    for j in jobs:
        print(json.dumps(j))
    print(json.dumps({"traces": [t[1] for t in traces], "skipped_below_floor": skipped}), file=sys.stderr)


if __name__ == "__main__":
    main()
