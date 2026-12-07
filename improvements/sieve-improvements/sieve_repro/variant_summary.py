"""Tables, decision rule and figures for the SIEVE variant study, from saved counters only."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .core import reduction
from .plot_export import save_figure_exports
from .variant_analysis import decision, relative_reduction, summarize
from .variant_targets import CHEAP, FRACTION_LABELS, load_saved_records, pick_baseline
from .variants import CONFIGS, FAMILIES, config_name

LABEL_FRACTION = {v: k for k, v in FRACTION_LABELS.items()}
FAMILY_OF = {name: family for family, members in FAMILIES.items() for name, _ in members}
# Okabe-Ito colour-blind-safe palette; family also differs by marker.
FAMILY_STYLE = {"ctr": ("#0072B2", "o"), "ghost": ("#D55E00", "s"),
                "age": ("#009E73", "^"), "bloom": ("#CC79A7", "D"), "door": ("#E69F00", "v")}
# Analytical extra state per object relative to SIEVE's single visited bit (protocol section 2).
EXTRA_STATE = {"ctr3": "2 bits instead of 1", "ctr7": "3 bits instead of 1",
               "ghost0.5": "8-byte ID + index per ghost entry, 0.5 x capacity entries",
               "ghost1.0": "8-byte ID + index per ghost entry, 1.0 x capacity entries",
               "age1": "one 32-bit epoch stamp per object", "age2": "one 32-bit epoch stamp per object",
               "age4": "one 32-bit epoch stamp per object", "age8": "one 32-bit epoch stamp per object",
               "bloom": "exact set of every ID ever seen (whole footprint)",
               "door1": "8-byte ID + index per doorkeeper entry, 1 x capacity entries",
               "door2": "8-byte ID + index per doorkeeper entry, 2 x capacity entries",
               "door4": "8-byte ID + index per doorkeeper entry, 4 x capacity entries"}


def group_of(label: str) -> str:
    for prefix, group in (("dev_zipf", "dev_zipf"), ("dev_phase", "dev_phase"),
                          ("holdout_zipf", "holdout_zipf"), ("holdout_phase", "holdout_phase")):
        if label.startswith(prefix):
            return group
    return "real"


def build_rows(variant_records: list[dict], saved_records: list[dict]) -> list[dict]:
    """One row per SIEVE-family variant run, joined to its baseline SIEVE and FIFO counters."""
    synthetic = {}
    for r in variant_records:
        synthetic[(r["spec"]["workload_label"], r["spec"]["capacity_label"], config_name(r["spec"]))] = r
    rows = []
    for r in variant_records:
        spec = r["spec"]
        name = config_name(spec)
        if name == "fifo":
            continue
        label, cap = spec["workload_label"], spec["capacity_label"]
        group = group_of(label)
        if group == "real":
            fraction = LABEL_FRACTION[cap]
            base = pick_baseline(saved_records, label, fraction, "sieve")
            fifo = pick_baseline(saved_records, label, fraction, "fifo")
            if base["spec"]["trace_sha256"] != spec["trace_sha256"] or base["cache_size"] != r["cache_size"]:
                raise ValueError(f"{label} {cap}: variant run not bound to the saved baseline")
            base_miss, fifo_miss = base["n_miss"], fifo["n_miss"]
            base_elapsed = None
        else:
            base = synthetic[(label, cap, "base")]
            fifo = synthetic[(label, cap, "fifo")]
            base_miss, fifo_miss = base["n_miss"], fifo["n_miss"]
            base_elapsed = base["elapsed_seconds"]
        if group == "real":
            twin = synthetic.get((label, cap, "base"))
            base_elapsed = twin["elapsed_seconds"] if twin else None
        rows.append({
            "group": group, "workload": label, "capacity": cap, "config": name,
            "family": FAMILY_OF.get(name, "base"), "n_req": r["n_req"], "n_miss": r["n_miss"],
            "miss_ratio": r["n_miss"] / r["n_req"], "base_miss": base_miss, "fifo_miss": fifo_miss,
            "rel_vs_sieve": relative_reduction(base_miss, r["n_miss"]) if base_miss else 0.0,
            "fifo_reduction": reduction(fifo_miss, r["n_req"], r["n_miss"]),
            "sieve_fifo_reduction": reduction(fifo_miss, r["n_req"], base_miss),
            "elapsed_seconds": r["elapsed_seconds"], "base_elapsed_seconds": base_elapsed,
            "peak_rss_kib": r["peak_rss_kib"], "run_id": r["run_id"],
            "baseline_run_id": spec.get("baseline_run_id", "")})
    rows.sort(key=lambda x: (x["group"], x["workload"], x["capacity"], x["config"]))
    return rows


def base_equality(variant_records: list[dict], saved_records: list[dict]) -> list[dict]:
    """The variant build with no parameters must equal the saved counter-build baseline."""
    out = []
    for r in variant_records:
        spec = r["spec"]
        if config_name(spec) != "base" or group_of(spec["workload_label"]) != "real":
            continue
        base = pick_baseline(saved_records, spec["workload_label"], LABEL_FRACTION[spec["capacity_label"]], "sieve")
        out.append({"workload": spec["workload_label"], "capacity": spec["capacity_label"],
                    "variant_build_misses": r["n_miss"], "saved_baseline_misses": base["n_miss"],
                    "equal": r["n_miss"] == base["n_miss"]})
    return sorted(out, key=lambda x: (x["workload"], x["capacity"]))


def real_summaries(rows: list[dict], configs, *, cheap_only: bool) -> dict:
    out = {}
    for config in configs:
        for cap in FRACTION_LABELS.values():
            sel = [r for r in rows if r["group"] == "real" and r["config"] == config and r["capacity"] == cap
                   and (not cheap_only or r["workload"] in CHEAP) and r["base_miss"] > 0]
            if sel:
                out[(config, cap)] = summarize({r["workload"]: r["rel_vs_sieve"] for r in sel},
                                               {r["workload"]: (r["base_miss"], r["n_miss"]) for r in sel})
    return out


def holdout_seed_means(rows: list[dict], config: str) -> list[float]:
    by_seed: dict[int, list[float]] = {}
    for r in rows:
        if r["group"] in ("holdout_zipf", "holdout_phase") and r["config"] == config:
            seed = int(r["workload"].rsplit("seed", 1)[1])
            by_seed.setdefault(seed, []).append(r["rel_vs_sieve"])
    return [sum(v) / len(v) for _, v in sorted(by_seed.items())]


def context_rows(rows: list[dict], saved_records: list[dict], configs) -> list[dict]:
    """Descriptive only: miss counts of SIEVE, the variant, and the saved LRU/ARC baselines."""
    out = []
    for r in rows:
        if r["group"] != "real" or r["config"] not in configs:
            continue
        entry = {"workload": r["workload"], "capacity": r["capacity"], "config": r["config"],
                 "sieve_miss": r["base_miss"], "variant_miss": r["n_miss"], "n_req": r["n_req"]}
        for policy in ("lru", "arc"):
            try:
                entry[f"{policy}_miss"] = pick_baseline(saved_records, r["workload"],
                                                        LABEL_FRACTION[r["capacity"]], policy)["n_miss"]
            except LookupError:
                entry[f"{policy}_miss"] = ""
        entry["variant_beats_sieve"] = r["n_miss"] < r["base_miss"]
        for policy in ("lru", "arc"):
            m = entry[f"{policy}_miss"]
            entry[f"sieve_beats_{policy}"] = "" if m == "" else r["base_miss"] < m
            entry[f"variant_beats_{policy}"] = "" if m == "" else r["n_miss"] < m
        out.append(entry)
    return sorted(out, key=lambda x: (x["capacity"], x["config"], x["workload"]))


CONFIRMATION_CONFIGS = ("ghost0.5", "ghost1.0")


def confirmation(rows: list[dict]) -> dict:
    """Amendment 3: real-trace conditions only, on traces outside the cheap subset."""
    result = {}
    for config in CONFIRMATION_CONFIGS:
        per_cap = {}
        for cap in FRACTION_LABELS.values():
            sel = [r for r in rows if r["group"] == "real" and r["config"] == config
                   and r["capacity"] == cap and r["workload"] not in CHEAP and r["base_miss"] > 0]
            if sel:
                per_cap[cap] = summarize({r["workload"]: r["rel_vs_sieve"] for r in sel},
                                         {r["workload"]: (r["base_miss"], r["n_miss"]) for r in sel})
        checks = {}
        for cap, s_ in per_cap.items():
            checks[f"{cap}: mean_rel > 0"] = s_["mean_rel"] > 0
            checks[f"{cap}: median_rel >= 0"] = s_["median_rel"] >= 0
            checks[f"{cap}: losses <= n/4"] = s_["losses"] * 4 <= s_["n"]
        result[config] = {"summaries": per_cap, "checks": checks,
                          "confirmed": bool(checks) and len(per_cap) == 2 and all(checks.values()),
                          "traces": {cap: sorted(r["workload"] for r in rows if r["group"] == "real"
                                                 and r["config"] == config and r["capacity"] == cap
                                                 and r["workload"] not in CHEAP) for cap in per_cap}}
    return result


def omitted_pairs(rows: list[dict], saved_records: list[dict], configs, labels) -> list[dict]:
    """Every (trace, capacity, config) with a saved baseline but no completed variant run."""
    done = {(r["workload"], r["capacity"], r["config"]) for r in rows if r["group"] == "real"}
    out = []
    for label in labels:
        for fraction, cap in FRACTION_LABELS.items():
            try:
                pick_baseline(saved_records, label, fraction, "sieve")
            except LookupError:
                continue
            for config in configs:
                if (label, cap, config) not in done:
                    out.append({"workload": label, "capacity": cap, "config": config})
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        return
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def summary_rows(summaries: dict, extra: dict) -> list[dict]:
    return [{"config": c, "capacity": cap, **extra, **{k: round(v, 6) if isinstance(v, float) else v
                                                     for k, v in s.items()}}
            for (c, cap), s in sorted(summaries.items())]


def cost_rows(rows: list[dict]) -> list[dict]:
    out = []
    for name in CONFIGS:
        ratios = [r["elapsed_seconds"] / r["base_elapsed_seconds"] for r in rows
                  if r["config"] == name and r["group"] == "real" and r["base_elapsed_seconds"]]
        out.append({"config": name, "extra_state": EXTRA_STATE[name], "n_timed_pairs": len(ratios),
                    "median_wall_time_ratio_vs_base_build": round(sorted(ratios)[len(ratios) // 2], 3) if ratios else ""})
    return out


def plot_dev_scores(selection: dict, root: Path) -> list[Path]:
    scores, primary = selection["scores"], set(v for v in selection["primary"].values() if v)
    names = sorted(scores, key=lambda n: scores[n])
    fig, ax = plt.subplots(figsize=(7, 4))
    for i, name in enumerate(names):
        color, _ = FAMILY_STYLE[FAMILY_OF[name]]
        ax.barh(i, scores[name] * 100, color=color, edgecolor="black" if name in primary else "none",
                linewidth=1.8)
    ax.set_yticks(range(len(names)), [n + (" (primary)" if n in primary else "") for n in names])
    ax.axvline(0, color="black", linewidth=0.8)
    ax.set_xlabel("mean miss reduction vs SIEVE on development data (%)")
    ax.set_title(f"Development scores ({selection['dev_cells']} synthetic cells, seeds 42-44)")
    fig.tight_layout()
    paths = save_figure_exports(fig, root, "variants_dev_scores")
    plt.close(fig)
    return paths


def plot_real(rows: list[dict], primary: list[str], root: Path) -> list[Path]:
    paths = []
    for cap in FRACTION_LABELS.values():
        traces = sorted({r["workload"] for r in rows if r["group"] == "real" and r["capacity"] == cap
                         and r["config"] in primary})
        if not traces:
            continue
        fig, ax = plt.subplots(figsize=(7, 0.32 * len(traces) + 1.8))
        for j, name in enumerate(primary):
            color, marker = FAMILY_STYLE[FAMILY_OF[name]]
            xs = {r["workload"]: r["rel_vs_sieve"] * 100 for r in rows
                  if r["group"] == "real" and r["capacity"] == cap and r["config"] == name}
            ax.scatter([xs[t] for t in traces if t in xs], [i for i, t in enumerate(traces) if t in xs],
                       color=color, marker=marker, s=34, label=name, zorder=3)
        ax.axvline(0, color="black", linewidth=0.8)
        ax.set_yticks(range(len(traces)), traces, fontsize=8)
        ax.set_xlabel("miss reduction vs SIEVE (%); right of zero is better")
        ax.set_title(f"Held-out real traces, {cap} capacity (primary configurations)")
        ax.grid(axis="x", alpha=0.3)
        ax.legend(loc="best", fontsize=8)
        fig.tight_layout()
        paths += save_figure_exports(fig, root, f"variants_real_primary_{cap.replace('%', 'pct')}")
        plt.close(fig)
    return paths


def plot_grid(rows: list[dict], root: Path) -> list[Path]:
    paths = []
    configs = list(CONFIGS)
    for cap in FRACTION_LABELS.values():
        traces = [t for t in CHEAP if any(r["workload"] == t and r["capacity"] == cap and r["group"] == "real"
                                          for r in rows)]
        if not traces:
            continue
        grid = [[None] * len(traces) for _ in configs]
        for r in rows:
            if r["group"] == "real" and r["capacity"] == cap and r["config"] in CONFIGS and r["workload"] in traces:
                grid[configs.index(r["config"])][traces.index(r["workload"])] = r["rel_vs_sieve"] * 100
        fig, ax = plt.subplots(figsize=(0.75 * len(traces) + 2.8, 4.2))
        limit = max(abs(v) for line in grid for v in line if v is not None) or 1
        im = ax.imshow([[float("nan") if v is None else v for v in line] for line in grid],
                       cmap="RdBu", vmin=-limit, vmax=limit, aspect="auto")
        for i, line in enumerate(grid):
            for j, v in enumerate(line):
                ax.text(j, i, "n/a" if v is None else f"{v:+.1f}", ha="center", va="center", fontsize=7)
        ax.set_xticks(range(len(traces)), traces, rotation=45, ha="right", fontsize=8)
        ax.set_yticks(range(len(configs)), configs, fontsize=8)
        ax.set_title(f"Grid sensitivity on cheap traces, {cap} capacity (% miss reduction vs SIEVE)")
        fig.colorbar(im, ax=ax, label="% (blue = fewer misses)")
        fig.tight_layout()
        paths += save_figure_exports(fig, root, f"variants_grid_cheap_{cap.replace('%', 'pct')}")
        plt.close(fig)
    return paths


def plot_ghost(rows: list[dict], root: Path) -> list[Path]:
    """Ghost-informed insertion on every real trace: hollow = exploratory (cheap subset), filled = confirmation."""
    paths = []
    for cap in FRACTION_LABELS.values():
        by = {}
        for r in rows:
            if r["group"] == "real" and r["capacity"] == cap and r["config"] in CONFIRMATION_CONFIGS:
                by.setdefault(r["workload"], {})[r["config"]] = r["rel_vs_sieve"] * 100
        if not by:
            continue
        traces = sorted(by, key=lambda t: by[t].get("ghost0.5", by[t].get("ghost1.0", 0)))
        fig, ax = plt.subplots(figsize=(7, 0.3 * len(traces) + 1.8))
        for config, color, marker in (("ghost0.5", "#D55E00", "s"), ("ghost1.0", "#0072B2", "o")):
            for i, t in enumerate(traces):
                if config in by[t]:
                    confirm = t not in CHEAP
                    ax.scatter(by[t][config], i, marker=marker, s=40, zorder=3, edgecolor=color,
                               facecolor=color if confirm else "none", linewidth=1.4)
        ax.scatter([], [], marker="s", color="#D55E00", label="ghost0.5")
        ax.scatter([], [], marker="o", color="#0072B2", label="ghost1.0")
        ax.scatter([], [], marker="o", facecolor="none", edgecolor="grey", label="hollow: exploratory (cheap subset)")
        ax.scatter([], [], marker="o", color="grey", label="filled: confirmation set")
        ax.axvline(0, color="black", linewidth=0.8)
        ax.set_yticks(range(len(traces)), traces, fontsize=8)
        ax.set_xlabel("miss reduction vs SIEVE (%); right of zero is better")
        ax.set_title(f"Ghost-informed insertion, {cap} capacity")
        ax.grid(axis="x", alpha=0.3)
        ax.legend(fontsize=7, loc="lower right")
        fig.tight_layout()
        paths += save_figure_exports(fig, root, f"variants_ghost_{cap.replace('%', 'pct')}")
        plt.close(fig)
    return paths


def plot_holdout(rows: list[dict], root: Path) -> list[Path]:
    seeds = sorted({int(r["workload"].rsplit("seed", 1)[1]) for r in rows
                    if r["group"] in ("holdout_zipf", "holdout_phase")})
    if not seeds:
        return []
    fig, ax = plt.subplots(figsize=(7, 4))
    for i, name in enumerate(CONFIGS):
        color, marker = FAMILY_STYLE[FAMILY_OF[name]]
        means = holdout_seed_means(rows, name)
        ax.scatter([i] * len(means), [m * 100 for m in means], color=color, marker=marker, s=40, zorder=3)
    ax.axhline(0, color="black", linewidth=0.8)
    ax.set_xticks(range(len(CONFIGS)), list(CONFIGS), rotation=45, ha="right")
    ax.set_ylabel("mean miss reduction vs SIEVE (%), one point per seed")
    ax.set_title("Held-out synthetic seeds 45-47 (Zipf and phase change)")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    paths = save_figure_exports(fig, root, "variants_holdout_synthetic")
    plt.close(fig)
    return paths


def summarize_all(variants_dir: Path, saved_runs_dir: Path, selection_path: Path,
                  binary_sha256: str | None = None) -> dict:
    variants_dir = Path(variants_dir)
    variant_records = load_saved_records(variants_dir / "runs")
    if binary_sha256 is not None:  # round-1 development runs used a different binary
        variant_records = [r for r in variant_records if r["spec"]["binary_sha256"] == binary_sha256]
    saved = load_saved_records(saved_runs_dir)
    rows = build_rows(variant_records, saved)
    selection = json.loads(Path(selection_path).read_text())
    primary = [n for n in selection["primary"].values() if n]
    equality = base_equality(variant_records, saved)
    if not all(e["equal"] for e in equality):
        raise ValueError("variant build with no parameters differs from the saved baseline")
    write_csv(variants_dir / "variants_runs.csv", rows)
    write_csv(variants_dir / "variants_base_equality.csv", equality)
    all_real = real_summaries(rows, list(CONFIGS), cheap_only=False)
    cheap = real_summaries(rows, list(CONFIGS), cheap_only=True)
    write_csv(variants_dir / "variants_real_summary_all_available.csv",
              summary_rows(all_real, {"scope": "all available traces"}))
    write_csv(variants_dir / "variants_real_summary_cheap.csv",
              summary_rows(cheap, {"scope": "cheap subset"}))
    write_csv(variants_dir / "variants_cost.csv", cost_rows(rows))
    write_csv(variants_dir / "variants_context_lru_arc.csv", context_rows(rows, saved, primary))
    seed_means = {name: holdout_seed_means(rows, name) for name in CONFIGS}
    write_csv(variants_dir / "variants_holdout_seed_means.csv",
              [{"config": n, **{f"seed_{45 + i}": round(m, 6) for i, m in enumerate(v)}}
               for n, v in seed_means.items() if v])
    decisions = {}
    for name in primary:
        real = {cap: all_real[(name, cap)] for cap in FRACTION_LABELS.values() if (name, cap) in all_real}
        if real and len(seed_means[name]) == 3:
            decisions[name] = decision(real, seed_means[name])
    conf = confirmation(rows)
    (variants_dir / "variants_confirmation_ghost.json").write_text(json.dumps(conf, indent=2, sort_keys=True) + "\n")
    from .variant_targets import TRACE_FILES
    write_csv(variants_dir / "variants_omitted.csv",
              omitted_pairs(rows, saved, primary + list(CONFIRMATION_CONFIGS), list(TRACE_FILES)))
    figures = {"dev": plot_dev_scores(selection, variants_dir / "figures"),
               "real": plot_real(rows, primary, variants_dir / "figures"),
               "grid": plot_grid(rows, variants_dir / "figures"),
               "holdout": plot_holdout(rows, variants_dir / "figures"),
               "ghost": plot_ghost(rows, variants_dir / "figures")}
    result = {"primary": primary, "decisions": decisions, "confirmation_ghost": {k: {"confirmed": v["confirmed"], "checks": v["checks"]} for k, v in conf.items()}, "base_equality_checks": len(equality),
              "runs": len(variant_records), "figures": {k: [str(p) for p in v] for k, v in figures.items()}}
    (variants_dir / "summary.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return result
