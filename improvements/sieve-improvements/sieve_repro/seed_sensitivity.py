"""Validate and summarize saved stochastic-policy seed sensitivity runs."""

from collections import defaultdict
from decimal import Decimal
import csv
import hashlib
import json
from pathlib import Path

POLICY_ORDER = ("hyperbolic", "lhd", "cacheus")
SEEDS = (42, 43, 44)
CAPACITY_FRACTIONS = ("0.001", "0.1")
LEGACY_TRACE_FILES = {
    "meta_reag": "data/metaCDN/meta_reag.oracleGeneral.zst",
    "twitter_cluster26": "data/twitter/cluster26.oracleGeneral.zst",
}


def resolve_seed42_source(root: Path, trace: str):
    """Return the original seed-42 manifest, result root, and trace path.

    The first two public traces predate the five-input extension and were run
    under ``online_baselines_seeded``. The later five use the extension manifest.
    """
    root = Path(root)
    for name, result_name in (
            ("online_baselines_public_extension.json", "online_baselines_public_extension"),
            ("online_baselines_seeded.json", "online_baselines_seeded")):
        manifest = root / "config" / name
        data = json.loads(manifest.read_text(encoding="utf-8"))
        if trace not in data.get("inputs", []):
            continue
        trace_file = data.get("trace_files", {}).get(trace) or LEGACY_TRACE_FILES.get(trace)
        if trace_file is None:
            raise ValueError(f"no recorded trace path for seed-42 input {trace}")
        return manifest, root / "local_results" / result_name, root / trace_file
    raise ValueError(f"no seed-42 manifest contains trace {trace}")


def format_exact_misses_millions(value, _position=None):
    """Display million-scaled miss counts at single-request precision."""
    return f"{value:.6f}"


def resolve_exact_unique_objects(trace_record, scan_record=None, *, schema_record_sha256=None):
    """Read the exact object count, binding external scans to the trace record.

    Large inputs can have an artifact working-set estimate rather than an exact
    count in the trace summary. In that case, require the separately saved
    bounded scan to match the stored input, stream, schema and summary hash.
    """
    recorded_unique = trace_record.get("unique_objects")
    if scan_record is None:
        if type(recorded_unique) is not int or recorded_unique <= 0:
            raise ValueError("trace record has no exact positive unique-object count or scan")
        return recorded_unique

    expected_schema = {
        "format": "little-endian <IQIq",
        "record_count": trace_record.get("record_count"),
        "zero_size_count": trace_record.get("zero_size_count"),
    }
    scan_schema_hash = scan_record.get("schema_scan_record_sha256")
    expected_stream_hash = trace_record.get("stream_sha256")
    scan_stream_hash = scan_record.get("trace_stream_sha256")
    stream_matches = (scan_stream_hash == expected_stream_hash if expected_stream_hash is not None
                      else isinstance(scan_stream_hash, str) and len(scan_stream_hash) == 64 and
                      all(character in "0123456789abcdef" for character in scan_stream_hash.lower()))
    if (scan_record.get("status") != "passed" or
            scan_record.get("trace_stored_sha256") != trace_record.get("sha256") or
            not stream_matches or
            (scan_schema_hash is not None and scan_schema_hash != schema_record_sha256) or
            scan_record.get("trace_schema") != expected_schema):
        raise ValueError("external unique-object scan does not match the current schema record")
    scanned_unique = scan_record.get("working_set", {}).get("unique_objects")
    if type(scanned_unique) is not int or scanned_unique <= 0:
        raise ValueError("external unique-object scan has no positive integer count")
    if recorded_unique is not None and recorded_unique != scanned_unique:
        raise ValueError("trace summary and external unique-object scan disagree")
    return scanned_unique


def _fraction_key(value):
    return format(Decimal(str(value)).normalize(), "f")


def build_seed_comparison(records_by_seed, *, trace):
    """Build exact-counter rows and rank summaries from complete run records.

    ``records_by_seed`` maps each seed to records keyed by ``(policy, fraction)``.
    All identities and exact capacities must agree across policies and seeds.
    """
    if set(records_by_seed) != set(SEEDS):
        raise ValueError("incomplete seed set")

    normalized = {}
    for seed in SEEDS:
        by_key = {}
        for (policy, fraction), record in records_by_seed[seed].items():
            key = (policy, _fraction_key(fraction))
            if key in by_key:
                raise ValueError(f"duplicate record for {seed}/{key}")
            by_key[key] = record
        expected = {(policy, fraction) for policy in POLICY_ORDER
                    for fraction in CAPACITY_FRACTIONS}
        if set(by_key) != expected:
            raise ValueError(f"incomplete policy/seed/capacity records for seed {seed}")
        normalized[seed] = by_key

    rows = []
    identity_by_fraction = {}
    for fraction in CAPACITY_FRACTIONS:
        for policy in POLICY_ORDER:
            selected = {seed: normalized[seed][(policy, fraction)] for seed in SEEDS}
            identities = set()
            for seed, record in selected.items():
                spec = record.get("spec", {})
                if record.get("status") != "complete" or record.get("exit_code") != 0:
                    raise ValueError(f"record is not complete for {seed}/{policy}/{fraction}")
                if spec.get("trace_label") != trace or spec.get("policy_label") != policy:
                    raise ValueError(f"record label mismatch for {seed}/{policy}/{fraction}")
                if int(spec.get("rng_seed", -1)) != seed:
                    raise ValueError(f"seed identity mismatch for {seed}/{policy}/{fraction}")
                unique = int(record["unique_objects"])
                requests = int(record["n_req"])
                capacity = int(record["cache_size"])
                exact_capacity = int(Decimal(unique) * Decimal(fraction))
                recorded_spec_capacity = spec.get("capacity_objects")
                if (capacity != exact_capacity or
                        (recorded_spec_capacity is not None and
                         int(recorded_spec_capacity) != capacity)):
                    raise ValueError(f"exact capacity mismatch for {seed}/{policy}/{fraction}")
                misses = int(record["n_miss"])
                if requests <= 0 or not 0 <= misses <= requests:
                    raise ValueError(f"invalid request/miss counters for {seed}/{policy}/{fraction}")
                identities.add((spec.get("trace_sha256"), unique, requests, capacity))
            if len(identities) != 1:
                raise ValueError(f"mixed trace/capacity identity for {policy}/{fraction}")
            identity = next(iter(identities))
            prior = identity_by_fraction.setdefault(fraction, identity)
            if prior != identity:
                raise ValueError(f"policies do not share source identity for {fraction}")
            unique_sha, unique, requests, capacity = identity
            misses = {seed: int(selected[seed]["n_miss"]) for seed in SEEDS}
            ratios = {seed: misses[seed] / requests for seed in SEEDS}
            rows.append({
                "trace": trace,
                "capacity_fraction": fraction,
                "capacity_objects": capacity,
                "unique_objects": unique,
                "requests": requests,
                "trace_sha256": unique_sha,
                "policy": policy,
                "seed42_misses": misses[42],
                "seed42_run_id": selected[42]["run_id"],
                "seed43_misses": misses[43],
                "seed43_run_id": selected[43]["run_id"],
                "delta_seed43_minus_seed42": misses[43] - misses[42],
                "seed44_misses": misses[44],
                "seed44_run_id": selected[44]["run_id"],
                "delta_seed44_minus_seed42": misses[44] - misses[42],
                "seed42_miss_ratio": f"{ratios[42]:.12f}",
                "seed43_miss_ratio": f"{ratios[43]:.12f}",
                "seed44_miss_ratio": f"{ratios[44]:.12f}",
            })

    ranking = {}
    spread = {}
    for fraction in CAPACITY_FRACTIONS:
        ranking[fraction] = {}
        spread[fraction] = {}
        for seed in SEEDS:
            values = {policy: int(normalized[seed][(policy, fraction)]["n_miss"])
                      for policy in POLICY_ORDER}
            ranking[fraction][str(seed)] = sorted(POLICY_ORDER, key=lambda p: (values[p], POLICY_ORDER.index(p)))
        for policy in POLICY_ORDER:
            values = [int(normalized[seed][(policy, fraction)]["n_miss"]) for seed in SEEDS]
            base = values[0]
            spread[fraction][policy] = {
                "minimum_misses": min(values),
                "maximum_misses": max(values),
                "range_misses": max(values) - min(values),
                "range_percent_of_seed42": (100 * (max(values) - min(values)) / base) if base else 0.0,
            }
    stable = all(len({tuple(order) for order in ranking[fraction].values()}) == 1
                 for fraction in CAPACITY_FRACTIONS)
    return rows, {"rank_order_by_seed": ranking, "rank_order_stable_across_seeds": stable,
                  "miss_spread_by_policy": spread}


def _sha256(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as source:
        for block in iter(lambda: source.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def build_outputs(root: Path, trace: str):
    """Validate saved runs, then write a table, deterministic plot and audit."""
    root = Path(root)
    from .baseline_run import validate_record
    from .run import file_sha256

    primary_manifest, primary_run_root, trace_path = resolve_seed42_source(root, trace)
    sensitivity_manifest = root / f"config/online_baselines_seed_sensitivity_{trace}.json"
    manifests = {42: primary_manifest, 43: sensitivity_manifest, 44: sensitivity_manifest}
    roots = {
        42: primary_run_root,
        43: root / f"local_results/seed_sensitivity/{trace}_seed43",
        44: root / f"local_results/seed_sensitivity/{trace}_seed44",
    }
    trace_record_path = root / f"local_results/{trace}_trace.json"
    trace_record = json.loads(trace_record_path.read_text(encoding="utf-8"))
    trace_hash = trace_record["sha256"]
    if file_sha256(trace_path) != trace_hash:
        raise ValueError(f"stored trace hash no longer matches the validated {trace} identity")
    scan_record_path = root / f"local_results/verification/{trace}_external_unique_scan.json"
    scan_record = (json.loads(scan_record_path.read_text(encoding="utf-8"))
                   if scan_record_path.is_file() else None)
    unique_objects = resolve_exact_unique_objects(
        trace_record, scan_record, schema_record_sha256=file_sha256(trace_record_path))
    records_by_seed = {}
    selected_records = {}
    anchor_records = {}
    output_root_complete_counts = {}
    selected_record_counts = {}
    attempt_counts = {}

    for seed in SEEDS:
        manifest = manifests[seed]
        manifest_data = json.loads(manifest.read_text(encoding="utf-8"))
        if trace not in manifest_data["inputs"]:
            raise ValueError(f"trace {trace} is not in the seed-{seed} manifest")
        expected_manifest_hash = file_sha256(manifest)
        run_root = roots[seed] / "runs"
        complete = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(run_root.glob("*/complete.json"))]
        attempts = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(run_root.glob("attempt-*.json"))]
        output_root_complete_counts[str(seed)] = len(complete)
        attempt_counts[str(seed)] = {"failed": sum(a.get("status") == "failed" for a in attempts),
                                     "running": sum(a.get("status") == "running" for a in attempts)}
        if attempt_counts[str(seed)]["failed"] or attempt_counts[str(seed)]["running"]:
            raise ValueError(f"failed or running attempts exist for seed {seed}")
        for record in complete:
            validate_record(record, record["spec"])
            spec = record["spec"]
            if spec.get("trace_label") != trace:
                continue
            if spec.get("trace_sha256") != trace_hash:
                raise ValueError(f"trace hash mismatch for seed {seed} run {record['run_id']}")
            expected_requests = int(trace_record["record_count"]) - int(trace_record["zero_size_count"])
            if (int(record["n_req"]) != expected_requests or
                    int(record["unique_objects"]) != unique_objects):
                raise ValueError(f"request or unique-object count mismatch for seed {seed} run {record['run_id']}")
            if spec.get("configuration_manifest_sha256") != expected_manifest_hash:
                raise ValueError(f"manifest hash mismatch for seed {seed} run {record['run_id']}")
            if record["available_before_bytes"] - record["estimated_peak_bytes"] < 4 * 1024**3:
                raise ValueError(f"resource headroom gate failed for run {record['run_id']}")
            if record["peak_rss_kib"] * 1024 > 12 * 1024**3:
                raise ValueError(f"12 GiB RSS limit exceeded for run {record['run_id']}")
            spec_policy = spec.get("policy_label")
            spec_fraction = _fraction_key(spec.get("capacity_fraction"))
            if spec_policy == "sieve_anchor" and seed in (43, 44):
                if spec_fraction == "0.001":
                    anchor_records[seed] = record
                continue
            if spec_policy not in POLICY_ORDER or int(spec.get("rng_seed", -1)) != seed:
                continue
            key = (spec_policy, spec_fraction)
            if key in selected_records.setdefault(seed, {}):
                raise ValueError(f"duplicate selected run for seed {seed}: {key}")
            selected_records[seed][key] = record
        expected = {(policy, fraction) for policy in POLICY_ORDER for fraction in CAPACITY_FRACTIONS}
        if set(selected_records.get(seed, {})) != expected:
            raise ValueError(f"incomplete selected run set for seed {seed}")
        records_by_seed[seed] = selected_records[seed]
        selected_record_counts[str(seed)] = len(selected_records[seed]) + (1 if seed in anchor_records else 0)

    # A seed-specific SIEVE anchor guards the stochastic build against a changed
    # input, counter path, or policy behavior before comparing random methods.
    for seed in (43, 44):
        anchor = anchor_records.get(seed)
        if anchor is None:
            raise ValueError(f"missing seed-{seed} SIEVE anchor")
        expected = anchor["spec"].get("expected_counters")
        if not expected or any(anchor[field] != expected[field] for field in
                               ("cache_size", "n_req", "n_miss", "n_req_byte", "n_miss_byte")):
            raise ValueError(f"seed-{seed} SIEVE anchor does not match its reference")

    rows, summary = build_seed_comparison(records_by_seed, trace=trace)
    output_root = root / "local_results/seed_sensitivity"
    output_root.mkdir(parents=True, exist_ok=True)
    base = f"{trace}_seed42_43_44"
    table_path = output_root / f"{base}.csv"
    with table_path.open("w", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    import matplotlib.pyplot as plt
    from matplotlib.ticker import FuncFormatter
    from .plot_export import save_figure_exports

    colors = {42: "#2878B5", 43: "#E07A1F", 44: "#2F8F5B"}
    markers = {42: "o", 43: "s", 44: "^"}
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 5.2), sharey=False)
    for axis, fraction in zip(axes, CAPACITY_FRACTIONS):
        capacity = rows[0]["capacity_objects"] if fraction == CAPACITY_FRACTIONS[0] else rows[3]["capacity_objects"]
        for seed in SEEDS:
            values = [int(next(r for r in rows if r["capacity_fraction"] == fraction and
                               r["policy"] == policy)[f"seed{seed}_misses"]) / 1_000_000
                      for policy in POLICY_ORDER]
            axis.plot(POLICY_ORDER, values, marker=markers[seed], color=colors[seed],
                      linewidth=1.2, markersize=6, label=f"seed {seed}")
        axis.set_title(f"{100*float(fraction):g}% capacity (C={capacity:,})")
        axis.set_xlabel("Stochastic policy")
        axis.set_ylabel("Exact misses (millions; 6 decimals = one miss)")
        axis.yaxis.set_major_formatter(FuncFormatter(format_exact_misses_millions))
        axis.grid(axis="y", alpha=0.25)
        axis.legend(frameon=False)
    fig.suptitle(f"Random-policy seed sensitivity on {trace}", fontsize=14)
    fig.text(0.5, 0.01,
             "Seed 42 is the primary run; seeds 43–44 are sensitivity checks. Three policies on one selected trace; not a paper-wide result.",
             ha="center", fontsize=8)
    fig.tight_layout(rect=(0, 0.045, 1, 0.92))
    plot_paths = save_figure_exports(fig, output_root, f"{trace}_seed_sensitivity")
    plt.close(fig)

    output_paths = [table_path, *plot_paths]
    output_hashes = {p.name: _sha256(p) for p in output_paths}
    audit_path = output_root / "verification" / f"{trace}_three_seed_audit.json"
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    audit = {
        "status": "passed",
        "trace": trace,
        "trace_sha256": trace_hash,
        "unique_objects": unique_objects,
        "unique_object_source": (str(scan_record_path.relative_to(root)) if scan_record is not None
                                 else str(trace_record_path.relative_to(root))),
        "unique_object_source_sha256": (file_sha256(scan_record_path) if scan_record is not None
                                        else file_sha256(trace_record_path)),
        "trace_schema_record_sha256": file_sha256(trace_record_path),
        "seed42_manifest_sha256": file_sha256(primary_manifest),
        "seed43_44_manifest_sha256": file_sha256(sensitivity_manifest),
        "seeds": list(SEEDS),
        "policies": list(POLICY_ORDER),
        "capacity_fractions": list(CAPACITY_FRACTIONS),
        "table_rows": len(rows),
        "complete_records_in_output_root_by_seed": output_root_complete_counts,
        "selected_records_by_seed_including_seed_specific_anchors": selected_record_counts,
        "attempt_status_by_seed": attempt_counts,
        "seed43_44_sieve_anchors_match_reference": True,
        "all_selected_run_resource_gates_pass": True,
        "maximum_peak_rss_kib": max(r["peak_rss_kib"] for records in records_by_seed.values()
                                     for r in records.values()),
        "minimum_available_after_estimate_bytes": min(
            r["available_before_bytes"] - r["estimated_peak_bytes"]
            for records in records_by_seed.values() for r in records.values()),
        "ranking_summary": summary,
        "output_sha256": output_hashes,
    }
    audit_path.write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return audit_path, output_paths, audit

