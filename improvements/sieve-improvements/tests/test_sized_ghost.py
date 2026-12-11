"""D2 gate (amendment 15): sized random-stream differential test of `ghost-fp-n=N` in the bytes build.

The model below is written from the protocol's description of SIEVE and the ghost, plus libCacheSim's documented
sized semantics. It does not call or copy the C code:

* every request first looks up its fingerprint in the ghost table; a match clears that slot (it is consumed even if
  the request then hits, or cannot be inserted);
* a hit sets the visited bit;
* a miss on an object larger than the cache inserts nothing (the consumed ghost entry is lost);
* otherwise the hand evicts until the object fits: from its position (or the tail), it clears visited bits moving
  toward the head, wrapping to the tail; the victim's fingerprint is written to slot fp % N; the hand moves to the
  next newer object;
* the new object goes to the head, visited if and only if its fingerprint was consumed by this request.

Objects keep one size for the whole stream, as in the primary D2 traces. So the "consumed entry is lost" case (an
object cached at one size that returns too large to insert) does not arise here; it is declared, not tested. Object
and byte misses must both be equal.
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

from sieve_repro.improve import fp_of

BYTES = ROOT / "build/sieve-improve-bytes/bin/cachesim"
STUDY = ROOT / "build/sieve-improve/bin/cachesim"


class SizedGhostModel:
    def __init__(self, capacity: int, n_entries: int):
        self.capacity = capacity
        self.n = n_entries
        self.slot: list[int | None] = [None] * n_entries
        self.queue: list[int] = []  # tail (oldest) first, head (newest) last
        self.visited: dict[int, bool] = {}
        self.size: dict[int, int] = {}
        self.used = 0
        self.hand: int | None = None  # object id the hand points at, None = start from the tail

    def _take(self, key: int) -> bool:
        if self.n == 0:
            return False
        f = fp_of(key)
        b = f % self.n
        if self.slot[b] == f:
            self.slot[b] = None
            return True
        return False

    def _evict(self) -> None:
        i = 0 if self.hand is None else self.queue.index(self.hand)
        while self.visited[self.queue[i]]:
            self.visited[self.queue[i]] = False
            i = i + 1 if i + 1 < len(self.queue) else 0
        victim = self.queue[i]
        self.hand = self.queue[i + 1] if i + 1 < len(self.queue) else None
        del self.queue[i]
        self.used -= self.size.pop(victim)
        del self.visited[victim]
        if self.n:
            f = fp_of(victim)
            self.slot[f % self.n] = f

    def access(self, key: int, size: int) -> bool:
        remembered = self._take(key)
        if key in self.visited:
            self.visited[key] = True
            return True
        if size > self.capacity:
            return False
        while self.used + size > self.capacity:
            self._evict()
        self.queue.append(key)
        self.visited[key] = remembered
        self.size[key] = size
        self.used += size
        return False


def write_trace(path: Path, reqs: list[tuple[int, int]]) -> None:
    with path.open("wb") as out:
        for i, (k, s) in enumerate(reqs, 1):
            out.write(struct.pack("<IQIq", i, k, s, -2))


def run(binary: Path, trace: Path, capacity: int, params: str | None) -> dict:
    cmd = [str(binary), str(trace), "oracleGeneral", "sieve", str(capacity), "--num-thread", "1"]
    if params:
        cmd += ["--eviction-params", params]
    with tempfile.TemporaryDirectory(prefix="sized_ghost_") as work:
        out = subprocess.run(cmd, cwd=work, capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise AssertionError(f"{cmd[3:]} failed: {out.stderr.strip()[-300:]}")
    line = [l for l in out.stdout.splitlines() if l.startswith("SIEVE_COUNTERS")]
    assert len(line) == 1, line
    return {k: int(v) for k, v in (p.split("=", 1) for p in line[0].split()[1:]) if v.isdigit()}


def stream(rng: random.Random, n_req: int, universe: int, max_size: int) -> list[tuple[int, int]]:
    ids = [rng.choice([rng.randrange(1, 2**64), rng.randrange(1, 64)]) for _ in range(universe)]
    size = {k: rng.choice([1, rng.randrange(1, max_size + 1), max_size * 3]) for k in ids}
    weights = [1.0 / (r + 1) ** 0.9 for r in range(universe)]
    return [(k, size[k]) for k in rng.choices(ids, weights, k=n_req)]


@unittest.skipUnless(BYTES.exists(), "bytes build absent; run scripts/bytes_patch.py")
class SizedRandomStream(unittest.TestCase):
    def test_model_matches_bytes_build(self):
        rng = random.Random(20261208)
        cases = 0
        for universe in (5, 40, 300):
            for max_size in (1, 50, 4000):
                reqs = stream(rng, 3000, universe, max_size)
                with tempfile.TemporaryDirectory(prefix="sized_trace_") as work:
                    trace = Path(work) / "fixture.oracleGeneral.bin"
                    write_trace(trace, reqs)
                    for capacity in (1, max_size, 7 * max_size + 3, 60 * max_size):
                        for n in (0, 1, 3, 17, 250):
                            got = run(BYTES, trace, capacity, f"ghost-fp-n={n}")
                            model = SizedGhostModel(capacity, n)
                            miss = miss_b = 0
                            for k, s in reqs:
                                if not model.access(k, s):
                                    miss += 1
                                    miss_b += s
                            where = f"universe={universe} max_size={max_size} cap={capacity} N={n}"
                            self.assertEqual(got["n_req"], len(reqs), where)
                            self.assertEqual(got["n_miss"], miss, where)
                            self.assertEqual(got["n_miss_byte"], miss_b, where)
                            cases += 1
        self.assertEqual(cases, 180)

    @unittest.skipUnless(STUDY.exists(), "study build absent")
    def test_n_zero_equals_study_sieve_sized(self):
        rng = random.Random(7)
        reqs = stream(rng, 5000, 200, 900)
        with tempfile.TemporaryDirectory(prefix="sized_trace_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, reqs)
            for capacity in (900, 20000, 100000):
                a = run(BYTES, trace, capacity, "ghost-fp-n=0")
                b = run(STUDY, trace, capacity, None)
                self.assertEqual((a["n_miss"], a["n_miss_byte"]), (b["n_miss"], b["n_miss_byte"]), capacity)

    def test_mutants_are_caught(self):
        """Each mutant changes one rule the model states; each must disagree with the build somewhere."""
        class WrongBucket(SizedGhostModel):
            def __init__(self, capacity, n):
                super().__init__(capacity, n + 1 if n else 0)

        class HandToTail(SizedGhostModel):
            def _evict(self):
                self.hand = None
                super()._evict()

        class FitOffByOne(SizedGhostModel):
            def access(self, key, size):
                return super().access(key, size if key in self.visited else size + 1)

        rng = random.Random(3)
        reqs = stream(rng, 3000, 40, 50)
        with tempfile.TemporaryDirectory(prefix="sized_trace_") as work:
            trace = Path(work) / "fixture.oracleGeneral.bin"
            write_trace(trace, reqs)
            got = {(c, n): run(BYTES, trace, c, f"ghost-fp-n={n}")["n_miss"] for c in (353, 1200) for n in (3, 17)}
        for mutant in (WrongBucket, HandToTail, FitOffByOne):
            differ = False
            for (c, n), want in got.items():
                model = mutant(c, n)
                differ |= sum(1 for k, s in reqs if not model.access(k, s)) != want
            self.assertTrue(differ, f"{mutant.__name__} is not caught")


if __name__ == "__main__":
    unittest.main()
