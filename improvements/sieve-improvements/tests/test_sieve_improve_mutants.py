"""Show that the differential test can fail, by running it against deliberately broken models.

`tests/test_sieve_improve.py` passes when the C build and the independent Python model agree after every
request. A test that cannot fail proves nothing, so this file builds copies of the model with one
specific mistake each and asserts that the same comparison the real test performs does catch them.

Every mutant below is a mistake a reasonable implementation could contain. If a mutant ever stops
failing, the real test has stopped being able to see that class of bug and the suite fails here.

  python3 -B -m unittest tests.test_sieve_improve_mutants
"""
from __future__ import annotations

import random
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from sieve_repro.improve import SieveImproveReference, eviction_params

STATE = ROOT / "build/sieve-improve-state/bin/cachesim"
# The pf-capable state build. The production state build is older than the pf candidate, so a test that
# exercises probation has to name the build that contains it; the production build still covers the rest.
STATE_PF = ROOT / "build/sieve-improve-pf-state/bin/cachesim"


def write_trace(path: Path, keys: list[int]) -> None:
    with path.open("wb") as stream:
        for index, key in enumerate(keys, 1):
            stream.write(struct.pack("<IQIq", index, key, 1, -2))


def run_state(trace: Path, capacity: int, spec: dict, binary: Path | None = None) -> tuple[int, list[str]]:
    params = eviction_params(spec)
    chosen = binary or (STATE_PF if spec.get("probation") else STATE)
    command = [str(chosen), str(trace), "oracleGeneral", "sieve", str(capacity),
               "--ignore-obj-size", "1", "--num-thread", "1"]
    if params:
        command += ["--eviction-params", params]
    with tempfile.TemporaryDirectory(prefix="mutant_") as work:
        out = subprocess.run(command, cwd=work, capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise AssertionError(f"state build failed: {out.stderr.strip()[-300:]}")
    counters = [l for l in out.stdout.splitlines() if l.startswith("SIEVE_COUNTERS")]
    fields = dict(part.split("=", 1) for part in counters[0].split()[1:] if "=" in part)
    return int(fields["n_miss"]), out.stderr.splitlines()


def queues_from(lines: list[str]) -> list[list[tuple[int, int]]]:
    """The queue as the C build reported it, after each request."""
    out = []
    for line in lines:
        if not line.startswith("SIEVE_IMPROVE_STATE"):
            continue
        chunk = line.split("queue=", 1)[1].split(" fp=", 1)[0]
        out.append([tuple(int(x) for x in item.split(":")) for item in chunk.split(",") if item])
    return out


class BrokenModel(SieveImproveReference):
    """A model with exactly one defect, named by `defect`."""

    def __init__(self, capacity: int, defect: str, **spec):
        super().__init__(capacity, **spec)
        self.defect = defect

    def _first_unvisited(self) -> int:
        # Defect 1: walk head-to-tail instead of tail-to-head, i.e. the hand moves the wrong way.
        if self.defect == "hand_direction":
            pointer = 0 if self.hand is None else self.queue.index(self.hand)
            while True:
                if self.freq[self.queue[pointer]] == 0:
                    return pointer
                self.freq[self.queue[pointer]] = 0
                pointer = pointer + 1 if pointer + 1 < len(self.queue) else 0
        return super()._first_unvisited()

    def _push(self, obj_id: int) -> None:
        # Defect 2: the ghost forgets to consume the entry it matched, so it keeps firing.
        if self.defect == "ghost_no_consume":
            fp = self._fp_of(obj_id)
            b = fp % self.fp_cap
            self.fp_slot[b] = fp
            return
        if self.defect == "ghost_off_by_one":
            fp = self._fp_of(obj_id)
            self.fp_slot[fp % self.fp_cap] = fp
            return
        super()._push(obj_id)

    def _take(self, obj_id: int) -> bool:
        # Defect 3: an off-by-one bucket, so the ghost looks in the wrong slot.
        if self.defect in ("ghost_off_by_one", "ghost_no_consume") and self.fp_cap:
            fp = self._fp_of(obj_id)
            b = (fp + 1) % self.fp_cap
            if self.fp_slot[b] == fp:
                self.fp_slot[b] = None
                return True
            return False
        return super()._take(obj_id)

    @staticmethod
    def _fp_of(obj_id: int) -> int:
        from sieve_repro.improve import fp_of
        return fp_of(obj_id)

    def access(self, obj_id: int) -> bool:
        if self.defect == "no_visited_on_insert":
            # Defect 4: a promoted ghost hit is inserted unvisited, so the hand can evict it at once.
            result = super().access(obj_id)
            if not result and obj_id in self.freq and self.freq[obj_id] == 1 and not self.fp_hit_pending:
                self.freq[obj_id] = 0
            return result
        if self.defect == "pf_promote_unvisited":
            # Defect 5: probation promotes a returning object without marking it visited.
            hit = obj_id in self.freq
            if hit and self.pf_cap and self.freq[obj_id] == 2:
                self.pf.remove(obj_id)
                self.queue.insert(0, obj_id)
                self.freq[obj_id] = 0
                return True
            return super().access(obj_id)
        if self.defect == "pf_never_demotes":
            # Defect 6: the segment has no cap, so it swallows the whole cache.
            hit = obj_id in self.freq
            if not hit and self.pf_cap:
                if len(self.queue) + len(self.pf) >= self.capacity:
                    self._evict()
                self.pf.insert(0, obj_id)
                self.freq[obj_id] = 2
                return False
        return super().access(obj_id)


class MutantTests(unittest.TestCase):
    def setUp(self):
        self.rng = random.Random(20261204)
        self.keys = [self.rng.choice([0, 2**40, 2**63 + 5, 2**64 - 1] + list(range(1, 17)))
                     for _ in range(400)]
        self.work = tempfile.TemporaryDirectory(prefix="mutant_trace_")
        self.trace = Path(self.work.name) / "fixture.oracleGeneral.bin"
        write_trace(self.trace, self.keys)

    def tearDown(self):
        self.work.cleanup()

    def baseline(self, capacity: int, spec: dict):
        misses, lines = run_state(self.trace, capacity, spec)
        return misses, queues_from(lines)

    def test_the_unbroken_model_agrees(self):
        """The control: without a defect the comparison must match, or the mutants prove nothing."""
        for capacity, spec in ((4, {"ghost_fp": 0.5}), (6, {"probation": 0.25})):
            misses, reported = self.baseline(capacity, spec)
            model = SieveImproveReference(capacity, ghost_fp=spec.get("ghost_fp", 0.0),
                                          probation=spec.get("probation", 0.0))
            states = [model.access(key) for key in self.keys]
            self.assertEqual(sum(1 for hit in states if not hit), misses, f"cap={capacity}")
            self.assertEqual([(k, model.freq[k]) for k in model.queue], reported[-1],
                             f"cap={capacity} final queue")
            self.assertTrue(reported, "the state build emitted no lines")

    def test_each_mutant_is_detected(self):
        """Every deliberate defect must change an observable the real test compares."""
        cases = [
            ("hand_direction", 4, {"ghost_fp": 0.5}),
            ("ghost_no_consume", 4, {"ghost_fp": 0.5}),
            ("ghost_off_by_one", 4, {"ghost_fp": 0.5}),
            ("no_visited_on_insert", 4, {"ghost_fp": 0.5}),
            ("pf_promote_unvisited", 6, {"probation": 0.25}),
            ("pf_never_demotes", 6, {"probation": 0.25}),
        ]
        for defect, capacity, spec in cases:
            with self.subTest(defect=defect):
                misses, reported = self.baseline(capacity, spec)
                model = BrokenModel(capacity, defect, ghost_fp=spec.get("ghost_fp", 0.0),
                                    probation=spec.get("probation", 0.0))
                states = [model.access(key) for key in self.keys]
                model_misses = sum(1 for hit in states if not hit)
                final_queue = [(k, model.freq[k]) for k in model.queue]
                diverged = (model_misses != misses) or (final_queue != reported[-1])
                self.assertTrue(diverged,
                                f"{defect} was NOT detected: it produced the same misses and final "
                                f"queue as the C build, so the differential test cannot see it")


if __name__ == "__main__":
    unittest.main()
