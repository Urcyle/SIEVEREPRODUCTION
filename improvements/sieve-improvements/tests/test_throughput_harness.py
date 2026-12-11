"""Correctness of the concurrent harness: differential vs libCacheSim, invariants, TSAN stress."""

import json
import random
import struct
import subprocess
import unittest
from pathlib import Path

from collections import OrderedDict

from sieve_repro.core import SieveReference, parse_counters

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "build/throughput/cache_bench"
TSAN = ROOT / "build/throughput/cache_bench_tsan"
SIM = ROOT / "build/counter-sim/bin/cachesim"
TRACE = ROOT / "data/zipf/first_slice_m10000_n1000000_a1_seed42.oracleGeneral"


def bench(binary, *args, timeout=300):
    done = subprocess.run([str(binary), *args], capture_output=True, text=True, timeout=timeout)
    return done.returncode, (json.loads(done.stdout) if done.stdout.strip() else None), done.stderr


def simulator_misses(policy, capacity, tmp):
    done = subprocess.run([str(SIM), str(TRACE), "oracleGeneral", policy, str(capacity),
                           "--ignore-obj-size", "1", "--num-thread", "1", "--warmup-sec", "-1"],
                          cwd=tmp, capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-400:]
    return next(parse_counters(l) for l in done.stdout.splitlines() if l.startswith("SIEVE_COUNTERS"))


class HarnessTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BENCH.is_file() and TSAN.is_file(), "build with scripts/build_throughput.sh")

    def test_single_thread_matches_libcachesim_exactly(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for capacity in (10, 1000):
                for ours, theirs in (("lru_strict", "lru"), ("lru_trylock", "lru"), ("sieve", "sieve")):
                    code, result, err = bench(BENCH, "--policy", ours, "--threads", "1", "--trace", str(TRACE),
                                              "--capacity-per-thread", str(capacity), "--warmup", "0",
                                              "--requests", "1000000", "--check")
                    self.assertEqual(code, 0, err)
                    expected = simulator_misses(theirs, capacity, tmp)
                    self.assertEqual(result["timed_requests"], expected["n_req"])
                    self.assertEqual(result["timed_misses"], expected["n_miss"], (ours, capacity))

    def test_multithread_shared_key_stress_keeps_structure_and_accounting(self):
        for policy in ("lru_strict", "lru_trylock", "sieve"):
            code, result, err = bench(BENCH, "--policy", policy, "--threads", "8", "--shared-keys",
                                      "--capacity-per-thread", "64", "--objects-per-thread", "3000",
                                      "--warmup", "50000", "--requests", "300000", "--check")
            self.assertEqual(code, 0, (policy, err, result))
            self.assertTrue(result["structure_ok"])
            self.assertEqual(result["timed_requests"], 8 * 300000)
            self.assertLessEqual(result["timed_misses"], result["timed_requests"])

    def test_threadsanitizer_reports_no_data_race(self):
        for policy in ("lru_strict", "lru_trylock", "sieve"):
            code, result, err = bench(TSAN, "--policy", policy, "--threads", "4", "--shared-keys",
                                      "--capacity-per-thread", "32", "--objects-per-thread", "400",
                                      "--warmup", "5000", "--requests", "20000", "--check", timeout=600)
            self.assertEqual(code, 0, (policy, err[-1500:]))
            self.assertNotIn("WARNING: ThreadSanitizer", err)

    def test_disjoint_key_mode_miss_ratio_is_consistent_across_policies_at_one_thread(self):
        results = {}
        for policy in ("lru_strict", "sieve"):
            code, result, err = bench(BENCH, "--policy", policy, "--threads", "1", "--capacity-per-thread", "2000",
                                      "--objects-per-thread", "20000", "--warmup", "20000", "--requests", "200000",
                                      "--check")
            self.assertEqual(code, 0, err)
            results[policy] = result["timed_misses"] / result["timed_requests"]
        self.assertTrue(0.05 < results["sieve"] < 0.95 and 0.05 < results["lru_strict"] < 0.95)

    def test_trace_mode_requires_one_thread_and_bad_policy_fails(self):
        code, _, _ = bench(BENCH, "--policy", "sieve", "--threads", "2", "--trace", str(TRACE))
        self.assertNotEqual(code, 0)
        code, _, _ = bench(BENCH, "--policy", "bogus")
        self.assertNotEqual(code, 0)


def splitmix(x):
    mask = (1 << 64) - 1
    x = (x + 0x9E3779B97F4A7C15) & mask
    x = ((x ^ (x >> 30)) * 0xBF58476D1CE4E5B9) & mask
    x = ((x ^ (x >> 27)) * 0x94D049BB133111EB) & mask
    return x ^ (x >> 31)


class LruModel:
    def __init__(self, capacity):
        self.capacity, self.items = capacity, OrderedDict()

    def access(self, key):
        if key in self.items:
            self.items.move_to_end(key)
            return True
        if len(self.items) == self.capacity:
            self.items.popitem(last=False)
        self.items[key] = None
        return False


class ShardedTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BENCH.is_file() and TSAN.is_file(), "build with scripts/build_throughput.sh")

    def test_sharded_single_thread_equals_composite_of_independent_models(self):
        import tempfile
        rng = random.Random(11)
        keys = [min(int(rng.paretovariate(0.9)), 400) + rng.choice([0, 2**40]) for _ in range(40000)]
        with tempfile.TemporaryDirectory() as tmp:
            trace = Path(tmp) / "t.oracleGeneral"
            trace.write_bytes(b"".join(struct.pack("<IQIq", i, k, 1, -2) for i, k in enumerate(keys, 1)))
            for shards, capacity in ((1, 20), (4, 40), (16, 160)):
                per = -(-capacity // shards)  # ceil: each shard gets ceil(total / shards)
                for policy, model in (("sieve", SieveReference), ("lru_strict", LruModel)):
                    models = [model(per) for _ in range(shards)]
                    expected = sum(not models[(splitmix(k) >> 32) % shards].access(k) for k in keys)
                    code, result, err = bench(BENCH, "--policy", policy, "--threads", "1", "--trace", str(trace),
                                              "--capacity-per-thread", str(capacity), "--shards", str(shards),
                                              "--warmup", "0", "--requests", str(len(keys)), "--check")
                    self.assertEqual(code, 0, err)
                    self.assertEqual(result["timed_misses"], expected, (policy, shards, capacity))

    def test_sharded_multithread_stress_and_threadsanitizer(self):
        for policy in ("lru_strict", "sieve"):
            code, result, err = bench(BENCH, "--policy", policy, "--threads", "8", "--shards", "16", "--shared-keys",
                                      "--capacity-per-thread", "64", "--objects-per-thread", "3000",
                                      "--warmup", "50000", "--requests", "300000", "--check")
            self.assertEqual(code, 0, (policy, err, result))
            code, result, err = bench(TSAN, "--policy", policy, "--threads", "4", "--shards", "4", "--shared-keys",
                                      "--capacity-per-thread", "32", "--objects-per-thread", "400",
                                      "--warmup", "5000", "--requests", "20000", "--check", timeout=600)
            self.assertEqual(code, 0, (policy, err[-1500:]))
            self.assertNotIn("WARNING: ThreadSanitizer", err)

    def test_zero_shards_is_rejected(self):
        code, _, _ = bench(BENCH, "--policy", "sieve", "--shards", "0")
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()


STUDY = ROOT / "build/sieve-improve/bin/cachesim"
# The local data/ link points at the trace drive (not published); TRACES_CALIB overrides it.
REAL = Path(__import__("os").environ.get(
    "TRACES_CALIB", ROOT / "data/twitter_sample100_calib/cluster50.oracleGeneral.sample100.zst"))


class Amendment15D1Gates(unittest.TestCase):
    """Gates for the two policies added by amendment 15 (D1), run before any timing is recorded."""

    def setUp(self):
        self.assertTrue(BENCH.is_file() and TSAN.is_file() and STUDY.is_file())

    def study_misses(self, trace, policy, capacity, params, tmp):
        cmd = [str(STUDY), str(trace), "oracleGeneral", policy, str(capacity), "--ignore-obj-size", "1",
               "--num-thread", "1", "--warmup-sec", "-1"]
        if params:
            cmd += ["--eviction-params", params]
        done = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        return next(parse_counters(l) for l in done.stdout.splitlines() if l.startswith("SIEVE_COUNTERS"))["n_miss"]

    def check_equal(self, trace, capacities):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            for capacity in capacities:
                for ours, theirs, params in (("sieve_ghost", "sieve", "ghost-fp=0.25"), ("s3fifo", "s3fifo", None),
                                             ("sieve", "sieve", None)):
                    code, result, err = bench(BENCH, "--policy", ours, "--threads", "1", "--trace", str(trace),
                                              "--capacity-per-thread", str(capacity), "--warmup", "0",
                                              "--requests", "100000000", "--check")
                    self.assertEqual(code, 0, err)
                    self.assertTrue(result["structure_ok"], result)
                    self.assertEqual(result["timed_misses"], self.study_misses(trace, theirs, capacity, params, tmp),
                                     (str(trace), ours, capacity))

    def test_single_thread_equals_libcachesim_on_zipf(self):
        self.check_equal(TRACE, (10, 1000, 2500))

    @unittest.skipUnless(REAL.is_file(), "Twitter cluster 50 sample needs the trace drive")
    def test_single_thread_equals_libcachesim_on_twitter_prefix(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "c50.oracleGeneral"
            with open(raw, "wb") as out:
                subprocess.run(["zstd", "-dcq", str(REAL)], stdout=out, check=True)
            self.check_equal(raw, (265, 2652))

    def test_multithread_shared_key_stress(self):
        for policy in ("sieve_ghost", "s3fifo"):
            code, result, err = bench(BENCH, "--policy", policy, "--threads", "8", "--shared-keys",
                                      "--capacity-per-thread", "64", "--objects-per-thread", "3000",
                                      "--warmup", "50000", "--requests", "300000", "--check")
            self.assertEqual(code, 0, (policy, err, result))
            self.assertTrue(result["structure_ok"])

    def test_threadsanitizer_reports_no_data_race(self):
        for policy in ("sieve_ghost", "s3fifo"):
            code, result, err = bench(TSAN, "--policy", policy, "--threads", "4", "--shared-keys",
                                      "--capacity-per-thread", "32", "--objects-per-thread", "400",
                                      "--warmup", "5000", "--requests", "20000", "--check", timeout=600)
            self.assertEqual(code, 0, (policy, err[-1500:]))
            self.assertNotIn("WARNING: ThreadSanitizer", err)
