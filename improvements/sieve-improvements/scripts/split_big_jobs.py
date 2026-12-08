#!/usr/bin/env python3
"""Move cells with more than 20 million cached objects to <dir>/jobs_big.jsonl, to run after everything else.

  python3 -B scripts/split_big_jobs.py local_results/d3/jobs.jsonl [UNIQUE_FOR_SIZED]

Their memory estimate is replaced by the measured peak per cached object (2026-12-08, from completed closing runs at
7 million objects): S3-FIFO 252 B, TwoQ 219 B, S3FIFOd 190 B, FIFO 124 B; SIEVE and the ghost are taken as 140 B.
A 10% margin is added. For sized jobs (D2) the object count is estimated as fraction x distinct objects x 1.5, since
a byte-sized cache can hold more objects than that when popular objects are small. Nothing about what a cell computes
changes, only when it runs.
"""
import json
import sys
from pathlib import Path

PER_OBJ = {"s3fifo": 252, "2q": 219, "s3fifod": 190, "fifo": 124, "sieve": 140}
LIMIT = 20_000_000


def objects(j: dict) -> float:
    if j.get("sized"):
        return float(j["fraction"]) * j["extra"]["unique_objects"] * 1.5
    return j["capacity"]


def main() -> None:
    path = Path(sys.argv[1])
    jobs = [json.loads(l) for l in path.open() if l.strip()]
    small, big = [], []
    for j in jobs:
        n = objects(j)
        if n > LIMIT:
            j["est_gib"] = round(0.3 + n * PER_OBJ[j["policy"]] * 1.1 / 2**30, 2)
            big.append(j)
        else:
            small.append(j)
    path.write_text("".join(json.dumps(j) + "\n" for j in small))
    (path.parent / "jobs_big.jsonl").write_text("".join(json.dumps(j) + "\n" for j in big))
    for j in big:
        print(j["id"], j["est_gib"], file=sys.stderr)
    print(f"{len(small)} kept, {len(big)} moved to jobs_big.jsonl", file=sys.stderr)


if __name__ == "__main__":
    main()
