# When Do Ghosts Help SIEVE Remember? Re-admitting Recently Evicted Objects in Small Caches

<!--
Source-only note, not part of the PDF: the build is `python3 -B paper/build_paper.py`, which converts this
file to IEEEtran and compiles it with tectonic. Figures come from scripts that read only saved records.
Every number is re-derived by `scripts/verify_improvement_numbers.py`, which also fails on any placeholder.
-->

## Abstract

SIEVE evicts with one FIFO queue, one moving hand and one visited bit per object. We reproduced its published
results in the authors' simulator; after correcting a bias in our plot reading, our
SIEVE points on the six public traces of its Figure 4 lie within 0.0003 of the paper's. We then tested a *ghost*:
a table of 32-bit fingerprints of recently evicted objects (8.25 bits per cache slot) that re-admits a returning
object already marked visited. Two pre-registered tests that required a median gain failed. The first finalist
lost 4.5% on a Wikipedia trace; the smaller table's median gain at a 0.1% cache was +0.64%, below both rules. A
third test, of consistency rather than size, was written after those failures and run on 24 traces from five
new families. It passed: 46 of 48 cells gained, the worst lost 2.15%, and the median gains were
+0.83% and +1.73%. S3-FIFO's adaptive variant still has fewer misses than the ghost on most small-cache cells.
In one concurrent harness it runs 7-11% slower than SIEVE and 25-48% faster than S3-FIFO. A hand pinned near the queue head is common to traces where the ghost gains and where it
loses.

## 1. Introduction

When a cache is full, a miss forces an eviction. LRU moves an object to the front on every hit, which costs a
lock on the hit path. SIEVE instead sets a bit on a hit. On a miss, a hand walks from the tail toward the head
clearing bits and evicts the first object whose bit is clear; survivors stay where they are. The NSDI 2024 paper
reports the lowest miss ratio of ten algorithms on more than 45% of 1,559 traces, and twice the throughput of an
optimized LRU at sixteen threads [1].

Reproducing that paper, we found SIEVE's weak spot: in tiny caches it can miss more often than plain FIFO (six
Twitter clusters at a 0.1% cache). A ghost list, which remembers recent victims, is the classical answer [5], [6].
We asked a narrow question: if a returning victim is simply re-inserted with its visited bit set, so that it gets
the second trip through the queue that FIFO would have given it, when does SIEVE gain, when does it lose, and
what does it cost? The mechanism is not new. What we contribute is the evidence around it:

* A replication of the SIEVE paper's public-trace and synthetic results in the authors' simulator, including a
  measured correction of our own figure digitization (§4).
* A map of where SIEVE loses, to which online policy and by how much (§5).
* Three held-out tests of one mechanism, each fixed before its data was run, with a differential test against an
  independent model (§6, §7). The two tests that required a median gain failed; the consistency test passed.
* A direct measurement of where the hand evicts, which replaces the mechanism we had inferred (§8).
* The ghost's cost: throughput and per-request time in a concurrent harness, and byte miss ratio (§9).
* S3-FIFO, its adaptive variant and TwoQ on every cell we ran, and a cache-size sweep (§10).

## 2. Background and related work

**SIEVE and CLOCK.** SIEVE's visited bit is CLOCK's reference bit [14]. The difference is what SIEVE does *not*
do: CLOCK re-inserts a referenced object at the head when it clears the bit, while SIEVE moves the hand and leaves
the object in place. That is why a SIEVE hit needs no lock. The SIEVE paper notes that the algorithm is not scan
resistant [1, §7.2].

**Ghost lists.** ARC keeps two ghost lists to steer its adaptive split [5]. S3-FIFO keeps a ghost FIFO of evicted
IDs to send returning objects straight to its main queue [6]. TwoQ [11] and LIRS [8] reason about reuse distance.
TinyLFU gates admission on a frequency sketch [7]; LHD ranks objects by expected hit density [9]; CACHEUS [10] and
LeCaR [12] learn a mixture of experts online. The ghost tested here changes only the insertion bit, never the victim
choice or the queue order. Unlike S3-FIFO's, it re-admits into the same queue, not a separate main segment.

**SIEVE-G.** SIEVE-G [15] adds to SIEVE a FIFO of the last 0.25·C evicted IDs, where C is the cache size in
objects, and inserts a returning ID visited. It was frozen on six Twitter clusters and passed its pre-registered
rule on 29 held-out clusters (mean reduction against SIEVE +1.90% at a 0.1% cache, +0.45% at 10%). A 16-bit
fingerprint version failed at 10%, since 65,536 values cannot represent a large table. The design studied here
follows the proposal in [15]: 32-bit fingerprints, a table size declared with its memory cost in advance, and
held-out traces for each test.

## 3. Methodology

**Simulator and metric.** libCacheSim at the authors' pinned commit `0861f8261c37b8286a70449a1defb5a4749c72d2` [2], a
controlled-seed build, cold start, one thread, the full trace replayed. Object sizes are ignored except in §9.
Miss ratio is exact integer misses over requests. The headline metric is the reduction against SIEVE,
`(m_SIEVE − m_variant)/m_SIEVE`; positive means fewer misses.

**Cache sizes.** 0.1% and 10% of each trace's exact distinct-object count, which we check against the cold-start
bound (no miss ratio can fall below distinct objects over requests). Our first pass over the exploratory panel of
§10 used a wrong count; only its re-run at exact counts is reported.

**Protocol and held-out data.** Hypotheses, candidates, a whole-trace split (development, validation, held-out
test), metrics, decision rules and a resource budget were committed before any candidate ran. Later changes are
dated amendments committed before the run they affect. A *held-out* ("sealed") trace is one no variant had been
run on when the rule for its test was committed. Each held-out file's SHA-256 was recorded before it was used.

**Traces and policies.** Traces come from the public collection that accompanies [2], recorded at caches of the
kinds studied in [3] and [4]. @fig:fig4 shows SIEVE and the ten other policies of [1, Fig. 4], each as a reduction
from FIFO; §5 compares SIEVE with those ten plus FIFO, eleven others in all.

**Statistics.** Every median is given with a distribution-free order-statistic interval, resampling traces rather
than cells; with fewer than six values we give the minimum and maximum instead. Coverage is stated where it is not
95%.

## 4. Replication results

Table: Replication of [1]. Fig. 3 values for [1] are read off its plot; Fig. 4 values are extracted from the plot's vector coordinates and calibrated on the drawn tick marks. {#tab:repro}

| quantity | in [1] | ours, 10% cache | ours, 0.1% cache |
|---|---|---|---|
| Fig. 4: SIEVE reduction from FIFO, 3 Meta CDN traces | as ours | 0.037-0.060 | 0.019-0.035 |
| Fig. 4: SIEVE reduction from FIFO, 3 Wiki traces | as ours | 0.302-0.446 | 0.117-0.206 |
| Fig. 3: mean SIEVE reduction from FIFO, 54 Twitter clusters | 0.153 / 0.083 | 0.160 (47 clusters) | 0.093 (48) |
| Fig. 3: same, the 24 clusters of the second run only | | 0.150 | 0.0845 |
| Fig. 3: rank correlation of 11 policy means with [1] | | 0.991 | 0.982 |

![The six traces of [1, Fig. 4]: each of our reductions from FIFO (y) against the nearest dot of the paper's plot for the same dataset, cache size and policy (x). SIEVE is filled. CACHEUS, TinyLFU and LHD are the three open discrepancies.](fig4_scatter.pdf){#fig:fig4}

**Agreement.** We extracted the paper's Fig. 4 dots from the vector drawing in its PDF. Our first calibration fitted
values to the tick labels' centres. Those sit a constant 0.17 pt below the drawn tick marks on both panels, which
moved every extracted value up by 0.0017 (10% panel) and 0.0008 (0.1% panel). Calibrated on the tick marks, our
SIEVE points lie within 0.0003 of a paper dot (0.0019 with the label calibration), and ARC, LIRS, TwoQ, CLOCK, LRU,
B-LRU and Hyperbolic within 0.0007 (@fig:fig4). A second, independent run of the artifact, compared with its own
extraction, places 26 SIEVE points within 0.0001 of a dot; that extraction equals our tick-calibrated values. On the
Zipf workloads our miss ratios differ from the paper's by at most 0.0007 ([1, Fig. 8a], α = 1) and 0.0018
([1, Fig. 9a]). @tab:fig11 gives all 18 miss ratios printed in [1, Fig. 11]; ours equal them at two decimals.

Table: Miss ratios printed in [1, Fig. 11] (LRU / FIFO / SIEVE). Ours, from the artifact, are equal at two decimals in all 18. {#tab:fig11}

| Zipf α | 10% cache | 0.1% cache |
|---|---|---|
| 0.8 | 0.51 / 0.55 / 0.43 | 0.90 / 0.91 / 0.80 |
| 1.0 | 0.22 / 0.25 / 0.18 | 0.60 / 0.63 / 0.49 |
| 1.2 | 0.05 / 0.06 / 0.04 | 0.25 / 0.28 / 0.19 |

**Discrepancies.** Three policies differ by more than 0.003. CACHEUS (up to 0.039) seeds its generator from the
clock; over eight fixed seeds on `wiki_2019t` it spans 0.078-0.081 at 0.1% and 0.230-0.302 at 10%, where one seed
lands 0.0007 from the paper's dot, so a seed draw explains it (the largest cell, `wiki_2016u`, needs more memory than
we had). TinyLFU (0.012) is the snapshot build shipped with the artifact, not the paper's. LHD (0.0055) is
unexplained. The Twitter means are not comparable as sets: [1] averages 54 clusters, the second run 24 scaled copies,
and our union adds full traces and 1-in-10 and 1-in-100 samples. Sampling hides SIEVE's tiny-cache failure: cluster
50's reduction from FIFO at 0.1% is −0.012 and −0.080 from its 1-in-100 and 1-in-10 copies against −0.182 on the
full trace, where the 1-in-100 cache holds 26 objects. We therefore claim the ordering (rank correlations 0.991 and
0.982), not the means. Fig. 1 of [1] averages 1,559 traces, 82% of them proprietary; we do not compare it.

## 5. Where SIEVE leaves performance on the table

![How far SIEVE's miss ratio sits above the best of eleven other online policies, as a percentage of the best policy's miss ratio, per trace and cache size (one degenerate cell excluded). The axis is linear within ±1% and logarithmic outside. The bar is the median.](headroom.pdf){#fig:headroom}

@fig:headroom measures `(m_SIEVE − m_best)/m_best` against the other online policies. At the 0.1% cache some other
policy beats SIEVE on **40 of 42** non-degenerate cells; the median gap is +2.90% and 27 cells exceed 2%. The
largest is `twitter_cluster49`, where LHD misses roughly half as often (0.461 against 0.919). At 10% SIEVE is best
or tied on 14 of 40 cells, the median gap is +0.55%, and the largest is +24.57% (`twitter_cluster34`, LHD).

We computed Belady's offline optimum [13] only on the three Meta CDN traces, over a declared 20-million-request prefix
(public traces carry no next-access field). There SIEVE is 13.7-15.2% above Belady at 0.1% and 5.8-10.3% at 10%,
far more than its gap to any online policy. We make no claim about Belady on other traces.

## 6. The ghost and its verification

Table: Candidate mechanisms on development data. Each has an off setting that reproduces SIEVE exactly. {#tab:cand}

| parameter | mechanism | extra bits per slot |
|---|---|---|
| `ghost-fp=g` | direct-mapped table of `floor(g·C)` 32-bit fingerprints; a victim's fingerprint overwrites its bucket; a miss whose fingerprint is present is inserted visited and the entry is consumed | 33·g |
| `ghost-ratio=g` | exact FIFO of the last `g·C` evicted IDs (SIEVE-G) | ~64·g + hash |
| `ghost-adapt=lo:hi` | the usable part of the table moves between `lo` and `hi` with how often a ghost hit is followed by a real hit | as `ghost-fp` |
| `victim-k=k` | if the victim is remembered, take the next unvisited one that is not | 0 |
| `probation=a` | a FIFO of `floor(a·C)` objects in front of the queue; a hit there promotes the object visited | ≈ 65·a |

The fingerprint table is not a ring. A new entry overwrites whatever occupies its bucket, so an entry survives a
random number of evictions: often fewer than `g·C`, sometimes many more (§10).

**Verification.** An independent Python model, written from the protocol text, is compared with the C build after
**every** request on random streams, scans, loops and 63/64-bit IDs: hit result, queue order, hand, table contents
and segment. Each off setting must equal plain SIEVE, and six deliberately broken model copies must each be detected.
The test caught two defects in the C `probation` path before any study cell used it. The sized runs of §9 have their
own random-stream test against a sized model (180 cases, three mutants caught).

## 7. Three held-out tests

**Development and selection.** On the three Meta CDN traces the gain grows with the table, up to +2.38% at 10% with
a table four times the cache, at 132 bits per slot; on development Wiki it is positive up to a table of 1.0 and
negative beyond. Adaptive sizing returned about half the static gain, `victim-k` switched 21 victims in 19.4 million
evictions, and `probation` lost on every CDN cell (−0.4% to −3.1%). The finalist, frozen on development data, was
`ghost-fp=0.5`. The protocol's validation split (`wiki_2016u` and seven sampled Twitter clusters) was never run, and
the freeze did not record the omission. A second Wiki trace is the step most likely to have caught the failure below.

![Reduction against SIEVE on every held-out cell of the three tests. Test 1: the frozen 0.5 table and the 0.25 table it was compared with; tests 2 and 3: the unchanged 0.25 table. The axis is linear within ±1%.](heldout_tests.pdf){wide}{#fig:heldout}

**Test 1: the frozen finalist fails.** Rule A ("improves SIEVE") required a median ≥ +2.0% at 0.1%, a median ≥ 0 at
10%, a positive mean at both sizes, no cell below −2.0%, losses on at most a quarter of cells, and at most 8 extra
bits per slot or the true cost reported. Rule B (a narrow claim) required a median ≥ +1.0% and a positive mean at
0.1%, no cell below −3.0%, and fewer losing cells than cells where SIEVE trails the best other policy. The test set
was `twitter_cluster29_sample10`, `twitter_cluster41_sample10`, `wiki_2019u`, `tencent_photo1` and `tencent_photo2`.
The finalist gained a median +3.42% at 0.1%, but its mean at 10% was −0.415% and `wiki_2019u` at 10% lost 4.51%, so
it fails Rule A (conditions 3 and 4) and Rule B as worded (−4.51% against −3.0%). The rule script committed before
the run applied Rule B's bound to 0.1% cells only; under that reading the narrow claim would hold. We take the
protocol text as authoritative. The 0.25 table, run beside it as a sensitivity, met Rule B (worst cell −2.17%), but
choosing it after seeing the test is a choice made on test data, so it became the hypothesis for tests 2 and 3.
`twitter_cluster41` gained 14.1%, taking SIEVE from worse than FIFO (0.280 against 0.262) to better (0.241).

Table: Fate of re-admitted objects in the losing and the gaining Wiki trace (post hoc diagnostic build; each run reproduces the study binary's miss count exactly). Shares are of all re-admissions. {#tab:diag}

| trace, 10% cache, table | rel | redundant | rescued | wasted | κ |
|---|---|---|---|---|---|
| `wiki_2019u`, 0.5 | −4.51% | 13.9% | 31.6% | 53.4% | 1.06 |
| `wiki_2019u`, 0.25 | −2.17% | 11.9% | 35.8% | 50.8% | 1.12 |
| `wiki_2019t`, 0.5 | +1.63% | 15.9% | 31.2% | 48.3% | 0.30 |
| `wiki_2019t`, 0.25 | +1.61% | 15.1% | 35.6% | 46.7% | 0.16 |
| `twitter_cluster41`, 0.1%, 0.5 | +14.11% | 96.2% | 0.4% | 3.4% | n/a* |

**Why the Wiki trace loses.** A re-admitted object is *redundant* if it is hit before the hand first reaches it,
*rescued* if it is hit after the hand spent its extra lap on it, and *wasted* if it is evicted unhit. κ is the
number of other hits lost per wasted re-admission, (rescued − net hits gained)/wasted. Our pre-stated hypothesis,
that the losing cell has the fewest rescues per waste, is **not supported**: the two Wiki traces have similar ratios
(0.59 against 0.65 rescued per wasted at 0.5). They differ in κ: on `wiki_2019u` each wasted lap costs about one
other hit (κ ≈ 1.1), on `wiki_2019t` 0.16-0.30. *On Twitter 41 the ghost changes which objects the hand reaches, so
the counterfactual behind κ fails and we print no value; §8 measures that case directly.

**Test 2: the 0.25 table, 15 new traces.** Rules A and B unchanged, every cell counted: `wiki_2016u` (the unrun
validation trace), six 1-in-10 Twitter samples (clusters 2, 14, 19, 20, 22, 24) and eight CloudPhysics traces drawn
with a fixed seed. `wiki_2016u`'s SIEVE miss counts equal the replication's exactly (171,390,311 at 10%). The table
gained on 29 of 30 cells, and the one loss was `wiki_2016u` at 0.1% (−1.21%), inside both
bounds. The median was +0.64% at 0.1% [+0.41, +1.58] and +1.39% at 10% [+0.04, +2.52] (96.5% intervals), with means
+1.08% and +2.33%. Both rules fail on their first condition, the median at 0.1%.

**Test 3: consistency, 24 new traces.** Rules A and B ask for a median gain over mixed traces, but the ghost targets
one failure, so the median measures how many traces have that failure as much as how well it is repaired. We
therefore wrote Rule C, a consistency claim, *after* the two failures. To keep it from re-reading old data, it was
tested on traces no variant had been run on, drawn before download: the six reserve CloudPhysics traces of test 2,
six Alibaba and six Tencent block traces drawn with a fixed seed (files of 10 MB-1.5 GB with at least 100,000
objects; none fell below that floor), Twitter clusters 4 and 11 (1-in-10 samples) and metaStorage block traces 2-5.
Rule C passes only if at least 80% of cells gain, no cell is below −3.0%, at each size the median and its one-sided
95% order-statistic lower bound are positive, and no family median is below −1.0%.

Table: Test 3 (Rule C), `ghost-fp=0.25` against SIEVE, 24 traces. The lower bound is Rule C's one-sided 95% bound; the interval is two-sided (97.7%). {#tab:rulec}

| | 0.1% cache | 10% cache |
|---|---|---|
| median | +0.83% | +1.73% |
| one-sided lower bound | +0.51% | +0.06% |
| two-sided interval | [+0.50, +1.93] | [+0.02, +5.33] |
| mean | +1.60% | +2.70% |
| family medians (Alibaba, CloudPhysics, Tencent block, Twitter, metaStorage) | +1.11, +0.56, +2.62, +0.91, +0.50 | +5.14, +0.75, +2.51, +3.75, +0.00 |

**Rule C passes** (@tab:rulec): 46 of 48 cells gain. The two losses are `cloudphysics_w15` at 10% (−2.15%) and
`metastorage_block_traces_3` at 10% (−0.006%, 437 misses). On metaStorage at 10% the ghost has no effect: all four
cells are within a few hundred misses of SIEVE out of about 7 million. The claim that passed is consistency at a
fixed cost of 8.25 bits per slot. The size of the gain is no larger than in test 2.

## 8. Where the hand evicts

Table: Victims by position, for SIEVE and the ghost (0.25 table): share of evictions taken from the newest 1% and 10% of the queue, mean rank from the head (0 = newest), and share of victims never hit while cached. Each run reproduces the study binary's miss count exactly. {#tab:hand}

| trace, cache | policy | newest 1% | newest 10% | mean rank | never hit |
|---|---|---|---|---|---|
| Twitter 50 (full), 0.1% | SIEVE | 63.4% | 72.6% | 0.18 | 89.3% |
| | ghost | 1.2% | 9.3% | 0.66 | 65.2% |
| Twitter 41 (1-in-10), 0.1% | SIEVE | 30.5% | 30.6% | 0.58 | 31.6% |
| | ghost | 0.2% | 0.4% | 0.86 | 1.8% |
| `wiki_2019t`, 10% | SIEVE | 7.9% | 45.1% | 0.15 | 94.3% |
| | ghost | 3.7% | 34.3% | 0.19 | 90.3% |
| `wiki_2019u`, 10% | SIEVE | 19.6% | 92.0% | 0.05 | 96.2% |
| | ghost | 5.9% | 50.1% | 0.13 | 89.9% |
| `tencent_photo1`, 0.1% | SIEVE | 14.9% | 53.7% | 0.15 | 94.7% |
| | ghost | 2.7% | 23.7% | 0.27 | 91.4% |

A diagnostic build records, at every eviction, the victim's rank from the head, kept exactly with a Fenwick tree
over insertion order. Before the runs we predicted that on the traces where the ghost gains most (Twitter 50 and
41) SIEVE takes a large share of victims from the newest 1% of the queue and the ghost lowers it, and that on
`wiki_2019u` the share is small under both. The first half is supported (@tab:hand): SIEVE takes 63% and 31% of its
victims from the newest 1%, and the ghost cuts that to about 1%; on `tencent_photo1`, where the ghost gains 3.2%, it
cuts 15% to 3%. The second half is **not**: on `wiki_2019u` SIEVE
takes 20% of victims from the newest 1% and 92% from the newest 10%, its hand sits closer to the head than on any
Twitter trace, and the ghost moves it away, yet the trace loses. A hand pinned near the head is therefore common to
gaining and losing traces. What differs is whether the objects it evicts would have returned: on `wiki_2019u` 96% of
SIEVE's victims are never hit while cached, so freeing them early is mostly right, and protecting them costs other
hits (κ ≈ 1.1, §7). The ghost helps where young victims return; the hand's position alone does not say which case
holds.

## 9. Cost: throughput, per-request time and bytes

**Throughput.** We extended the concurrent harness used for the replication's throughput adaptation with SIEVE plus
the ghost (the table probed on a miss and written on an eviction, both under the queue lock) and with S3-FIFO as in
the pinned build (one lock). Before any timing, single-thread miss counts equalled libCacheSim's on a Zipf fixture
and a Twitter sample, an 8-thread stress test passed and ThreadSanitizer was clean. The machine has 4 cores and 8
hardware threads, so we run 1, 2, 4 and 8 threads (not 16), 7 passes in shuffled order, with other applications
closed or paused. Every run started with background load below 25%. With 100,000 objects per thread, the ghost runs at
0.93× SIEVE's throughput at one thread and 0.90× at eight; with 10,000, at 0.89× and 0.93×. Against S3-FIFO it runs
at 1.48× and 1.25× (1.36× and 1.26× at 10,000). These ratios compare our one-lock ports in one harness and say
nothing about other implementations. Solving each pass's hit-heavy and miss-heavy runs for per-request times gives,
at one thread, 98, 99 and 120 ns per hit and 38, 39 and 86 ns per miss for SIEVE, the ghost and S3-FIFO (medians of 7
passes). The hit-heavy cache holds 1,000,000 objects and the miss-heavy one 1,000, so each time includes that cache's
memory locality: the times compare designs within a column, not hits with misses. In this solve the ghost adds
under 1 ns per request, but it costs 7-11% of throughput in the scaling runs; we did not isolate where that
difference comes from. We expected no hit-path difference between the SIEVE designs, and found none; S3-FIFO's hit,
which only increments a small counter, was 21 ns slower in our port.

**Byte miss ratio.** With object sizes, the table needs a size in entries, not bytes: `ghost-fp-n=N` with
`N = floor(0.25·B/S)`, where B is the cache in bytes and S the mean size of distinct objects (first-seen size). We
ran SIEVE, the ghost, S3-FIFO and S3FIFOd at 0.1% and 10% of each trace's footprint bytes. No request on these traces
is larger than the cache, so no ghost entry is lost to a refused insert. The ghost reduces byte misses on 7 of these 8 cells (@tab:bytes); the exception is `wiki_2019t` at 0.1%
(−0.25% bytes, +0.28% objects). Its byte and object reductions differ by at most 0.53 points except on
`wiki_2019u` at 10%, where it gains +0.85% in bytes and +2.02% in objects, unlike the object-count cache of test 1
(−2.17% for this table). At 10%, S3FIFOd has more byte misses than SIEVE on `tencent_photo1` (−5.14%),
`tencent_photo2` (−4.25%) and `wiki_2019u` (−2.22%), where the ghost gains 0.85-0.88%; at 0.1%, S3-FIFO has fewer
byte misses than the ghost on all four traces and S3FIFOd on three.

Table: Byte and object miss reduction against SIEVE (%), caches sized at 0.1% and 10% of each trace's footprint bytes; ghost table `N = floor(0.25·B/S)` entries. Each cell is byte / object. {#tab:bytes}

| trace | cache | ghost | S3-FIFO | S3FIFOd |
|---|---|---|---|---|
| `wiki_2019t` | 0.1% | −0.25 / +0.28 | +0.69 / +0.82 | −0.43 / +0.28 |
| `wiki_2019t` | 10% | +1.54 / +1.01 | +1.36 / +0.68 | +2.40 / +1.65 |
| `wiki_2019u` | 0.1% | +0.14 / +0.11 | +1.57 / +3.52 | +1.00 / +2.63 |
| `wiki_2019u` | 10% | +0.85 / +2.02 | +0.51 / +1.38 | −2.22 / −4.18 |
| `tencent_photo1` | 0.1% | +2.51 / +2.83 | +3.11 / +3.34 | +3.24 / +3.68 |
| `tencent_photo1` | 10% | +0.88 / +0.86 | +0.33 / +0.58 | −5.14 / −5.14 |
| `tencent_photo2` | 0.1% | +2.48 / +2.79 | +3.00 / +3.24 | +3.19 / +3.64 |
| `tencent_photo2` | 10% | +0.87 / +0.81 | +0.29 / +0.52 | −4.25 / −4.25 |

On the three Meta CDN traces the 32-bit size field holds its maximum on at least 0.1% of requests, so their byte miss ratios rest on sizes
the trace cannot represent; we report them separately in the artifact and draw no conclusion from them.

## 10. Against S3-FIFO and across cache sizes

**Matched capacity on every cell.** S3-FIFO [6] and its authors' adaptive variant S3FIFOd ship in the pinned
artifact. We ran both, and TwoQ, at the same capacity on every earlier cell (development, tests 1-2 and the panel,
100 cells) and on test 3. On test 3, the ghost has fewer misses than S3FIFOd on 1 of 24 cells at 0.1% and 13 of 24 at
10%, and fewer than S3-FIFO on 9 and 15 of 24. S3FIFOd never loses to SIEVE at 0.1% on test 3 (worst +0.05%).
Over the 100 earlier cells the ghost has fewer misses than S3FIFOd on 7 of 50 cells at 0.1% and 11 of 50 at 10% (median gaps −0.57% and −0.63%, both intervals below zero), than S3-FIFO on 14 and 22, and than TwoQ on 21 and 35. Unlike on test 3, S3FIFOd does lose to SIEVE there, on 3 cells at 0.1% (worst −6.17%) and 7 at 10% (worst −8.90%, `wiki_2019u`). The ghost does not beat S3-FIFO's adaptive variant on miss ratio; at
equal metadata it is the cheaper change to SIEVE (S3-FIFO's ghost holds 0.9·C IDs), and in our harness it is the
faster of the two (§9).

S3-FIFO's default can fail at small caches: on `twitter_cluster26` at 0.1% (12,231 objects) it reads 0.1474 against
SIEVE's 0.1013 (−45%). Raising its small queue to 0.50 gives 0.0934, but the same setting costs 22.6% on
`twitter_cluster53` and 15.1% on `wiki_2019t`; the adaptive variant loses only 3.5% there. Both S3-FIFO and the ghost
are sensitive to one parameter: the ghost's is its table size (on `wiki_2019u` the 10% loss grows from −2.17% to
−8.09% as the table grows from 0.25 to 1.0).

![Median reduction against SIEVE over nine traces as the cache grows from 0.1% to 10% of distinct objects, with order-statistic intervals. FIFO is off the scale below.](size_sweep.pdf){#fig:sweep}

**Cache-size sweep.** On nine traces (full Twitter clusters 26, 45 and 50, `tencent_photo1`, `wiki_2019u`, two FIU
and two MSR traces) we ran SIEVE, FIFO, the ghost, S3-FIFO and S3FIFOd at 0.1, 0.5, 1, 2, 5 and 10% (@fig:sweep).
The ghost's median gain is +3.19% at 0.1% and +3.44% at 0.5%,
then between +0.75% and +1.58% from 1% to 10%. It loses on 6 of 54 cells, four of them `wiki_2019u` from 1% up
(worst −2.53% at 5%). S3-FIFO's and S3FIFOd's medians are larger than the ghost's at every size up to 5% (+6.09%
and +5.37% at 0.5%); at 10% the three medians lie within 0.3 points (+1.08%, +0.80%, +0.93%). Per cell, the ghost
has fewer misses than S3-FIFO on 14 of 54 and than S3FIFOd on 11, mostly at 5% and 10% (10 and 7 of 18). On
`wiki_2019u` all three lose from 1% up, the ghost least (−2.17% at 10% against −6.08% and −8.90%).

**Exploratory: a panel and the retention policy.** These results were not held out from the choice of the 0.25 table
and are descriptive. A panel of every MSR (12) and FIU (8) trace in the public collection, plus one metaStorage
trace, was declared after test 1 with a family rule weaker than Rules A and B. At exact cache sizes the 0.25 table
lost on none of the 42 cells; the median over all 21 traces was +2.37% at 0.1% [+0.58, +6.01] and +1.14% at 10%
[+0.08, +8.80] (97.3%). Several FIU caches at 0.1% hold only 45-196 objects. On the same panel the retention policy
mattered: at equal size, the fingerprint table and an exact FIFO of IDs differ by more than half a point on 16 of 42
cells, the fingerprints winning 13. The largest difference is `fiu_webmail` at 10% (+37.7% against +11.5%): the
fingerprint table keeps some victims far longer than a FIFO of the same size.

## 11. Discussion and limitations

**What the evidence supports.** Re-admitting returning victims visited, at 8.25 bits per slot, improved SIEVE
consistently on traces never used before: on 46 of 48 cells of test 3 and 29 of 30 of test 2, with a worst loss of
2.2%. The typical gain is small (medians under 2% at both sizes), and the large gains come from traces where SIEVE
evicts objects that return soon, such as Twitter 41 (+14.1%). The rule that passed was written after two rules that
demanded a larger median gain had failed; we report all three.

**What it does not support.** The ghost is not a general improvement in the sense of Rules A and B, and on miss ratio
it does not reach S3FIFOd. The Wiki loss was not predicted, our pre-stated explanation for it was wrong (§7), and
half of our hand-position prediction failed (§8). Larger tables buy little and can cost: the development median at
0.1% rises from +0.31% at 0.25 to +0.85% at 4.0, while the 10% loss on `wiki_2019u` grows with the table.

**Errors that bear on validity.** We skipped the protocol's validation step and froze the finalist from a
development set with one Wiki trace (§7). The panel's first cache sizes came from the wrong count (§3). Our
digitization of [1, Fig. 4] was biased by 0.0017 until we calibrated on tick marks (§4). Each was found by
recomputing from saved records; the artifact's errata list every correction.

**Limitations.** Simulation, apart from the harness of §9; one machine with 8 hardware threads; the Twitter clusters
in tests 1-3 are 1-in-10 samples, which can hide SIEVE's tiny-cache failure (§4) and so understate the ghost's gain;
the full Twitter 41 trace was not available; byte results on Meta CDN are unusable (§9); LHD and CACHEUS on
`wiki_2016u` remain unexplained.

**Future work.** A switch that turns the ghost off where its re-admissions are wasted: the shares a running cache
can count are nearly equal on the losing and the gaining Wiki trace (@tab:diag), so a switch would have to estimate
plain SIEVE's misses online, for example on sampled keys. A retention policy chosen on purpose, since the
fingerprint table's long-tailed retention beat exact recall on 13 of 16 differing cells.

## 12. Conclusion

A ghost that re-admits recently evicted objects as visited is a small, fixed-cost change to SIEVE. In three
held-out tests it failed the two rules that demanded a median gain and passed the consistency rule: on 24 new traces
it gained on 46 of 48 cells and lost at most 2.2%, with median gains of +0.83% and +1.73%. It helps where SIEVE
evicts objects that return soon, which a hand pinned near the head does not by itself identify. It does not reach
S3-FIFO's adaptive variant on miss ratio. It costs 7-11% of SIEVE's throughput in our harness and runs 25-48%
faster than our port of S3-FIFO.

## Acknowledgments

Generative AI assistants were used substantially in this work: to write and review analysis, test and plotting
code, to draft and edit text, and to cross-check reported numbers against saved records. The authors reviewed
all of it and are responsible for every claim. Every number in this paper is re-derived from saved simulator
records by a script in the artifact, which, with the code, protocol and all run records, will be released on
acceptance.

## References

1. Y. Zhang, J. Yang, Y. Yue, Y. Vigfusson, K. V. Rashmi. *SIEVE is Simpler than LRU: an Efficient Turn-Key
   Eviction Algorithm for Web Caches.* NSDI 2024.
2. Y. Zhang, J. Yang, Y. Yue, Y. Vigfusson, K. V. Rashmi. *Artifact of "SIEVE is Simpler than LRU"* (libCacheSim),
   github.com/cacheMon/NSDI24-SIEVE, commit `0861f82`, 2024.
3. J. Yang, Y. Yue, K. V. Rashmi. *A Large Scale Analysis of Hundreds of In-memory Cache Clusters at Twitter.*
   OSDI 2020.
4. B. Berg, D. S. Berger, S. McAllister, I. Grosof, S. Gunasekar, J. Lu, M. Uhlar, J. Carrig, N. Beckmann,
   M. Harchol-Balter, G. R. Ganger. *The CacheLib Caching Engine: Design and Experiences at Scale.* OSDI 2020.
5. N. Megiddo, D. S. Modha. *ARC: A Self-Tuning, Low Overhead Replacement Cache.* FAST 2003.
6. J. Yang, Y. Zhang, Z. Qiu, Y. Yue, K. V. Rashmi. *FIFO Queues are All You Need for Cache Eviction.* SOSP 2023.
7. G. Einziger, R. Friedman, B. Manes. *TinyLFU: A Highly Efficient Cache Admission Policy.* ACM Transactions on
   Storage 13(4), 2017.
8. S. Jiang, X. Zhang. *LIRS: An Efficient Low Inter-reference Recency Set Replacement Policy to Improve Buffer
   Cache Performance.* SIGMETRICS 2002.
9. N. Beckmann, H. Chen, A. Cidon. *LHD: Improving Cache Hit Rate by Maximizing Hit Density.* NSDI 2018.
10. L. V. Rodriguez, F. Yusuf, S. Lyons, E. Paz, R. Rangaswami, J. Liu, M. Zhao, G. Narasimhan. *Learning Cache
    Replacement with CACHEUS.* FAST 2021.
11. T. Johnson, D. Shasha. *2Q: A Low Overhead High Performance Buffer Management Replacement Algorithm.* VLDB 1994.
12. G. Vietri, L. V. Rodriguez, W. A. Martinez, S. Lyons, J. Liu, R. Rangaswami, M. Zhao, G. Narasimhan. *Driving
    Cache Replacement with ML-based LeCaR.* HotStorage 2018.
13. L. A. Belady. *A Study of Replacement Algorithms for a Virtual-Storage Computer.* IBM Systems Journal 5(2), 1966.
14. F. J. Corbató. *A Paging Experiment with the Multics System.* In *In Honor of Philip M. Morse*, MIT Press,
    1969 (MIT Project MAC report MAC-M-384, 1968).
15. K. Arthur, U. Umurangamirwa. *SIEVE-G: A Ghost List for SIEVE's Tiny-Cache Failures.* Unpublished pre-registered
    study, 2026.
