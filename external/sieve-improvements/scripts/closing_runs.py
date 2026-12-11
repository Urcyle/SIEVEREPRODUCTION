#!/usr/bin/env python3
"""Runner for the closing studies and the second sealed test (docs/closing_studies_protocol.md,
docs/improvement_protocol.md amendment 14).

A job is one simulator run. Jobs are JSON lines in a jobs file; each finished job writes one record
local_results/closing/runs/<job id>.json with the exact command, counters, wall time and binary SHA-256.
A job whose record exists is skipped, so the runner can be restarted. A job starts only when
MemAvailable minus its estimated peak leaves at least 4 GiB (the study's headroom rule).

  python3 -B scripts/closing_runs.py run JOBS.jsonl --workers 2
  python3 -B scripts/closing_runs.py table > local_results/closing/runs.csv

Job fields: id, study, trace (label), path, binary (repo-relative), policy (cli name), capacity, params (eviction
params or null), seed (int or null), admission (or null), est_gib (estimated peak), fraction, extra (dict, copied).
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/closing/runs"
GIB = 1024 ** 3
HEADROOM = int(float(os.environ.get("CLOSING_HEADROOM_GIB", "4")) * GIB)  # free memory kept beside a run
COUNTERS = re.compile(r"SIEVE_COUNTERS policy=(\S+) cache_size=(\d+) n_req=(\d+) n_miss=(\d+)"
                      r"(?: n_req_byte=(\d+) n_miss_byte=(\d+))?")
HAND = re.compile(r"SIEVE_HAND_RANK (.*)")  # amendment 15 D5 (build/sieve-improve-rank)
DIAG = re.compile(r"SIEVE_GHOST_DIAG (.*)")
_sha: dict = {}
_lock = threading.Lock()


def sha256(path: Path) -> str:
    key = str(path)
    if key not in _sha:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while b := f.read(1 << 20):
                h.update(b)
        _sha[key] = h.hexdigest()
    return _sha[key]


def mem_available() -> int:
    for line in open("/proc/meminfo"):
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) * 1024
    raise RuntimeError("no MemAvailable")


def command(job: dict) -> list[str]:
    # job["sized"] (amendment 15 D2): capacity is bytes and object sizes are used
    size_flag = [] if job.get("sized") else ["--ignore-obj-size", "1"]
    cmd = [str(ROOT / job["binary"]), job["path"], "oracleGeneral", job["policy"], str(job["capacity"]),
           *size_flag, "--num-thread", "1", "--warmup-sec", "-1"]
    if job.get("params"):
        cmd += ["--eviction-params", job["params"]]
    if job.get("admission"):
        cmd += ["--admission", job["admission"]]
    return cmd


def run_one(job: dict) -> None:
    out = OUT / f"{job['id']}.json"
    if out.exists():
        return
    need = int(job.get("est_gib", 1.0) * GIB)
    while True:
        with _lock:
            if mem_available() - need >= HEADROOM:
                break
        time.sleep(20)
    env = dict(os.environ)
    if job.get("seed") is not None:
        env["SIEVE_RNG_SEED"] = str(job["seed"])
    cmd = command(job)
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.time()
    log = OUT / f"{job['id']}.log"
    with open(log, "w") as fh:
        p = subprocess.Popen(cmd, stdout=fh, stderr=subprocess.STDOUT, env=env, preexec_fn=lambda: os.nice(10))
        _, status, usage = os.wait4(p.pid, 0)  # this child's own rusage, not the sum over threads' children
    returncode = os.waitstatus_to_exitcode(status)
    wall = time.time() - t0
    text = "\n".join(l for l in log.read_text(errors="replace").splitlines() if "SIEVE_" in l or "rror" in l)
    log.unlink()
    m = COUNTERS.search(text)
    rec = {"job": job, "command": cmd, "started_utc": started, "wall_seconds": round(wall, 1),
           "returncode": returncode, "binary_sha256": sha256(ROOT / job["binary"]),
           "peak_rss_kib": usage.ru_maxrss}
    if returncode != 0 or not m:
        rec["status"] = "failed"
        rec["tail"] = text[-2000:]
        (OUT / f"{job['id']}.failed.json").write_text(json.dumps(rec, indent=1))
        print(f"FAILED {job['id']} rc={returncode}", flush=True)
        return
    rec["status"] = "complete"
    rec["counters"] = {"policy": m.group(1), "cache_size": int(m.group(2)), "n_req": int(m.group(3)),
                       "n_miss": int(m.group(4))}
    if m.group(5) is not None:
        rec["counters"]["n_req_byte"] = int(m.group(5))
        rec["counters"]["n_miss_byte"] = int(m.group(6))
    h = HAND.search(text)
    if h:
        rec["hand_rank"] = {k: float(v) for k, v in (kv.split("=") for kv in h.group(1).split())}
    d = DIAG.search(text)
    if d:
        rec["diag"] = {k: int(v) for k, v in (kv.split("=") for kv in d.group(1).split())}
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1))
    tmp.rename(out)
    print(f"done {job['id']} miss={rec['counters']['n_miss']} wall={wall:.0f}s", flush=True)


def run(jobs_file: str, workers: int) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = [json.loads(l) for l in open(jobs_file) if l.strip()]
    for j in jobs:  # trace identity once per file, before any simulation of it (a known hash is checked by the caller)
        if not j.get("trace_sha256"):
            j["trace_sha256"] = sha256(Path(j["path"]))
    queue = [j for j in jobs if not (OUT / f"{j['id']}.json").exists()]
    print(f"{len(queue)} of {len(jobs)} jobs to run", flush=True)
    it = iter(queue)
    lock = threading.Lock()

    def worker():
        while True:
            with lock:
                job = next(it, None)
            if job is None:
                return
            run_one(job)
            time.sleep(2)

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for i, t in enumerate(threads):
        t.start()
        time.sleep(30 if i == 0 else 5)  # let the first run's memory show up before the next gate check
    for t in threads:
        t.join()


def table() -> None:
    w = csv.writer(sys.stdout)
    w.writerow(["id", "study", "trace", "fraction", "policy", "params", "seed", "capacity", "n_req", "n_miss",
                "wall_seconds", "peak_rss_kib", "trace_sha256", "binary_sha256", "diag"])
    for f in sorted(OUT.glob("*.json")):
        if f.name.endswith(".failed.json"):
            continue
        r = json.loads(f.read_text())
        j = r["job"]
        w.writerow([j["id"], j["study"], j["trace"], j["fraction"], j["policy"], j.get("params") or "",
                    "" if j.get("seed") is None else j["seed"], j["capacity"], r["counters"]["n_req"],
                    r["counters"]["n_miss"], r["wall_seconds"], r["peak_rss_kib"], j.get("trace_sha256", ""),
                    r["binary_sha256"], json.dumps(r.get("diag", ""))])


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "run":
        n = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 1
        run(sys.argv[2], n)
    elif len(sys.argv) == 2 and sys.argv[1] == "table":
        table()
    else:
        raise SystemExit(__doc__)
