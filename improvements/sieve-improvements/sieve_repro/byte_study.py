"""Exact-counter runner for artifact-native byte-capacity studies."""

from datetime import datetime, timezone
from hashlib import sha256
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time

from .core import parse_counters
from .run import (GIB, check_memory, file_sha256, mem_available_bytes,
                  process_tree_rss_bytes)


BYTE_POLICIES = {"fifo": "FIFO", "lru": "LRU", "clock": "Clock", "sieve": "Sieve",
                 "arc": "ARC", "lfu": "LFU"}
BYTE_WSS = re.compile(r"working set size:\s*(\d+) object\s+(\d+) byte")
BYTE_FRACTIONS = (0.001, 0.10)
BYTE_WSS_RULE = ("pinned artifact cal_working_set_size: sum req->obj_size on the first "
                 "observed request for each object ID; later sizes for that ID are skipped")


def parse_byte_sim_output(output: str, *, expected_policy: str, fraction: float,
                          expected_records: int, expected_zero_size_count: int,
                          expected_request_bytes: int) -> dict:
    counters = [parse_counters(line) for line in output.splitlines()
                if line.startswith("SIEVE_COUNTERS")]
    wss_matches = BYTE_WSS.findall(output)
    if len(counters) != 1 or counters[0]["policy"] != expected_policy:
        raise ValueError("simulator did not emit one matching exact-counter line")
    if len(wss_matches) != 1:
        raise ValueError("simulator did not emit one unambiguous byte working-set line")
    if type(fraction) not in (int, float) or not 0 < fraction < 1:
        raise ValueError("byte capacity fraction must be between zero and one")
    values = (expected_records, expected_zero_size_count, expected_request_bytes)
    if (any(type(value) is not int or value < 0 for value in values) or
            expected_records <= 0 or expected_zero_size_count > expected_records):
        raise ValueError("invalid validated byte-trace counters")

    record = counters[0]
    unique_objects, unique_object_bytes = map(int, wss_matches[0])
    expected_capacity = int(unique_object_bytes * fraction)
    expected_requests = expected_records - expected_zero_size_count
    if record["cache_size"] != expected_capacity:
        raise ValueError("byte capacity differs from artifact WSS times configured fraction")
    if record["n_req"] != expected_requests:
        raise ValueError("simulator request count differs from the validated reader schema")
    if record["n_req_byte"] != expected_request_bytes:
        raise ValueError("simulator request-byte counter differs from the independent scan")
    if (record["n_miss"] > record["n_req"] or
            record["n_miss_byte"] > record["n_req_byte"]):
        raise ValueError("miss counters exceed their exact request denominators")
    return {**record, "unique_objects": unique_objects,
            "unique_object_bytes_first_seen": unique_object_bytes,
            "capacity_fraction": float(fraction), "capacity_unit": "bytes"}


def _atomic_json(path: Path, value: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w") as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def _run_id(spec: dict) -> str:
    encoded = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
    return sha256(encoded).hexdigest()[:16]


def _validate_scan(trace: Path, scan_path: Path) -> tuple[dict, str]:
    if not scan_path.is_file():
        raise FileNotFoundError(f"byte scan record is missing: {scan_path}")
    scan = json.loads(scan_path.read_text())
    if scan.get("status") != "passed":
        raise ValueError("byte scan record did not pass")
    working = scan.get("working_set", {})
    if (scan.get("trace_sha256_after") != file_sha256(trace) or
            not working.get("stream_sha256") or
            type(working.get("request_bytes")) is not int or
            type(working.get("record_count")) is not int or
            type(working.get("zero_size_count")) is not int):
        raise ValueError("byte scan record is incomplete or bound to a different trace")
    if working["record_count"] != scan.get("trace_schema", {}).get("record_count"):
        raise ValueError("byte scan record count differs from its schema")
    return scan, file_sha256(scan_path)


def run_byte_configuration(*, trace: Path, scan_path: Path, policy: str,
                           fraction: float, binary: Path, output_root: Path,
                           workload_label: str, estimated_peak_bytes: int = 3 * GIB) -> dict:
    """Run one full trace/configuration with native WSS sizing and durable counters."""
    trace = Path(trace).resolve()
    scan_path = Path(scan_path).resolve()
    binary = Path(binary).resolve()
    output_root = Path(output_root).resolve()
    if (policy not in BYTE_POLICIES or type(fraction) not in (int, float) or
            not 0 < fraction < 1):
        raise ValueError("unsupported byte policy or capacity fraction")
    if not trace.is_file() or not binary.is_file():
        raise FileNotFoundError("byte trace or simulator binary is missing")
    scan, scan_hash = _validate_scan(trace, scan_path)
    input_hash = file_sha256(trace)
    trace_schema = scan["trace_schema"]
    working = scan["working_set"]
    binary_hash = file_sha256(binary)
    source_file = Path(__file__).resolve()
    spec = {"study": "artifact_native_byte_capacity", "workload_label": workload_label,
            "trace_path": str(trace), "trace_sha256": input_hash,
            "stream_sha256": working["stream_sha256"],
            "scan_record_path": str(scan_path), "scan_record_sha256": scan_hash,
            "record_count": trace_schema["record_count"],
            "zero_size_count": trace_schema["zero_size_count"],
            "request_bytes": working["request_bytes"], "policy": policy,
            "capacity_fraction": fraction, "capacity_unit": "bytes",
            "wss_rule": BYTE_WSS_RULE, "ignore_object_size": False,
            "consider_object_metadata": False, "warmup_sec": -1, "threads": 1,
            "binary_sha256": binary_hash, "runner_sha256": file_sha256(source_file)}
    identity = _run_id(spec)
    run_dir = output_root / "runs" / identity
    run_dir.mkdir(parents=True, exist_ok=True)
    complete_path = run_dir / "complete.json"
    if complete_path.is_file():
        cached = json.loads(complete_path.read_text())
        if cached.get("status") != "complete" or cached.get("spec") != spec:
            raise ValueError("cached byte run has a stale specification")
        log = Path(cached["log"])
        if not log.is_file() or file_sha256(log) != cached.get("log_sha256"):
            raise ValueError("cached byte run log is missing or changed")
        parsed = parse_byte_sim_output(
            log.read_text(errors="strict"), expected_policy=BYTE_POLICIES[policy],
            fraction=fraction, expected_records=trace_schema["record_count"],
            expected_zero_size_count=trace_schema["zero_size_count"],
            expected_request_bytes=working["request_bytes"])
        if any(cached.get(key) != value for key, value in parsed.items()):
            raise ValueError("cached byte counters differ from their raw log")
        return cached

    lock_path = output_root / "simulation.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise RuntimeError("another byte-study simulator is active") from error
        check_memory(mem_available_bytes(), estimated_peak_bytes)
        attempts = sorted(run_dir.glob("attempt-*.json"))
        attempt = len(attempts) + 1
        attempt_path = run_dir / f"attempt-{attempt:04d}.json"
        log_path = run_dir / f"attempt-{attempt:04d}.log"
        command = [str(binary), str(trace), "oracleGeneral", policy, str(fraction),
                   "--ignore-obj-size", "0", "--num-thread", "1", "--warmup-sec", "-1"]
        record = {"status": "running", "run_id": identity, "attempt": attempt,
                  "spec": spec, "command": command, "log": str(log_path),
                  "started_at_utc": datetime.now(timezone.utc).isoformat(),
                  "available_before_bytes": mem_available_bytes(),
                  "estimated_peak_bytes": estimated_peak_bytes,
                  "input_sha256_before": input_hash}
        _atomic_json(attempt_path, record)
        proc = None
        sampled_peak = 0
        wait4_peak_kib = None
        started = time.monotonic()
        try:
            with tempfile.TemporaryDirectory(prefix="sieve-byte-run-") as cwd:
                with log_path.open("w") as log:
                    proc = subprocess.Popen(command, cwd=cwd, stdout=log,
                                            stderr=subprocess.STDOUT,
                                            start_new_session=True)
                    while True:
                        sampled_peak = max(sampled_peak,
                                           process_tree_rss_bytes(proc.pid))
                        finished, status, usage = os.wait4(proc.pid, os.WNOHANG)
                        if finished:
                            proc.returncode = os.waitstatus_to_exitcode(status)
                            wait4_peak_kib = usage.ru_maxrss
                            break
                        if sampled_peak > 12 * GIB:
                            raise MemoryError("byte simulator crossed the 12 GiB soft RSS limit")
                        if mem_available_bytes() < 4 * GIB:
                            raise MemoryError("byte simulator crossed the 4 GiB RAM reserve")
                        time.sleep(0.1)
            elapsed = time.monotonic() - started
            if proc.returncode != 0:
                raise RuntimeError(f"byte simulator exited {proc.returncode}")
            if file_sha256(trace) != input_hash:
                raise ValueError("trace changed while byte simulator was running")
            output = log_path.read_text(errors="strict")
            parsed = parse_byte_sim_output(
                output, expected_policy=BYTE_POLICIES[policy], fraction=fraction,
                expected_records=trace_schema["record_count"],
                expected_zero_size_count=trace_schema["zero_size_count"],
                expected_request_bytes=working["request_bytes"])
            complete = {**record, **parsed, "status": "complete", "exit_code": 0,
                        "elapsed_seconds": round(elapsed, 3),
                        "peak_rss_kib": (sampled_peak + 1023) // 1024,
                        "wait4_peak_rss_kib": wait4_peak_kib,
                        "resource_measurement": "process-tree RSS sampled every 0.1 seconds",
                        "log_sha256": file_sha256(log_path),
                        "input_sha256_after": file_sha256(trace),
                        "finished_at_utc": datetime.now(timezone.utc).isoformat()}
            _atomic_json(complete_path, complete)
            _atomic_json(attempt_path, complete)
            return complete
        except BaseException as error:
            if proc is not None and proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=5)
                except ProcessLookupError:
                    proc.wait()
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
            record.update({"status": "failed", "error": f"{type(error).__name__}: {error}",
                           "exit_code": proc.returncode if proc else None,
                           "elapsed_seconds": round(time.monotonic() - started, 3),
                           "peak_rss_kib": (sampled_peak + 1023) // 1024,
                           "finished_at_utc": datetime.now(timezone.utc).isoformat()})
            _atomic_json(attempt_path, record)
            raise
