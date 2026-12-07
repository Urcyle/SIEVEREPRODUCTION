"""Real-trace targets: capacities and baseline counters taken from saved baseline runs."""

from __future__ import annotations

import json
from pathlib import Path

NON_BASELINE_KEYS = ("rng_seed", "eviction_params", "policy_state_debug", "observer")
FRACTION_LABELS = {0.001: "0.1%", 0.1: "10%"}

TRACE_FILES = {
    "meta_reag": "data/metaCDN/meta_reag.oracleGeneral.zst",
    "meta_rprn": "data/metaCDN/meta_rprn.oracleGeneral.zst",
    "meta_rnha": "data/metaCDN/meta_rnha.oracleGeneral.zst",
    "wiki_2019t": "data/wiki/wiki_2019t.oracleGeneral.zst",
    "metakv_trace1_candidate": "data/metakv_candidate/meta_kvcache_traces_1.oracleGeneral.bin.zst",
    # Re-downloaded to the main disk on 2026-10-20 (protocol amendment 5); the external copies were removed.
    "metakv_202206": "data/metakv_2022/202206_kv_traces_all.csv.oracleGeneral.zst",
    "metakv_202210": "data/metakv_2022/202210_kv_traces_all_sort.csv.oracleGeneral.zst",
    **{f"twitter_cluster{n}": f"data/twitter/cluster{n}.oracleGeneral.zst"
       for n in (3, 7, 8, 10, 13, 21, 26, 31, 35, 38, 39, 45, 48, 49, 50, 53)},
}
# Protocol section 5: full grids and the base-equality check only on traces below 400M requests.
CHEAP = ("meta_reag", "meta_rprn", "meta_rnha", "wiki_2019t", "metakv_trace1_candidate",
         "twitter_cluster10", "twitter_cluster26", "twitter_cluster45", "twitter_cluster50",
         "twitter_cluster53")
TRACE_FILES["twitter_cluster50"] = "data/twitter/cluster50.oracleGeneral.zst"
BLOOM_MAX_IDS = 70_000_000


def is_baseline_spec(spec: dict) -> bool:
    return not any(key in spec for key in NON_BASELINE_KEYS)


def pick_baseline(records: list[dict], label: str, fraction: float, policy: str) -> dict:
    """The saved baseline run for one trace/capacity/policy; all equivalent records must agree."""
    matches = [r for r in records
               if r.get("status") == "complete" and is_baseline_spec(r["spec"])
               and r["spec"]["workload_label"] == label and r["spec"]["policy"] == policy
               and r["spec"].get("capacity_fraction") == fraction]
    if not matches:
        raise LookupError(f"no saved baseline for {label} {policy} {fraction}")
    keys = {(r["cache_size"], r["n_req"], r["n_miss"], r["unique_objects"],
             r["spec"]["trace_sha256"]) for r in matches}
    if len(keys) != 1:
        raise ValueError(f"saved baselines for {label} {policy} {fraction} disagree: {sorted(keys)}")
    return sorted(matches, key=lambda r: r["run_id"])[0]


def load_saved_records(runs_dir: Path) -> list[dict]:
    return [json.loads(p.read_text()) for p in sorted(Path(runs_dir).glob("*/complete.json"))]
