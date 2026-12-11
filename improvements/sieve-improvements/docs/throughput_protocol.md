# Concurrent throughput adaptation: protocol (frozen before any timed run)

**Fidelity label: laptop adaptation with an independent implementation. Not Figure 6.** The paper's Figure 6 used the authors' CacheLib prototype on a dual-socket 16-core Xeon (turbo off, pinned) with a cache of `4 x threads` GB and 1-16 threads. CacheLib could not be built here (see `figure6_cachelib_feasibility.md`), and this machine has 4 physical cores / 8 SMT threads and 23 GiB RAM. This study therefore tests only the *mechanism* behind the paper's scalability claim: a hit that merely sets a visited flag needs no queue lock, so SIEVE should lose less throughput to lock contention than LRU as threads are added. Absolute throughput numbers are not comparable with the paper's.

## 1. What is built

`throughput/cache_bench.cpp` (C++20, built by `scripts/build_throughput.sh`): one shared chained hash table with striped spinlocks and a preallocated node pool, and three policies on top of it.

* `lru_strict`: one global lock around every operation. The naive strict-LRU baseline.
* `lru_trylock`: a hit promotes only if the queue lock is free; otherwise promotion is skipped. A common optimization, and a stronger baseline than strict LRU. It is *our* version of an "optimized LRU"; it is not CacheLib's delayed-promotion LRU or TwoQ, and results must not be described as such.
* `sieve`: a hit takes only the bucket lock and sets an atomic visited flag (test-then-set); the queue lock is taken on misses only. Eviction follows Algorithm 1 (hand, wrap-around, visited bit cleared during the sweep). Node memory is a fixed pool, and a node is recycled only after it has been unlinked under the same bucket lock a reader holds, so a reader never touches a recycled node. Lock order is queue lock then bucket lock everywhere.

All three policies share the hash table, node layout, pool, key size (8 bytes), no value payload, and the miss-path code shape. There is no TTL, deletion or size awareness. This is deliberately minimal: its purpose is to isolate the promotion/locking difference, not to be a production cache.

## 2. Correctness gates (must pass before any timing is recorded)

`tests/test_throughput_harness.py`:

1. Single thread, replaying the same trace file, miss counts equal libCacheSim's LRU and SIEVE counters exactly at two capacities (`lru_trylock` equals LRU when uncontended).
2. 8-thread shared-key stress with end-of-run structural checks: queue links, size counter, node pool conservation, and that the hash table holds exactly the queued nodes (no duplicate or stale key).
3. A ThreadSanitizer build reports no data race on the same stress for all three policies.
4. Mutation check: a copy of SIEVE whose hit path skips the bucket lock is flagged by ThreadSanitizer (done during development).

## 3. Workload and settings (fixed now)

* Each thread replays its own stream of requests drawn from a finite-support Zipf distribution (alpha = 1.0, 1,000,000 objects, NumPy-free C++ `std::mt19937_64`, seed `42 + 1000003 * (thread + 1)`), mapped to a disjoint ID range per thread, as in the paper's protocol of disjoint-ID copies that scale both the working set and the cache.
* Cache capacity per thread: 100,000 objects (10% of the per-thread object count, "large") and 10,000 objects (1%, "small"). Total capacity is `threads x` that. The achieved miss ratio is reported for every run; policies can differ in miss ratio and therefore in miss-path load.
* Per thread: 2,000,000 untimed warm-up requests, then a barrier, then 4,000,000 timed requests. Throughput is total timed requests divided by the monotonic-clock time from barrier release to the last thread finishing.
* Threads: 1, 2, 4 (one per physical core) and 8 (SMT siblings in use; labeled "SMT, 4 cores x 2"). Pinning with `sched_setaffinity` in the order 0, 2, 4, 6, 1, 3, 5, 7 (siblings are 0-1, 2-3, 4-5, 6-7). 16-thread oversubscription is not run.
* Repetitions: 7 per (threads, capacity, policy) cell, as 7 full passes. Within each (pass, threads, capacity) block the three policies run in an order shuffled with a fixed seed, so slow drift does not favor one policy.
* No system setting is changed (governor, boost, SMT, swap, priorities). Before and after every run the driver records: 1-minute load average, whole-machine busy fraction over a 1 s sample just before the run (before our process starts, so it is background load), CPU frequency of the pinned cores, power-supply state, and the highest thermal-zone temperature. Governor and boost state are recorded once.

## 4. Analysis (fixed now)

* Per cell: median, minimum and maximum of the 7 repetitions, in millions of operations per second, plus the median achieved miss ratio.
* Scaling efficiency: median throughput at `T` threads divided by `T` times the median at 1 thread.
* SIEVE versus each LRU variant at each thread count: ratio of medians, with the range of the 7 per-pass ratios (each pass's SIEVE value over that pass's LRU value, since policies in a pass share conditions).
* All runs are reported. A second table restricts to runs whose recorded background busy fraction was below 25%; if few runs qualify this is stated rather than hidden. Because this laptop is shared and uncontrolled, conclusions are stated only where the direction is the same in the full and the quiet-only tables.
* No claim is made about 16 threads, about CacheLib, about other hardware, or about relative throughput beyond the mechanism.

## 5. Claims this study can and cannot support

It can show whether, in a minimal shared-table design on this laptop, removing the queue lock from the hit path changes how throughput scales with threads, and by how much, at two cache sizes. It cannot reproduce Figure 6, cannot say anything about CacheLib's optimizations (delayed promotion, TwoQ, refcounts), and cannot separate the effect of fewer lock acquisitions from cache-line traffic on the visited flag. SMT results at 8 threads are labeled separately because two threads share a core.

## Amendments

### Amendment 1 (2026-10-19): round 2 adds sharded designs; written after round 1 results, before any round-2 timing

Round 1 (168 runs, `runs.jsonl`, [report](throughput_report.md)) showed that no design scaled because all three share one lock on the miss path, and that "strict LRU" is a weak baseline. Round 2 adds the standard remedy and tests whether SIEVE's advantage survives it.

* **New designs:** `lru_sharded16` (strict LRU, 16 independent partitions) and `sieve_sharded16` (SIEVE, 16 partitions). A key's partition is the high 32 bits of its splitmix64 hash modulo 16 (the bucket index uses the low bits); each partition has its own table, node pool and locks, and capacity is split evenly (rounded up). Partitions change the policy slightly (per-partition capacity), so achieved miss ratios are reported. Correctness gates: with one partition the harness still equals libCacheSim exactly; with 4 and 16 partitions single-thread miss counts equal a composite of independent per-partition reference models using the same hash; 8-thread stress and ThreadSanitizer pass (`tests/test_throughput_harness.py`).
* **Plan:** all five designs (the three round-1 designs plus the two sharded ones), same workload, caches, thread counts, 7 interleaved passes with a fixed shuffle seed, new file `runs_round2.jsonl`. Round 1 numbers are kept and are not mixed with round 2 in any paired ratio, because every round-2 pass interleaves all five designs. The harness binary changed (the partition wrapper, run with one partition for the unsharded designs); round 2 uses it for all five, and the binary hash is recorded.
* **Analysis added:** SIEVE-sharded over LRU-sharded and over each unsharded design, ratios of medians with per-pass ranges, scaling efficiency for all five. Same all-runs and quiet-only tables.
* **Timing hygiene:** round 2 runs only when no other experiment of mine is running; background load is still recorded and reported, not controlled.

### Amendment 2 (2026-12-08, 04:50 MST): round 3, SIEVE + ghost and S3-FIFO (improvement protocol amendment 15, D1); written before any round-3 timing

* **Designs:** `sieve` (the round-2 binary's design), `sieve_ghost` (SIEVE plus a fingerprint table of 0.25·C entries,
  probed on a miss and written on an eviction, both under the queue lock) and `s3fifo` (the pinned build's S3-FIFO:
  small FIFO 0.10·C, exact-ID ghost 0.90·C, threshold 2, main FIFO with reinsertion, one lock). Gates passed before
  any timing (`tests/test_throughput_harness.py`, class `Amendment15D1Gates`): single-thread miss counts equal
  libCacheSim's on a Zipf fixture and on a Twitter sample, the structural stress test, and ThreadSanitizer.
* **Scaling plan:** the round-2 workload, caches (10,000 and 100,000 objects per thread) and thread counts (1, 2, 4,
  8; 16 is not possible on 4 cores / 8 SMT threads), 7 passes, each block's policy order shuffled with seed 20261208.
  New file `runs_round3.jsonl`; no ratio mixes rounds.
* **Cost runs (single thread, CPU 0):** two workloads with the same generator (uniform over 1,000,000 keys, 2M warm-up,
  4M timed requests): cache of 1,000,000 ("hit", 3.3% misses in a trial) and of 1,000 ("miss", 99.9% misses). Per pass,
  `seconds = hits·t_hit + misses·t_miss` is solved over the pair; median and range over 7 passes are reported, order
  shuffled with seed 20261209, file `costs_round3.jsonl`. The two caches differ in size, so the cache's own memory
  locality is not separated from the hit and miss paths; this is stated with the numbers.
* **Timing hygiene:** the runs start at 06:25 MST, when Kevin allowed other applications to be closed (video players
  excepted). All of my simulation runs are suspended (SIGSTOP) for the duration and resumed afterwards. VS Code stays
  open because this session runs in it, as do the desktop shell and system services. Background load is recorded per
  run and the quiet-run table (busy < 25% before the run) is reported beside the all-runs table.
* **Reporting:** throughput medians with min-max over passes, paired ratios `sieve_ghost/sieve`, `sieve_ghost/s3fifo`,
  `s3fifo/sieve`. No sentence about a cost advantage of either design is written unless these ratios support it;
  a result in which S3-FIFO is as fast or faster is reported as such.
