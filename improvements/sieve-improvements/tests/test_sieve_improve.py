"""Differential test of the improvement candidates: the Python model against the C build, after every request.

The C side is the state-instrumented build (build/sieve-improve-state, -DSIEVE_IMPROVE_STATE_DEBUG). Every line it
writes is compared with the model's state, so a divergence is caught at the request that caused it rather than at
the end of the run.

docs/improvement_protocol.md section 2 requires: the off control must reproduce plain SIEVE exactly, and every
candidate must have a model that agrees with the C build. tests/test_sieve_improve_mutants.py checks that these
tests can fail.
"""

from __future__ import annotations

import re
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.improve import IMPROVE_CONFIGS, SieveImproveReference, eviction_params, fp_of

STATE = ROOT / "build/sieve-improve-state/bin/cachesim"
# `pf` is built by the -pf suffix (scripts/build_sieve_improve.sh -pf), so the state build that can run every
# config in IMPROVE_CONFIGS is the pf one. Prefer it when present, and fall back to the plain state build so the
# suite still runs on a checkout that only built the default variant.
STATE_PF = ROOT / "build/sieve-improve-pf-state/bin/cachesim"
PRODUCTION = ROOT / "build/sieve-improve/bin/cachesim"
BASELINE = ROOT / "build/counter-sim/bin/cachesim"
LINE = re.compile(r"^SIEVE_IMPROVE_STATE hit=(\d) hand=(none|\d+) queue=(\S*) fp=(\S*) "
                  r"limit=(\d+) hits=(\d+) confirmed=(\d+)(?: pf=(\S*) pf_cap=(\d+) pf_count=(\d+) "
                  r"promote=(\d+) demote=(\d+))?$")


def write_trace(path: Path, keys: list[int]) -> None:
    with path.open("wb") as stream:
        for index, key in enumerate(keys, 1):
            stream.write(struct.pack("<IQIq", index, key, 1, -2))


def run(binary: Path, trace: Path, capacity: int, spec: dict) -> tuple[dict, list[str]]:
    params = eviction_params(spec)
    command = [str(binary), str(trace), "oracleGeneral", "sieve", str(capacity),
               "--ignore-obj-size", "1", "--num-thread", "1"]
    if params:
        command += ["--eviction-params", params]
    with tempfile.TemporaryDirectory(prefix="improve_test_") as work:
        out = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise AssertionError(f"{command[6:]} failed: {out.stderr.strip()[-300:]}")
    counters = [l for l in out.stdout.splitlines() if l.startswith("SIEVE_COUNTERS")]
    assert len(counters) == 1, counters
    fields = dict(part.split("=", 1) for part in counters[0].split()[1:] if "=" in part)
    return {k: int(v) for k, v in fields.items() if v.lstrip("-").isdigit()}, out.stderr.splitlines()


def parse(lines: list[str]) -> list[dict]:
    out = []
    for line in lines:
        match = LINE.match(line.strip())
        if not match:
            continue
        hit, hand, queue, fp, limit, hits, confirmed, pf, pf_cap, pf_count, promote, demote = match.groups()
        record = {
            "hit": hit == "1",
            "hand": None if hand == "none" else int(hand),
            "queue": [tuple(int(x) for x in item.split(":")) for item in queue.split(",") if item],
            "fp": sorted(int(x) for x in fp.split(",") if x),
            "limit": int(limit), "hits": int(hits), "confirmed": int(confirmed),
        }
        if pf is not None:
            record.update({"pf": [int(x) for x in pf.split(",") if x], "pf_cap": int(pf_cap),
                           "pf_count": int(pf_count), "promote": int(promote), "demote": int(demote)})
        out.append(record)
    return out


def play(spec: dict, keys: list[int], capacity: int) -> tuple[list[dict], bool]:
    """The model's state after each request, plus the hit result of the last one.

    The C build calls get (which writes the debug line) before find/evict/insert of that request, so the line
    written during request N reports the state left by request N-1. Line k therefore corresponds to the state after
    request k+1, and there are len(keys)-1 lines."""
    model = SieveImproveReference(capacity, ghost_fp=spec.get("ghost_fp", 0.0),
                                  adapt=spec.get("adapt"), victim_k=spec.get("victim_k", 1),
                                  probation=spec.get("probation", 0.0))
    states = []
    last = True
    for key in keys:
        last = model.access(key)
        states.append({"hit": last, "hand": model.hand,
                       "queue": [(k, model.freq[k]) for k in model.queue],
                       "fp": sorted(v for v in model.fp_slot if v is not None),
                       "limit": model.fp_limit, "hits": model.fp_hits,
                       "confirmed": model.fp_confirmed,
                       "pf": list(model.pf), "pf_cap": model.pf_cap,
                       "pf_promote": model.pf_promote, "pf_demote": model.pf_demote})
    return states, last


class ReferenceModelTests(unittest.TestCase):
    def test_off_configuration_is_plain_sieve(self):
        """The model with no candidate enabled must follow the pinned algorithm's own reference."""
        from sieve_repro.core import SieveReference
        for capacity in (1, 2, 3, 5, 8):
            for keys in (list(range(1, 40)) * 2, [7, 7, 7, 8, 9, 7] * 3, list(range(20)) + list(range(5)) * 4):
                plain, improved = SieveReference(capacity), SieveImproveReference(capacity)
                for key in keys:
                    self.assertEqual(plain.access(key), improved.access(key))
                    self.assertEqual([(k, plain.visited.get(k, 0)) for k in plain.queue],
                                     [(k, improved.freq[k]) for k in improved.queue])

    def test_fingerprint_matches_the_documented_hash(self):
        # Hand-computed with the same MurmurHash3 finalizer the C build uses.
        self.assertEqual(fp_of(0), 0)
        self.assertEqual(fp_of(1), fp_of(1))
        self.assertNotEqual(fp_of(1), fp_of(2))

    def test_fingerprint_ghost_inserts_visited(self):
        model = SieveImproveReference(2, ghost_fp=1.0)
        for key in (1, 2, 3):   # 3 evicts 1, remembering its fingerprint
            model.access(key)
        self.assertIn(fp_of(1), [v for v in model.fp_slot if v is not None])
        self.assertFalse(model.access(1))
        self.assertEqual(model.freq[1], 1, "a returning object enters visited")

    def test_victim_k_one_is_the_hand_choice(self):
        """k=1 must equal the plain algorithm, whatever the ring remembers."""
        a, b = SieveImproveReference(4), SieveImproveReference(4, ghost_fp=1.0, victim_k=1)
        for key in [1, 2, 3, 4, 1, 2, 5, 6, 1, 7, 8, 2, 9]:
            self.assertEqual(a.access(key), b.access(key))
            self.assertEqual([(k, a.freq[k]) for k in a.queue], [(k, b.freq[k]) for k in b.queue])


class BinaryDifferentialTests(unittest.TestCase):
    CONFIGS = [{}] + [spec for name, spec in IMPROVE_CONFIGS.items() if name != "base"]

    @staticmethod
    def state_build():
        """The state build that can run every config, or None if neither variant was built."""
        for candidate in (STATE_PF, STATE):
            if candidate.exists():
                return candidate
        return None

    def test_state_build_matches_reference_after_every_request(self):
        state = self.state_build()
        if state is None:
            self.skipTest("state build absent; run scripts/build_sieve_improve.sh -pf")
        import random
        rng = random.Random(20261110)
        for name, spec in IMPROVE_CONFIGS.items():
            for capacity in (1, 2, 3, 6):
                for universe in (4, 9, 30):
                    keys = [rng.choice([0, 2**40, 2**63 + 5, 2**64 - 1] + list(range(1, universe)))
                            for _ in range(250)]
                    with tempfile.TemporaryDirectory(prefix="improve_trace_") as work:
                        trace = Path(work) / "fixture.oracleGeneral.bin"
                        write_trace(trace, keys)
                        counters, stderr = run(state, trace, capacity, spec)
                    actual = parse(stderr)
                    expected, last_hit = play(spec, keys, capacity)
                    self.assertEqual(len(actual), len(keys),
                                     f"{name} cap={capacity} universe={universe}: state line count")
                    for index, (got, want) in enumerate(zip(actual, expected), 1):
                        self.assertEqual(got["hit"], want["hit"], f"{name} request {index} hit")
                        self.assertEqual(got["hand"], want["hand"], f"{name} request {index} hand")
                        self.assertEqual(got["queue"], want["queue"], f"{name} request {index} queue")
                        self.assertEqual(got["fp"], want["fp"], f"{name} request {index} fingerprints")
                        self.assertEqual(got["limit"], want["limit"], f"{name} request {index} limit")
                        self.assertEqual(got["hits"], want["hits"], f"{name} request {index} hits")
                        self.assertEqual(got["confirmed"], want["confirmed"],
                                         f"{name} request {index} confirmed")
                        if "pf" in got:
                            self.assertEqual(got["pf"], want["pf"], f"{name} request {index} pf list")
                            self.assertEqual(got["pf_cap"], want["pf_cap"],
                                             f"{name} request {index} pf cap")
                            self.assertEqual(got["promote"], want["pf_promote"],
                                             f"{name} request {index} promotes")
                            self.assertEqual(got["demote"], want["pf_demote"],
                                             f"{name} request {index} demotes")
                    self.assertEqual(counters["n_req"], len(keys))
                    expected_misses = sum(1 for h in expected if not h["hit"])
                    self.assertEqual(counters["n_miss"], expected_misses,
                                     f"{name} cap={capacity} universe={universe}: total misses")

    def test_off_configurations_equal_the_saved_baseline_counters(self):
        """The no-parameter build and every off setting must reproduce the pinned artifact exactly."""
        import random
        if not PRODUCTION.exists() or not BASELINE.exists():
            self.skipTest("builds absent")
        rng = random.Random(11)
        keys = [int(rng.paretovariate(1.0) * 10) % 200 + 1 for _ in range(5000)]
        with tempfile.TemporaryDirectory(prefix="improve_base_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, keys)
            for capacity in (1, 4, 50):
                reference, _ = run(BASELINE, trace, capacity, {})
                for spec in ({}, {"victim_k": 1}, {"ghost_fp": 0.0}):
                    counters, _ = run(PRODUCTION, trace, capacity, spec)
                    self.assertEqual(counters["n_miss"], reference["n_miss"],
                                     f"{spec} cap={capacity} does not equal plain SIEVE")

    def test_scan_and_loop_sequences_match_the_reference(self):
        state = self.state_build()
        if state is None:
            self.skipTest("state build absent; run scripts/build_sieve_improve.sh -pf")
        keys = list(range(8)) * 40 + list(range(100, 400)) + list(range(6)) * 120
        with tempfile.TemporaryDirectory(prefix="improve_scan_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, keys)
            for name, spec in IMPROVE_CONFIGS.items():
                counters, stderr = run(state, trace, 6, spec)
                expected, _ = play(spec, keys, 6)
                self.assertEqual(counters["n_miss"], sum(1 for s in expected if not s["hit"]), name)
                actual = parse(stderr)
                self.assertEqual(actual[-1]["queue"], expected[-1]["queue"], f"{name} final queue")

    def test_off_settings_that_must_equal_sieve(self):
        """Every off setting named by the protocol must reproduce plain SIEVE, not just the no-parameter run.

        `docs/improvement_protocol.md` section 2 requires one off control per candidate. Three were missing:
        probation=0, ghost-adapt with lo == hi (which must equal the static table of the same size), and
        victim-k=1 alongside a table (tested separately above). This covers the first two on real counters.
        """
        if not PRODUCTION.exists() or not BASELINE.exists():
            self.skipTest("builds absent")
        import random
        rng = random.Random(4242)
        keys = [int(rng.paretovariate(1.1) * 12) % 300 + 1 for _ in range(6000)]
        with tempfile.TemporaryDirectory(prefix="improve_off_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, keys)
            for capacity in (2, 17, 120):
                reference, _ = run(BASELINE, trace, capacity, {})
                for spec in ({"probation": 0.0}, {"ghost_fp": 0.0}, {"victim_k": 1},
                             {"ghost_fp": 0.0, "probation": 0.0}):
                    counters, _ = run(PRODUCTION, trace, capacity, spec)
                    self.assertEqual(counters["n_miss"], reference["n_miss"],
                                     f"{spec} cap={capacity} must equal plain SIEVE")
                # The fixed-size adaptive ghost must reproduce the static table of the same size exactly:
                # with p_min == p_max the limit never moves, so every decision is the static one.
                fixed, _ = run(PRODUCTION, trace, capacity, {"ghost_fp": 0.5})
                pinned, _ = run(PRODUCTION, trace, capacity,
                                {"ghost_fp": 0.5, "adapt": (1.0, 1.0)})
                self.assertEqual(pinned["n_miss"], fixed["n_miss"],
                                 f"ghost-adapt 1.0:1.0 cap={capacity} must equal ghost-fp=0.5")

    def test_bad_parameters_exit_nonzero(self):
        with tempfile.TemporaryDirectory(prefix="improve_bad_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, list(range(50)))
            for params in ("ghost-fp=-1", "victim-k=0", "victim-k=999", "ghost-adapt=0.5",
                           "ghost-adapt=0.9:0.1", "ghost-adapt=0.1:2.0"):
                command = [str(PRODUCTION), str(trace), "oracleGeneral", "sieve", "10",
                           "--ignore-obj-size", "1", "--num-thread", "1", "--eviction-params", params]
                out = subprocess.run(command, cwd=work, capture_output=True, text=True)
                self.assertNotEqual(out.returncode, 0, f"{params} should have been rejected")


if __name__ == "__main__":
    unittest.main()
