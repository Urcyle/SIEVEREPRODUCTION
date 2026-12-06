"""Original request/support scale Figure 8a-style Zipf capacity sweep."""

import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .core import capacity_for
from .plot_export import save_figure_exports
from .run import GIB, _atomic_record, check_memory, file_sha256, mem_available_bytes, run_one


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config/zipf8_original_scale.json"
CONFIG = json.loads(CONFIG_PATH.read_text())
TRACE_RECIPE = ROOT / "local_results/instructions/inputs/instructions_paper_a1_0.json"
TRACE_PATH = ROOT / "data/zipf/instructions_paper_a1_0_m1000000_n100000000_seed42.oracleGeneral.zst"
BINARY = ROOT / "build/counter-sim/bin/cachesim"
OUTPUT = ROOT / "local_results/zipf8_original_scale_seed42"
POLICY_ORDER = tuple(CONFIG["policies"])
COLORS = {"lru": "#1f77b4", "lfu": "#9467bd",
          "arc": "#ff7f0e", "sieve": "#2ca02c"}


def select_seed(seed):
    """Select a separately pinned seed configuration without touching other outputs."""
    global CONFIG_PATH, CONFIG, TRACE_RECIPE, TRACE_PATH, OUTPUT, POLICY_ORDER
    if type(seed) is not int or seed not in (42, 43, 44):
        raise ValueError("only seeds 42, 43, and 44 are supported")
    CONFIG_PATH = ROOT / ("config/zipf8_original_scale.json" if seed == 42
                          else f"config/zipf8_original_scale_seed{seed}.json")
    CONFIG = json.loads(CONFIG_PATH.read_text())
    if CONFIG["trace_parameters"].get("seed") != seed:
        raise ValueError("capacity study configuration seed differs from requested seed")
    TRACE_RECIPE = ROOT / CONFIG["trace_recipe"]
    TRACE_PATH = ROOT / CONFIG["trace_path"]
    OUTPUT = ROOT / CONFIG["output_dir"]
    POLICY_ORDER = tuple(CONFIG["policies"])


def summarize_records(records, *, fractions=None, policies=None,
                      expected_requests=None, expected_unique_objects=None):
    """Validate a complete policy/capacity matrix and export exact saved counters."""
    fractions = tuple(CONFIG["capacity_fractions"] if fractions is None else fractions)
    policies = tuple(POLICY_ORDER if policies is None else policies)
    if not fractions or not policies or len(set(fractions)) != len(fractions) or len(set(policies)) != len(policies):
        raise ValueError("capacity fractions and policies must be nonempty and unique")
    expected = {(fraction, policy) for fraction in fractions for policy in policies}
    found = {}
    rows = []
    for record in records:
        spec = record.get("spec", {})
        if (record.get("status") != "complete" or record.get("exit_code") != 0 or
                spec.get("workload_label") != CONFIG["workload_label"] or
                spec.get("trace_sha256") != CONFIG["trace_raw_sha256"] or
                spec.get("binary_sha256") != CONFIG["counter_binary_sha256"] or
                spec.get("ignore_object_size") is not True or
                spec.get("warmup_seconds") != -1 or spec.get("threads") != 1):
            continue
        key = (spec.get("capacity_fraction"), spec.get("policy"))
        if key not in expected:
            continue
        if key in found:
            raise ValueError(f"duplicate saved result for {key}")
        unique = record.get("unique_objects")
        requests = record.get("n_req")
        misses = record.get("n_miss")
        capacity = record.get("cache_size")
        if (type(unique) is not int or
                (expected_unique_objects is not None and unique != expected_unique_objects) or
                type(requests) is not int or
                (expected_requests is not None and requests != expected_requests) or
                type(misses) is not int or not 0 <= misses <= requests or
                type(capacity) is not int or capacity != capacity_for(unique, key[0]) or
                not record.get("run_id")):
            raise ValueError(f"invalid exact counters or capacity for {key}")
        found[key] = record
        rows.append({"run_id": record["run_id"], "workload": CONFIG["workload_label"],
                     "trace_sha256": spec["trace_sha256"], "binary_sha256": spec["binary_sha256"],
                     "policy": key[1], "capacity_fraction": key[0], "capacity_objects": capacity,
                     "unique_objects": unique, "requests": requests, "misses": misses,
                     "miss_ratio": misses / requests, "elapsed_seconds": record["elapsed_seconds"],
                     "peak_rss_kib": record["peak_rss_kib"]})
    missing = expected - set(found)
    if missing:
        raise ValueError(f"incomplete saved matrix; missing {sorted(missing)}")
    rows.sort(key=lambda row: (row["capacity_fraction"], policies.index(row["policy"])))
    return rows


def source_records():
    records = []
    for path in sorted((ROOT / "local_results/runs").glob("*/complete.json")):
        records.append(json.loads(path.read_text()))
    return records


def regenerate():
    rows = summarize_records(source_records(), expected_requests=CONFIG["requests"],
                             expected_unique_objects=CONFIG["unique_objects"])
    OUTPUT.mkdir(parents=True, exist_ok=True)
    table = OUTPUT / f"{CONFIG['output_stem']}.csv"
    with table.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    fig, ax = plt.subplots(figsize=(7.4, 4.7), layout="constrained")
    for policy in POLICY_ORDER:
        subset = [row for row in rows if row["policy"] == policy]
        ax.plot([100 * row["capacity_fraction"] for row in subset],
                [row["miss_ratio"] for row in subset], marker="o", linewidth=1.8,
                color=COLORS[policy], label=policy.upper())
    ax.set_xscale("log")
    ax.set_xticks([100 * value for value in CONFIG["capacity_fractions"]],
                  labels=[f"{100 * value:g}%" for value in CONFIG["capacity_fractions"]])
    ax.set_xlabel("Cache capacity (% of observed unique objects)")
    ax.set_ylabel("Object miss ratio")
    seed = CONFIG["trace_parameters"]["seed"]
    ax.set_title(f"α=1 Zipf, 1M support / 100M requests — local seed {seed}; cold start")
    ax.grid(axis="both", alpha=0.2)
    ax.legend(frameon=False, ncols=3)
    exports = [table, *save_figure_exports(fig, OUTPUT, CONFIG["output_stem"])]
    plt.close(fig)
    return exports


def verify_saved():
    """Reparse all completed raw simulator logs without launching simulations."""
    (OUTPUT / "verification").mkdir(parents=True, exist_ok=True)
    acceptance_path = OUTPUT / "acceptance.json"
    acceptance = json.loads(acceptance_path.read_text())
    config_hash = file_sha256(CONFIG_PATH)
    runner_hash = file_sha256(Path(__file__))
    cli_hash = file_sha256(ROOT / "scripts/zipf8_original_scale.py")
    recipe_hash = file_sha256(TRACE_RECIPE)
    artifact_commit = subprocess.check_output(
        ["git", "-C", str(ROOT / "external/NSDI24-SIEVE"), "rev-parse", "HEAD"], text=True).strip()
    if (acceptance.get("status") != "complete" or
            acceptance.get("configuration_sha256") != config_hash or
            acceptance.get("artifact_commit") != CONFIG["artifact_commit"] or artifact_commit != CONFIG["artifact_commit"] or
            acceptance.get("trace_stored_sha256") != CONFIG["trace_stored_sha256"] or
            acceptance.get("trace_raw_sha256") != CONFIG["trace_raw_sha256"] or
            file_sha256(TRACE_PATH) != CONFIG["trace_stored_sha256"] or
            file_sha256(BINARY) != CONFIG["counter_binary_sha256"]):
        raise ValueError("saved acceptance or input identity changed")
    for key, expected_hash in (("input_recipe_sha256", recipe_hash),
                               ("runner_module_sha256", runner_hash),
                               ("runner_cli_sha256", cli_hash)):
        if acceptance.get(key) not in (None, expected_hash):
            raise ValueError(f"saved {key} differs from current provenance")
    trace_meta = {"sha256": CONFIG["trace_raw_sha256"],
                  "stored_sha256": CONFIG["trace_stored_sha256"],
                  "stream_sha256": CONFIG["trace_raw_sha256"], "storage_format": "zstd",
                  "record_count": CONFIG["requests"], "zero_size_count": 0,
                  "unique_objects": CONFIG["unique_objects"]}
    audited = []
    for fraction in CONFIG["capacity_fractions"]:
        capacity = capacity_for(CONFIG["unique_objects"], fraction)
        for policy in POLICY_ORDER:
            record = run_one(trace=TRACE_PATH, trace_meta=trace_meta, policy=policy, fraction=fraction,
                             capacity_objects=capacity, binary=BINARY,
                             output_root=ROOT / "local_results",
                             estimated_peak_bytes=CONFIG["job_estimated_peak_bytes"],
                             workload_label=CONFIG["workload_label"])
            audited.append(record)
    rows = summarize_records(audited, expected_requests=CONFIG["requests"],
                             expected_unique_objects=CONFIG["unique_objects"])
    if ({record["run_id"] for record in audited} != set(acceptance.get("completed_run_ids", [])) or
            acceptance.get("row_count") != len(rows)):
        raise ValueError("accepted run-id list or row count differs from revalidated raw logs")
    output_hashes = {path.name: file_sha256(path) for path in regenerate()}
    result = {"status": "passed", "simulations_launched": 0,
              "run_count": len(audited), "source_rows": len(rows),
              "configuration_sha256": config_hash,
              "trace_raw_sha256": CONFIG["trace_raw_sha256"],
              "trace_stored_sha256": CONFIG["trace_stored_sha256"],
              "input_recipe_sha256": recipe_hash,
              "binary_sha256": CONFIG["counter_binary_sha256"],
              "runner_module_sha256": runner_hash, "runner_cli_sha256": cli_hash,
              "artifact_commit": artifact_commit,
              "run_ids": [row["run_id"] for row in rows],
              "output_sha256": output_hashes}
    _atomic_record(OUTPUT / "verification/accepted_result_audit.json", result)
    acceptance.update({"input_recipe_sha256": recipe_hash,
                       "runner_module_sha256": runner_hash,
                       "runner_cli_sha256": cli_hash,
                       "verified_at_utc": datetime.now(timezone.utc).isoformat()})
    _atomic_record(acceptance_path, acceptance)
    return result


def _historical_source_revision(relative_path, expected_sha256):
    """Return an ancestor revision whose committed source matches a recipe hash."""
    revisions = subprocess.check_output(
        ["git", "-C", str(ROOT), "rev-list", "--first-parent", "HEAD", "--",
         str(relative_path)], text=True).splitlines()
    for revision in revisions:
        source = subprocess.run(
            ["git", "-C", str(ROOT), "show", f"{revision}:{relative_path}"],
            check=False, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        if source.returncode == 0 and hashlib.sha256(source.stdout).hexdigest() == expected_sha256:
            return revision
    return None


def _source_gate():
    artifact = ROOT / "external/NSDI24-SIEVE"
    commit = subprocess.check_output(["git", "-C", str(artifact), "rev-parse", "HEAD"], text=True).strip()
    if commit != CONFIG["artifact_commit"]:
        raise ValueError("author artifact pin changed")
    recipe = json.loads(TRACE_RECIPE.read_text())
    # The trace was generated before zipf.py acquired unrelated phase-change
    # helpers. Verify the recipe's whole-file hash against an ancestor Git blob
    # rather than requiring today's evolved source file to have the old hash.
    zipf_source = ROOT / "sieve_repro/zipf.py"
    matching_zipf_revision = _historical_source_revision(
        zipf_source.relative_to(ROOT), recipe.get("zipf_definition_sha256"))
    if (recipe.get("status") != "complete" or recipe.get("parameters") != CONFIG["trace_parameters"] or
            recipe.get("sha256") != CONFIG["trace_stored_sha256"] or
            recipe.get("raw_sha256") != CONFIG["trace_raw_sha256"] or
            recipe.get("unique_objects") != CONFIG["unique_objects"] or
            recipe.get("record_count") != CONFIG["requests"] or
            recipe.get("zero_size_count") != 0 or
            recipe.get("stored_bytes") != TRACE_PATH.stat().st_size or
            recipe.get("generator_sha256") != file_sha256(ROOT / "sieve_repro/instruction_trace.py") or
            matching_zipf_revision is None or
            file_sha256(TRACE_PATH) != CONFIG["trace_stored_sha256"]):
        raise ValueError("saved paper-scale input recipe or stored trace identity changed")
    subprocess.run(["zstd", "-tq", "--", str(TRACE_PATH)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    checked = {"sha256": recipe["sha256"], "stream_sha256": recipe["raw_sha256"],
               "record_count": recipe["record_count"], "unique_objects": recipe["unique_objects"],
               "zero_size_count": recipe["zero_size_count"],
               "stored_bytes": recipe["stored_bytes"],
               "zipf_definition_sha256": recipe["zipf_definition_sha256"],
               "zipf_definition_revision": matching_zipf_revision,
               "validation": "saved complete packed-record/hash scan; current zstd integrity and compressed SHA rechecked"}
    if file_sha256(BINARY) != CONFIG["counter_binary_sha256"]:
        raise ValueError("exact-counter binary identity changed")
    return {"recipe": recipe, "checked_trace": checked}


def execute():
    if not TRACE_PATH.is_file() or not BINARY.is_file():
        raise FileNotFoundError("accepted trace or exact-counter binary is missing")
    provenance = _source_gate()
    out = ROOT / "local_results"
    used = sum(path.stat().st_size for name in ("data", "build", "local_results", "external/NSDI24-SIEVE", "paper_reference")
               for path in (ROOT / name).rglob("*") if path.is_file() and not path.is_symlink())
    free = __import__("shutil").disk_usage(ROOT).free
    if used + CONFIG["result_reserve_bytes"] > CONFIG["aggregate_cap_bytes"] or free < CONFIG["minimum_filesystem_free_bytes"]:
        raise OSError(f"aggregate or filesystem disk gate failed: used={used}, free={free}")
    check_memory(mem_available_bytes(), CONFIG["job_estimated_peak_bytes"])
    meta = {"sha256": CONFIG["trace_raw_sha256"], "stored_sha256": CONFIG["trace_stored_sha256"],
            "stream_sha256": CONFIG["trace_raw_sha256"], "storage_format": "zstd",
            "record_count": CONFIG["requests"], "zero_size_count": 0,
            "unique_objects": CONFIG["unique_objects"]}
    run_ids = []
    acceptance_path = OUTPUT / "acceptance.json"
    OUTPUT.mkdir(parents=True, exist_ok=True)
    for fraction in CONFIG["capacity_fractions"]:
        capacity = capacity_for(CONFIG["unique_objects"], fraction)
        for policy in POLICY_ORDER:
            check_memory(mem_available_bytes(), CONFIG["job_estimated_peak_bytes"])
            record = run_one(trace=TRACE_PATH, trace_meta=meta, policy=policy, fraction=fraction,
                             capacity_objects=capacity, binary=BINARY, output_root=out,
                             estimated_peak_bytes=CONFIG["job_estimated_peak_bytes"],
                             workload_label=CONFIG["workload_label"])
            run_ids.append(record["run_id"])
            acceptance = {"status": "running", "completed_run_ids": run_ids,
                          "configuration_sha256": file_sha256(CONFIG_PATH),
                          "artifact_commit": CONFIG["artifact_commit"],
                          "input_recipe_sha256": file_sha256(TRACE_RECIPE),
                          "runner_module_sha256": file_sha256(Path(__file__)),
                          "runner_cli_sha256": file_sha256(ROOT / "scripts/zipf8_original_scale.py"),
                          "trace_stored_sha256": CONFIG["trace_stored_sha256"],
                          "trace_raw_sha256": CONFIG["trace_raw_sha256"],
                          "source_validation": provenance["checked_trace"],
                          "disk_preflight": {"aggregate_used_bytes": used, "free_bytes": free}}
            _atomic_record(acceptance_path, acceptance)
            print(f"{record['run_id']} {policy.upper()} {100*fraction:g}% C={capacity:,} "
                  f"misses={record['n_miss']:,} wall={record['elapsed_seconds']:.2f}s "
                  f"RSS={record['peak_rss_kib']:,} KiB", flush=True)
    rows = summarize_records(source_records(), expected_requests=CONFIG["requests"],
                             expected_unique_objects=CONFIG["unique_objects"])
    acceptance = json.loads(acceptance_path.read_text())
    acceptance.update({"status": "complete", "row_count": len(rows),
                       "capacity_matrix_complete": True})
    _atomic_record(acceptance_path, acceptance)
    return regenerate()
