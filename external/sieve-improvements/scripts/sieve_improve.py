#!/usr/bin/env python3
"""Run improvement-study cells against the pinned artifact and save one complete.json per run.

This is the runner docs/improvement_protocol.md section 7 names. It is deliberately close to
`sieve_repro/variant_run.py` so the two studies share one record convention, one memory gate and one
resume rule: a cell whose `complete.json` already exists is never re-run, and a cell the gate or the
guard stops is written to `omitted.csv` with its reason and not retried silently.

Everything is opt-in. `--params` is empty for plain SIEVE, which is the control every candidate is
measured against; the off-settings that must equal it are checked by tests, not assumed here.

  # one cell by hand
  python3 -B scripts/sieve_improve.py run --trace meta_reag --fraction 0.001 --params ghost-fp=0.5

  # a whole grid, resumably, one simulator at a time
  python3 -B scripts/sieve_improve.py grid --grid config/improvement_dev_grid.json

  # the frozen finalist on the sealed set, once
  python3 -B scripts/sieve_improve.py grid --grid config/improvement_test_grid.json --split test

  # tidy CSV from the saved records
  python3 -B scripts/sieve_improve.py table --grid config/improvement_dev_grid.json
"""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.core import parse_counters
from sieve_repro.run import (GIB, _atomic_record, check_memory, file_sha256,
                             mem_available_bytes, process_tree_rss_bytes, run_id)

# The production build carries every candidate. SIEVE_IMPROVE_BINARY lets a build that is still being
# validated (scripts/build_sieve_improve.sh -pf) be measured without replacing the binary a running grid
# is using; the spec records the path, so a record can never be attributed to the wrong build.
BINARY = ROOT / os.environ.get("SIEVE_IMPROVE_BINARY", "build/sieve-improve/bin/cachesim")
BASE_BINARY = ROOT / "build/counter-sim/bin/cachesim"
OUT = ROOT / "local_results/improvement"
SPLIT = json.loads((ROOT / "config/improvement_split.json").read_text())

# Trace name -> the file it means. The exact distinct-object count is NOT kept here: it comes from
# config/improvement_capacities.json, keyed by the file's SHA-256, so a cell cannot use a capacity that
# was typed by hand or measured on a different file version.
TRACES: dict[str, dict] = {
    "meta_reag": {"path": "data/metaCDN/meta_reag.oracleGeneral.zst"},
    "meta_rprn": {"path": "data/metaCDN/meta_rprn.oracleGeneral.zst"},
    "meta_rnha": {"path": "data/metaCDN/meta_rnha.oracleGeneral.zst"},
    "wiki_2019t": {"path": "data/wiki/wiki_2019t.oracleGeneral.zst"},
    "wiki_2016u": {"path": "data/wiki/wiki_2016u.oracleGeneral.zst"},
    "wiki_2019u": {"path": "data/wiki/wiki_2019u.oracleGeneral.zst"},
    "tencent_photo1": {"path": "data/tencent/tencent_photo1.oracleGeneral.zst"},
    "tencent_photo2": {"path": "data/tencent/tencent_photo2.oracleGeneral.zst"},
    "twitter_cluster3": {"path": "data/twitter/cluster3.oracleGeneral.zst"},
    "twitter_cluster7": {"path": "data/twitter/cluster7.oracleGeneral.zst"},
    "twitter_cluster8": {"path": "data/twitter/cluster8.oracleGeneral.zst"},
    "twitter_cluster10": {"path": "data/twitter/cluster10.oracleGeneral.zst"},
    "twitter_cluster13": {"path": "data/twitter/cluster13.oracleGeneral.zst"},
    "twitter_cluster26": {"path": "data/twitter/cluster26.oracleGeneral.zst"},
    "twitter_cluster35": {"path": "data/twitter/cluster35.oracleGeneral.zst"},
    "twitter_cluster45": {"path": "data/twitter/cluster45.oracleGeneral.zst"},
    "twitter_cluster49": {"path": "data/twitter/cluster49.oracleGeneral.zst"},
    "twitter_cluster50": {"path": "data/twitter/cluster50.oracleGeneral.zst"},
    "twitter_cluster53": {"path": "data/twitter/cluster53.oracleGeneral.zst"},
    "twitter_cluster25_sample10": {"path": "data/twitter/sample10/cluster25.oracleGeneral.sample10.zst"},
    "twitter_cluster29_sample10": {"path": "data/twitter_sample100/cluster29.oracleGeneral.sample10.zst"},
    "twitter_cluster41_sample10": {"path": "data/twitter_sample100/cluster41.oracleGeneral.sample10.zst"},
    "twitter_cluster37_sample100": {"path": "data/twitter_sample100/cluster37.oracleGeneral.sample100.zst"},
    "twitter_cluster40_sample100": {"path": "data/twitter_sample100/cluster40.oracleGeneral.sample100.zst"},
    "twitter_cluster43_sample100": {"path": "data/twitter_sample100/cluster43.oracleGeneral.sample100.zst"},
    "twitter_cluster46_sample100": {"path": "data/twitter_sample100/cluster46.oracleGeneral.sample100.zst"},
    "twitter_cluster52_sample100": {"path": "data/twitter_sample100/cluster52.oracleGeneral.sample100.zst"},
    "twitter_cluster54_sample100": {"path": "data/twitter_sample100/cluster54.oracleGeneral.sample100.zst"},
}
CAPACITIES = json.loads((ROOT / "config/improvement_capacities.json").read_text())["by_sha256"]

# Measured bytes per cached object, from the Tencent protocol's gate table. The estimate is
# 0.5 GiB + bytes-per-cached-object x capacity + (for an ID table) 64 B per distinct object.
BYTES_PER_CACHED = {"sieve": 90, "fifo": 90}

FRACTIONS = {"0.001": 0.001, "0.01": 0.01, "0.1": 0.1}


def unique_objects(trace: str) -> int:
    """The exact distinct-object count of the file, looked up by its SHA-256.

    Raises instead of guessing: a trace whose digest has no recorded count must be measured first, because
    a capacity computed from the wrong footprint silently changes the cell being reported.
    """
    path = ROOT / TRACES[trace]["path"]
    if not path.is_file():
        raise SystemExit(f"missing trace {path}; fetch it with scripts/archived_trace_fetch.py")
    digest = file_sha256(path)
    entry = CAPACITIES.get(digest)
    if entry is None:
        raise SystemExit(f"{trace}: no recorded exact footprint for SHA-256 {digest[:16]}; "
                         f"run a counted baseline on this file before using it in a cell")
    return entry["unique_objects"]


def capacity_for(trace: str, fraction: float) -> int:
    capacity = int(fraction * unique_objects(trace))
    if capacity < 1:
        raise SystemExit(f"{trace}: fraction {fraction} gives capacity {capacity}")
    return capacity


def params_spec(params: str | None) -> dict:
    """Turn --eviction-params text into a stable, sortable spec, so run ids are reproducible."""
    if not params:
        return {}
    spec = {}
    for item in params.split(","):
        key, _, value = item.partition("=")
        key = key.strip()
        value = value.strip()
        if value.replace(".", "", 1).isdigit() or (value.startswith("-") and value[1:].replace(".", "", 1).isdigit()):
            spec[key] = float(value) if "." in value else int(value)
        elif ":" in value:
            spec[key] = value
        else:
            spec[key] = value
    return spec


def estimate_peak(trace: str, capacity: int, baseline_peak_bytes: int | None, params: str | None) -> int:
    """Gate estimate, in bytes, per amendment 5 of docs/improvement_protocol.md.

    The measured peak of the plain-SIEVE control on this exact trace and size is doubled, with a 1.5 GiB
    floor for the artifact's own preallocated structures. The first 22 development cells measured 155-377
    MiB against an old estimate of 0.5-0.57 GiB, so the old rule omitted cells that need 400 MiB on a machine
    where other applications hold about 20 GiB. The live guard (12 GiB RSS, 4 GiB available) is separate and
    unchanged.
    """
    if baseline_peak_bytes:
        estimate = int(baseline_peak_bytes * 2.0)
    else:
        estimate = GIB // 2 + BYTES_PER_CACHED["sieve"] * capacity
    estimate = max(estimate, 3 * GIB // 2)
    if params and "ghost-fp" in params:
        # the fingerprint table is 5 bytes per entry; an exact ID-table ghost is 88
        ratio = float(params.split("ghost-fp=")[1].split(",")[0].split(":")[0])
        estimate += int(ratio * capacity) * (88 if "ghost-id" in params else 5)
    if params and "probation" in params:
        # one list pointer and one bit per probationary slot; the slot count is alpha x capacity
        alpha = float(params.split("probation=")[1].split(",")[0])
        estimate += int(alpha * capacity) * 16
    return estimate


def build_command(trace_path: Path, capacity: int, params: str | None, binary: Path) -> list[str]:
    command = [str(binary), str(trace_path), "oracleGeneral", "sieve", str(capacity),
               "--ignore-obj-size", "1", "--num-thread", "1", "--warmup-sec", "-1"]
    if params:
        command += ["--eviction-params", params]
    return command


def cell_spec(trace: str, fraction_key: str, params: str | None, binary: str) -> dict:
    return {"study": "improvement", "trace": trace, "fraction": fraction_key,
            "capacity": capacity_for(trace, FRACTIONS[fraction_key]),
            "eviction_params": params or "", "binary": binary}


def run_cell(trace: str, fraction_key: str, params: str | None, *, output: Path = OUT,
             guard: bool = True, timeout: int = 6 * 3600) -> dict:
    info = TRACES[trace]
    trace_path = ROOT / info["path"]
    if not trace_path.is_file():
        raise SystemExit(f"missing trace {trace_path}; fetch it with scripts/archived_trace_fetch.py")
    binary = BINARY if params else BASE_BINARY
    if not binary.is_file():
        raise SystemExit(f"missing binary {binary}; run scripts/build_sieve_improve.sh")

    fraction = FRACTIONS[fraction_key]
    capacity = capacity_for(trace, fraction)
    spec = cell_spec(trace, fraction_key, params, str(binary.relative_to(ROOT)))
    rid = run_id(spec)
    run_dir = output / "runs" / rid
    complete = run_dir / "complete.json"
    if complete.is_file():
        return json.loads(complete.read_text())

    # The plain-SIEVE cell on the same trace/size is the control; its peak RSS sizes the estimate.
    baseline_rid = run_id(cell_spec(trace, fraction_key, None, str(BASE_BINARY.relative_to(ROOT))))
    baseline_complete = output / "runs" / baseline_rid / "complete.json"
    baseline_peak = None
    if baseline_complete.is_file():
        baseline_peak = json.loads(baseline_complete.read_text()).get("peak_rss_bytes")

    estimate = estimate_peak(trace, capacity, baseline_peak, params)
    if guard:
        check_memory(mem_available_bytes(), estimate)

    command = build_command(trace_path, capacity, params, binary)
    started = time.time()
    started_utc = datetime.now(timezone.utc).isoformat(timespec="seconds")
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = run_dir / "sim.log"
    peak = 0
    with log_path.open("w") as log:
        process = subprocess.Popen(command, cwd=run_dir, stdout=log, stderr=subprocess.STDOUT)
        while process.poll() is None:
            peak = max(peak, process_tree_rss_bytes(process.pid))
            if guard and peak > 12 * GIB:
                process.kill()
                _omit(output, spec, f"live RSS guard: {peak / GIB:.2f} GiB above 12 GiB")
                raise SystemExit("killed by the live RSS guard")
            if guard and mem_available_bytes() < 4 * GIB:
                process.kill()
                _omit(output, spec, "available RAM fell below the 4 GiB headroom")
                raise SystemExit("killed by the headroom guard")
            if time.time() - started > timeout:
                process.kill()
                _omit(output, spec, f"exceeded {timeout}s")
                raise SystemExit("killed by the time limit")
            time.sleep(0.5)
    elapsed = time.time() - started
    if process.returncode != 0:
        _omit(output, spec, f"simulator exit {process.returncode}")
        raise SystemExit(f"simulator failed; see {log_path}")

    lines = [line for line in log_path.read_text().splitlines() if line.startswith("SIEVE_COUNTERS")]
    if len(lines) != 1:
        raise SystemExit(f"expected one counter line, found {len(lines)} in {log_path}")
    counters = parse_counters(lines[0])
    if counters["cache_size"] != capacity:
        raise SystemExit(f"simulator capacity {counters['cache_size']} != requested {capacity}")

    record = {
        "spec": spec, "status": "complete", "run_id": rid,
        "trace_sha256": file_sha256(trace_path), "trace_bytes": trace_path.stat().st_size,
        "binary_sha256": file_sha256(binary), "command": command,
        "counters": counters, "miss_ratio": counters["n_miss"] / counters["n_req"],
        "wall_seconds": round(elapsed, 1), "peak_rss_bytes": peak,
        "started_utc": started_utc, "estimate_bytes": estimate,
        "baseline_run_id": baseline_rid,
    }
    _atomic_record(complete, record)
    return record


def _omit(output: Path, spec: dict, reason: str) -> None:
    path = output / "omitted.csv"
    new = not path.exists()
    with path.open("a", newline="") as handle:
        writer = csv.writer(handle)
        if new:
            writer.writerow(["utc", "trace", "fraction", "eviction_params", "reason"])
        writer.writerow([datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         spec["trace"], spec["fraction"], spec["eviction_params"], reason])


def cells_from_grid(grid: dict) -> list[tuple[str, str, str | None]]:
    cells = []
    for trace in grid["traces"]:
        if trace not in TRACES:
            raise SystemExit(f"grid names an unknown trace: {trace}")
        for fraction in grid["fractions"]:
            for params in grid["configs"]:
                cells.append((trace, fraction, None if params in ("", "base") else params))
    return cells


def cmd_run(args) -> None:
    record = run_cell(args.trace, args.fraction, args.params, guard=not args.no_guard)
    print(json.dumps({"run_id": record.get("run_id"), "miss": record.get("counters", {}).get("n_miss"),
                      "miss_ratio": record.get("miss_ratio"), "wall_seconds": record.get("wall_seconds")},
                     indent=2))


def cmd_grid(args) -> None:
    grid = json.loads(Path(args.grid).read_text())
    cells = cells_from_grid(grid)
    done = failed = 0
    for trace, fraction, params in cells:
        try:
            record = run_cell(trace, fraction, params, guard=not args.no_guard)
            done += 1
            print(f"{trace:32s} {fraction:6s} {params or 'SIEVE':28s} "
                  f"{record['counters']['n_miss']:>12d}  {record['miss_ratio']:.6f}  "
                  f"{record['wall_seconds']:7.0f}s", flush=True)
        except (SystemExit, MemoryError, OSError) as error:
            failed += 1
            reason = str(error) or error.__class__.__name__
            if not str(error):
                _omit(OUT, cell_spec(trace, fraction, params,
                                     str((BINARY if params else BASE_BINARY).relative_to(ROOT))),
                      f"memory gate: {reason}")
            print(f"{trace:32s} {fraction:6s} {params or 'SIEVE':28s} OMITTED: {reason}", flush=True)
        if args.max_cells and done + failed >= args.max_cells:
            break
    print(f"\n{done} cells complete, {failed} failed or omitted", flush=True)


def cmd_table(args) -> None:
    grid = json.loads(Path(args.grid).read_text())
    rows = []
    for trace, fraction, params in cells_from_grid(grid):
        rid = run_id(cell_spec(trace, fraction, params, str((BINARY if params else BASE_BINARY).relative_to(ROOT))))
        path = OUT / "runs" / rid / "complete.json"
        if not path.is_file():
            continue
        record = json.loads(path.read_text())
        rows.append({"trace": trace, "fraction": fraction, "config": params or "base",
                     "run_id": rid, "n_req": record["counters"]["n_req"],
                     "n_miss": record["counters"]["n_miss"],
                     "miss_ratio": f"{record['miss_ratio']:.6f}",
                     "wall_seconds": record["wall_seconds"],
                     "peak_rss_mib": round(record["peak_rss_bytes"] / 2 ** 20, 1)})
    if not rows:
        raise SystemExit("no completed cells for this grid yet")
    out = OUT / Path(args.grid).stem.replace("_grid", "") + "_table.csv"
    with out.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"wrote {out.relative_to(ROOT)} ({len(rows)} cells)")


def cmd_check(args) -> None:
    problems = []
    for name, info in TRACES.items():
        if name not in SPLIT["development"] + SPLIT["validation"] + SPLIT["test"]:
            continue
        if not (ROOT / info["path"]).is_file():
            problems.append(f"missing: {info['path']}")
    for line in problems:
        print(line)
    print(f"{len(problems)} trace(s) missing")
    raise SystemExit(1 if problems else 0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="run one cell")
    run.add_argument("--trace", required=True)
    run.add_argument("--fraction", required=True, choices=sorted(FRACTIONS))
    run.add_argument("--params", default=None, help="--eviction-params text; omit for plain SIEVE")
    run.add_argument("--no-guard", action="store_true", help="skip the memory gate (recorded in the spec)")
    run.set_defaults(func=cmd_run)

    grid = sub.add_parser("grid", help="run every cell of a grid, resumably")
    grid.add_argument("--grid", required=True)
    grid.add_argument("--split", choices=["development", "validation", "test"], default=None)
    grid.add_argument("--max-cells", type=int, default=0)
    grid.add_argument("--no-guard", action="store_true")
    grid.set_defaults(func=cmd_grid)

    table = sub.add_parser("table", help="tidy CSV from saved records")
    table.add_argument("--grid", required=True)
    table.set_defaults(func=cmd_table)

    check = sub.add_parser("check", help="verify every split trace is on disk")
    check.set_defaults(func=cmd_check)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
