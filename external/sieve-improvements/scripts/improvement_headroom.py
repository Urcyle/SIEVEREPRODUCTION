#!/usr/bin/env python3
"""Headroom before any SIEVE variant: how far SIEVE sits from the best online policy we ran, and (on a declared
prefix) from the offline optimum. Protocol: docs/improvement_protocol.md, section 2.

  python3 -B scripts/improvement_headroom.py table      # every trace/size cell from saved counters only
  python3 -B scripts/improvement_headroom.py belady     # prefix-bounded offline optimum on the cheap Meta CDN traces
  python3 -B scripts/improvement_headroom.py plot       # local_results/improvement/headroom.{png,svg,pdf}

Nothing here runs a policy on a full trace except `belady`, which is a declared request prefix and deletes its
derived input. Every number is read from a saved file or written by this script under local_results/improvement/.
"""

from __future__ import annotations

import csv
import hashlib
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.core import parse_counters

OUT = ROOT / "local_results/improvement"
LR = ROOT / "local_results"
LABELS = {"fifo": "FIFO", "lru": "LRU", "clock": "CLOCK", "sieve": "SIEVE", "arc": "ARC", "lfu": "LFU",
          "twoq": "TwoQ", "lirs": "LIRS", "tinylfu_snapshot": "TinyLFU", "blru": "B-LRU", "hyperbolic": "Hyperbolic",
          "lhd": "LHD", "cacheus": "CACHEUS", "s3fifo": "S3-FIFO"}
# The paper's eleven candidates plus FIFO. An online comparison needs every one of them present.
PAPER_ELEVEN = ("SIEVE", "ARC", "TinyLFU", "TwoQ", "LIRS", "LHD", "CACHEUS", "Hyperbolic", "CLOCK", "LRU", "B-LRU")
# A cell is degenerate when the online policies cannot be told apart: the spread between the best and the worst
# of them is under this fraction of the miss ratio. Twitter cluster 10 at 10% is such a cell — its cache holds more
# than the working set, every policy misses on the first touch of each object, and the 2e-7 "gap" is rounding.
DEGENERATE_SPREAD = 0.001
BELADY_BINARY = ROOT / "build/oracle-prefix/bin/cachesim"
BELADY_PREFIX_REQUESTS = 20_000_000
BELADY_TRACES = ("meta_reag", "meta_rprn", "meta_rnha")
BELADY_FRACTIONS = (0.001, 0.1)
DISK_FLOOR_BYTES = 12 * 1024**3

# (path, trace column, capacity column, policy column, miss-ratio column, filter)
SOURCES = (
    ("online_baselines_public_extension/public_twelve_subset.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("metakv_split_extension/metakv_split_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("wiki_2016u_extension/wiki_2016u_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("wiki_2019u_extension/wiki_2019u_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("tencent_full/tencent_full.csv", "trace", "fraction", "policy", "miss_ratio", ("family", "sample")),
    ("online_baselines_cluster3_extension/cluster3_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster3_10pct_extension/cluster3_10pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster13_extension/cluster13_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster13_10pct_extension/cluster13_10pct_twelve_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster26_extension/cluster26_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster45_extension/cluster45_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster49_extension/cluster49_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster49_10pct_extension/cluster49_10pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("online_baselines_cluster53_extension/cluster53_0p1pct_thirteen_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("twitter_cluster31_seeded_extension/cluster31_0p1pct_available_policy.csv", "workload", "capacity_fraction", "policy", "miss_ratio", None),
    ("figure12_public_selected_seven/figure12_public_selected_seven.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    # Sampled Twitter files (the sealed test set and the validation set). Same 12-policy schema as the split files.
    ("twitter_sample10_extension/sample10_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("twitter_sampled_extension/sample100_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("twitter_gated_extension/gated_extension.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
    ("twitter_full_remaining/twitter_full_remaining.csv", "trace", "capacity_fraction", "policy", "miss_ratio", None),
)


def rows(path: Path) -> list[dict]:
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def collect() -> dict:
    """{(trace, capacity): {policy label: miss ratio}} plus the source file each cell came from."""
    cells: dict[tuple[str, float], dict[str, float]] = defaultdict(dict)
    origin: dict[tuple[str, float], str] = {}
    # Later sources win for a duplicate cell, so the widest policy grid ends up in the table. The 13-policy
    # extension files and the remaining-cluster runs are therefore listed after the narrower ones.
    for rel, trace_col, cap_col, policy_col, metric_col, filt in SOURCES:
        path = LR / rel
        if not path.exists():
            continue
        for r in rows(path):
            if filt and r.get(filt[0]) != filt[1]:
                continue
            policy, metric = r.get(policy_col, ""), r.get(metric_col, "")
            if policy not in LABELS or not metric:
                continue
            try:
                cap = float(r[cap_col])
                value = float(metric)
            except (KeyError, ValueError):
                continue
            key = (r[trace_col], cap)
            cells[key][LABELS[policy]] = value
            origin.setdefault(key, rel)
    return {"cells": cells, "origin": origin}


def reduction(fifo: float, other: float) -> float:
    return (fifo - other) / max(fifo, other) if max(fifo, other) else 0.0


def family_of(trace: str) -> str:
    if trace.startswith("meta_"):
        return "Meta CDN"
    if trace.startswith("metakv_"):
        return "Meta KV"
    if trace.startswith("wiki_"):
        return "Wiki"
    if trace.startswith("twitter_"):
        return "Twitter"
    if trace.startswith("tencent_"):
        return "Tencent"
    return "other"


def table() -> None:
    data = collect()
    cells, origin = data["cells"], data["origin"]
    belady = belady_measured()
    out = []
    for (trace, cap), values in sorted(cells.items()):
        if "SIEVE" not in values:
            continue
        others = {p: v for p, v in values.items() if p not in ("SIEVE", "FIFO")}
        if not others:
            continue
        best_policy = min(others, key=lambda p: (others[p], p))
        best = others[best_policy]
        sieve = values["SIEVE"]
        rank = 1 + sum(1 for p, v in values.items() if p != "SIEVE" and v < sieve)
        spread = (max(values.values()) - min(values.values())) / max(values.values(), default=1.0)
        degenerate = spread <= DEGENERATE_SPREAD
        off = belady.get((trace, cap))
        row = {
            "trace": trace, "family": family_of(trace), "capacity": cap,
            "fifo": f"{values['FIFO']:.6f}" if "FIFO" in values else "",
            "lru": f"{values['LRU']:.6f}" if "LRU" in values else "",
            "sieve": f"{sieve:.6f}",
            "best_online": f"{best:.6f}", "best_online_policy": best_policy,
            "sieve_minus_best": f"{sieve - best:+.6f}",
            "sieve_relative_to_best": f"{(sieve - best) / best * 100:+.2f}" if best else "",
            "online_policies": len(values),
            "paper_eleven_complete": int(set(PAPER_ELEVEN) <= set(values)),
            "sieve_rank_of": rank,
            "sieve_beats_fifo_reduction": f"{reduction(values['FIFO'], sieve):.6f}" if "FIFO" in values else "",
            "belady_prefix": off["offline_belady"] if off else "",
            "sieve_prefix_vs_offline_pct": off["sieve_gap_to_offline_pct"] if off else "",
            "prefix_requests": off["prefix_requests"] if off else "",
            "degenerate_cache": int(degenerate),
            "source": origin[(trace, cap)],
        }
        out.append(row)
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "headroom.csv").open("w", newline="") as stream:
        w = csv.DictWriter(stream, tuple(out[0]))
        w.writeheader()
        w.writerows(out)

    real = [r for r in out if not r["degenerate_cache"]]
    losing = [r for r in real if float(r["sieve_minus_best"]) > 0]
    print(f"cells with SIEVE and at least one other online policy: {len(out)} ({len(real)} non-degenerate)")
    print(f"SIEVE not the best online policy: {len(losing)} of {len(real)}")
    print(f"cells with all eleven paper candidates: {sum(r['paper_eleven_complete'] for r in out)}")
    by_family = defaultdict(lambda: [0, 0])
    for r in real:
        by_family[r["family"]][0] += 1
        by_family[r["family"]][1] += float(r["sieve_minus_best"]) > 0
    for family, (n, lost) in sorted(by_family.items()):
        print(f"  {family:10s} {lost:2d} of {n:2d} cells lose")
    worst = sorted(real, key=lambda r: -float(r["sieve_minus_best"]))[:8]
    print("worst cells (SIEVE minus best other, absolute miss ratio):")
    for r in worst:
        print(f"  {r['trace']:26s} {r['capacity']:<6} SIEVE {r['sieve']} vs {r['best_online_policy']} {r['best_online']} "
              f"({r['sieve_minus_best']}, {r['sieve_relative_to_best']}%)")
    near = [r for r in real if r["sieve_prefix_vs_offline_pct"] and abs(float(r["sieve_prefix_vs_offline_pct"])) < 1.0]
    if near:
        print("no variant can help here (SIEVE within 1% of the prefix-bounded offline optimum):")
        for r in near:
            print(f"  {r['trace']} {r['capacity']} gap {r['sieve_prefix_vs_offline_pct']}%")
    print(f"wrote {OUT / 'headroom.csv'}")


def belady_measured() -> dict:
    """The offline number and the gap SIEVE shows against it, keyed by trace and capacity."""
    path = OUT / "belady_prefix.csv"
    if not path.exists():
        return {}
    return {(r["trace"], float(r["capacity"])): r for r in rows(path)}


def next_access_for_prefix(ids: "np.ndarray") -> "np.ndarray":
    """0-based request index of each record's next occurrence, or -1 when there is none in the prefix.

    Computed by stable-sorting the ids once and chaining each group's positions, so it is O(n log n) with no
    per-key Python dictionary. This is the field the pinned Belady policy needs; the public traces carry the
    -2 "unknown" sentinel instead.
    """
    import numpy as np
    n = len(ids)
    order = np.argsort(ids, kind="stable")
    ordered = ids[order]
    nxt = np.full(n, -1, dtype=np.int64)
    if n:
        same = ordered[1:] == ordered[:-1]
        # positions[order[k]] is the record index; where two neighbours in the sorted order share an id, the
        # earlier record's next access is the later record's index.
        nxt[order[:-1][same]] = order[1:][same]
    return nxt


def read_prefix(path: Path, requests: int) -> tuple["np.ndarray", "np.ndarray", "np.ndarray"]:
    """First `requests` reader-visible records of a compressed oracleGeneral trace."""
    import numpy as np
    import zstandard
    RECORD = np.dtype([("timestamp", "<u4"), ("object_id", "<u8"), ("object_size", "<u4"), ("next_access", "<i8")])
    chunks, total, pending = [], 0, b""
    with zstandard.ZstdDecompressor().stream_reader(path.open("rb")) as reader:
        while total < requests:
            chunk = reader.read(24 * (requests - total))
            if not chunk:
                break
            pending += chunk
            usable = len(pending) - (len(pending) % 24)
            block = np.frombuffer(pending[:usable], dtype=RECORD)
            pending = pending[usable:]
            chunks.append(block)
            total += len(block)
    block = np.concatenate(chunks)[:requests] if chunks else np.zeros(0, dtype=RECORD)
    return block["timestamp"], block["object_id"], block["object_size"]


def write_oracle(ids, timestamps, sizes, nexts, target: Path) -> None:
    import numpy as np
    out = np.empty(len(ids), dtype=[("timestamp", "<u4"), ("object_id", "<u8"), ("object_size", "<u4"), ("next_access", "<i8")])
    out["timestamp"], out["object_id"], out["object_size"], out["next_access"] = timestamps, ids, sizes, nexts
    out.tofile(target)


def belady() -> None:
    """Prefix-bounded offline optimum.

    The public traces carry the -2 next-access sentinel, which the pinned Belady policy rejects, so the field is
    derived for a declared request prefix and the derived file is deleted afterwards. Belady, SIEVE and FIFO are
    all re-run on that same prefix, because a prefix-bounded offline bound is only comparable to prefix-bounded
    online results; comparing it to the saved full-trace ratios would understate the gap.
    """
    import numpy as np
    free = shutil.disk_usage(ROOT).free
    if free < DISK_FLOOR_BYTES:
        raise SystemExit(f"need {DISK_FLOOR_BYTES / 1024**3:.0f} GiB free for the derived prefix, have {free / 1024**3:.1f} GiB")
    binary = ROOT / "build/oracle-prefix/bin/cachesim"
    if not binary.exists():
        raise SystemExit(f"no counter build at {binary}; run bash scripts/build_oracle_prefix.sh")
    path = OUT / "belady_prefix.csv"
    done = {(r["trace"], float(r["capacity"])) for r in rows(path)} if path.exists() else set()
    fields = ("trace", "capacity", "capacity_objects", "prefix_requests", "offline_belady", "sieve_prefix",
              "fifo_prefix", "sieve_gap_to_offline_pct", "fifo_gap_to_offline_pct", "sieve_full_trace",
              "derived_sha256")
    with path.open("a", newline="") as stream:
        w = csv.DictWriter(stream, fields)
        if stream.tell() == 0:
            w.writeheader()
        for trace in BELADY_TRACES:
            for fraction in BELADY_FRACTIONS:
                if (trace, fraction) in done:
                    continue
                source = trace_path(trace)
                if source is None:
                    print(f"skip {trace}: no local file")
                    continue
                timestamps, ids, sizes = read_prefix(source, BELADY_PREFIX_REQUESTS)
                nexts = next_access_for_prefix(ids)
                capacity = reference_capacity(trace, fraction)
                with tempfile.TemporaryDirectory(prefix="belady_") as tmp:
                    derived = Path(tmp) / "prefix.oracleGeneral.bin"
                    write_oracle(ids, timestamps, sizes, nexts, derived)
                    results = {}
                    for policy in ("belady", "sieve", "fifo"):
                        out = subprocess.run([str(binary), str(derived), "oracleGeneral", policy, str(capacity),
                                              "--ignore-obj-size", "1", "--num-thread", "1", "--warmup-sec", "-1"],
                                             cwd=tmp, capture_output=True, text=True)
                        if out.returncode != 0:
                            raise RuntimeError(f"{policy} failed on {trace} {fraction}: {out.stderr[-400:]}")
                        line = [l for l in out.stdout.splitlines() if l.startswith("SIEVE_COUNTERS")][-1]
                        rec = parse_counters("SIEVE_COUNTERS policy=X " + line.split(" ", 2)[2])
                        if rec["n_req"] != len(ids):
                            raise RuntimeError(f"{policy} processed {rec['n_req']} of {len(ids)} prefix requests")
                        results[policy] = rec["n_miss"] / rec["n_req"]
                    w.writerow({
                        "trace": trace, "capacity": fraction, "capacity_objects": capacity,
                        "prefix_requests": len(ids),
                        "offline_belady": f"{results['belady']:.6f}",
                        "sieve_prefix": f"{results['sieve']:.6f}",
                        "fifo_prefix": f"{results['fifo']:.6f}",
                        "sieve_gap_to_offline_pct": f"{(results['sieve'] - results['belady']) / results['belady'] * 100:+.2f}",
                        "fifo_gap_to_offline_pct": f"{(results['fifo'] - results['belady']) / results['belady'] * 100:+.2f}",
                        "sieve_full_trace": full_trace_sieve(trace, fraction),
                        "derived_sha256": sha256(derived),
                    })
                    stream.flush()
                    print(f"{trace} {fraction}: 20M prefix — belady {results['belady']:.4f}, SIEVE {results['sieve']:.4f} "
                          f"({(results['sieve'] - results['belady']) / results['belady'] * 100:+.1f}% above offline), "
                          f"FIFO {results['fifo']:.4f}", flush=True)
    print(f"wrote {path}")


def full_trace_sieve(trace: str, fraction: float) -> str:
    for rel in ("online_baselines_public_extension/public_twelve_subset.csv",):
        path = LR / rel
        if not path.exists():
            continue
        for r in rows(path):
            if r["trace"] == trace and float(r["capacity_fraction"]) == fraction and r["policy"] == "sieve":
                return r["miss_ratio"]
    return ""


def trace_path(trace: str) -> Path | None:
    for candidate in (ROOT / f"data/metaCDN/{trace}.oracleGeneral.zst", ROOT / f"data/{trace}.oracleGeneral.zst"):
        if candidate.exists():
            return candidate
    return None


def reference_capacity(trace: str, fraction: float) -> int:
    """The exact object capacity of the saved baseline run for this trace and size."""
    for rel in ("online_baselines_public_extension/public_twelve_subset.csv",):
        path = LR / rel
        if not path.exists():
            continue
        for r in rows(path):
            if r["trace"] == trace and float(r["capacity_fraction"]) == fraction and r["policy"] == "sieve":
                return int(r["capacity_objects"])
    raise LookupError(f"no saved SIEVE capacity for {trace} {fraction}")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def plot() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    data = rows(OUT / "headroom.csv")
    real = [r for r in data if not r["degenerate_cache"]]
    fig, axes = plt.subplots(1, 2, figsize=(11.4, 4.4))
    families = ["Meta CDN", "Meta KV", "Wiki", "Twitter", "Tencent"]
    colors = {"0.001": "#a7d3e8", "0.1": "#f5a623"}
    for ax, cap, tag in ((axes[0], "0.001", "(a) Small cache (0.1% of the footprint)"),
                         (axes[1], "0.1", "(b) Large cache (10%)")):
        for i, family in enumerate(families):
            subset = [r for r in real if r["family"] == family and float(r["capacity"]) == float(cap)]
            offsets = [0.0] if len(subset) == 1 else [-0.12 + 0.24 * k / max(len(subset) - 1, 1) for k in range(len(subset))]
            for dx, r in zip(offsets, subset):
                ax.scatter(i + dx, float(r["sieve_relative_to_best"]), s=26, color=colors[cap], edgecolors="black", linewidths=0.4, zorder=3)
        ax.axhline(0, color="black", linewidth=1)
        ax.set_xticks(range(len(families)))
        ax.set_xticklabels(families, fontsize=9)
        ax.set_title(tag, fontsize=10)
        ax.set_ylabel("SIEVE miss ratio relative to\nthe best other policy (%)", fontsize=8)
        ax.grid(axis="y", linestyle="--", alpha=0.4)
    fig.suptitle("Headroom: SIEVE above the best of the other online policies (positive = SIEVE loses)", fontsize=10)
    fig.tight_layout()
    OUT.mkdir(parents=True, exist_ok=True)
    for suffix in ("png", "svg", "pdf"):
        fig.savefig(OUT / f"headroom.{suffix}", dpi=200)
    plt.close(fig)
    print(f"wrote {OUT}/headroom.png (and .svg, .pdf)")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"table", "belady", "plot"}:
        raise SystemExit(__doc__)
    {"table": table, "belady": belady, "plot": plot}[sys.argv[1]]()
