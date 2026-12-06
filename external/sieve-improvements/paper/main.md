# Ghosts Help SIEVE Remember: Cheap Re-admission of Recently Evicted Objects for Small Caches

<!--
Source-only note, not part of the PDF: the build is `python3 -B paper/build_paper.py`, which converts this
file to IEEEtran and compiles it with tectonic. Figures come from `scripts/improvement_figures_v2.py`, which
reads only saved records. Corrections made on 2026-12-06 are listed in `docs/review_20261206_errata.md`.
-->

## Abstract

SIEVE evicts with one FIFO queue, one moving hand and one visited bit per object. We reproduced its published
results in the authors' simulator: on the six public Meta CDN and Wiki traces of its Figure 4 our SIEVE points lie
within 0.002 of the paper's, the ordering of eleven policies on Twitter matches (rank correlation 0.99 and 0.98),
and its synthetic and printed miss ratios are reproduced. We then asked whether one cheap addition can recover the miss ratio it
leaves on the table. The addition we study is a *ghost*: a bounded memory of recently evicted object IDs, so that
an object that returns soon after eviction is re-inserted already marked visited. An earlier pre-registered study
(SIEVE-G, an exact-ID ghost of 0.25 times the cache) passed its own rule on 29 held-out Twitter clusters. This
paper re-tests the idea with a direct-mapped table of 32-bit fingerprints, under a stricter protocol frozen before
any evaluation.

The confirmatory result is negative. The finalist frozen on development data, a table of 0.5 times the cache,
fails the main pre-declared rule on five sealed traces, because one Wikipedia trace loses 4.5% at the 10% cache.
It also fails the narrow rule as worded, although the rule script committed before the seal applies a narrower
reading under which it would pass. The
development Wiki trace had gained 1.6% at the same setting, so the failure was not foreseen. Among the sizes
measured on the sealed traces only 0.25 would meet the narrow rule, and we report that as exploratory. A later
panel of 21 traces from families the SIEVE paper never used, named in advance and re-run at exact cache sizes after
we found a sizing error in our first pass, supports it: no losses, a median gain of +9.1% on university web caches
and +1.3% on enterprise storage at a 0.1% cache (one storage trace gains only 6 misses), and +1.1% at a 10% cache. Where SIEVE trails the best online
policy by a modest margin the ghost closes 76-83% of the gap. Elsewhere it closes 3-53%, and on one trace it widens
the gap. The fingerprint table is not the same policy as an exact FIFO ghost: the two agree on most cells but differ
by up to 26 points. We report the negatives and our own errors in full, because they are what a reader needs in
order to trust the positive results.

## 1. Introduction

When a cache is full, a miss forces an eviction. LRU moves an object to the front on every hit, which costs a
lock on the hit path. SIEVE instead sets a bit on a hit. On a miss, a hand walks from the tail toward the head
clearing bits, and evicts the first object whose bit is clear; survivors stay where they are. The NSDI 2024 paper
reports the lowest miss ratio of ten algorithms on more than 45% of 1,559 traces, and twice the throughput of an
optimized LRU at sixteen threads [1].

Our reproduction found the weak spot that motivates this work. When few objects are visited, the hand sits next
to the head, and a newly inserted object can be evicted before its second request arrives. In tiny caches this
happens constantly: on six Twitter clusters SIEVE misses more often than plain FIFO at a 0.1% cache. A ghost
targets exactly that failure. It remembers the IDs of recent victims, and an ID that comes back is re-admitted
already visited, so it receives the extra trip through the queue that FIFO would have given it.

This paper makes five contributions:

* A replication of the SIEVE paper's public-trace and synthetic results in the authors' own simulator, with
  paper values and ours reported separately and every discrepancy explained (§4).
* A measured map of where SIEVE loses, to which policy and by how much, against eleven online policies and
  against Belady's offline optimum (§5).
* A pre-registered re-test of the ghost, with a per-request differential test against an independent model, off
  controls, and mutants showing that the test can fail (§6). It yields a negative confirmatory verdict for the
  frozen finalist, which we report as such (§8).
* A 21-trace generalization panel from four families outside the SIEVE paper, pre-declared and re-run at exact
  cache sizes (§9), and a head-to-head of the exact and fingerprint ghosts showing they are two different
  retention policies (§10).
* A comparison with S3-FIFO and TwoQ in the same simulator, including S3-FIFO's own parameter sweep (§11).

## 2. Background and related work

**SIEVE and CLOCK.** SIEVE's visited bit is CLOCK's reference bit [14]. The difference is what SIEVE does *not*
do: CLOCK re-inserts a referenced object at the head when it clears the bit, while SIEVE moves the hand and leaves
the object in place. That is why a SIEVE hit needs no lock. The SIEVE paper notes that the algorithm is not scan
resistant [1, §7.2].

**Ghost lists.** Remembering the identities of evicted objects is a classical device. ARC keeps two ghost lists to
steer its adaptive split [5]. S3-FIFO keeps a ghost FIFO of fingerprints to decide which misses go straight to its
main queue [6]. TwoQ [11] and LIRS [8] reason about reuse distance instead. TinyLFU gates admission on a
frequency sketch [7]. LHD ranks objects by their expected hit density [9]. CACHEUS [10] and its predecessor
LeCaR [12] learn a mixture of simple experts online. Our ghost differs from ARC's in that it changes only the
insertion bit, never the victim choice or the queue order, so SIEVE's hit path is untouched. It differs from
S3-FIFO's in that a returning object re-enters the same SIEVE queue rather than a separate main segment. The traces
come from caches of the kind CacheLib serves [4] and from the Twitter study [3].

**The earlier round.** SIEVE-G [15] is SIEVE plus a FIFO of the last 0.25 × C evicted IDs. It was frozen on six
development clusters, passed its pre-registered rule on 29 held-out Twitter clusters (mean reduction against SIEVE
of +1.90% at a 0.1% cache and +0.45% at 10%), and costs about 22 bytes per cached object when the ghost is stored
as full simulator objects (about 2 bytes per cached object as a plain ID set). Its 16-bit fingerprint variant
failed at 10% because 65,536 values cannot represent a large table. This paper is the follow-up that round
announced. It widens fingerprints to 32 bits, makes the table size a parameter with a cost budget declared in
advance, and seals five traces for a single test.

## 3. Methodology

**Simulator.** libCacheSim at the authors' pinned commit `0861f8261c37b8286a70449a1defb5a4749c72d2` [2], a controlled-seed build, cold start, one
thread, the full trace replayed, object sizes ignored. Miss ratio is exact integer misses over exact integer
requests. The headline metric is the relative reduction against SIEVE, `(m_SIEVE − m_variant) / m_SIEVE`; positive
means fewer misses.

**Cache sizes.** 0.1% and 10% of each trace's distinct objects. For the development and sealed traces, the
distinct count comes from the reproduction's saved footprint record of the same file, identified by SHA-256. Our
first pass over the generalization traces instead used SIEVE's miss count at capacity 1, which counts requests
whose object differs from the previous one and overstates the footprint by up to 82 times. §9 reports the re-run
at exact counts, and the errata document gives the full comparison. We now check every count against the
cold-start bound: no miss ratio can fall below distinct objects divided by requests.

**Protocol.** Hypotheses, candidates, a whole-trace data split (development, validation, sealed test), metrics, two
decision rules and a resource budget were committed before any candidate was run. Later changes are dated
amendments written before the run they affect.

**Offline optimum.** Public traces do not carry a next-access field, so for Belady we derived it for a declared
20-million-request prefix and re-ran Belady, SIEVE and FIFO on that same prefix.

## 4. Replication results

We replayed the SIEVE paper's public traces through the authors' simulator and compared the result with what the
paper reports. Paper values and our values are kept in separate tables and figures: @tab:paper and @fig:paperfig4 hold the
paper's values, and @tab:repro and @fig:reprofig4 hold ours.

Table: Values reported in the SIEVE paper [1]. Values marked "read off" were measured from the plotted figure. {#tab:paper}

| quantity in [1] | 10% cache | 0.1% cache |
|---|---|---|
| [1] Fig. 3: mean SIEVE miss ratio, 54 Twitter traces (read off) | 0.153-0.155 | 0.083 |
| [1] Fig. 4: SIEVE reduction from FIFO, 3 Meta CDN traces | 0.039-0.061 | 0.020-0.035 |
| [1] Fig. 4: SIEVE reduction from FIFO, 3 Wiki traces | 0.303-0.447 | 0.118-0.207 |
| [1] Fig. 11: printed miss ratios, LRU / FIFO / SIEVE, Zipf 0.8 | 0.51 / 0.55 / 0.43 | |

Table: Our reproduction, same quantities, from saved runs of the pinned artifact. {#tab:repro}

| quantity, our runs | 10% cache | 0.1% cache |
|---|---|---|
| [1] Fig. 3: mean SIEVE miss ratio, union of our Twitter runs (47 / 48 of 54 clusters) | 0.160 | 0.093 |
| [1] Fig. 3: rank correlation of the 11 policy means with [1] | 0.991 | 0.982 |
| [1] Fig. 4: SIEVE reduction from FIFO, same 3 Meta CDN traces | 0.037-0.060 | 0.019-0.035 |
| [1] Fig. 4: SIEVE reduction from FIFO, same 3 Wiki traces | 0.302-0.446 | 0.117-0.206 |
| [1] Fig. 11: printed miss ratios equal at two decimals | 18 of 18 values | |

![Paper values only: the SIEVE paper's Fig. 4 points (reduction from FIFO, per trace) for the three Meta CDN and three Wiki traces, extracted from the published figure. SIEVE is shaded.](paper_fig4_points.pdf){#fig:paperfig4}

![Our reproduction only: the same six traces, eleven policies and axes as @fig:paperfig4, from our own runs (full traces).](repro_fig4_points.pdf){#fig:reprofig4}

**Agreement.** On the six traces of [1, Fig. 4] our SIEVE points lie within 0.0019 of the nearest paper dot of the same
dataset, size and policy, and ARC, LIRS, TwoQ, CLOCK, LRU, B-LRU and Hyperbolic lie within 0.0024 (@fig:paperfig4 and @fig:reprofig4). A
second, independent run of the same artifact over 13 public traces places all 26 SIEVE points within 0.0001 of a
paper dot, and 207 of 208 deterministic cells within 0.0005. On the synthetic Zipf workloads our miss ratios differ
from the paper's by at most 0.0007 ([1, Fig. 8a], α = 1) and 0.0018 ([1, Fig. 9a], across skews), and every printed miss
ratio in [1, Fig. 11] is reproduced at two decimals.

**Discrepancies, and why.** Three policies differ by more than 0.003. CACHEUS (up to 0.038) learns online and its
result depends on the artifact version and seed. TinyLFU (0.0104) is the snapshot build shipped with the artifact,
not the paper's. LHD differs by up to 0.0046. Our Twitter means sit above the paper's (0.160 against 0.153 at 10%,
0.093 against 0.083 at 0.1%). Our union covers 47 and 48 of the 54 clusters: 24 from the second run, which used scaled copies, 3 and 5 full traces of our own, and 20 and 19 clusters available only as 1-in-100 sampled copies. The ordering of the
eleven policies, which is what the paper's claims rest on, is preserved (rank correlation 0.991 and 0.982). Fig. 1
of [1] averages 1,559 traces, 82% of them proprietary, so its means cannot be reproduced on public traces; we do not
compare them. This reproduced SIEVE is the baseline for every result that follows.

## 5. Where SIEVE leaves performance on the table

![How far SIEVE's miss ratio sits above the best of eleven other online policies, as a percentage of the best policy's miss ratio, on every reproduced trace and cache size (headroom.csv; one degenerate cell excluded; symmetric-log axis). Each dot is one trace; the bar is the median.](headroom.pdf){#fig:headroom}

@fig:headroom shows the room against the other online policies, measured as `(m_SIEVE − m_best)/m_best`. At the 0.1% cache some other policy beats SIEVE on
**40 of 42** non-degenerate cells. The median gap over all 42 is +2.90%, and 27 cells exceed 2%. The largest gap is
`twitter_cluster49`, where LHD misses roughly half as often (0.461 against 0.919). At the 10% cache SIEVE is best or tied-best on 14 of
40 cells, and the median gap over all 40 is +0.55%. Where SIEVE is beaten at 10%, the median gap is +2.25%, the
maximum is +24.57% (`twitter_cluster34`, LHD), and all six largest gaps are Twitter clusters.

Against the offline optimum on the three Meta CDN traces, SIEVE is 13.7-15.2% above Belady at 0.1% and 5.8-10.3%
at 10% (`belady_prefix.csv`). That is real headroom, and it is much larger than the gap to any online policy. A
one-bit change is not expected to close it.

**Why a ghost should help, and where.** A deterministic 1/1,024 key sample gives the fraction of repeats that
return within one cache capacity of the previous request. That fraction is 43-57% on the CDN traces and 25% on the
development Wiki trace, which predicts a smaller gain on Wiki. It does not predict a loss (§8).

## 6. Mechanisms and verification

Table: The candidate mechanisms, each with an off setting that reproduces SIEVE exactly, and their memory cost.

| parameter | mechanism | extra bits per cache slot |
|---|---|---|
| `ghost-fp=g` | direct-mapped table of `floor(g·C)` 32-bit fingerprints; an evicted ID overwrites its bucket; a miss whose fingerprint is present is inserted visited and the entry is consumed | 33·g |
| `ghost-ratio=g` | exact FIFO of the last `g·C` evicted IDs (the SIEVE-G mechanism) | ~64·g plus hash overhead |
| `ghost-adapt=lo:hi` | the usable part of the fingerprint table moves between `lo` and `hi`, driven by how often a ghost hit is followed by a real hit | as `ghost-fp` |
| `victim-k=k` | if the hand's victim is remembered, take the next unvisited object the table does not remember | 0 |
| `probation=a` | a FIFO of `floor(a·C)` objects in front of the queue; a hit inside it promotes the object visited | ≈ 65·a |

The fingerprint table is not a ring. Because a new entry overwrites whatever occupies its bucket, an entry survives
for a random number of evictions: often fewer than `g·C`, sometimes many more. That difference matters in §10.

**Verification.** Every candidate has an off setting that must reproduce plain SIEVE exactly (`g=0`, `a=0`, `k=1`).
An independent Python model, written from the protocol text, is compared with the C build after **every** request
on random streams, scans, loops and 63/64-bit IDs. The comparison covers hit result, queue order, hand, table
contents and segment. Six deliberately broken model copies must each be detected. The differential test caught two
defects in the C `probation` path before any study cell used it: a new object linked into both lists (43% worse
than SIEVE where the model said +0.2%), and a hand walk that followed a NULL tail and hung the simulator.

## 7. Development results

![Development traces: reduction against SIEVE as the fingerprint table grows, at both cache sizes. Twitter 50 is omitted for scale (+16.8% to +16.9% at 0.1%).](dev_ghost_size.pdf){wide}{#fig:devsize}

On the three Meta CDN traces the gain rises with table size at both cache sizes, up to +2.38% at 10% with a
table four times the cache (@fig:devsize). That setting costs 132 bits per slot, sixteen times the protocol's 8-bit
budget, so it is reported as a cost curve and not as a candidate. On the development Wiki trace the gain is
positive at 10% up to a table of 1.0 (+1.61%, +1.63%, +0.88%) and turns negative only at 2.0 and 4.0. The adaptive
table returned about half the gain of the static one it adapts; `victim-k` switched 21 victims in 19.4 million
evictions and moved nothing measurable; `probation` was worse than SIEVE on every CDN cell (−0.4% to −3.1%) and
helped only on `twitter_cluster50`, where SIEVE loses to FIFO (+18.3%). @fig:devcand shows every candidate on every
development trace. The combined `probation` + `ghost-fp` configuration is omitted: its ghost was never consulted
(the probation path ignores the ghost-hit flag), so its 18 cells equal `probation=0.25` alone.

![Every candidate against SIEVE on the development traces, one point per trace; the bar is the median (symmetric-log axis). The victim rule ran on one cell.](dev_candidates.pdf){wide}{#fig:devcand}

**Selection.** Amendment 8 froze `ghost-fp=0.5` as the single finalist on development data. The protocol had also
assigned a validation split (`wiki_2016u` and seven sampled Twitter clusters) for choosing among finalists. It was
never run, and the amendment did not record the omission. A Wiki validation trace is the step most likely to have
exposed §8's failure before the seal.

## 8. Sealed evaluation

**Rules, fixed before any sealed run.** Rule A ("improves SIEVE") requires all six of: median ≥ +2.0% at 0.1%;
median ≥ 0.0% at 10%; positive mean at both sizes; no cell below −2.0%; losses on at most a quarter of cells; at
most 8 extra bits per slot, or the claim is reported with its true cost. Rule B (the narrow claim) requires a median
≥ +1.0% and a positive mean at 0.1%, no cell below −3.0%, and fewer losing cells than the cells where SIEVE itself
trails the best other policy.

**Sealed set.** `twitter_cluster29_sample10`, `twitter_cluster41_sample10`, `wiki_2019u`, `tencent_photo1` and
`tencent_photo2`. All five were verified against their frozen SHA-256 and decompressed-stream hashes. One re-download
was corrupt at the correct byte length, and the stream hash caught it.

![Sealed traces: reduction against SIEVE for three table sizes. The frozen finalist is 0.5; values are labelled for 0.25.](sealed_grid.pdf){wide}{#fig:sealed}

Table: Sealed verdict, five traces at both cache sizes (10 cells per setting). Failed rule conditions in parentheses; *as worded in the protocol (see text for the narrower reading of the pre-seal script).

| setting | bits/slot | median 0.1% | median 10% | mean 10% | worst cell | losses | Rule A | Rule B |
|---|---|---|---|---|---|---|---|---|
| **`ghost-fp=0.5` (frozen)** | 16.5 | +3.420% | +0.098% | −0.415% | −4.511% | 2/10 | **FAIL** (3, 4) | **FAIL** (3)* |
| `ghost-fp=0.25` (exploratory) | 8.25 | +3.148% | +0.070% | +0.051% | −2.168% | 1/10 | FAIL (4) | meets |
| `ghost-fp=1.0` (exploratory) | 33.0 | +3.588% | +0.107% | −1.058% | −8.094% | 2/10 | FAIL (3, 4) | FAIL (3)* |

**Verdict.** The frozen finalist fails Rule A on condition 3 (its mean at 10% is −0.415%) and condition 4 (worst
cell −4.511%). Its 16.5 bits exceed the 8-bit budget, which condition 6 permits only with the cost reported, as it
is here. As worded, Rule B fails on the same worst cell (−4.511% against −3.0%). The other three Rule B conditions
hold: SIEVE trails the best other policy on 7 of the 10 sealed cells, and the finalist loses 2.

*One ambiguity has to be stated. The rule script committed before the first sealed run (`improve_analysis.py`)
applies Rule B's "no cell worse than −3.0%" to 0.1% cells only, and omits the fourth condition. Under that reading
the finalist would meet the narrow claim at the 0.1% cache (worst 0.1% cell −0.190%). We take the protocol text,
frozen weeks earlier, as authoritative, and report the alternative rather than choose the reading that passes. The
Rule A failure does not depend on this. An earlier draft also pooled the two cache sizes into one mean, which hid
the condition 3 failure.

The confirmatory result is therefore negative. Amendment 10 added the 0.25 and
1.0 cells as a reported sensitivity that "cannot change the verdict for the frozen finalist". Picking 0.25 because
it is the size that would meet Rule B is a choice made on the test set, so we treat it as a hypothesis for new data
(§9), not as a pass. Note also that 0.25 costs 8.25 bits, just over the 8-bit budget.

**What the grid shows.** Three traces gain at every size and both cache sizes: the two Tencent days (+3.1% to +3.6%
at 0.1%, +1.1% to +1.4% at 10%) and both Twitter clusters. `twitter_cluster41` gains +14.1%, which takes SIEVE from
worse than FIFO (0.280 against 0.262) to better than it (0.241). `wiki_2019u` loses at 10% at every size, more as
the table grows (−2.17%, −4.51%, −8.09%). The development Wiki trace had gained 1.6% at these settings, so this is a
sign reversal between two Wikimedia traces, and the ghost's sign on that family cannot be predicted from a sibling.

**Agreement with the earlier round.** On `twitter_cluster41_sample10` at 0.1%, SIEVE-G's saved record gives a
reduction of 14.07%, computed from miss ratios saved to four decimals at capacity 25,183. The fingerprint table gives
14.11% at capacity 25,181. Two implementations of different retention policies agree at about 14.1%, within the
rounding of the earlier record.

![Share of SIEVE's gap to the best online policy that the ghost closes, sealed traces, 0.1% cache: (SIEVE − ghost)/(SIEVE − best), all on the same trace and capacity.](share_of_gap.pdf){#fig:share}

**How much of the gap the ghost closes.** @fig:share relates each gain to the room available on that trace. Here the deficit is measured as a share of SIEVE's own miss ratio. On the two
Tencent days, where LHD's miss ratio is 4.1-4.2% below SIEVE's, the ghost closes 76-77% of the gap at 0.25 and
83% at 0.5. On `twitter_cluster41` (LHD 26% below SIEVE) it closes 53%. On `twitter_cluster29` (TwoQ 16% below SIEVE) it
closes 3-4%, and on `wiki_2019u`, where the whole deficit is 0.8%, it closes 23% at 0.25 but widens the gap at 0.5. The gain tracks how much of the
deficit comes from early eviction of returning objects, which the ghost can repair. It does not track the size of
the deficit itself.

## 9. Generalization at exact cache sizes

![Generalization panel at exact cache sizes: reduction against SIEVE for the fingerprint table and the exact FIFO ghost, both at 0.25 × C (symmetric-log axis).](panel_exact_sizes.pdf){wide}{#fig:panel}

**Design.** After the sealed verdict we pre-declared a panel of every MSR (enterprise storage, 12 traces) and FIU
(university web, 8 traces) file in the public trace collection, plus one metaStorage block trace. None appears in the
SIEVE paper. The panel's rule was committed before it ran and names `ghost-fp=0.25`. A family is *consistent* if every
trace gains at 0.1%, the family median is at least +0.5%, and no trace is below −1% at either size. It is
*inconsistent* if any trace is negative at 0.1% or two traces fall below −1%; anything else is *mixed*.

**A sizing error, and the re-run.** The first pass set each cache from SIEVE's miss count at capacity 1. That count
is the number of requests whose object differs from the previous request, not the number of distinct objects; on
`fiu_casa` it was 8,972,460 against a true 325,844. Every "0.1%" cache in that pass was really 0.2-8% of the
footprint, and every "10%" cache was 17-820%. That is why 11 of 20 traces read exactly 0.000% "at 10%". We counted
distinct objects exactly with a full pass over each file and re-ran all 210 cells. Only the re-run is used below.

Table: Pre-declared generalization panel at exact cache sizes, `ghost-fp=0.25` against SIEVE. *By the letter of the rule; see text.

| family | traces | median 0.1% | minimum 0.1% | worst at either size | verdict |
|---|---|---|---|---|---|
| FIU | 8 | **+9.14%** | +2.37% | +0.01% | **consistent** |
| MSR | 12 | +1.33% | +0.0001% (`msr_web_2`) | +0.0001% | consistent* |
| metaStorage | 1 | +0.58% | +0.58% | +0.02% | (one trace) |
| all | 21 | +2.37% | +0.0001% | +0.0001% | no loss |

Both families meet the rule. *MSR meets it only by the letter of the rule: `msr_web_2` has 6 fewer misses than
SIEVE out of 5,155,178 (+0.0001%). Its miss ratio is 0.996 at 0.1%, so there is almost no reuse for any policy to
exploit. An earlier version of this analysis rounded that gain to 0.000% before testing its sign and called MSR
mixed. We report MSR as consistent with one trace at effectively zero. No trace is negative at either size. At the true 10% cache the median
over the 21 traces is **+1.14%** and the worst cell is +0.007%, which contradicts the earlier summary that the effect
vanishes at large caches. The metaStorage block trace gains +0.58% at 0.1% and +0.02% at 10%. A caveat: at a true
0.1% several FIU caches hold only 45-196 objects, a regime in which single evictions move the ratio.

**Other families.** `metakv_202210` (Meta KV, a family of [1, Fig. 4] that had no improvement cell before this round) gains
+0.59% at 0.1% and +0.96% at 10%; its capacity comes from the reproduction record and is unaffected by the sizing
error. The cloudphysics VM-storage trace `w01`, re-run at its exact footprint of 122,804,013 objects (the first
pass used about 215.7 M), gains +6.91% at 0.1% and +0.04% at 10%. Its 10% cache is far from the compulsory floor
(SIEVE 0.796 against 0.569), so a saturated cache does not explain the near-zero gain there. The earlier `metakv_202401` cells used an impossible footprint (the cold-start bound caps it near 55 M against
the 535.7 M used) and are withdrawn until re-run.

## 10. Exact IDs against fingerprints: two retention policies

![S3-FIFO with its small-queue size varied, development traces: reduction against S3-FIFO at its default 0.10 (symmetric-log axis).](s3fifo_sweep.pdf){wide}{#fig:s3}

![Same table size, same cell: reduction from the exact FIFO ghost (x) and the fingerprint table (y). Points above the diagonal favour fingerprints.](fp_vs_exact.pdf){#fig:fpexact}

On the 18 development cells the two ghosts were within hundredths of a percent (median difference +0.026% at 0.25 and
+0.031% at 0.5, in favour of exact IDs), which earlier drafts read as "the same policy". The corrected panel says otherwise (@fig:fpexact). The
median difference is 0.15 points at 0.25, but 16 of 42 cells differ by more than half a point, and the largest
difference is 26.2 points (`fiu_webmail` at 10%: +37.7% with fingerprints against +11.5% with exact IDs). The
fingerprint table's random, long-tailed retention keeps some victims far longer than a FIFO of the same size. On
traces whose reuse distances exceed `g·C`, that is worth more than exact recall. Of the 16 cells that differ by
more than half a point, fingerprints win 13. The exact ghost wins 3 (`fiu_homes`, `msr_prn_0`, `msr_usr_1`, all at
10%).

**Memory.** At equal size the fingerprint table needs 33 bits per entry, while a plain exact ID set needs 64 bits
plus hash overhead, so the saving is about 2x. The "twenty-fold" figure in earlier drafts compared round one's
table, stored as full 88-byte simulator objects at 0.25, with a 0.5 fingerprint table.

## 11. Against published policies in the same simulator

S3-FIFO [6] ships in the pinned artifact, and its ghost also stores fingerprints. On 18 development cells at matched
capacity, S3-FIFO at its defaults beats `ghost-fp=0.5` on 15 (median −0.674% for ours). Against TwoQ, ours is
ahead on 10 of 18 cells by a median of +0.047%. By family, S3-FIFO's median reduction against SIEVE is +1.32% on Meta CDN, +1.79% on Wiki and +2.10%
on Twitter. We do not claim to beat it.

Its default can fail badly at small caches, though. On `twitter_cluster26` at 0.1% (12,231 objects) S3-FIFO reads
0.1474 and TwoQ 0.1578, against SIEVE's 0.1013. Raising S3-FIFO's small queue to 0.50 brings it to 0.0934, better
than any of our mechanisms there. @fig:s3 shows the same knob costing 22.6% on `twitter_cluster53` and 15.1% on
`wiki_2019t`. The best setting differs between two clusters of one family, so it cannot be fixed per family either.
The ghost has an analogous cliff in its own table size (`wiki_2019u`). Both mechanisms are sensitive to one
parameter.

## 12. Sensitivity analysis

![Gain against memory cost for the fingerprint table, g = 0.25 to 4 (33·g bits per slot). Solid: development median over the six traces measured at every size. Dashed: sealed mean over five traces.](cost_benefit.pdf){#fig:cost}

**Table size.** On development data the median gain at 0.1% rises steadily with the table, from +0.31% at 0.25
to +0.85% at 4.0, while at 10% it peaks at 0.5 (+1.05%) and does not improve beyond it (@fig:cost). On the sealed
traces the 0.1% mean is flat (+4.23%, +4.27%, +4.14%) and the 10% mean falls as the table grows (+0.051%,
−0.415%, −1.058%), driven by `wiki_2019u`. More memory buys little and, at the large cache, can cost; the
smallest table is the most robust setting we measured.

**Cache size.** The gain is largest where SIEVE is weakest. At 0.1% the ghost gains on every sealed trace; at 10%
it is near zero on the Twitter clusters and negative on one Wiki trace (§8), while on the FIU traces at a true 10%
cache it still gains more than 10% (§9).

**Implementation.** Holding the size fixed and switching from exact IDs to fingerprints changes 16 of 42 panel cells
by more than half a point (§10), so the retention policy matters as much as the size.

**The other candidates' parameters.** The probationary segment loses at every fraction tried (0.1, 0.25, 0.5;
@fig:devcand), and its worst cell grows with the fraction (−129.98% on `twitter_cluster26` at 0.5). Adaptive sizing
returned less than the static table it adapts at both ranges tried.

**The comparison policy's parameter.** S3-FIFO's best small-queue size differs between clusters of one family
(@fig:s3), so a fair comparison cannot fix it per family either (§11).

## 13. Discussion, limitations and future work

**What held.** On held-out data the ghost repairs SIEVE's tiny-cache failure where that failure is early eviction of
returning objects. Examples: `twitter_cluster41` goes from worse than FIFO to better, the Tencent gap is three-quarters
closed, and the 21-trace panel has no losses.

**What did not.** The pre-registered finalist failed Rule A, and Rule B as worded. The Wiki sign reversal was not predicted. Adaptation, the
victim rule and the probationary segment are negatives on traces where SIEVE already works.

**Our own errors, and how they were caught.** The generalization caches were sized from the wrong count. The
"share of gap" figures first mixed denominators and traces. The sealed rule script pooled the two cache sizes into
one mean and skipped a Rule B condition. An earlier PDF build dropped every minus sign. A large-cache headroom table mis-stated its maximum. Four
references were wrong. Each was found by recomputing a claim from saved records, and each is listed with its
correction in `docs/review_20261206_errata.md`.

**Limitations.** Simulation only; object miss ratio with sizes ignored; no throughput or concurrency measurement; the
sealed set is five traces in three families, so its verdict is a narrow test; the validation split was not run;
synthetic workloads were not evaluated in this round.

**Why we do not attempt a learner.** LHD and CACHEUS are the strongest small-cache competitors, but a learned policy
fits parameters to a workload. Testing one fairly needs a training split this study does not have, and its cost is
not a fixed number of bits per slot.

**Future work.** First, a confirmatory test of `ghost-fp=0.25` on a newly sealed set that includes the families
where it was exploratory (Wiki, FIU, MSR), with the validation split run this time. Second, a ghost whose
retention is chosen deliberately: the fingerprint table's long-tailed retention beat exact recall on 13 of 16
differing cells, which suggests that retention, not size, is the parameter to design. Third, combining the ghost
with an admission filter in the spirit of TwoQ, which is where the remaining small-cache gap to the best online
policy is concentrated. Fourth, measuring the hit-path cost in a concurrent cache, which this study did not do.

## 14. Conclusion

A ghost list re-admits recently evicted objects as visited and leaves SIEVE's lock-free hit path intact. Under a
protocol frozen in advance, the finalist we chose on development data failed its main sealed test because of one
Wiki trace that development data did not foresee. That is the confirmatory result. The smallest table we measured,
0.25 × C at 8.25 bits per slot, lost only that one cell (−2.2%), and on 21 later traces named in advance it never
lost: +9.1% median on FIU and +1.3% on MSR at a 0.1% cache, and +1.1% at 10%. That makes 0.25 × C a well-supported
setting to evaluate next, not a proven improvement. Where SIEVE's small-cache deficit comes from evicting objects that
return soon, the ghost recovers most of it, but it does not reach the ceiling of a well-tuned S3-FIFO.

## Acknowledgments

Generative AI assistants were used substantially in this work: to write and review analysis, test and plotting
code, to draft and edit text, and to cross-check reported numbers against saved records. The authors reviewed
all of it and are responsible for every claim. Every number in this paper is re-derived from saved simulator
records by a script in the artifact.

## References

1. Y. Zhang, J. Yang, Y. Yue, Y. Vigfusson, K. V. Rashmi. *SIEVE is Simpler than LRU: an Efficient Turn-Key
   Eviction Algorithm for Web Caches.* NSDI 2024.
2. libCacheSim, commit `0861f82` (the SIEVE authors' artifact; full hash in §3).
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
15. *SIEVE-G: a ghost list for SIEVE's tiny-cache failures.* Pre-registered course study on the pinned artifact,
    2026; code, gates and held-out results in `external/sieve-g/` of the study repository. Cited in the third person.

References 1 and 3-14 are published work, each cited where its result, mechanism or dataset is relied on, and each
checked against the publisher's page. Reference 2 is the artifact the measurements run on, and 15 is the earlier
round of this study.
