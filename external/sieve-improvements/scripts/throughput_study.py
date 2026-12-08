#!/usr/bin/env python3
"""Concurrent throughput adaptation driver (docs/throughput_protocol.md).

  python3 -B scripts/throughput_study.py run [--passes 7]   # timed runs, resumable
  python3 -B scripts/throughput_study.py summarize          # tables and plots from saved runs

Runs execute one at a time. Nothing about the system is changed; context is only recorded.
"""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.run import file_sha256, mem_available_bytes
from sieve_repro.throughput import (CAPACITIES, PIN_ORDER, POLICIES, POLICIES_R2, POLICY_SPECS,
                                    RATIO_PAIRS, RATIO_PAIRS_R2, load_runs, make_plan, plan_key,
                                    plot_ratio, plot_throughput, quiet_runs, ratio_rows, stats_rows,
                                    write_csv)

BENCH = ROOT / "build/throughput/cache_bench"
OUT = ROOT / "local_results/throughput"
RUNS = OUT / "runs.jsonl"
RUNS_R2 = OUT / "runs_round2.jsonl"
WARMUP, REQUESTS, OBJECTS = 2_000_000, 4_000_000, 1_000_000


def read(path, default=None):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def busy_fraction(seconds=1.0):
    def snap():
        fields = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:]]
        return sum(fields), fields[3] + fields[4]  # total, idle + iowait
    t0, i0 = snap()
    time.sleep(seconds)
    t1, i1 = snap()
    return 1.0 - (i1 - i0) / max(1, t1 - t0)


def max_temp_c():
    temps = []
    for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        value = read(zone)
        if value and value.lstrip("-").isdigit():
            temps.append(int(value) / 1000)
    return max(temps) if temps else None


def core_mhz(cpus):
    out = []
    for cpu in cpus:
        value = read(f"/sys/devices/system/cpu/cpu{cpu}/cpufreq/scaling_cur_freq")
        out.append(int(value) / 1000 if value and value.isdigit() else None)
    return out


def power_state():
    return {p.parent.name: read(p) for p in Path("/sys/class/power_supply").glob("*/online")}


def context(cpus):
    return {"loadavg_1m": float(read("/proc/loadavg").split()[0]), "core_mhz": core_mhz(cpus),
            "max_temp_c": max_temp_c(), "power_online": power_state(),
            "mem_available_bytes": mem_available_bytes()}


def environment():
    return {"host": platform.node(), "kernel": platform.release(), "machine": platform.machine(),
            "governor": read("/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor"),
            "boost": read("/sys/devices/system/cpu/cpufreq/boost"),
            "smt_active": read("/sys/devices/system/cpu/smt/active"),
            "cpu_model": next((l.split(":", 1)[1].strip() for l in Path("/proc/cpuinfo").read_text().splitlines()
                               if l.startswith("model name")), None),
            "logical_cpus": os.cpu_count(), "bench_sha256": file_sha256(BENCH),
            "bench_source_sha256": file_sha256(ROOT / "throughput/cache_bench.cpp"),
            "protocol_sha256": file_sha256(ROOT / "docs/throughput_protocol.md"),
            "recorded_at_utc": datetime.now(timezone.utc).isoformat()}


def run_plan(passes, round2=False):
    runs_path = RUNS_R2 if round2 else RUNS
    policies = POLICIES_R2 if round2 else POLICIES
    OUT.mkdir(parents=True, exist_ok=True)
    env_path = OUT / ("environment_round2.json" if round2 else "environment.json")
    if not env_path.exists():
        env_path.write_text(json.dumps(environment(), indent=2, sort_keys=True) + "\n")
    done = {plan_key(r) for r in load_runs(runs_path)}
    plan = [p for p in make_plan(passes, policies=policies) if plan_key(p) not in done]
    print(f"{len(plan)} runs to do", flush=True)
    for item in plan:
        cpus = list(PIN_ORDER[:item["threads"]])
        harness_policy, shards = POLICY_SPECS[item["policy"]]
        command = [str(BENCH), "--policy", harness_policy, "--shards", str(shards), "--threads", str(item["threads"]),
                   "--capacity-per-thread", str(CAPACITIES[item["capacity"]]),
                   "--objects-per-thread", str(OBJECTS), "--alpha", "1.0", "--warmup", str(WARMUP),
                   "--requests", str(REQUESTS), "--seed", "42", "--cpus", ",".join(map(str, cpus))]
        busy = busy_fraction(1.0)
        before = context(cpus)
        done_proc = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        after = context(cpus)
        if done_proc.returncode != 0:
            failure = {"item": item, "returncode": done_proc.returncode, "stderr": done_proc.stderr[-800:]}
            with (OUT / "failures.jsonl").open("a") as handle:
                handle.write(json.dumps(failure) + "\n")
            raise SystemExit(f"run failed: {failure}")
        result = json.loads(done_proc.stdout)
        result["label"] = item["policy"]
        record = {**item, **{k: v for k, v in result.items() if k != "policy"}, "command": command,
                  "context": {"background_busy_before": busy, "before": before, "after": after}}
        with runs_path.open("a") as handle:
            handle.write(json.dumps(record, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        print(f"rep{item['rep']} T={item['threads']} {item['capacity']:5s} {item['policy']:12s} "
              f"{result['mops']:8.3f} Mops/s miss={result['timed_misses']/result['timed_requests']:.4f} "
              f"busy={busy:.2f}", flush=True)


def summarize(round2=False):
    runs_path = RUNS_R2 if round2 else RUNS
    policies = POLICIES_R2 if round2 else POLICIES
    pairs = RATIO_PAIRS_R2 if round2 else RATIO_PAIRS
    tag = "_round2" if round2 else ""
    runs = load_runs(runs_path)
    if not runs:
        raise SystemExit("no runs saved")
    quiet = quiet_runs(runs)
    write_csv(OUT / f"throughput_cells_all{tag}.csv", stats_rows(runs, "all runs", policies))
    write_csv(OUT / f"throughput_ratios_all{tag}.csv", ratio_rows(runs, "all runs", pairs))
    figures = plot_throughput(runs, OUT / "figures", f"throughput_all{tag}", f"(all {len(runs)} runs)", policies)
    figures += plot_ratio(runs, OUT / "figures", f"throughput_ratio_all{tag}", f"(all {len(runs)} runs)", pairs)
    if quiet:
        write_csv(OUT / f"throughput_cells_quiet{tag}.csv", stats_rows(quiet, "background busy < 25%", policies))
        write_csv(OUT / f"throughput_ratios_quiet{tag}.csv", ratio_rows(quiet, "background busy < 25%", pairs))
        figures += plot_throughput(quiet, OUT / "figures", f"throughput_quiet{tag}", f"(quiet only, {len(quiet)} runs)", policies)
        figures += plot_ratio(quiet, OUT / "figures", f"throughput_ratio_quiet{tag}", f"(quiet only, {len(quiet)} runs)", pairs)
    summary = {"runs": len(runs), "quiet_runs": len(quiet), "figures": [str(p) for p in figures]}
    (OUT / f"summary{tag}.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("command", choices=("run", "summarize"))
    parser.add_argument("--passes", type=int, default=7)
    parser.add_argument("--round2", action="store_true", help="five designs incl. sharded (amendment 1)")
    args = parser.parse_args()
    if args.command == "run":
        if not BENCH.is_file():
            raise SystemExit("build first: bash scripts/build_throughput.sh")
        run_plan(args.passes, args.round2)
    else:
        summarize(args.round2)


if __name__ == "__main__":
    main()
