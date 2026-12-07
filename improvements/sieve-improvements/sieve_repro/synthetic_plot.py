"""Regenerate later synthetic figures and descriptive recovery metrics."""

import csv
import json
from collections import defaultdict
from pathlib import Path
import re

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

matplotlib.rcParams["svg.hashsalt"] = "sieve-periodic-observer-v1"

from .observer import parse_observer_output
from .core import capacity_for
from .run import file_sha256
from .zipf8_plot import POLICIES, FRACTIONS, STYLE
from .zipf9_plot import ALPHAS


SIZE_LABEL = re.compile(r"zipf8b_scaled_seed(\d+)")
SKEW_LABEL = re.compile(r"zipf9b_scaled_a(\d+p\d+)_seed(\d+)")
PHASE_LABEL = re.compile(r"phase_change_scaled_seed(\d+)")
SEEDS = (42, 43, 44)
DEFINITION = "empirical full-phase frequency descending; ties numeric ID ascending"


def recovery_requests(rows, *, boundary, field, margin, lower=True,
                      interval=100_000, pre_windows=10):
    """End of first five consecutive post-switch windows within a frozen tolerance."""
    if interval <= 0 or pre_windows <= 0 or margin < 0:
        raise ValueError("invalid descriptive recovery configuration")
    selected = [r for r in rows if r["interval_req"] == interval and r[field] is not None
                and (r["n_req"] - boundary) % interval == 0]
    by_time = {r["n_req"]: r for r in selected}
    if len(by_time) != len(selected):
        raise ValueError("duplicated complete recovery interval")
    required = [boundary - i * interval for i in reversed(range(pre_windows))]
    if any(t not in by_time for t in required):
        raise ValueError("recovery reference needs consecutive complete pre-switch windows")
    before = [by_time[t] for t in required]
    after = [r for r in selected if r["n_req"] > boundary]
    reference = sum(r[field] for r in before) / len(before)
    bound = reference + margin if lower else reference - margin
    for i in range(len(after) - 4):
        window = after[i:i + 5]
        if (all(row["n_req"] == window[0]["n_req"] + j * interval for j, row in enumerate(window))
                and all(r[field] <= bound if lower else r[field] >= bound for r in window)):
            return reference, bound, window[-1]["n_req"] - boundary
    return reference, bound, None


def validate_protocol(record, recipe, *, family, seed, alpha=None):
    spec, config = record["spec"], record["spec"]["observer"]
    phase = family == "phase"
    expected_requests = 20_000_000 if phase else 10_000_000
    if (record["n_req"] != expected_requests or recipe.get("record_count") != expected_requests or
            recipe.get("sha256") != spec["trace_sha256"] or
            recipe.get("unique_objects") != record["unique_objects"] or recipe.get("zero_size_count") != 0 or
            config.get("interval") != 100_000 or recipe.get("sampling_interval") != 100_000 or
            config.get("hotset_definition") != DEFINITION or recipe.get("hotset_definition") != DEFINITION):
        raise ValueError("observed recipe/trace/sampling protocol mismatch")
    if phase:
        expected = {"objects_per_phase": 100_000, "requests_per_phase": 10_000_000,
                    "seeds": [seed, seed + 1000], "alpha": 1.0, "capacity_objects": 10_000,
                    "boundary_request": 10_000_000, "overlap": "disjoint IDs; declared local assumption"}
        if (any(recipe.get(k) != v for k, v in expected.items()) or record["cache_size"] != 10_000 or
                config.get("switch_after") != 10_000_000 or "hotset_next_sha256" not in config):
            raise ValueError("phase study scale/capacity/population mismatch")
    else:
        expected = {"objects": 100_000, "requests": 10_000_000, "seed": seed, "alpha": alpha}
        if any(recipe.get(k) != v for k, v in expected.items()):
            raise ValueError("retention study support/seed/skew mismatch")
        if family != "size" and record["cache_size"] != 10_000:
            raise ValueError("skew/hand study requires fixed C=10000")
        if family == "hand" and config.get("hand_interval") != 1_000:
            raise ValueError("hand study requires 1000-request sampling")


def require_comparable(records):
    builds = {(r["spec"]["binary_sha256"], r["spec"]["observer"]["patch_sha256"],
               r["spec"]["observer"]["validator_sha256"], r["spec"]["observer"]["runner_sha256"])
              for r in records}
    if len(builds) != 1:
        raise ValueError("comparison mixes observer build/patch/validation identities")
    grouped = defaultdict(set)
    for record in records:
        spec, observer = record["spec"], record["spec"]["observer"]
        grouped[(spec["workload_label"], record["cache_size"])].add(
            (spec["trace_sha256"], record["unique_objects"], record["n_req"],
             observer.get("hotset_sha256"), observer.get("hotset_next_sha256")))
    if any(len(identities) != 1 for identities in grouped.values()):
        raise ValueError("policies within a replicate use different traces/footprints/hot sets")


def load_observed(root: Path):
    for path in sorted((root / "runs").glob("*/complete.json")):
        record = json.loads(path.read_text())
        spec = record["spec"]
        label = spec["workload_label"]
        if not (SIZE_LABEL.fullmatch(label) or SKEW_LABEL.fullmatch(label) or PHASE_LABEL.fullmatch(label)):
            continue
        if record.get("status") != "complete" or record.get("exit_code") != 0 or "observer" not in spec:
            raise ValueError("invalid observed run completion")
        if any(record[k] != v for k, v in spec["expected_counters"].items()):
            raise ValueError("observed counters differ from reference")
        sample_path, log_path = Path(record["observations_path"]), Path(record["log"])
        if (file_sha256(sample_path) != record["observations_sha256"] or
                file_sha256(log_path) != record["log_sha256"]):
            raise ValueError("saved observation source hash mismatch")
        config = spec["observer"]
        rows = parse_observer_output(log_path.read_text(), n_req=record["n_req"],
                                     n_miss=record["n_miss"], cache_size=record["cache_size"],
                                     interval=config["interval"], policy=spec["policy"],
                                     has_hotset="hotset_sha256" in config,
                                     hand_interval=config.get("hand_interval"),
                                     switch_after=config.get("switch_after"))
        with sample_path.open(newline="") as input_file:
            saved = list(csv.DictReader(input_file))
        expected = [{k: "" if v is None else str(v) for k, v in row.items()} for row in rows]
        if saved != expected or len(rows) != record["observation_count"]:
            raise ValueError("observation CSV differs from raw simulator records")
        yield record, rows


def write_table(path, rows):
    if not rows:
        raise ValueError("cannot export an empty result table")
    with path.open("w", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def export(fig, root, name):
    files = []
    for extension in ("png", "svg", "pdf"):
        path = root / f"{name}.{extension}"
        metadata = ({"Date": None} if extension == "svg" else
                    {"CreationDate": None, "ModDate": None} if extension == "pdf" else {})
        fig.savefig(path, dpi=220, bbox_inches="tight", metadata=metadata)
        files.append(path)
    plt.close(fig)
    return files


def retention_plot(root: Path, *, size: bool):
    rows = []
    records = []
    for record, observations in load_observed(root):
        spec = record["spec"]
        match = (SIZE_LABEL if size else SKEW_LABEL).fullmatch(spec["workload_label"])
        if match is None:
            continue
        seed = int(match.group(1 if size else 2))
        alpha = 1.0 if size else float(match.group(1).replace("p", "."))
        recipe = json.loads((root / f"{spec['workload_label']}_recipe.json").read_text())
        validate_protocol(record, recipe, family="size" if size else "skew", seed=seed, alpha=alpha)
        records.append(record)
        fraction = next((f for f in FRACTIONS if capacity_for(record["unique_objects"], f) == record["cache_size"]), None) if size else None
        if size and fraction is None:
            raise ValueError("unexpected capacity in retention sweep")
        snapshots = [r for r in observations if r["kind"] in ("sample", "final")]
        if record["n_req"] != 10_000_000 or len(snapshots) != 100:
            raise ValueError("unexpected full-trace retention sample count")
        rows.append({"seed": seed, "alpha": alpha, "capacity_fraction": fraction,
                     "capacity_objects": record["cache_size"], "unique_objects": record["unique_objects"],
                     "policy": spec["policy"], "run_id": record["run_id"],
                     "trace_sha256": spec["trace_sha256"], "binary_sha256": spec["binary_sha256"],
                     "hotset_sha256": spec["observer"]["hotset_sha256"],
                     "requests": record["n_req"], "misses": record["n_miss"],
                     "sample_count": len(snapshots),
                     "mean_popular_ratio": sum(r["popular_ratio"] for r in snapshots) / len(snapshots),
                     "final_popular_ratio": snapshots[-1]["popular_ratio"],
                     "elapsed_seconds": record["elapsed_seconds"], "peak_rss_kib": record["peak_rss_kib"]})
    axis = FRACTIONS if size else ALPHAS
    expected = {(s, p, x) for s in SEEDS for p in POLICIES for x in axis}
    actual = {(r["seed"], r["policy"], r["capacity_fraction"] if size else r["alpha"]) for r in rows}
    if actual != expected or len(rows) != len(expected):
        raise ValueError("retention sweep incomplete or duplicated")
    require_comparable(records)
    rows.sort(key=lambda r: (r["seed"], r["capacity_fraction"] if size else r["alpha"], POLICIES.index(r["policy"])))
    name = "zipf8b_scaled" if size else "zipf9b_scaled"
    table = root / f"{name}.csv"
    write_table(table, rows)
    fig, ax = plt.subplots(figsize=(8, 5), layout="constrained")
    for policy in POLICIES:
        values = [[r["mean_popular_ratio"] for r in rows if r["policy"] == policy and
                   (r["capacity_fraction"] if size else r["alpha"]) == x] for x in axis]
        means = [sum(v) / len(v) for v in values]
        color, marker, line = STYLE[policy]
        display_x = [x * 100 if size else x for x in axis]
        ax.plot(display_x, means, color=color, marker=marker, linestyle=line,
                linewidth=1.8, markersize=5, label=policy.upper())
        ax.errorbar(display_x, means, yerr=[[m - min(v) for m, v in zip(means, values)],
                                          [max(v) - m for m, v in zip(means, values)]],
                    fmt="none", ecolor=color, capsize=2, alpha=0.5)
    ax.set(ylim=(0, 1), xlabel="Cache size (% of observed unique objects)" if size else "Zipf skew α",
           ylabel="Mean popular-object ratio |H ∩ residents| / C",
           title=f"Scaled Figure {'8b' if size else '9b'} study: empirical popularity, 3 seeds")
    if not size:
        ax.set_xticks(ALPHAS)
    ax.grid(alpha=0.2)
    ax.legend(title="Policy")
    fig.supxlabel("100,000-ID support, 10M requests; cold start; mean of 100 snapshots. Whiskers: seed ranges.\n"
                  f"Observer build {records[0]['spec']['binary_sha256'][:12]}; per-run configuration IDs and hashes in source CSV.", fontsize=8)
    return [table, *export(fig, root, f"{name}_popular_ratio")]


def hand_plot(root: Path):
    selected = {}
    records = []
    table_rows = []
    for record, rows in load_observed(root):
        spec = record["spec"]
        match = SKEW_LABEL.fullmatch(spec["workload_label"])
        if match is None or int(match.group(2)) != 42 or spec["policy"] != "sieve":
            continue
        alpha = float(match.group(1).replace("p", "."))
        if alpha not in (0.8, 1.0, 1.2):
            continue
        recipe = json.loads((root / f"{spec['workload_label']}_recipe.json").read_text())
        validate_protocol(record, recipe, family="hand", seed=42, alpha=alpha)
        records.append(record)
        if alpha in selected or spec["observer"].get("hand_interval") != 1_000 or len(rows) != 10_000:
            raise ValueError("hand study duplicated or sampling incomplete")
        selected[alpha] = rows
        table_rows.extend({"alpha": alpha, "seed": 42, "run_id": record["run_id"],
                           "trace_sha256": spec["trace_sha256"], "binary_sha256": spec["binary_sha256"],
                           "n_req": r["n_req"], "occupancy": r["occupancy"],
                           "hand_rank_from_tail": r["hand_rank_from_tail"],
                           "hand_pointer_null": r["hand_pointer_null"],
                           "hand_normalized": r["hand_normalized"]} for r in rows)
    if set(selected) != {0.8, 1.0, 1.2}:
        raise ValueError("hand study incomplete")
    require_comparable(records)
    table = root / "zipf9c_scaled_hand.csv"
    write_table(table, sorted(table_rows, key=lambda r: (r["alpha"], r["n_req"])))
    fig, axes = plt.subplots(3, 2, figsize=(11, 7), layout="constrained")
    for index, alpha in enumerate((0.8, 1.0, 1.2)):
        for ax, upper in zip(axes[index], (500_000, 10_000_000)):
            rows = [r for r in selected[alpha] if r["n_req"] <= upper]
            ax.plot([r["n_req"] for r in rows], [r["hand_normalized"] for r in rows],
                    linewidth=0.7, color="#2ca02c")
            ax.set(ylim=(0, 1), xlim=(0, upper), title=f"α={alpha:g}; {'first 500k' if upper == 500_000 else 'full 10M'} requests",
                   ylabel="Hand: tail 0 → head 1")
            ax.grid(alpha=0.2)
    for ax in axes[-1]:
        ax.set_xlabel("Request index")
    fig.suptitle("Scaled Figure 9c study: fixed 10,000-object SIEVE cache, seed 42")
    fig.supxlabel("Every 1,000 requests; no smoothing. Null pointer means effective tail. Sampling can miss complete sweeps.\n"
                  f"Observer build {records[0]['spec']['binary_sha256'][:12]}; per-run configuration IDs and hashes in source CSV.", fontsize=8)
    return [table, *export(fig, root, "zipf9c_scaled_hand")]


def phase_plot(root: Path):
    runs = {}
    records = []
    tidy = []
    recovery = []
    for record, observations in load_observed(root):
        spec = record["spec"]
        match = PHASE_LABEL.fullmatch(spec["workload_label"])
        if match is None:
            continue
        key = (int(match.group(1)), spec["policy"])
        recipe = json.loads((root / f"{spec['workload_label']}_recipe.json").read_text())
        validate_protocol(record, recipe, family="phase", seed=key[0])
        records.append(record)
        if key in runs or record["n_req"] != 20_000_000 or len(observations) != 201:
            raise ValueError("phase study duplicated or incomplete")
        boundary = spec["observer"]["switch_after"]
        if boundary != 10_000_000 or any(r["hot_count"] != 0 for r in observations if r["kind"] == "switch"):
            raise ValueError("disjoint phase boundary snapshot is inconsistent")
        runs[key] = observations
        tidy.extend({"seed": key[0], "policy": key[1], "run_id": record["run_id"],
                     "trace_sha256": spec["trace_sha256"], "binary_sha256": spec["binary_sha256"],
                     **row} for row in observations)
        miss_reference, miss_bound, miss_time = recovery_requests(
            observations, boundary=boundary, field="interval_miss_ratio", margin=0.01)
        hot_reference, hot_bound, hot_time = recovery_requests(
            observations, boundary=boundary, field="popular_ratio", margin=0.05, lower=False)
        recovery.append({"seed": key[0], "policy": key[1], "run_id": record["run_id"],
                         "prechange_miss_ratio_last_10_intervals": miss_reference,
                         "miss_recovery_bound": miss_bound, "miss_recovery_requests": miss_time,
                         "prechange_popular_ratio_last_10_intervals": hot_reference,
                         "retention_recovery_bound": hot_bound, "retention_recovery_requests": hot_time})
    if set(runs) != {(s, p) for s in SEEDS for p in POLICIES}:
        raise ValueError("three-seed phase study incomplete")
    require_comparable(records)
    table, recovery_table = root / "phase_change_scaled.csv", root / "phase_change_recovery.csv"
    write_table(table, sorted(tidy, key=lambda r: (r["seed"], POLICIES.index(r["policy"]), r["n_req"])))
    write_table(recovery_table, sorted(recovery, key=lambda r: (r["seed"], POLICIES.index(r["policy"]))))
    fig, axes = plt.subplots(1, 2, figsize=(12, 5), layout="constrained")
    for ax, field, title in zip(axes, ("interval_miss_ratio", "popular_ratio"),
                                ("Miss ratio per 100,000 requests", "Popular-object ratio over time")):
        for policy in POLICIES:
            grouped = defaultdict(list)
            for seed in SEEDS:
                for row in runs[(seed, policy)]:
                    if row[field] is not None:
                        grouped[(row["n_req"], row["kind"])].append(row[field])
            keys = sorted(grouped, key=lambda k: (k[0], k[1] == "switch"))
            x = [k[0] / 20_000_000 for k in keys]
            values = [grouped[k] for k in keys]
            means = [sum(v) / len(v) for v in values]
            color, marker, line = STYLE[policy]
            ax.plot(x, means, label=policy.upper(), color=color, linestyle=line, linewidth=1.7)
            ax.fill_between(x, [min(v) for v in values], [max(v) for v in values], color=color, alpha=0.13)
        ax.axvline(0.5, color="#777777", linestyle=":", linewidth=1)
        ax.set(ylim=(0, 1), xlim=(0, 1), title=title, xlabel="Fraction of full request stream")
        ax.grid(alpha=0.2)
    axes[0].set_ylabel("Object miss ratio")
    axes[1].set_ylabel("|H of current phase ∩ residents| / C")
    axes[0].legend(title="Policy")
    fig.suptitle("Scaled Figure 10 study: two disjoint Zipf α=1 populations, 3 seeds")
    fig.supxlabel("100k IDs and 10M requests per phase; fixed C=10k; continuing cache. Lines: seed means; bands: ranges. No smoothing.\n"
                  f"Observer build {records[0]['spec']['binary_sha256'][:12]}; per-run configuration IDs and hashes in source CSV.", fontsize=8)
    return [table, recovery_table, *export(fig, root, "phase_change_scaled")]
