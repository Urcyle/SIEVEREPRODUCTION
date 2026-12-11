#!/usr/bin/env python3
"""D2 (amendment 15): byte miss ratio, sized runs at B = 0.1% and 10% of each trace's footprint bytes.

  python3 -B scripts/d2_jobs.py > local_results/d2/jobs.jsonl

Footprints come from local_results/d2/footprints.csv (scripts/footprint_bytes.py: first-seen size of each distinct
object). The ghost table has N = floor(0.25 x B / s_bar) entries, s_bar = footprint bytes / distinct objects, set
with `ghost-fp-n=N` in build/sieve-improve-bytes; the other three policies use the study binary (both builds are the
same simulator, and `ghost-fp-n=0` equals the study binary's sized SIEVE: tests/test_sized_ghost.py). Primary traces
come first; Meta CDN (size field saturated, amendment 15a) is listed after them and reported separately. A trace whose
footprint has not been computed yet is skipped with a note on stderr, so the list can be regenerated and the runner
resumed when it is.
"""
import csv
import glob
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = "build/sieve-improve/bin/cachesim"
BYTES = "build/sieve-improve-bytes/bin/cachesim"
FRACTIONS = ("0.001", "0.1")
TRACES = [  # (label, footprint file name, run-record label, group)
    ("wiki_2019t", "wiki_2019t.oracleGeneral.zst", "wiki_2019t", "primary"),
    ("tencent_photo2", "tencent_photo2.oracleGeneral.zst", "tencent_photo2_sealed", "primary"),
    ("wiki_2019u", "wiki_2019u.oracleGeneral.zst", "wiki_2019u_sealed", "primary"),
    ("tencent_photo1", "tencent_photo1.oracleGeneral.zst", "tencent_photo1_sealed", "primary"),
    ("meta_reag", "meta_reag.oracleGeneral.zst", "meta_reag", "saturated"),
    ("meta_rprn", "meta_rprn.oracleGeneral.zst", "meta_rprn", "saturated"),
    ("meta_rnha", "meta_rnha.oracleGeneral.zst", "meta_rnha", "saturated"),
]


def main() -> None:
    foot = {}
    for r in csv.reader((ROOT / "local_results/d2/footprints.csv").open()):
        if r:
            foot[r[0]] = dict(n_req=int(r[1]), unique=int(r[2]), bytes=int(r[3]), sat_req=int(r[4]))
    run_path = {}
    for p in glob.glob(str(ROOT / "local_results/improvement/runs/*/complete.json")):
        d = json.loads(Path(p).read_text())
        run_path.setdefault(d["spec"]["trace"], (d["command"][1], d.get("trace_sha256")))
    for label, fname, rl, group in TRACES:
        if fname not in foot:
            print(f"skip {label}: footprint not computed yet", file=sys.stderr)
            continue
        f = foot[fname]
        path, sha = run_path[rl]
        s_bar = f["bytes"] / f["unique"]
        for fr in FRACTIONS:
            b = int(f["bytes"] * float(fr))
            n = int(0.25 * b / s_bar)
            est = round(0.5 + f["unique"] * float(fr) * 400 / 2**30 * 2, 2)
            pols = {"sieve": (STUDY, "sieve", None), "fp0.25": (BYTES, "sieve", f"ghost-fp-n={n}"),
                    "s3fifo": (STUDY, "s3fifo", None), "s3fifod": (STUDY, "s3fifod", None)}
            for lab, (binary, cli, par) in pols.items():
                print(json.dumps(dict(id=f"d2_{label}_{fr}_{lab}", study="d2", trace=label, path=path, binary=binary,
                                      policy=cli, capacity=b, params=par, est_gib=est, fraction=fr, seed=None,
                                      admission=None, trace_sha256=sha, sized=True,
                                      extra={"label": lab, "group": group, "footprint_bytes": f["bytes"],
                                             "unique_objects": f["unique"], "ghost_entries": n,
                                             "saturated_requests": f["sat_req"]})))


if __name__ == "__main__":
    main()
