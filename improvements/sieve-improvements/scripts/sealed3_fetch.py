#!/usr/bin/env python3
"""Download sealed set 3 (docs/improvement_protocol.md, amendment 15) and record identities.

  python3 -B scripts/sealed3_fetch.py DEST_DIR

For each file: HTTP GET from the public cache-datasets bucket, byte length checked against the saved listing
(public_s3_key_inventory_oracleGeneral_20261018.json), SHA-256 written to local_results/sealed3/identity/downloads.log
as "OK <bytes> <sha256> <path>" before anything simulates it. Up to three attempts per file; a file that fails three
times is logged FAIL and the caller takes the next file in that family's draw order (amendment 15). Alibaba and
Tencent need distinct-object counts to apply the 100,000 floor, so this script downloads the first ten of each order;
the six kept per family are chosen by scripts/sealed3_jobs.py from the counts. Files already logged OK are skipped.
"""
from __future__ import annotations

import hashlib
import json
import random
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "local_results/provenance_sources/figure7_cache_dataset/public_s3_key_inventory_oracleGeneral_20261018.json"
LOG = ROOT / "local_results/sealed3/identity/downloads.log"
BASE = "https://cache-datasets.s3.amazonaws.com/"
PREFIX = "cache_dataset_oracleGeneral/"


def draw(objects: list, family: str) -> list:
    xs = sorted((o["key"], o["size_bytes"]) for o in objects
                if o["key"].split("/")[1] == family and o["key"].count("/") == 2)
    elig = [x for x in xs if 10e6 <= x[1] <= 1.5e9]
    random.Random(20261207).shuffle(elig)
    return elig


def wanted() -> list:
    objs = json.loads(INV.read_text())["objects"]
    size = {o["key"]: o["size_bytes"] for o in objs}
    out = []
    for fam in ("2020_alibabaBlock", "2020_tencentBlock"):
        out += draw(objs, fam)[:10]
    for c in (4, 11):
        k = f"{PREFIX}2020_twitter/cluster{c}.oracleGeneral.sample10.zst"
        out.append((k, size[k]))
    for i in (2, 3, 4, 5):
        k = f"{PREFIX}2022_metaStorage/block_traces_{i}.oracleGeneral.bin.zst"
        out.append((k, size[k]))
    return out


def done() -> set:
    if not LOG.exists():
        return set()
    return {line.split()[3] for line in LOG.read_text().splitlines() if line.startswith("OK ")}


def fetch(key: str, size: int, dest: Path) -> None:
    fam = key.split("/")[1]
    path = dest / fam / key.split("/")[-1]
    if str(path) in done():
        print("have", path.name, flush=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(1, 4):
        try:
            h = hashlib.sha256()
            n = 0
            t0 = time.time()
            with urllib.request.urlopen(BASE + key, timeout=120) as r, open(path, "wb") as f:
                while chunk := r.read(1 << 22):
                    h.update(chunk)
                    f.write(chunk)
                    n += len(chunk)
            if n != size:
                raise IOError(f"length {n} != listed {size}")
            with LOG.open("a") as lg:
                lg.write(f"OK {n} {h.hexdigest()} {path}\n")
            print(f"OK {path.name} {n/1e6:.0f} MB {n/1e6/(time.time()-t0):.1f} MB/s", flush=True)
            return
        except Exception as e:  # noqa: BLE001 - every failure is logged and retried
            with LOG.open("a") as lg:
                lg.write(f"RETRY {attempt} {key} {e}\n")
            print("retry", attempt, key, e, flush=True)
            time.sleep(10)
    with LOG.open("a") as lg:
        lg.write(f"FAIL {key}\n")


def main() -> None:
    dest = Path(sys.argv[1])
    LOG.parent.mkdir(parents=True, exist_ok=True)
    for key, size in wanted():
        fetch(key, size, dest)
    with LOG.open("a") as lg:
        lg.write("DONE\n")


if __name__ == "__main__":
    main()
