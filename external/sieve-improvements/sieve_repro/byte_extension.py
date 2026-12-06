"""Six-policy byte extension over the already verified Meta CDN byte traces."""

import csv
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess

from .byte_study import BYTE_FRACTIONS, BYTE_POLICIES
from .core import reduction
from .run import GIB, file_sha256, mem_available_bytes


ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = ROOT / "data"
LOCAL_ROOT = ROOT / "local_results/byte_capacity_study"
EXTENSION_ROOT = LOCAL_ROOT / "six_policy_extension"
TRACE_CONFIG = {
    "meta_reag": (DATA_ROOT / "metaCDN/meta_reag.oracleGeneral.zst",
                  ROOT / "local_results/verification/meta_reag_byte_wss_scan.json"),
    "meta_rprn": (DATA_ROOT / "metaCDN/meta_rprn.oracleGeneral.zst",
                  ROOT / "local_results/verification/meta_rprn_byte_wss_scan.json"),
    "meta_rnha": (DATA_ROOT / "metaCDN/meta_rnha.oracleGeneral.zst",
                  ROOT / "local_results/verification/meta_rnha_byte_wss_scan.json"),
}
PRIMARY_BYTE_POLICIES = ("fifo", "lru", "clock", "sieve")
ADDITIONAL_BYTE_POLICIES = ("arc", "lfu")
EXPECTED_ORIGINAL_RUNS_PER_TRACE = 8
STORAGE_CAP_BYTES = 10 * GIB
STORAGE_OUTPUT_RESERVE_BYTES = 64 * 1024 * 1024
MEMORY_PEAK_ESTIMATE_BYTES = 3 * GIB
MEMORY_RESERVE_BYTES = 4 * GIB


SIX_POLICY_ORDER = ("fifo", "lru", "clock", "sieve", "arc", "lfu")


def index_six_policy_records(records: list[dict]) -> dict[tuple[float, str], dict]:
    """Validate a complete six-policy × two-capacity byte-counter grid."""
    expected = {(fraction, policy) for fraction in BYTE_FRACTIONS
                for policy in SIX_POLICY_ORDER}
    indexed: dict[tuple[float, str], dict] = {}
    for record in records:
        spec = record.get("spec", {})
        policy = spec.get("policy")
        fraction = record.get("capacity_fraction")
        key = (fraction, policy)
        if key not in expected:
            raise ValueError("unexpected policy/capacity in six-policy byte grid")
        if key in indexed:
            raise ValueError(f"duplicate policy/capacity record: {key}")
        if record.get("status") != "complete" or record.get("exit_code") != 0:
            raise ValueError(f"incomplete run record: {key}")
        if record.get("policy") != BYTE_POLICIES[policy]:
            raise ValueError(f"policy output label mismatch: {key}")
        if spec.get("capacity_fraction") != fraction:
            raise ValueError(f"capacity specification mismatch: {key}")

        integer_fields = ("cache_size", "unique_objects", "unique_object_bytes_first_seen",
                          "n_req", "n_miss", "n_req_byte", "n_miss_byte")
        if any(type(record.get(field)) is not int for field in integer_fields):
            raise ValueError(f"non-integer byte counter in run record: {key}")
        if (record["cache_size"] != int(record["unique_object_bytes_first_seen"] * fraction) or
                record["unique_objects"] <= 0 or record["n_req"] <= 0 or
                not 0 <= record["n_miss"] <= record["n_req"] or
                record["n_req_byte"] <= 0 or
                not 0 <= record["n_miss_byte"] <= record["n_req_byte"]):
            raise ValueError(f"counter or byte-capacity invariant failed: {key}")
        indexed[key] = record

    if set(indexed) != expected:
        raise ValueError("incomplete six-policy byte grid")

    for fraction in BYTE_FRACTIONS:
        at_fraction = [indexed[(fraction, policy)] for policy in SIX_POLICY_ORDER]
        capacities = {record["cache_size"] for record in at_fraction}
        if len(capacities) != 1:
            raise ValueError(f"capacity mismatch across policies at {fraction}")
        identities = {
            (record["spec"].get("trace_sha256"),
             record["spec"].get("stream_sha256"),
             record["unique_objects"],
             record["unique_object_bytes_first_seen"],
             record["n_req"], record["n_req_byte"])
            for record in at_fraction
        }
        if len(identities) != 1 or any(not identity[0] or not identity[1]
                                       for identity in identities):
            raise ValueError(f"trace or request identity mismatch at {fraction}")
    return indexed


def six_policy_source_rows(indexed: dict[tuple[float, str], dict],
                           trace_label: str) -> list[dict]:
    """Derive tidy ratio and FIFO-normalized rows from exact byte counters."""
    rows = []
    for fraction in BYTE_FRACTIONS:
        fifo = indexed[(fraction, "fifo")]
        for policy in SIX_POLICY_ORDER:
            record = indexed[(fraction, policy)]
            rows.append({
                "trace": trace_label,
                "capacity_fraction": fraction,
                "capacity_bytes": record["cache_size"],
                "policy": policy,
                "n_req": record["n_req"],
                "n_miss": record["n_miss"],
                "n_req_byte": record["n_req_byte"],
                "n_miss_byte": record["n_miss_byte"],
                "byte_miss_ratio": record["n_miss_byte"] / record["n_req_byte"],
                "reduction_from_fifo": reduction(fifo["n_miss_byte"],
                                                  fifo["n_req_byte"],
                                                  record["n_miss_byte"]),
                "run_id": record["run_id"],
                "trace_sha256": record["spec"]["trace_sha256"],
                "stream_sha256": record["spec"]["stream_sha256"],
                "log_sha256": record["log_sha256"],
            })
    return rows


def six_policy_legend_config() -> dict:
    """Place the six-item legend above the axes, clear of data annotations."""
    return {"frameon": False, "ncol": 6, "loc": "lower center",
            "bbox_to_anchor": (0.5, 1.02)}


def original_study_root(trace_label: str) -> Path:
    if trace_label not in TRACE_CONFIG:
        raise ValueError(f"unsupported trace label: {trace_label}")
    return (LOCAL_ROOT if trace_label == "meta_reag" else
            LOCAL_ROOT / "traces" / trace_label)


def extension_study_root(trace_label: str) -> Path:
    if trace_label not in TRACE_CONFIG:
        raise ValueError(f"unsupported trace label: {trace_label}")
    return EXTENSION_ROOT / "traces" / trace_label


def validate_primary_batch_metadata(batch: dict, trace_label: str,
                                    trace_hash: str, scan_hash: str) -> bool:
    """Validate the legacy primary batch through its path and pinned hashes."""
    if trace_label not in TRACE_CONFIG:
        raise ValueError(f"unsupported trace label: {trace_label}")
    if (batch.get("status") != "passed" or
            len(batch.get("configs", [])) != EXPECTED_ORIGINAL_RUNS_PER_TRACE or
            batch.get("trace_sha256") != trace_hash or
            batch.get("scan_record_sha256") != scan_hash):
        raise ValueError("primary batch trace or scan hash/configuration mismatch")
    return True


def storage_preflight(root: Path = ROOT) -> dict:
    """Require output reserve under the frozen aggregate cap and available disk."""
    accounting = ("build", "data", "docs", "external/NSDI24-SIEVE",
                  "local_results", "paper_reference")
    sizes = {}
    for relative in accounting:
        path = root / relative
        if path.exists():
            result = subprocess.run(["du", "-sb", str(path)], check=True,
                                    capture_output=True, text=True)
            sizes[relative] = int(result.stdout.split()[0])
    used = sum(sizes.values())
    free = shutil.disk_usage(root).free
    if used + STORAGE_OUTPUT_RESERVE_BYTES > STORAGE_CAP_BYTES:
        raise RuntimeError("six-policy byte outputs do not fit the remaining aggregate storage cap")
    if free < STORAGE_OUTPUT_RESERVE_BYTES:
        raise RuntimeError("insufficient filesystem space for the reserved byte-study outputs")
    return {"accounted_trees_bytes": sizes, "aggregate_logical_bytes": used,
            "aggregate_cap_bytes": STORAGE_CAP_BYTES,
            "aggregate_remaining_bytes": STORAGE_CAP_BYTES - used,
            "required_output_reserve_bytes": STORAGE_OUTPUT_RESERVE_BYTES,
            "filesystem_free_bytes": free}


def _atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as output:
        json.dump(value, output, indent=2, sort_keys=True)
        output.write("\n")
        output.flush()
        os.fsync(output.fileno())
    os.replace(temporary, path)


def _load_scan(trace_label: str) -> tuple[Path, Path, dict, str, str]:
    from .byte_study import _validate_scan

    trace, scan_path = TRACE_CONFIG[trace_label]
    if not trace.is_file():
        raise FileNotFoundError(f"verified byte trace is missing: {trace}")
    scan, scan_hash = _validate_scan(trace, scan_path)
    return trace, scan_path, scan, file_sha256(trace), scan_hash


def _load_complete(run_root: Path, run_id: str, *, trace_label: str,
                   scan: dict, trace_hash: str, scan_hash: str) -> dict:
    from .byte_study import (BYTE_WSS_RULE, _run_id, parse_byte_sim_output)

    complete_path = run_root / "runs" / run_id / "complete.json"
    if not complete_path.is_file():
        raise FileNotFoundError(f"complete byte run is missing: {complete_path}")
    record = json.loads(complete_path.read_text(encoding="utf-8"))
    spec = record.get("spec", {})
    working = scan["working_set"]
    schema = scan["trace_schema"]
    if (record.get("status") != "complete" or record.get("exit_code") != 0 or
            record.get("run_id") != run_id or _run_id(spec) != run_id or
            complete_path.parent.name != run_id or
            spec.get("trace_sha256") != trace_hash or
            spec.get("stream_sha256") != working.get("stream_sha256") or
            spec.get("scan_record_sha256") != scan_hash or
            spec.get("record_count") != schema.get("record_count") or
            spec.get("zero_size_count") != schema.get("zero_size_count") or
            spec.get("request_bytes") != working.get("request_bytes") or
            spec.get("ignore_object_size") is not False or
            spec.get("consider_object_metadata") is not False or
            spec.get("warmup_sec") != -1 or spec.get("threads") != 1 or
            spec.get("wss_rule") != BYTE_WSS_RULE or
            spec.get("workload_label") not in
            (f"{trace_label}_byte_subset", f"{trace_label}_byte_six_policy_extension")):
        raise ValueError(f"saved byte run identity/configuration mismatch: {run_id}")
    if record.get("input_sha256_before") != trace_hash or record.get("input_sha256_after") != trace_hash:
        raise ValueError(f"trace hash mismatch in saved byte run: {run_id}")
    log = Path(record.get("log", ""))
    if not log.is_file() or file_sha256(log) != record.get("log_sha256"):
        raise ValueError(f"saved byte run log is missing or changed: {run_id}")
    policy = spec.get("policy")
    if policy not in SIX_POLICY_ORDER:
        raise ValueError(f"unsupported saved byte policy: {policy}")
    exact = parse_byte_sim_output(
        log.read_text(encoding="utf-8"), expected_policy=BYTE_POLICIES[policy],
        fraction=spec["capacity_fraction"],
        expected_records=schema["record_count"],
        expected_zero_size_count=schema["zero_size_count"],
        expected_request_bytes=working["request_bytes"])
    if any(record.get(key) != value for key, value in exact.items()):
        raise ValueError(f"saved byte counters differ from raw log: {run_id}")
    if (record.get("capacity_fraction") != spec["capacity_fraction"] or
            record.get("policy") != BYTE_POLICIES[policy] or
            record.get("unique_object_bytes_first_seen") != exact["unique_object_bytes_first_seen"] or
            record.get("unique_objects") != working["unique_objects"]):
        raise ValueError(f"saved byte metadata mismatch: {run_id}")
    return record


def _load_primary_records(trace_label: str, scan: dict, trace_hash: str,
                          scan_hash: str) -> list[dict]:
    root = original_study_root(trace_label)
    batch_path = root / "verification/full_byte_batch.json"
    if not batch_path.is_file():
        raise FileNotFoundError(f"accepted four-policy byte batch is missing: {batch_path}")
    batch = json.loads(batch_path.read_text(encoding="utf-8"))
    validate_primary_batch_metadata(batch, trace_label, trace_hash, scan_hash)
    records = []
    for item in batch["configs"]:
        record = _load_complete(root, item["run_id"], trace_label=trace_label,
                                scan=scan, trace_hash=trace_hash, scan_hash=scan_hash)
        if any(record.get(key) != item.get(key) for key in
               ("capacity_fraction", "cache_size", "n_req", "n_miss", "n_req_byte",
                "n_miss_byte", "elapsed_seconds", "peak_rss_kib")):
            raise ValueError(f"original byte batch differs from its run record: {item['run_id']}")
        if record["spec"]["policy"] not in PRIMARY_BYTE_POLICIES:
            raise ValueError("original four-policy batch contains an unexpected policy")
        records.append(record)
    return records


def run_policy_fixture() -> dict:
    """Exercise ARC and LFU against the existing hand-worked byte fixture."""
    fixture_root = LOCAL_ROOT / "fixtures"
    trace = fixture_root / "changed-zero-oversize.oracleGeneral"
    scan_path = fixture_root / "fixture_scan.json"
    if not trace.is_file() or not scan_path.is_file():
        raise FileNotFoundError("run the accepted four-policy byte fixture first")
    scan = json.loads(scan_path.read_text(encoding="utf-8"))
    if scan.get("status") != "passed" or scan["working_set"].get(
            "unique_object_bytes_first_seen") != 65:
        raise ValueError("the hand-worked byte fixture is not the accepted 65-byte fixture")

    from .byte_study import run_byte_configuration

    runs = []
    fixture_run_root = EXTENSION_ROOT / "fixtures"
    for policy in ADDITIONAL_BYTE_POLICIES:
        record = run_byte_configuration(
            trace=trace, scan_path=scan_path, policy=policy, fraction=0.5,
            binary=ROOT / "build/counter-sim/bin/cachesim",
            output_root=fixture_run_root,
            workload_label="byte_six_policy_fixture", estimated_peak_bytes=GIB)
        expected = {"cache_size": 32, "n_req": 5, "n_miss": 3,
                    "n_req_byte": 95, "n_miss_byte": 65}
        if any(record.get(key) != value for key, value in expected.items()):
            raise ValueError(f"ARC/LFU byte fixture mismatch for {policy}")
        runs.append({"policy": policy, "run_id": record["run_id"],
                     "counters": expected, "log_sha256": record["log_sha256"],
                     "elapsed_seconds": record["elapsed_seconds"],
                     "peak_rss_kib": record["peak_rss_kib"]})
    acceptance = {"status": "passed", "trace_sha256": file_sha256(trace),
                  "stream_sha256": scan["working_set"]["stream_sha256"],
                  "policies": list(ADDITIONAL_BYTE_POLICIES), "runs": runs,
                  "expected": {"first_seen_wss_bytes": 65, "capacity_bytes": 32,
                              "request_count_after_zero_size_filter": 5,
                              "miss_count": 3, "request_bytes": 95, "miss_bytes": 65},
                  "recorded_at_utc": datetime.now(timezone.utc).isoformat()}
    _atomic_json(EXTENSION_ROOT / "verification/arc_lfu_fixture_acceptance.json", acceptance)
    return acceptance


def run_additional_policy(trace_label: str, policy: str) -> dict:
    """Run ARC or LFU at both existing byte capacities on one verified trace."""
    if trace_label not in TRACE_CONFIG or policy not in ADDITIONAL_BYTE_POLICIES:
        raise ValueError("choose one verified Meta CDN trace and policy arc or lfu")
    fixture_acceptance = EXTENSION_ROOT / "verification/arc_lfu_fixture_acceptance.json"
    if not fixture_acceptance.is_file() or json.loads(
            fixture_acceptance.read_text(encoding="utf-8")).get("status") != "passed":
        raise ValueError("run the ARC/LFU byte fixture before expanding to public traces")
    storage = storage_preflight()
    trace, scan_path, scan, trace_hash, scan_hash = _load_scan(trace_label)
    original = _load_primary_records(trace_label, scan, trace_hash, scan_hash)
    original_index = {(item["capacity_fraction"], item["spec"]["policy"]): item
                      for item in original}
    if len(original_index) != EXPECTED_ORIGINAL_RUNS_PER_TRACE:
        raise ValueError("accepted four-policy reference grid is incomplete")

    # Refuse to overlap this family with any other cache simulation.
    process_list = subprocess.run(["ps", "-eo", "args="], check=True,
                                  capture_output=True, text=True).stdout.splitlines()
    active = [line for line in process_list if "cachesim" in line.lower()]
    if active:
        raise RuntimeError("another cachesim process is active; byte extension remains serial")
    available = mem_available_bytes()
    if available - MEMORY_PEAK_ESTIMATE_BYTES < MEMORY_RESERVE_BYTES:
        raise RuntimeError("memory preflight lacks the 3 GiB job estimate plus 4 GiB reserve")

    from .byte_study import run_byte_configuration

    extension_root = extension_study_root(trace_label)
    configurations = []
    for fraction in BYTE_FRACTIONS:
        result = run_byte_configuration(
            trace=trace, scan_path=scan_path, policy=policy, fraction=fraction,
            binary=ROOT / "build/counter-sim/bin/cachesim",
            output_root=extension_root,
            workload_label=f"{trace_label}_byte_six_policy_extension",
            estimated_peak_bytes=MEMORY_PEAK_ESTIMATE_BYTES)
        reference = original_index[(fraction, "fifo")]
        if (result["cache_size"] != reference["cache_size"] or
                result["unique_objects"] != scan["working_set"]["unique_objects"] or
                result["unique_object_bytes_first_seen"] !=
                reference["unique_object_bytes_first_seen"] or
                result["n_req_byte"] != scan["working_set"]["request_bytes"]):
            raise ValueError("additional byte run differs from accepted trace/capacity identity")
        configurations.append({key: result[key] for key in (
            "run_id", "capacity_fraction", "cache_size", "unique_object_bytes_first_seen",
            "n_req", "n_miss", "n_req_byte", "n_miss_byte", "elapsed_seconds",
            "peak_rss_kib")})

    batch = {"status": "passed", "trace_label": trace_label, "policy": policy,
             "configs": configurations, "trace_sha256": trace_hash,
             "scan_record_sha256": scan_hash, "storage_preflight": storage,
             "available_before_batch_bytes": available,
             "estimated_peak_bytes": MEMORY_PEAK_ESTIMATE_BYTES,
             "available_reserve_bytes": MEMORY_RESERVE_BYTES,
             "recorded_at_utc": datetime.now(timezone.utc).isoformat()}
    _atomic_json(extension_root / "verification" / f"additional_{policy}_batch.json", batch)
    return batch


def load_six_policy_records(trace_label: str) -> list[dict]:
    """Load and independently validate all 12 raw byte run records for a trace."""
    if trace_label not in TRACE_CONFIG:
        raise ValueError(f"unsupported trace label: {trace_label}")
    trace, scan_path, scan, trace_hash, scan_hash = _load_scan(trace_label)
    records = _load_primary_records(trace_label, scan, trace_hash, scan_hash)
    extension_root = extension_study_root(trace_label)
    for policy in ADDITIONAL_BYTE_POLICIES:
        batch_path = extension_root / "verification" / f"additional_{policy}_batch.json"
        if not batch_path.is_file():
            raise FileNotFoundError(f"additional byte batch is incomplete: {batch_path}")
        batch = json.loads(batch_path.read_text(encoding="utf-8"))
        if (batch.get("status") != "passed" or batch.get("trace_label") != trace_label or
                batch.get("policy") != policy or len(batch.get("configs", [])) != 2 or
                batch.get("trace_sha256") != trace_hash or
                batch.get("scan_record_sha256") != scan_hash):
            raise ValueError(f"additional byte batch is stale or incomplete: {policy}/{trace_label}")
        for item in batch["configs"]:
            record = _load_complete(extension_root, item["run_id"], trace_label=trace_label,
                                    scan=scan, trace_hash=trace_hash, scan_hash=scan_hash)
            if record["spec"]["policy"] != policy or any(
                    record.get(key) != item.get(key) for key in (
                        "capacity_fraction", "cache_size", "unique_object_bytes_first_seen",
                        "n_req", "n_miss", "n_req_byte", "n_miss_byte",
                        "elapsed_seconds", "peak_rss_kib")):
                raise ValueError(f"additional byte batch differs from its run: {item['run_id']}")
            records.append(record)
    indexed = index_six_policy_records(records)
    working = scan["working_set"]
    for (fraction, _policy), record in indexed.items():
        if (record["unique_objects"] != working["unique_objects"] or
                record["n_req"] != scan["trace_schema"]["record_count"] -
                scan["trace_schema"]["zero_size_count"] or
                record["n_req_byte"] != working["request_bytes"]):
            raise ValueError("six-policy byte grid differs from independently scanned trace")
    return [indexed[(fraction, policy)] for fraction in BYTE_FRACTIONS
            for policy in SIX_POLICY_ORDER]


def plot_six_policy(trace_label: str) -> dict:
    """Regenerate the six-policy table and two plot metrics from saved counters."""
    records = load_six_policy_records(trace_label)
    indexed = index_six_policy_records(records)
    rows = six_policy_source_rows(indexed, trace_label)
    output_root = extension_study_root(trace_label)
    output_root.mkdir(parents=True, exist_ok=True)
    csv_path = output_root / "six_policy_byte_source.csv"
    fields = ("trace", "capacity_fraction", "capacity_bytes", "policy", "n_req",
              "n_miss", "n_req_byte", "n_miss_byte", "byte_miss_ratio",
              "reduction_from_fifo", "run_id", "trace_sha256", "stream_sha256",
              "log_sha256")
    with csv_path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "byte_miss_ratio": f"{row['byte_miss_ratio']:.12f}",
                             "reduction_from_fifo": f"{row['reduction_from_fifo']:.12f}"})

    import matplotlib
    matplotlib.use("Agg")
    matplotlib.rcParams["svg.hashsalt"] = "sieve-meta-cdn-byte-six-policy-v1"
    import matplotlib.pyplot as plt

    labels = {"fifo": "FIFO", "lru": "LRU", "clock": "CLOCK", "sieve": "SIEVE",
              "arc": "ARC", "lfu": "LFU"}
    colors = {"fifo": "#8c8c8c", "lru": "#3178a8", "clock": "#db8734",
              "sieve": "#39845a", "arc": "#7b61a8", "lfu": "#bd4d49"}
    ratios = {(fraction, policy): indexed[(fraction, policy)]["n_miss_byte"] /
              indexed[(fraction, policy)]["n_req_byte"]
              for fraction in BYTE_FRACTIONS for policy in SIX_POLICY_ORDER}
    reductions = {(fraction, policy): reduction(
        indexed[(fraction, "fifo")]["n_miss_byte"],
        indexed[(fraction, "fifo")]["n_req_byte"],
        indexed[(fraction, policy)]["n_miss_byte"])
        for fraction in BYTE_FRACTIONS for policy in SIX_POLICY_ORDER}
    stable_date = datetime(2026, 10, 14, tzinfo=timezone.utc)
    exports = {}
    for stem, values, ylabel in (
            ("byte_miss_ratio_six_policy", ratios, "Byte miss ratio"),
            ("byte_miss_ratio_reduction_six_policy", reductions,
             "Byte miss ratio reduction from FIFO")):
        figure, axis = plt.subplots(figsize=(9.6, 5.2), layout="constrained")
        figure.suptitle(f"Meta CDN {trace_label} — six-policy byte results\n"
                        "First-seen-size WSS; one trace; not a Figure 13 reproduction",
                        fontsize=12)
        width = 0.125
        centers = range(len(BYTE_FRACTIONS))
        for offset, policy in enumerate(SIX_POLICY_ORDER):
            positions = [center + (offset - (len(SIX_POLICY_ORDER) - 1) / 2) * width
                         for center in centers]
            bar_values = [values[(fraction, policy)] for fraction in BYTE_FRACTIONS]
            bars = axis.bar(positions, bar_values, width, label=labels[policy],
                            color=colors[policy], edgecolor="white", linewidth=0.5)
            axis.bar_label(bars, fmt="%.4f", padding=2, fontsize=7, rotation=90)
        axis.set_xticks(list(centers), ["0.1% byte WSS", "10% byte WSS"])
        axis.set_ylabel(ylabel)
        if stem == "byte_miss_ratio_six_policy":
            axis.set_ylim(0, min(1.0, max(ratios.values()) * 1.24 + 0.02))
        else:
            low, high = min(reductions.values()), max(reductions.values())
            axis.axhline(0, color="#333333", linewidth=0.8)
            axis.set_ylim(min(0.0, low * 1.2 - 0.005), max(0.005, high * 1.24 + 0.005))
        axis.legend(**six_policy_legend_config())
        for extension in ("png", "svg", "pdf"):
            path = output_root / f"{stem}.{extension}"
            metadata = {"Creator": "SIEVE reproduction six-policy byte extension"}
            if extension == "svg":
                metadata["Date"] = "2026-10-14T00:00:00Z"
            elif extension == "pdf":
                metadata["CreationDate"] = stable_date
                metadata["ModDate"] = stable_date
            figure.savefig(path, dpi=200, metadata=metadata)
            exports[path.name] = file_sha256(path)
        plt.close(figure)
    audit = {"status": "passed", "simulation_count": 0, "trace_label": trace_label,
             "run_ids": [record["run_id"] for record in records],
             "source_csv_sha256": file_sha256(csv_path), "exports": exports}
    _atomic_json(output_root / "verification/six_policy_plot_regeneration.json", audit)
    return audit


def verify_six_policy_study() -> dict:
    """Revalidate three complete traces and prove two saved-counter regenerations."""
    initial = {}
    for trace_label in TRACE_CONFIG:
        initial[trace_label] = plot_six_policy(trace_label)
    repeated = {}
    for trace_label in TRACE_CONFIG:
        repeated[trace_label] = plot_six_policy(trace_label)
    comparisons = {}
    for trace_label in TRACE_CONFIG:
        if (initial[trace_label]["source_csv_sha256"] !=
                repeated[trace_label]["source_csv_sha256"] or
                initial[trace_label]["exports"] != repeated[trace_label]["exports"]):
            raise ValueError(f"saved-counter plot regeneration changed bytes: {trace_label}")
        comparisons[trace_label] = {"run_ids": initial[trace_label]["run_ids"],
                                    "source_csv_sha256": initial[trace_label]["source_csv_sha256"],
                                    "exports": initial[trace_label]["exports"],
                                    "regeneration_identical": True}
    result = {"status": "passed", "simulation_count": 0,
              "trace_count": len(TRACE_CONFIG), "configuration_count": 36,
              "policy_order": list(SIX_POLICY_ORDER), "traces": comparisons,
              "recorded_at_utc": datetime.now(timezone.utc).isoformat()}
    _atomic_json(EXTENSION_ROOT / "verification/six_policy_acceptance.json", result)
    return result
