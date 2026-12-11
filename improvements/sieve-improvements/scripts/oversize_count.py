#!/usr/bin/env python3
"""D2 (amendment 15): requests too large to insert, for each D2 cache size.

  python3 -B scripts/oversize_count.py TRACE.zst B1 [B2 ...]

Prints file,n_req,B,requests_over_B,bytes_over_B for each B. libCacheSim refuses an insert when
size + metadata (0 here) > cache bytes, so "too large" is size > B. Such a request is always a miss and its object is
never cached.
"""
import os
import subprocess
import sys

import numpy as np

DT = np.dtype([("t", "<u4"), ("id", "<u8"), ("sz", "<u4"), ("nx", "<i8")])


def main() -> None:
    path, caps = sys.argv[1], [int(x) for x in sys.argv[2:]]
    proc = subprocess.Popen(["zstd", "-dcq", os.path.realpath(path)], stdout=subprocess.PIPE)
    n = 0
    over = [0] * len(caps)
    over_b = [0] * len(caps)
    while True:
        buf = proc.stdout.read(24 * 4_000_000)
        if not buf:
            break
        a = np.frombuffer(buf[: len(buf) // 24 * 24], dtype=DT)["sz"].astype(np.uint64)
        n += len(a)
        for i, b in enumerate(caps):
            m = a > np.uint64(b)
            over[i] += int(np.count_nonzero(m))
            over_b[i] += int(a[m].sum())
    if proc.wait() != 0:
        raise SystemExit(f"zstd failed on {path}")
    for b, c, cb in zip(caps, over, over_b):
        print(f"{os.path.basename(path)},{n},{b},{c},{cb}", flush=True)


if __name__ == "__main__":
    main()
