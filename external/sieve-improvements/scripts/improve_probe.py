#!/usr/bin/env python3
"""Quick development probe for the improvement candidates: a few traces, a few configurations, printed.

Not part of the study's evidence — the study runs through scripts/sieve_improve.py and saves complete.json records.
This exists so a candidate can be sanity-checked in seconds while it is being written.

  python3 -B scripts/improve_probe.py meta_reag 12262 ghost-fp=0.5 ghost-fp=1.0 victim-k=2
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.core import parse_counters

BINARY = ROOT / "build/sieve-improve/bin/cachesim"
FILES = {
    "meta_reag": ("data/metaCDN/meta_reag.oracleGeneral.zst", {0.001: 12262, 0.1: 1226253}),
    "meta_rprn": ("data/metaCDN/meta_rprn.oracleGeneral.zst", {0.001: 29030, 0.1: 2903028}),
    "meta_rnha": ("data/metaCDN/meta_rnha.oracleGeneral.zst", {0.001: 35040, 0.1: 3504028}),
    "wiki_2019t": ("data/wiki/wiki_2019t.oracleGeneral.zst", {0.001: 18394, 0.1: 1839433}),
}


def run(trace: Path, capacity: int, params: str | None) -> int:
    command = [str(BINARY), str(trace), "oracleGeneral", "sieve", str(capacity), "--ignore-obj-size", "1",
               "--num-thread", "1", "--warmup-sec", "-1"]
    if params:
        command += ["--eviction-params", params]
    with tempfile.TemporaryDirectory(prefix="probe_") as work:
        out = subprocess.run(command, cwd=work, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"{params}: {out.stderr.strip().splitlines()[-1] if out.stderr else out.returncode}")
    line = [l for l in out.stdout.splitlines() if l.startswith("SIEVE_COUNTERS")][-1]
    return parse_counters("SIEVE_COUNTERS policy=X " + line.split(" ", 2)[2])["n_miss"]


def main() -> None:
    if len(sys.argv) < 4:
        raise SystemExit(__doc__)
    names = sys.argv[1].split(",")
    capacities = [int(c) for c in sys.argv[2].split(",")]
    configs = sys.argv[3:]
    for name in names:
        rel, table = FILES[name]
        trace = ROOT / rel
        for capacity in capacities:
            if capacity not in table.values():
                continue
            base = run(trace, capacity, None)
            cells = []
            for config in configs:
                params = None if config == "base" else config
                try:
                    value = run(trace, capacity, params)
                    cells.append(f"{config}={100 * (base - value) / base:+.3f}%")
                except RuntimeError as error:
                    cells.append(f"{config}=ERROR({error})")
            print(f"{name:12s} cap={capacity:<8d} SIEVE={base:<12d} " + "  ".join(cells), flush=True)


if __name__ == "__main__":
    main()
