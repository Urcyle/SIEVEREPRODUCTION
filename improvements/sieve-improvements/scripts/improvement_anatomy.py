#!/usr/bin/env python3
"""Failure anatomy of the cells where SIEVE loses. Feeds docs/improvement_protocol.md section 1.

Two cheap, independent measurements, neither of which simulates a policy:
  * from saved counters: how much of SIEVE's gap is a scan/one-hit-wonder signature, using the FIFO and LRU
    columns we already have (SIEVE below FIFO means the hand is doing damage, not helping);
  * from a deterministic 1/1024 object-key hash sample of the trace: the singleton share, the reuse-gap
    distribution of sampled keys, and — the measurement the ghost mechanism depends on — the fraction of a
    sampled key's repeats that fall within 0.5x, 1x and 2x the cache capacity of its previous appearance.

  python3 -B scripts/improvement_anatomy.py table
  python3 -B scripts/improvement_anatomy.py sample       # streaming pass over the named traces, resumable
  python3 -B scripts/improvement_anatomy.py plot

Output: local_results/improvement/anatomy.csv, local_results/improvement/sample_anatomy.csv, anatomy.png
"""

from __future__ import annotations

import csv
import json
import os
import sys
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "local_results/improvement"
LR = ROOT / "local_results"
RECORD = np.dtype([("timestamp", "<u4"), ("object_id", "<u8"), ("object_size", "<u4"), ("next_access", "<i8")])
BLOCK = 2_000_000
DENOMINATOR = 1024
SEED = 42
# Traces whose losing cells matter and that are cheap enough to stream. Capacity comes from the saved baseline.
SAMPLE_TRACES = ("meta_reag", "meta_rprn", "meta_rnha", "wiki_2019t", "twitter_cluster10",
                 "twitter_cluster26", "twitter_cluster45", "twitter_cluster50", "twitter_cluster53")


def splitmix64(values: np.ndarray, seed: int) -> np.ndarray:
    with np.errstate(over="ignore"):
        x = values.astype(np.uint64, copy=True) + np.uint64(seed) + np.uint64(0x9E3779B97F4A7C15)
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        return x ^ (x >> np.uint64(31))


def rows(path: Path) -> list[dict]:
    with path.open(newline="") as stream:
        return list(csv.DictReader(stream))


def capacity_of(trace: str, fraction: float) -> int | None:
    path = LR / "online_baselines_public_extension/public_twelve_subset.csv"
    for r in rows(path):
        if r["trace"] == trace and float(r["capacity_fraction"]) == fraction and r["policy"] == "sieve":
            return int(r["capacity_objects"])
    return None


def trace_file(trace: str) -> Path | None:
    """Local file for a trace label such as meta_reag, wiki_2019t or twitter_cluster10."""
    name = trace.removeprefix("twitter_")
    candidates = [ROOT / f"data/metaCDN/{trace}.oracleGeneral.zst", ROOT / f"data/wiki/{trace}.oracleGeneral.zst",
                  ROOT / f"data/twitter/{name}.oracleGeneral.zst"]
    for p in candidates:
        if p.exists():
            return p
    return None


def table() -> None:
    """Signatures that need no new simulation: SIEVE vs FIFO vs LRU on the losing cells."""
    head = rows(OUT / "headroom.csv")
    out = []
    for r in head:
        if r["degenerate_cache"] == "1":
            continue
        sieve, fifo, lru = float(r["sieve"]), float(r["fifo"] or "nan"), float(r["lru"] or "nan")
        if not np.isfinite(fifo):
            continue
        out.append({
            "trace": r["trace"], "family": r["family"], "capacity": r["capacity"],
            "sieve": f"{sieve:.6f}", "fifo": f"{fifo:.6f}", "lru": f"{lru:.6f}",
            "best_online_policy": r["best_online_policy"], "best_online": r["best_online"],
            "sieve_vs_fifo_pct": f"{(sieve - fifo) / fifo * 100:+.2f}",
            "sieve_vs_lru_pct": f"{(sieve - lru) / lru * 100:+.2f}" if np.isfinite(lru) else "",
            # SIEVE losing to FIFO is the hand making things worse: a scan destroying retention, not a
            # one-hit-wonder problem (a doorkeeper would not help there; a probation segment would).
            "loses_to_fifo": int(sieve > fifo),
            "sieve_beats_fifo_but_loses_to_best": int(sieve <= fifo and float(r["sieve_minus_best"]) > 0),
        })
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "anatomy.csv").open("w", newline="") as stream:
        w = csv.DictWriter(stream, tuple(out[0]))
        w.writeheader()
        w.writerows(out)
    n = len(out)
    lose = [r for r in out if r["sieve_beats_fifo_but_loses_to_best"] == 1]
    worse = [r for r in out if r["loses_to_fifo"] == 1]
    print(f"non-degenerate cells with a FIFO baseline: {n}")
    print(f"  SIEVE beats FIFO but loses to the best other policy (admission/reuse-distance problem): {len(lose)}")
    print(f"  SIEVE worse than FIFO itself (hand actively harming retention): {len(worse)}")
    for r in worse:
        print(f"    {r['trace']} {r['capacity']}: SIEVE {r['sieve']} vs FIFO {r['fifo']} ({r['sieve_vs_fifo_pct']}%)")
    print(f"wrote {OUT / 'anatomy.csv'}")


def sample() -> None:
    """Streaming key-hash sample: singleton share, gap distribution, and gap-vs-capacity fractions."""
    path = OUT / "sample_anatomy.csv"
    done = {(r["trace"], r["capacity"]) for r in rows(path)} if path.exists() else set()
    fields = ("trace", "capacity", "cache_objects", "requests_scanned", "sampled_keys", "sampled_accesses",
              "singleton_share_of_keys", "singleton_share_of_accesses", "repeats", "repeat_gap_le_0.5C",
              "repeat_gap_le_1C", "repeat_gap_le_2C", "gap_median", "gap_p90", "adjacent_repeat_share",
              "trace_sha256")
    if path.exists():
        # Rewrite once so an interrupted or duplicated run cannot leave two rows for one cell.
        unique = {(r["trace"], r["capacity"]): r for r in rows(path)}
        with path.open("w", newline="") as stream:
            w = csv.DictWriter(stream, fields)
            w.writeheader()
            w.writerows(unique.values())
    with path.open("a", newline="") as stream:
        w = csv.DictWriter(stream, fields)
        if stream.tell() == 0:
            w.writeheader()
        for trace in SAMPLE_TRACES:
            source = trace_file(trace)
            if source is None:
                print(f"skip {trace}: no file")
                continue
            for fraction in (0.001, 0.1):
                if (trace, fraction) in done:
                    continue
                capacity = capacity_of(trace, fraction)
                if capacity is None:
                    print(f"skip {trace} {fraction}: no saved capacity")
                    continue
                result = anatomy_of(source, capacity)
                result.update({"trace": trace, "capacity": fraction, "cache_objects": capacity,
                               "trace_sha256": file_sha256(source)})
                w.writerow(result)
                stream.flush()
                print(f"{trace} {fraction}: sampled keys {result['sampled_keys']}, singleton share "
                      f"{result['singleton_share_of_keys']}, repeats within 1C {result['repeat_gap_le_1C']}", flush=True)


def anatomy_of(path: Path, capacity: int) -> dict:
    """One streaming pass. Only records whose key hashes into the sample are kept, so memory is O(sample)."""
    import zstandard
    history: dict[int, list[int]] = defaultdict(list)
    requests = 0
    sampled_accesses = 0
    last_id, adjacent_repeats = None, 0
    with zstandard.ZstdDecompressor().stream_reader(path.open("rb")) as reader:
        pending = b""
        while True:
            chunk = reader.read(BLOCK * 24)
            if not chunk:
                break
            pending += chunk
            usable = len(pending) - (len(pending) % 24)
            block = np.frombuffer(pending[:usable], dtype=RECORD)
            pending = pending[usable:]
            ids = block["object_id"]
            select = (splitmix64(ids, SEED) % np.uint64(DENOMINATOR)) == 0
            positions = np.flatnonzero(select)
            sampled_accesses += len(positions)
            for offset in positions.tolist():
                history[int(ids[offset])].append(requests + offset)
            if last_id is not None and len(ids):
                adjacent_repeats += int(bool(ids[0] == last_id))
            if len(ids) > 1:
                adjacent_repeats += int((ids[1:] == ids[:-1]).sum())
            if len(ids):
                last_id = int(ids[-1])
            requests += len(block)
            if requests % 200_000_000 < BLOCK:
                print(f"  ... {requests / 1e9:.2f} G requests", flush=True)
    gaps, repeats = [], 0
    singleton = sum(1 for v in history.values() if len(v) == 1)
    singleton_accesses = sum(len(v) for v in history.values() if len(v) == 1)
    for positions in history.values():
        if len(positions) > 1:
            gaps.extend(b - a for a, b in zip(positions, positions[1:]))
            repeats += len(positions) - 1
    gaps.sort()
    base = {"requests_scanned": requests, "sampled_keys": len(history), "sampled_accesses": sampled_accesses,
            "singleton_share_of_keys": f"{singleton / max(len(history), 1):.4f}",
            "singleton_share_of_accesses": f"{singleton_accesses / max(sampled_accesses, 1):.4f}",
            "adjacent_repeat_share": f"{adjacent_repeats / max(requests, 1):.6f}"}
    if not gaps:
        return {**base, "repeats": 0, "repeat_gap_le_0.5C": "", "repeat_gap_le_1C": "",
                "repeat_gap_le_2C": "", "gap_median": "", "gap_p90": ""}
    array = np.asarray(gaps, dtype=np.int64)
    return {
        **base,
        "repeats": repeats,
        "repeat_gap_le_0.5C": f"{float((array <= 0.5 * capacity).mean()):.4f}",
        "repeat_gap_le_1C": f"{float((array <= capacity).mean()):.4f}",
        "repeat_gap_le_2C": f"{float((array <= 2 * capacity).mean()):.4f}",
        "gap_median": f"{float(np.median(array)):.1f}",
        "gap_p90": f"{float(np.quantile(array, 0.9)):.1f}",
    }


def file_sha256(path: Path) -> str:
    digest = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def plot() -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    data = rows(OUT / "anatomy.csv")
    fig, ax = plt.subplots(figsize=(8.6, 4.0))
    families = sorted({r["family"] for r in data})
    colors = {"0.001": "#a7d3e8", "0.1": "#f5a623"}
    for i, family in enumerate(families):
        for cap in ("0.001", "0.1"):
            subset = [r for r in data if r["family"] == family and r["capacity"] == cap]
            vals = [float(r["sieve_vs_fifo_pct"]) for r in subset]
            if not vals:
                continue
            dx = -0.18 if cap == "0.001" else 0.18
            ax.scatter([i + dx] * len(vals), vals, s=30, color=colors[cap], edgecolors="black", linewidths=0.4,
                       label=("0.1% cache" if cap == "0.001" else "10% cache") if i == 0 else None, zorder=3)
    ax.axhline(0, color="black", linewidth=1)
    ax.set_xticks(range(len(families)))
    ax.set_xticklabels(families, fontsize=9)
    ax.set_ylabel("SIEVE miss ratio relative to FIFO (%)\npositive = SIEVE is worse than FIFO", fontsize=8)
    ax.set_title("Where SIEVE's hand hurts: cells above zero lose to plain FIFO", fontsize=10)
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(fontsize=8)
    fig.tight_layout()
    for suffix in ("png", "svg", "pdf"):
        fig.savefig(OUT / f"anatomy.{suffix}", dpi=200)
    plt.close(fig)
    print(f"wrote {OUT}/anatomy.png")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"table", "sample", "plot"}:
        raise SystemExit(__doc__)
    {"table": table, "sample": sample, "plot": plot}[sys.argv[1]]()
