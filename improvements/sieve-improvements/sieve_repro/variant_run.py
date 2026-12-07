"""Serial, resumable runs of the SIEVE variant simulator with exact counters.

Every record binds the trace SHA-256, the exact parameters, the binary SHA-256 and (for
real traces) the saved baseline run it is compared against. See docs/variant_protocol.md.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from .core import parse_counters
from .run import (GIB, _atomic_record, check_memory, file_sha256, mem_available_bytes, run_id)

BLOOM_BYTES_PER_ID = 64  # glib hash-table entry plus allocator slack, measured conservatively
POLICY_NAMES = {"sieve": "Sieve", "fifo": "FIFO"}


def build_command(*, binary: Path, trace: Path, policy: str, capacity_objects: int,
                  eviction_params: str | None, admission: str | None) -> list[str]:
    if policy not in POLICY_NAMES:
        raise ValueError("variant runner supports only sieve and fifo")
    if capacity_objects <= 0:
        raise ValueError("capacity must be a positive object count")
    if eviction_params is not None and policy != "sieve":
        raise ValueError("eviction parameters apply to sieve only")
    if admission not in (None, "bloom-filter"):
        raise ValueError("unsupported admission")
    command = [str(binary), str(trace), "oracleGeneral", policy, str(capacity_objects),
               "--ignore-obj-size", "1", "--num-thread", "1", "--warmup-sec", "-1"]
    if eviction_params is not None:
        command += ["--eviction-params", eviction_params]
    if admission is not None:
        command += ["-a", admission]
    return command


def estimate_peak(*, baseline_peak_kib: int | None, unique_objects: int, admission: str | None) -> int:
    base = int(baseline_peak_kib * 1024 * 1.5) + GIB // 4 if baseline_peak_kib else GIB
    base = max(base, GIB // 2)
    if admission:
        base += unique_objects * BLOOM_BYTES_PER_ID
    return base


def parse_run(stdout: str, *, policy: str, capacity_objects: int, expected_requests: int | None) -> dict:
    records = [parse_counters(line) for line in stdout.splitlines() if line.startswith("SIEVE_COUNTERS")]
    if len(records) != 1 or records[0]["policy"] != POLICY_NAMES[policy]:
        raise ValueError("simulator did not emit exactly one matching counter record")
    record = records[0]
    if record["cache_size"] != capacity_objects:
        raise ValueError(f"simulator capacity {record['cache_size']} != requested {capacity_objects}")
    if expected_requests is not None and record["n_req"] != expected_requests:
        raise ValueError(f"request count {record['n_req']} != expected {expected_requests}")
    if record["n_req"] <= 0 or not 0 <= record["n_miss"] <= record["n_req"]:
        raise ValueError("implausible counters")
    return record


def load_complete(output_root: Path, spec: dict) -> dict | None:
    path = Path(output_root) / "runs" / run_id(spec) / "complete.json"
    if not path.is_file():
        return None
    record = json.loads(path.read_text())
    if record.get("spec") != spec or record.get("status") != "complete":
        raise ValueError(f"stale or mismatched record for run {run_id(spec)}")
    return record


def run_variant(*, binary: Path, trace: Path, trace_sha256: str, workload_label: str,
                policy: str, capacity_objects: int, capacity_label: str,
                eviction_params: str | None = None, admission: str | None = None,
                unique_objects: int, expected_requests: int | None,
                baseline_run_id: str | None, baseline_peak_kib: int | None,
                output_root: Path, max_seconds: int = 6 * 3600) -> dict:
    binary, trace, output_root = Path(binary).resolve(), Path(trace), Path(output_root)
    binary_sha = file_sha256(binary)
    spec = {"binary_sha256": binary_sha, "trace_sha256": trace_sha256,
            "workload_label": workload_label, "policy": policy,
            "capacity_objects": capacity_objects, "capacity_label": capacity_label,
            "ignore_object_size": True, "warmup_seconds": -1, "threads": 1}
    if eviction_params is not None:
        spec["eviction_params"] = eviction_params
    if admission is not None:
        spec["admission"] = admission
    if baseline_run_id is not None:
        spec["baseline_run_id"] = baseline_run_id
    previous = load_complete(output_root, spec)
    if previous is not None:
        return previous
    command = build_command(binary=binary, trace=trace, policy=policy,
                            capacity_objects=capacity_objects,
                            eviction_params=eviction_params, admission=admission)
    estimate = estimate_peak(baseline_peak_kib=baseline_peak_kib, unique_objects=unique_objects,
                             admission=admission)
    check_memory(mem_available_bytes(), estimate)
    run_dir = output_root / "runs" / run_id(spec)
    run_dir.mkdir(parents=True, exist_ok=True)
    attempt = len(list(run_dir.glob("attempt-*.json"))) + 1
    log_path = run_dir / f"attempt-{attempt:04d}.log"
    started = datetime.now(timezone.utc).isoformat()
    t0 = time.monotonic()
    failure = None
    peak_kib = None
    exit_code = None
    with tempfile.TemporaryDirectory(prefix="sieve_variant_") as scratch, log_path.open("w") as log:
        proc = subprocess.Popen(command, cwd=scratch, stdout=log, stderr=subprocess.STDOUT)
        deadline = t0 + max_seconds
        while True:
            pid, status, usage = os.wait4(proc.pid, os.WNOHANG)
            if pid:
                proc.returncode = os.waitstatus_to_exitcode(status)
                exit_code, peak_kib = proc.returncode, usage.ru_maxrss
                break
            if time.monotonic() > deadline:
                proc.kill()
                os.wait4(proc.pid, 0)
                exit_code, failure = -9, f"timed out after {max_seconds} s"
                break
            time.sleep(0.5)
    elapsed = time.monotonic() - t0
    counters = None
    if failure is None and exit_code == 0:
        try:
            counters = parse_run(log_path.read_text(errors="replace"), policy=policy,
                                 capacity_objects=capacity_objects,
                                 expected_requests=expected_requests)
        except ValueError as error:
            failure = str(error)
    elif failure is None:
        failure = f"simulator exited {exit_code}"
    base = {"attempt": attempt, "command": command, "started_at_utc": started,
            "elapsed_seconds": elapsed, "exit_code": exit_code, "peak_rss_kib": peak_kib,
            "log": str(log_path), "estimated_peak_bytes": estimate, "spec": spec,
            "unique_objects": unique_objects, "run_id": run_id(spec)}
    if failure is not None:
        _atomic_record(run_dir / f"attempt-{attempt:04d}.json",
                       {**base, "status": "failed", "failure": failure})
        raise RuntimeError(f"variant run failed ({run_id(spec)}): {failure}")
    record = {**base, "status": "complete", "cache_size": counters["cache_size"],
              "n_req": counters["n_req"], "n_miss": counters["n_miss"],
              "finished_at_utc": datetime.now(timezone.utc).isoformat()}
    _atomic_record(run_dir / f"attempt-{attempt:04d}.json", record)
    _atomic_record(run_dir / "complete.json", record)
    return record
