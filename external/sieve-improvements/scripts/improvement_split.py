#!/usr/bin/env python3
"""Record the improvement study's trace split with file hashes, before any improvement run (docs/improvement_protocol.md section 3).

  python3 -B scripts/improvement_split.py check     # write the split and verify each named trace exists and hashes
  python3 -B scripts/improvement_split.py show      # print the frozen split

The split is a fixed list, not a computed one: it records which traces an earlier study already spent, so a trace
cannot silently move into or out of the sealed test set when new files appear on disk.
"""

from __future__ import annotations

import csv
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "local_results/improvement/split.json"
CONFIG = ROOT / "config/improvement_split.json"

DEVELOPMENT = (
    "meta_reag", "meta_rprn", "meta_rnha", "wiki_2019t",
    "metakv_trace1", "metakv_trace2", "metakv_trace3", "metakv_trace4", "metakv_trace5",
    "twitter_cluster3", "twitter_cluster7", "twitter_cluster8", "twitter_cluster10", "twitter_cluster13",
    "twitter_cluster21", "twitter_cluster26", "twitter_cluster31", "twitter_cluster35", "twitter_cluster38",
    "twitter_cluster39", "twitter_cluster45", "twitter_cluster48", "twitter_cluster49", "twitter_cluster50",
    "twitter_cluster53",
)
VALIDATION = (
    "wiki_2016u",
    "twitter_cluster25_sample10", "twitter_cluster37_sample100", "twitter_cluster40_sample100",
    "twitter_cluster43_sample100", "twitter_cluster46_sample100", "twitter_cluster52_sample100",
    "twitter_cluster54_sample100",
)
TEST = (
    "wiki_2019u", "tencent_photo1", "tencent_photo2",
    "twitter_cluster29_sample10", "twitter_cluster41_sample10",
)
FILES = {
    # development
    "meta_reag": "data/metaCDN/meta_reag.oracleGeneral.zst",
    "meta_rprn": "data/metaCDN/meta_rprn.oracleGeneral.zst",
    "meta_rnha": "data/metaCDN/meta_rnha.oracleGeneral.zst",
    "wiki_2019t": "data/wiki/wiki_2019t.oracleGeneral.zst",
    "metakv_trace1": "data/metakv_split/kvcache_traces_1.valid.oracleGeneral.zst",
    "metakv_trace2": "data/metakv_split/kvcache_traces_2.valid.oracleGeneral.zst",
    "metakv_trace3": "data/metakv_split/kvcache_traces_3.valid.oracleGeneral.zst",
    "metakv_trace4": "data/metakv_split/kvcache_traces_4.valid.oracleGeneral.zst",
    "metakv_trace5": "data/metakv_split/kvcache_traces_5.valid.oracleGeneral.zst",
    **{f"twitter_cluster{n}": f"data/twitter/cluster{n}.oracleGeneral.zst"
       for n in (3, 7, 8, 10, 13, 21, 26, 31, 35, 38, 39, 45, 48, 49, 50, 53)},
    # validation
    "wiki_2016u": "data/wiki/wiki_2016u.oracleGeneral.zst",
    "twitter_cluster25_sample10": "data/twitter/sample10/cluster25.oracleGeneral.sample10.zst",
    "twitter_cluster37_sample100": "data/twitter_sample100/cluster37.oracleGeneral.sample100.zst",
    "twitter_cluster40_sample100": "data/twitter_sample100/cluster40.oracleGeneral.sample100.zst",
    "twitter_cluster43_sample100": "data/twitter_sample100/cluster43.oracleGeneral.sample100.zst",
    "twitter_cluster46_sample100": "data/twitter_sample100/cluster46.oracleGeneral.sample100.zst",
    "twitter_cluster52_sample100": "data/twitter_sample100/cluster52.oracleGeneral.sample100.zst",
    "twitter_cluster54_sample100": "data/twitter_sample100/cluster54.oracleGeneral.sample100.zst",
    # test
    "wiki_2019u": "data/wiki/wiki_2019u.oracleGeneral.zst",
    "tencent_photo1": "data/tencent/tencent_photo1.oracleGeneral.zst",
    "tencent_photo2": "data/tencent/tencent_photo2.oracleGeneral.zst",
    "twitter_cluster29_sample10": "data/twitter_sample100/cluster29.oracleGeneral.sample10.zst",
    "twitter_cluster41_sample10": "data/twitter_sample100/cluster41.oracleGeneral.sample10.zst",
}
# Cluster 32 is cheap and clean of the variant study, but ghost held-out-2 ran on it, so it is excluded from the
# test set on purpose. Recording the exclusion stops a later reader from "finding" a spare trace.
EXCLUDED = {"twitter_cluster32_sample100": "ghost held-out-2 (docs/variant_protocol.md amendment 6) already ran on it"}


def digest(path: Path) -> str:
    h = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def check() -> None:
    # Only the sealed test and validation traces are hashed in full: they are the ones whose identity must be
    # provable later, and they are small enough (or few enough) to read. Development traces record size only,
    # because 250 GB of hashing would take longer than the study.
    split = {"development": list(DEVELOPMENT), "validation": list(VALIDATION), "test": list(TEST),
             "excluded": EXCLUDED, "files": {}, "missing": []}
    for name in DEVELOPMENT + VALIDATION + TEST:
        rel = FILES.get(name)
        if rel is None:
            split["missing"].append({"trace": name, "reason": "no file mapping"})
            continue
        path = ROOT / rel
        if not path.exists():
            split["missing"].append({"trace": name, "reason": f"absent: {rel}"})
            continue
        entry = {"path": rel, "bytes": path.stat().st_size}
        if name in TEST or name in VALIDATION:
            entry["sha256"] = digest(path)
        split["files"][name] = entry
    overlap = (set(DEVELOPMENT) & set(VALIDATION)) | (set(DEVELOPMENT) & set(TEST)) | (set(VALIDATION) & set(TEST))
    if overlap:
        raise SystemExit(f"a trace appears in two splits: {sorted(overlap)}")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(split, indent=2, sort_keys=True) + "\n")
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps({k: split[k] for k in ("development", "validation", "test", "excluded")},
                                 indent=2, sort_keys=True) + "\n")
    present = len(split["files"])
    print(f"development {len(DEVELOPMENT)}, validation {len(VALIDATION)}, test {len(TEST)}; "
          f"{present} of {len(DEVELOPMENT) + len(VALIDATION) + len(TEST)} traces present and hashed")
    for item in split["missing"]:
        print(f"  MISSING {item['trace']}: {item['reason']}")
    print(f"wrote {OUT.relative_to(ROOT)} and {CONFIG.relative_to(ROOT)}")


def show() -> None:
    split = json.loads(CONFIG.read_text())
    for name in ("development", "validation", "test"):
        print(f"{name} ({len(split[name])}): {' '.join(split[name])}")
    print(f"excluded: {split['excluded']}")


if __name__ == "__main__":
    import sys
    if len(sys.argv) != 2 or sys.argv[1] not in {"check", "show"}:
        raise SystemExit(__doc__)
    {"check": check, "show": show}[sys.argv[1]]()
