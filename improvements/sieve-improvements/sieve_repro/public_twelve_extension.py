"""Build a source-audited twelve-policy table for seven selected public traces."""

from __future__ import annotations

import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from .baseline_plot import CANDIDATES, LABELS, load_primary, require_identity
from .baseline_run import COMMIT, POLICIES as SEEDED_POLICIES, validate_record
from .core import capacity_for, reduction
from .run import (POLICIES as ORIGINAL_OUTPUT, file_sha256, parse_sim_output,
                  validate_sampled_wss_spec)


WORKLOADS = ("meta_reag", "twitter_cluster26", "twitter_cluster10", "meta_rprn",
             "meta_rnha", "wiki_2019t", "twitter_cluster50")
EXTENSION_WORKLOADS = ("meta_rprn", "meta_rnha", "twitter_cluster10",
                       "twitter_cluster50", "wiki_2019t")
CAPACITY_FRACTIONS = ("0.001", "0.1")
POLICY_ORDER = tuple(LABELS)
BASE_POLICIES = ("fifo", "lru", "clock", "sieve", "arc")
ADDED_POLICIES = tuple(p for p in POLICY_ORDER if p not in BASE_POLICIES)
TRACE_PATHS = {
    "meta_reag": "data/metaCDN/meta_reag.oracleGeneral.zst",
    "meta_rprn": "data/metaCDN/meta_rprn.oracleGeneral.zst",
    "meta_rnha": "data/metaCDN/meta_rnha.oracleGeneral.zst",
    "twitter_cluster26": "data/twitter/cluster26.oracleGeneral.zst",
    "twitter_cluster10": "data/twitter/cluster10.oracleGeneral.zst",
    "twitter_cluster50": "data/twitter/cluster50.oracleGeneral.zst",
    "wiki_2019t": "data/wiki/wiki_2019t.oracleGeneral.zst",
}
TABLE_FIELDS = (
    "trace", "capacity_fraction", "capacity_objects", "unique_objects", "policy",
    "display_label", "run_id", "requests", "misses", "requested_bytes_counter",
    "missed_bytes_counter", "miss_ratio", "reduction_from_fifo", "trace_sha256",
    "binary_sha256", "rng_seed", "source_family", "elapsed_seconds", "peak_rss_kib",
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as source:
        rows = list(csv.DictReader(source))
    if not rows:
        raise ValueError(f"empty source table: {path}")
    return rows


def _hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _table_row(record: dict, *, trace: str, policy: str, source_family: str) -> dict[str, str | int | float]:
    spec = record["spec"]
    fraction = str(spec["capacity_fraction"])
    return {
        "trace": trace,
        "capacity_fraction": fraction,
        "capacity_objects": record["cache_size"],
        "unique_objects": record["unique_objects"],
        "policy": policy,
        "display_label": LABELS[policy],
        "run_id": record["run_id"],
        "requests": record["n_req"],
        "misses": record["n_miss"],
        "requested_bytes_counter": record["n_req_byte"],
        "missed_bytes_counter": record["n_miss_byte"],
        "miss_ratio": record["n_miss"] / record["n_req"],
        "reduction_from_fifo": 0.0,
        "trace_sha256": spec["trace_sha256"],
        "binary_sha256": spec["binary_sha256"],
        "rng_seed": spec.get("rng_seed", ""),
        "source_family": source_family,
        "elapsed_seconds": record["elapsed_seconds"],
        "peak_rss_kib": record["peak_rss_kib"],
    }


def summarize_winners(rows, *, workloads, candidates=CANDIDATES):
    """Return exact tie-shared winner credit and point winners from integer misses."""
    candidate_set = set(candidates)
    groups: dict[tuple[str, str], dict[str, dict]] = {}
    capacities = set()
    for row in rows:
        trace = str(row["trace"])
        fraction = str(row["capacity_fraction"])
        policy = str(row["policy"])
        if trace not in workloads:
            continue
        capacities.add(fraction)
        if policy not in candidate_set:
            continue
        group = groups.setdefault((trace, fraction), {})
        if policy in group:
            raise ValueError(f"duplicate candidate policy row for {trace} at {fraction}: {policy}")
        group[policy] = row

    if not capacities:
        raise ValueError("no winner groups found")
    credits = {capacity: {policy: Fraction(0, 1) for policy in candidates}
               for capacity in sorted(capacities, key=float)}
    point_winners = []
    for capacity in sorted(capacities, key=float):
        for trace in workloads:
            group = groups.get((trace, capacity), {})
            if set(group) != candidate_set:
                raise ValueError(f"incomplete candidate set for {trace} at {capacity}")
            counts = {policy: int(group[policy]["misses"]) for policy in candidates}
            if any(count < 0 for count in counts.values()):
                raise ValueError("negative miss count")
            best = min(counts.values())
            winners = tuple(sorted(policy for policy, count in counts.items() if count == best))
            share = Fraction(1, len(winners))
            for policy in winners:
                credits[capacity][policy] += share
            point_winners.append({"trace": trace, "capacity_fraction": capacity,
                                  "best_misses": best, "winners": winners,
                                  "exact_tie_count": len(winners), "shared_credit_each": share})
        if sum(credits[capacity].values()) != len(workloads):
            raise AssertionError("tie-shared winner credits must sum to one per selected trace")
    return credits, point_winners


def _record_index(local_results: Path) -> dict[str, dict]:
    result = {}
    for path in (local_results / "runs").glob("*/complete.json"):
        record = json.loads(path.read_text())
        result[record["run_id"]] = record
    return result


def _validate_original_record(record: dict, local_results: Path) -> None:
    """Check an original five-policy run, including exact-WSS sampled traces."""
    spec = record["spec"]
    if (record.get("status") != "complete" or record.get("exit_code") != 0 or
            spec.get("policy") not in {"fifo", "lru", "clock", "arc", "sieve"} or
            spec.get("artifact_commit") != COMMIT or spec.get("ignore_object_size") is not True or
            spec.get("warmup_seconds") != -1 or spec.get("threads") != 1 or
            record.get("policy") != ORIGINAL_OUTPUT[spec["policy"]]):
        raise ValueError("unsupported original public protocol/source")
    allow_mismatch = validate_sampled_wss_spec(spec, record["unique_objects"], local_results)
    exact = parse_sim_output(Path(record["log"]).read_text(), ORIGINAL_OUTPUT[spec["policy"]],
                             spec["capacity_fraction"], spec.get("capacity_objects"),
                             record["unique_objects"], allow_sampled_wss_mismatch=allow_mismatch)
    if any(record.get(key) != value for key, value in exact.items()):
        raise ValueError(f"original public raw log/counter mismatch: {record['run_id']}")


def load_and_validate(root: Path):
    """Load validated production baselines plus all seven-policy extensions."""
    root = Path(root).resolve()
    local = root / "local_results"
    extension_root = local / "online_baselines_public_extension"
    seeded_root = local / "online_baselines_seeded"
    config_path = root / "config/online_baselines_public_extension.json"
    config = json.loads(config_path.read_text())

    # Existing loader checks raw logs, run IDs, the SIEVE anchors, exact input
    # identity and the controlled-seed primary protocol on the first two files.
    primary = load_primary(local)
    rows: list[dict] = []
    records_by_id = _record_index(local)
    public_six_path = local / "public_six.csv"
    six_rows = _read_csv(public_six_path)
    six_map = {(r["workload"], str(r["capacity_fraction"]), r["policy"]): r
               for r in six_rows}

    for (trace, fraction, policy), record in primary.items():
        rows.append(_table_row(record, trace=trace, policy=policy,
                               source_family=record["spec"].get("family", "original-exact-counter-public")))

    # The five deterministic reference rows for each added trace are read from
    # exact-counter source rows, then cross-checked against their raw run logs.
    base_records = {}
    for trace in EXTENSION_WORKLOADS:
        for fraction in CAPACITY_FRACTIONS:
            for policy in BASE_POLICIES:
                source = six_map.get((trace, fraction, policy))
                if source is None:
                    raise ValueError(f"missing six-policy reference row: {trace}/{fraction}/{policy}")
                record = records_by_id.get(source["run_id"])
                if record is None:
                    raise ValueError(f"missing raw reference record {source['run_id']}")
                require_identity(local / "runs" / record["run_id"] / "complete.json", record)
                _validate_original_record(record, local)
                spec = record["spec"]
                if (spec["workload_label"] != trace or spec["capacity_fraction"] != float(fraction) or
                        spec["policy"] != policy or record["n_miss"] != int(source["misses"]) or
                        record["n_req"] != int(source["requests"]) or
                        record["cache_size"] != int(source["capacity_objects"]) or
                        spec["trace_sha256"] != source["trace_sha256"]):
                    raise ValueError(f"six-policy source table differs from raw run {record['run_id']}")
                base_records[(trace, fraction, policy)] = record
                rows.append(_table_row(record, trace=trace, policy=policy,
                                       source_family="original-exact-counter-public"))

    # Validate all extension completions, including the SIEVE pilot anchor, and
    # require one complete, fixed-seed configuration for each declared point.
    extension_records = []
    failures = []
    running = []
    seen = {}
    manifest_sha = file_sha256(config_path)
    for path in sorted((extension_root / "runs").glob("*/complete.json")):
        record = json.loads(path.read_text())
        require_identity(path, record)
        spec = record["spec"]
        validate_record(record, spec)
        status = spec.get("policy_label")
        if status == "sieve_anchor":
            key = (spec["trace_label"], str(spec["capacity_fraction"]), "sieve")
            reference = base_records.get(key)
            if reference is None or any(record[k] != reference[k] for k in
                                        ("cache_size", "unique_objects", "n_req", "n_miss",
                                         "n_req_byte", "n_miss_byte")):
                raise ValueError("extension SIEVE anchor differs from the six-policy reference")
            extension_records.append(record)
            continue
        if (spec.get("family") != "seeded-online-baselines" or spec.get("artifact_commit") != COMMIT or
                spec.get("configuration_manifest_sha256") != manifest_sha or
                spec.get("rng_seed") != 42 or spec.get("trace_label") not in EXTENSION_WORKLOADS or
                status not in ADDED_POLICIES or spec.get("policy_configuration") != SEEDED_POLICIES[status]):
            raise ValueError(f"extension protocol/source mismatch: {record['run_id']}")
        fraction = str(spec["capacity_fraction"])
        key = (spec["trace_label"], fraction, status)
        if key in seen:
            raise ValueError(f"duplicate extension configuration: {key}")
        if fraction not in CAPACITY_FRACTIONS:
            raise ValueError(f"unexpected capacity: {fraction}")
        if (record["cache_size"] != capacity_for(record["unique_objects"], float(fraction)) or
                spec.get("capacity_objects") != record["cache_size"]):
            raise ValueError(f"extension capacity is not exact floor(unique × fraction): {key}")
        base = base_records[(key[0], key[1], "fifo")]
        if (record["unique_objects"] != base["unique_objects"] or record["n_req"] != base["n_req"] or
                spec["trace_sha256"] != base["spec"]["trace_sha256"] or
                record["cache_size"] != base["cache_size"]):
            raise ValueError(f"extension input/capacity differs from deterministic references: {key}")
        seen[key] = record
        extension_records.append(record)
        rows.append(_table_row(record, trace=key[0], policy=status,
                               source_family="seeded-online-baselines"))

    expected = {(trace, fraction, policy) for trace in EXTENSION_WORKLOADS
                for fraction in CAPACITY_FRACTIONS for policy in ADDED_POLICIES}
    if set(seen) != expected:
        raise ValueError(f"extension grid incomplete; missing={sorted(expected-set(seen))}; extra={sorted(set(seen)-expected)}")
    anchors = [r for r in extension_records if r["spec"].get("policy_label") == "sieve_anchor"]
    if len(anchors) != 1:
        raise ValueError(f"expected one SIEVE pilot anchor, found {len(anchors)}")
    for path in (extension_root / "runs").glob("*/attempt-*.json"):
        attempt = json.loads(path.read_text())
        if attempt.get("status") == "failed":
            failures.append(str(path.relative_to(root)))
        elif attempt.get("status") == "running":
            running.append(str(path.relative_to(root)))
    if running:
        raise ValueError(f"extension has active attempts: {running}")

    _derive_reductions(rows)
    validate_combined_rows(rows)
    source_hashes = {
        "seeded_primary_csv": _hash(seeded_root / "public_twelve_primary_seed42.csv"),
        "public_six_csv": _hash(public_six_path),
        "extension_manifest": file_sha256(config_path),
    }
    trace_hashes = {}
    for trace in WORKLOADS:
        trace_path = root / TRACE_PATHS[trace]
        info = json.loads((local / f"{trace}_trace.json").read_text())
        digest = file_sha256(trace_path)
        if info.get("sha256") != digest:
            raise ValueError(f"current compressed trace differs from saved fingerprint: {trace}")
        trace_hashes[trace] = digest
    return rows, {"source_hashes": source_hashes, "trace_hashes": trace_hashes,
                  "extension_completed_records": len(extension_records),
                  "extension_policy_records": len(seen), "extension_anchor_records": len(anchors),
                  "failed_attempt_files": failures, "running_attempt_files": running}


def validate_combined_rows(rows):
    expected_count = len(WORKLOADS) * len(CAPACITY_FRACTIONS) * len(POLICY_ORDER)
    if len(rows) != expected_count:
        raise ValueError(f"expected {expected_count} combined policy rows, found {len(rows)}")
    grouped = {}
    for row in rows:
        key = (row["trace"], str(row["capacity_fraction"]))
        if key[0] not in WORKLOADS or key[1] not in CAPACITY_FRACTIONS:
            raise ValueError(f"unexpected trace/capacity group: {key}")
        group = grouped.setdefault(key, {})
        if row["policy"] in group:
            raise ValueError(f"duplicate combined policy row: {key}, {row['policy']}")
        group[row["policy"]] = row
    for trace in WORKLOADS:
        for fraction in CAPACITY_FRACTIONS:
            group = grouped.get((trace, fraction), {})
            if set(group) != set(POLICY_ORDER):
                raise ValueError(f"incomplete 12-policy group: {trace}, {fraction}")
            identities = {(r["trace_sha256"], int(r["unique_objects"]), int(r["requests"]),
                           int(r["capacity_objects"])) for r in group.values()}
            if len(identities) != 1:
                raise ValueError(f"policy rows mix trace/footprint/capacity: {trace}, {fraction}")
            digest, unique, requests, capacity = next(iter(identities))
            if capacity != capacity_for(unique, float(fraction)):
                raise ValueError(f"capacity does not match floor(unique × fraction): {trace}, {fraction}")
            fifo = int(group["fifo"]["misses"])
            for policy, row in group.items():
                misses = int(row["misses"])
                if not 0 <= misses <= requests:
                    raise ValueError(f"invalid exact misses for {trace}, {fraction}, {policy}")
                if abs(float(row["miss_ratio"]) - misses / requests) > 1e-12:
                    raise ValueError(f"miss ratio differs from exact counters: {trace}, {fraction}, {policy}")
                expected_reduction = reduction(fifo, requests, misses)
                if abs(float(row["reduction_from_fifo"]) - expected_reduction) > 1e-12:
                    raise ValueError(f"FIFO reduction differs from exact counters: {trace}, {fraction}, {policy}")
    rows.sort(key=lambda r: (WORKLOADS.index(r["trace"]), CAPACITY_FRACTIONS.index(str(r["capacity_fraction"])),
                             POLICY_ORDER.index(r["policy"])))
    return grouped


def _derive_reductions(rows):
    groups = {}
    for row in rows:
        groups.setdefault((row["trace"], str(row["capacity_fraction"])), []).append(row)
    for (trace, fraction), group in groups.items():
        fifo = next((row for row in group if row["policy"] == "fifo"), None)
        if fifo is None:
            raise ValueError(f"missing FIFO reference for {trace} at {fraction}")
        for row in group:
            row["reduction_from_fifo"] = reduction(
                int(fifo["misses"]), int(row["requests"]), int(row["misses"]))


def _write_csv(path: Path, rows, fields=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        raise ValueError(f"cannot write empty table: {path}")
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fields or list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build_outputs(root: Path):
    root = Path(root).resolve()
    local = root / "local_results"
    output_root = local / "online_baselines_public_extension"
    rows, audit = load_and_validate(root)
    grouped = validate_combined_rows(rows)
    table_path = output_root / "public_twelve_subset.csv"
    _write_csv(table_path, rows, TABLE_FIELDS)

    credits, point_winners = summarize_winners(rows, workloads=WORKLOADS)
    point_rows = [{"trace": item["trace"], "capacity_fraction": item["capacity_fraction"],
                   "best_misses": item["best_misses"], "winners": ";".join(item["winners"]),
                   "exact_tie_count": item["exact_tie_count"],
                   "shared_credit_each": f"{item['shared_credit_each'].numerator}/{item['shared_credit_each'].denominator}",
                   "candidate_count": len(CANDIDATES)} for item in point_winners]
    point_path = output_root / "public_twelve_subset_point_winners.csv"
    _write_csv(point_path, point_rows)
    winner_rows = []
    for fraction in CAPACITY_FRACTIONS:
        ties = sum(p["capacity_fraction"] == fraction and p["exact_tie_count"] > 1 for p in point_winners)
        for policy in CANDIDATES:
            credit = credits[fraction][policy]
            winner_rows.append({"capacity_fraction": fraction, "policy": policy,
                                "tie_shared_winner_credit": f"{credit.numerator}/{credit.denominator}",
                                "share_percent": f"{100 * float(credit) / len(WORKLOADS):.6f}",
                                "selected_trace_count": len(WORKLOADS), "tie_groups_at_capacity": ties,
                                "source_table": table_path.name})
    winner_path = output_root / "public_twelve_subset_winner_share.csv"
    _write_csv(winner_path, winner_rows)

    output_paths = [table_path, point_path, winner_path]
    output_paths += write_plots(output_root, rows, grouped, credits)
    output_hashes = {p.name: file_sha256(p) for p in output_paths}
    audit.update({"status": "passed", "row_count": len(rows), "policy_order": list(POLICY_ORDER),
                  "candidate_policies_for_winner_credit": list(CANDIDATES),
                  "workloads": list(WORKLOADS), "capacity_fractions": list(CAPACITY_FRACTIONS),
                  "actual_saved_integer_counters": True,
                  "paper_reference_values_used": False,
                  "tie_rule": "Exact integer-miss ties among the eleven non-FIFO candidates share one credit equally per trace/capacity.",
                  "winner_credit_total_by_capacity": {k: f"{sum(v.values()).numerator}/{sum(v.values()).denominator}"
                                                       for k, v in credits.items()},
                  "claim_boundary": "Seven selected processed public files and one controlled RNG seed; not paper-wide Figures 3–5 or Table 2.",
                  "output_sha256": output_hashes})
    audit_path = output_root / "verification/public_twelve_extension_audit.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit_path.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit_path, output_paths, audit


def write_plots(output_root: Path, rows, grouped, credits):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    matplotlib.rcParams["svg.hashsalt"] = "sieve-public-twelve-subset-v1"
    colors = {p: ("#218c43" if p == "sieve" else "#555555" if p == "fifo" else "#3478a8")
              for p in POLICY_ORDER}
    fig, axes = plt.subplots(len(WORKLOADS), 2, figsize=(14, 23), sharex=True,
                             layout="constrained")
    for r_index, trace in enumerate(WORKLOADS):
        for c_index, fraction in enumerate(CAPACITY_FRACTIONS):
            ax = axes[r_index, c_index]
            group = grouped[(trace, fraction)]
            values = [int(group[p]["misses"]) / int(group[p]["requests"]) for p in POLICY_ORDER]
            bars = ax.barh(range(len(POLICY_ORDER)), values,
                           color=[colors[p] for p in POLICY_ORDER], height=0.72)
            ax.set_yticks(range(len(POLICY_ORDER)), [LABELS[p] for p in POLICY_ORDER], fontsize=7)
            ax.invert_yaxis()
            ax.set_xlim(0, 1)
            ax.grid(axis="x", alpha=0.2)
            ax.set_axisbelow(True)
            ax.set_title(f"{trace} — {float(fraction) * 100:g}% (C={int(group['fifo']['capacity_objects']):,})",
                         fontsize=9)
            for bar, value in zip(bars, values):
                if value > 0.94:
                    ax.text(value - 0.012, bar.get_y() + bar.get_height() / 2, f"{value:.3f}",
                            va="center", ha="right", fontsize=6, color="white")
                else:
                    ax.text(value + 0.008, bar.get_y() + bar.get_height() / 2, f"{value:.3f}",
                            va="center", ha="left", fontsize=6)
            if r_index == len(WORKLOADS) - 1:
                ax.set_xlabel("Object miss ratio: exact misses / requests")
    fig.suptitle("Twelve artifact policies on seven selected public traces", fontsize=14)
    fig.supxlabel("Complete trace, cold start, object sizes ignored. Added methods use controlled RNG seed 42; source IDs and exact counters are in the CSV. This selected subset is not the paper's full population.",
                  fontsize=8)
    miss_path = output_root / "public_twelve_subset_miss_ratio"

    winner_fig, ax = plt.subplots(figsize=(11, 5.2), layout="constrained")
    x = list(range(len(CANDIDATES)))
    width = 0.36
    cap_colors = {"0.001": "#2f6b9a", "0.1": "#e07a27"}
    for index, fraction in enumerate(CAPACITY_FRACTIONS):
        values = [100 * float(credits[fraction][policy]) / len(WORKLOADS) for policy in CANDIDATES]
        offset = (index - 0.5) * width
        bars = ax.bar([i + offset for i in x], values, width,
                      label=f"{float(fraction) * 100:g}% capacity", color=cap_colors[fraction],
                      edgecolor="white", linewidth=0.6)
        for bar, value in zip(bars, values):
            if value > 0:
                ax.text(bar.get_x() + bar.get_width() / 2, value + 1,
                        f"{value:.1f}%", ha="center", va="bottom", fontsize=7)
    max_value = max(100 * float(v) / len(WORKLOADS)
                    for cap in credits.values() for v in cap.values())
    ax.set_ylim(0, max(30, min(110, max_value + 12)))
    ax.set_xticks(x, [LABELS[p] for p in CANDIDATES], rotation=25, ha="right")
    ax.set_ylabel("Tie-shared winner credit (% of selected traces)")
    ax.grid(axis="y", alpha=0.2)
    ax.set_axisbelow(True)
    ax.legend(frameon=False)
    winner_fig.suptitle("Local exact-counter winner credit among eleven non-FIFO policies\n"
                        "Seven selected files; one RNG seed; ties split equally; not paper Figure 5")
    winner_path = output_root / "public_twelve_subset_winner_share"

    paths = []
    for figure, stem in ((fig, miss_path), (winner_fig, winner_path)):
        for ext in ("png", "svg", "pdf"):
            path = stem.with_suffix(f".{ext}")
            metadata = None
            if ext == "svg":
                metadata = {"Date": None, "Creator": "SIEVE saved-counter subset analysis"}
            elif ext == "pdf":
                metadata = {"CreationDate": None, "ModDate": None,
                            "Creator": "SIEVE saved-counter subset analysis"}
            figure.savefig(path, dpi=200, bbox_inches="tight", metadata=metadata)
            paths.append(path)
        plt.close(figure)
    return paths
