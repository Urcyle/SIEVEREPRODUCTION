#!/usr/bin/env python3
"""D2 (amendment 15): exact byte footprint of an oracleGeneral trace, by first-seen object size.

  python3 scripts/footprint_bytes.py TRACE.zst SCRATCH_DIR

Prints one CSV line: file,n_req,unique_objects,footprint_bytes,saturated_requests,saturated_footprint_objects,
size_changing_objects. "Saturated" means the 32-bit size field holds 4294967295 (amendment 15a). Object IDs are
partitioned by hash into files on disk (as count_big.py), each holding (id, size) of the first occurrence of an ID
within a 4M-record chunk, in trace order; the first occurrence over a partition is then the first-seen size.
"""
import os
import shutil
import subprocess
import sys

import numpy as np

DT = np.dtype([("t", "<u4"), ("id", "<u8"), ("sz", "<u4"), ("nx", "<i8")])
PAIR = np.dtype([("id", "<u8"), ("sz", "<u4")])
P = 32
SAT = np.uint32(4294967295)


def main() -> None:
    path, tmp = sys.argv[1], sys.argv[2]
    os.makedirs(tmp, exist_ok=True)
    outs = [open(f"{tmp}/p{i}.bin", "wb") for i in range(P)]
    proc = subprocess.Popen(["zstd", "-dcq", os.path.realpath(path)], stdout=subprocess.PIPE)
    n = sat = 0
    while True:
        buf = proc.stdout.read(24 * 4_000_000)
        if not buf:
            break
        a = np.frombuffer(buf[: len(buf) // 24 * 24], dtype=DT)
        n += len(a)
        sat += int(np.count_nonzero(a["sz"] == SAT))
        k = ((a["id"] * np.uint64(0x9E3779B97F4A7C15)) >> np.uint64(59)).astype(np.int64)
        for i in range(P):
            s = a[k == i]
            if s.size:
                _, first = np.unique(s["id"], return_index=True)
                first.sort()
                pairs = np.empty(len(first), dtype=PAIR)
                pairs["id"] = s["id"][first]
                pairs["sz"] = s["sz"][first]
                outs[i].write(pairs.tobytes())
    proc.wait()
    for o in outs:
        o.close()
    uniq = foot = sat_obj = changing = 0
    for i in range(P):
        pr = np.fromfile(f"{tmp}/p{i}.bin", dtype=PAIR)
        if pr.size == 0:
            continue
        ids, first, inv = np.unique(pr["id"], return_index=True, return_inverse=True)
        sizes = pr["sz"][first].astype(np.uint64)
        uniq += len(ids)
        foot += int(sizes.sum())
        sat_obj += int(np.count_nonzero(pr["sz"][first] == SAT))
        mx = np.zeros(len(ids), dtype=np.uint64)
        mn = np.full(len(ids), np.iinfo(np.uint64).max, dtype=np.uint64)
        np.maximum.at(mx, inv, pr["sz"].astype(np.uint64))
        np.minimum.at(mn, inv, pr["sz"].astype(np.uint64))
        changing += int(np.count_nonzero(mx != mn))  # only across chunks' first occurrences: a lower bound
    shutil.rmtree(tmp)
    print(f"{os.path.basename(path)},{n},{uniq},{foot},{sat},{sat_obj},{changing}", flush=True)


if __name__ == "__main__":
    main()
