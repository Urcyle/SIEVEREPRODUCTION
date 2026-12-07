# When Do Ghosts Help SIEVE Remember? Re-admitting Recently Evicted Objects in Small Caches

<!--
Source-only note, not part of the PDF: the build is `python3 -B paper/build_paper.py`, which converts this
file to IEEEtran and compiles it with tectonic. Figures come from `scripts/improvement_figures_v2.py`, which
reads only saved records. Corrections made on 2026-12-06 are listed in `docs/review_20261206_errata.md`.
-->

## Abstract

SIEVE evicts with one FIFO queue, one moving hand and one visited bit per object. We reproduced its published
results in the authors' simulator: our SIEVE points on the six public Meta CDN and Wiki traces of its Figure 4 lie
within 0.002 of the paper's, and the ordering of eleven policies on Twitter matches (rank correlation 0.99 and 0.98).
We then asked whether a *ghost*, a bounded memory of recently evicted object IDs that re-inserts a returning object
already marked visited, recovers the miss ratio SIEVE leaves on the table in small caches. Under a protocol frozen
before any evaluation, the finalist chosen on development data (a fingerprint table of 0.5 times the cache; we
skipped the protocol's validation step) failed its sealed test, because one Wikipedia trace lost 4.5% at the 10% cache. Diagnostic counters show why: there, each
wasted re-admission costs about one other hit, while on traces that gain it costs far less, or the re-admissions
free a stuck hand (our inference). The smaller 0.25 table, which looked best after the seal, was tested again on 15 new traces in
three families. It gained on 29 of 30 cells and lost at most 1.2%, but its median gain at a 0.1% cache was +0.64%,
below both pre-declared rules, so it also fails. On a pre-declared panel of 21 traces from families the SIEVE paper
never used, the same table never lost and gained a median +9.1% on university web caches. The ghost is a safe,
cheap repair where SIEVE evicts returning objects too early; it is not a general improvement. We report negatives
and our own errors in full.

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
  paper values and ours reported separately and each discrepancy explained or marked open (§4).
* A measured map of where SIEVE loses, to which policy and by how much, against eleven online policies and
  against Belady's offline optimum (§5).
* A pre-registered test of the ghost, with a per-request differential test against an independent model, off
  controls, and mutants showing that the test can fail (§6). Its frozen finalist fails the sealed rules (§8), and
  counters on every re-admitted object account for the losing trace's loss.
* A second sealed test of the post hoc favourite on 15 new traces, which also fails, and a 21-trace panel from four
  families outside the SIEVE paper, with no losses (§9, §10).
* A comparison with S3-FIFO and TwoQ in the same simulator, including S3-FIFO's own parameter sweep (§12).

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

**SIEVE-G.** SIEVE-G [15] is SIEVE plus a FIFO of the last 0.25 × C evicted IDs. It was frozen on six
development clusters, passed its pre-registered rule on 29 held-out Twitter clusters (mean reduction against SIEVE
of +1.90% at a 0.1% cache and +0.45% at 10%), and costs about 22 bytes per cached object when the ghost is stored
as full simulator objects (about 2 bytes per cached object as a plain ID set). Its 16-bit fingerprint variant
failed at 10% because 65,536 values cannot represent a large table. Arthur and Umurangamirwa [15] proposed the
follow-up tested here: 32-bit fingerprints, a table size that is a parameter with a cost budget declared in advance,
and five sealed traces for a single test.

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
| [1] Fig. 3: mean SIEVE reduction from FIFO, 54 Twitter traces (read off) | 0.153-0.155 | 0.083 |
| [1] Fig. 4: SIEVE reduction from FIFO, 3 Meta CDN traces | 0.039-0.061 | 0.020-0.035 |
| [1] Fig. 4: SIEVE reduction from FIFO, 3 Wiki traces | 0.303-0.447 | 0.118-0.207 |
| [1] Fig. 11: printed miss ratios, LRU / FIFO / SIEVE, Zipf 0.8 | 0.51 / 0.55 / 0.43 | |

Table: Our reproduction, same quantities, from saved runs of the pinned artifact. {#tab:repro}

| quantity, our runs | 10% cache | 0.1% cache |
|---|---|---|
| [1] Fig. 3: mean SIEVE reduction from FIFO, union of our Twitter runs (47 / 48 of 54 clusters) | 0.160 | 0.093 |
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

**Discrepancies, and why.** Three policies differ by more than 0.003. CACHEUS (up to 0.038) seeds its
generator from the clock; over eight fixed seeds on `wiki_2019t` it spans 0.078-0.081 at 0.1%, within 0.0012 of the
paper's dot, and 0.230-0.302 at 10%, where one seed lands 0.0007 from the paper's dot and the rest near 0.30. A seed
draw explains both cells (the 0.038 cell, `wiki_2016u`, needs more memory than we had free). TinyLFU (0.0104) is the snapshot build shipped with the artifact,
not the paper's. LHD differs by up to 0.0046. Our Twitter means of SIEVE's reduction from FIFO sit above the paper's (0.160 against 0.153 at 10%,
0.093 against 0.083 at 0.1%). Our union covers 47 and 48 of the 54 clusters: 24 from the second run, which used scaled copies, 3 and 5 full traces of our own, and 20 and 19 clusters available to us only as sampled copies (8 at 1-in-100; 12 and 11 at 1-in-10). Sampling explains
part of the 0.1% gap. We re-ran five clusters we hold in full from their sampled copies: at 10% SIEVE's reduction moves
by at most 0.005, but at 0.1% the sampled cache is tiny (26 objects for cluster 50 at 1-in-100) and hides SIEVE's
failure there (−0.012 and −0.080 against −0.182 on the full trace). If the mean bias we measured holds for the 19 sampled
clusters, it lifts our 0.1% union mean by about 0.012, roughly the 0.010 gap; without cluster 50, by only 0.002. The ordering of the
eleven policies, which is what the paper's claims rest on, is preserved (rank correlation 0.991 and 0.982). Fig. 1
of [1] averages 1,559 traces, 82% of them proprietary, so its means cannot be reproduced on public traces; we do not
compare them.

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
for a random number of evictions: often fewer than `g·C`, sometimes many more. That difference matters in §11.

**Verification.** Every candidate has an off setting that must reproduce plain SIEVE exactly (`g=0`, `a=0`, `k=1`).
An independent Python model, written from the protocol text, is compared with the C build after **every** request
on random streams, scans, loops and 63/64-bit IDs. The comparison covers hit result, queue order, hand, table
contents and segment. Six deliberately broken model copies must each be detected. The differential test caught two
defects in the C `probation` path before any study cell used it: a new object linked into both lists (43% worse
than SIEVE where the model said +0.2%), and a hand walk that followed a NULL tail and hung the simulator.

## 7. Development results

On the three Meta CDN traces the gain rises with table size at both cache sizes, up to +2.38% at 10% with a
table four times the cache (@fig:cost). That setting costs 132 bits per slot, sixteen times the protocol's 8-bit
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
(§9, §10), not as a pass. Note also that 0.25 costs 8.25 bits, just over the 8-bit budget.

**What the grid shows.** Three traces gain at every size and both cache sizes: the two Tencent days (+3.1% to +3.6%
at 0.1%, +1.1% to +1.4% at 10%) and both Twitter clusters. `twitter_cluster41` gains +14.1%, which takes SIEVE from
worse than FIFO (0.280 against 0.262) to better than it (0.241). `wiki_2019u` loses at 10% at every size, more as
the table grows (−2.17%, −4.51%, −8.09%). The development Wiki trace had gained 1.6% at these settings, so this is a
sign reversal between two Wikimedia traces, and the ghost's sign on that family cannot be predicted from a sibling.

**Why the Wiki trace loses (post hoc diagnosis).** We rebuilt the study binary with counters that follow every
re-admitted object, and checked that each diagnostic run reproduces the study binary's miss count exactly. A
re-admitted object is *redundant* if it is hit before the hand first reaches it (plain SIEVE would also have held it),
*rescued* if it is hit after the hand has spent its extra lap on it (the ghost's gain), and *wasted* if it is evicted
without a hit (its slot came from another object). κ is the number of other hits lost per wasted re-admission,
(rescued − net hits gained) / wasted. @tab:diag gives the result. Our hypothesis, written before these runs, was that
the losing cell has the lowest rescued-to-wasted ratio. It is **not supported**: the two Wiki traces re-admit
similar shares of objects that pay off (0.59 against 0.65 rescued per wasted at 0.5), and Twitter 41, which gains
14%, has the lowest ratio of all. What separates them is κ. On `wiki_2019u` at 10% each wasted lap costs about one
other hit (κ ≈ 1.1), so the cost exceeds the rescues. On `wiki_2019t` it costs 0.16-0.30. On Twitter 41 κ is
negative: almost every re-admitted object is hit before the hand returns, and the gain reaches objects the ghost never
touched. We infer, but did not measure, that visited re-admissions move the hand away from the head, where it was evicting new objects at once.
(There, the redundant/rescued split, which assumes the hand would have followed the same path, does not hold.)
The ghost appears to pay where SIEVE's failure is the stuck hand, and costs where SIEVE's retained set is already valuable.

Table: Fate of re-admitted objects (post hoc diagnostic runs, each reproducing the study binary's miss count exactly). Shares are of all re-admissions. {#tab:diag}

| trace, cache, table | rel | re-admits / miss | redundant | rescued | wasted | rescued / wasted | κ |
|---|---|---|---|---|---|---|---|
| `wiki_2019u`, 10%, 0.5 | −4.51% | 0.174 | 13.9% | 31.6% | 53.4% | 0.59 | 1.06 |
| `wiki_2019u`, 10%, 0.25 | −2.17% | 0.101 | 11.9% | 35.8% | 50.8% | 0.71 | 1.12 |
| `wiki_2019t`, 10%, 0.5 | +1.63% | 0.099 | 15.9% | 31.2% | 48.3% | 0.65 | 0.30 |
| `wiki_2019t`, 10%, 0.25 | +1.61% | 0.058 | 15.1% | 35.6% | 46.7% | 0.76 | 0.16 |
| `wiki_2019u`, 0.1%, 0.5 | −0.19% | 0.022 | 2.8% | 33.3% | 63.9% | 0.52 | 0.65 |
| `wiki_2019t`, 0.1%, 0.5 | +0.21% | 0.030 | 5.3% | 28.3% | 66.3% | 0.43 | 0.32 |
| `twitter_cluster41`, 0.1%, 0.5 | +14.11% | 0.077 | 96.2% | 0.4% | 3.4% | 0.13 | −63.5 |

**Agreement with SIEVE-G.** On `twitter_cluster41_sample10` at 0.1%, the SIEVE-G record [15] gives a
reduction of 14.07%, computed from miss ratios saved to four decimals at capacity 25,183. The fingerprint table gives
14.11% at capacity 25,181. Two implementations of different retention policies agree at about 14.1%, within the
rounding of that record.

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

**A sizing error, and the re-run.** The first pass set each cache from SIEVE's miss count at capacity 1, which counts
requests whose object differs from the previous one, not distinct objects (`fiu_casa`: 8,972,460 against a true
325,844). Its "0.1%" caches were 0.2-8% of the footprint and its "10%" caches 17-820%. We counted distinct objects
exactly and re-ran all 210 cells; only the re-run is used.

Table: Pre-declared generalization panel at exact cache sizes, `ghost-fp=0.25` against SIEVE. *By the letter of the rule; see text.

| family | traces | median 0.1% | minimum 0.1% | worst at either size | verdict |
|---|---|---|---|---|---|
| FIU | 8 | **+9.14%** | +2.37% | +0.01% | **consistent** |
| MSR | 12 | +1.33% | +0.0001% (`msr_web_2`) | +0.0001% | consistent* |
| metaStorage | 1 | +0.58% | +0.58% | +0.02% | (one trace) |
| all | 21 | +2.37% | +0.0001% | +0.0001% | no loss |

Both families meet the rule. *MSR only by its letter: `msr_web_2` gains 6 misses out of 5,155,178, with a miss ratio
of 0.996, so there is almost no reuse to exploit. No trace is negative at either size, and at the true 10% cache the
median is **+1.14%** (worst +0.007%). At 0.1% several FIU caches hold only 45-196 objects, where single evictions
move the ratio.

**Other families.** `metakv_202210` (Meta KV) gains +0.59% at 0.1% and +0.96% at 10%. The cloudphysics trace `w01`,
re-run at its exact footprint, gains +6.91% at 0.1% and +0.04% at 10%. The earlier `metakv_202401` cells used an
impossible footprint and are withdrawn.

## 10. A second sealed test of the 0.25 table

**Design.** Because 0.25 was chosen after the first seal, we tested it once more under a protocol amendment
committed before any download. Candidate, rules and binary were fixed: `ghost-fp=0.25` (8.25 bits per slot), Rules A
and B as worded, every cell counted. The set is 15 traces that no variant had touched: `wiki_2016u` (the unrun
validation trace), the six smallest unrun 1-in-10 Twitter samples (clusters 2, 14, 19, 20, 22, 24, chosen by file
size) and eight CloudPhysics traces drawn with a fixed seed (w106, w80, w59, w39, w76, w86, w18, w74; none fell
below the 100,000-object floor). Caches are exact fractions of the counted distinct objects; each file's SHA-256 was
recorded before it was run. `wiki_2016u`'s SIEVE miss counts equal the replication's exactly (171,390,311 at 10%).

![Second sealed set: reduction against SIEVE for `ghost-fp=0.25`, 15 traces, both cache sizes (symmetric-log axis). One loss: `wiki_2016u` at 0.1%.](sealed2.pdf){#fig:sealed2}

**Verdict: neither rule passes.** The ghost gains on 29 of 30 cells (@fig:sealed2): median +0.64% at 0.1% and
+1.39% at 10%, mean +1.08% and +2.33%. The one loss is `wiki_2016u` at 0.1% (−1.21%), inside both rules' bounds.
Rule A fails only its first condition (median at 0.1% must be ≥ +2.0%), and Rule B fails its first (≥ +1.0%). Since
condition 1 decides Rule B, the Twitter comparison runs, needed only for condition 4, were stopped and recorded as
not run. By family, the 0.1% median is +1.26% on CloudPhysics, +0.48% on Twitter and −1.21% on Wiki; at 10% it is
+1.74%, +0.17% and +1.77%. On every CloudPhysics cell where all comparison policies ran, SIEVE trails the best of them
(TwoQ, LIRS, ARC or W-TinyLFU) by 0.5-22.6%, and the ghost recovers part of that gap. On `wiki_2016u` at 0.1% SIEVE
beats all eleven policies, and there the ghost loses, the same pattern as the diagnosis in §8.

The second test thus replaces "untested" with a measured answer. The 0.25 table is safe, losing at most 1.2% in 30
new cells and nothing on the 21 panel traces, but on these sealed traces its typical small-cache gain is below one
percent, less than either rule demands.

## 11. Exact IDs against fingerprints: two retention policies

![Same table size, same cell: reduction from the exact FIFO ghost (x) and the fingerprint table (y). Points above the diagonal favour fingerprints.](fp_vs_exact.pdf){#fig:fpexact}

On the 18 development cells the two ghosts were within hundredths of a percent (median difference +0.026% at 0.25 and
+0.031% at 0.5, in favour of exact IDs). The corrected panel says otherwise (@fig:fpexact). The
median difference is 0.15 points at 0.25, but 16 of 42 cells differ by more than half a point, and the largest
difference is 26.2 points (`fiu_webmail` at 10%: +37.7% with fingerprints against +11.5% with exact IDs). The
fingerprint table's random, long-tailed retention keeps some victims far longer than a FIFO of the same size. On
traces whose reuse distances exceed `g·C`, that is worth more than exact recall. Of the 16 cells that differ by
more than half a point, fingerprints win 13. The exact ghost wins 3 (`fiu_homes`, `msr_prn_0`, `msr_usr_1`, all at
10%).

**Memory.** At equal size the fingerprint table needs 33 bits per entry, while a plain exact ID set needs 64 bits
plus hash overhead, so the saving is about 2x. The "twenty-fold" figure in earlier drafts compared SIEVE-G's
table, stored as full 88-byte simulator objects at 0.25, with a 0.5 fingerprint table.

## 12. Against published policies in the same simulator

S3-FIFO [6] ships in the pinned artifact, and its ghost also stores fingerprints. On 18 development cells at matched
capacity, S3-FIFO at its defaults beats `ghost-fp=0.5` on 15 (median −0.674% for ours). Against TwoQ, ours is
ahead on 10 of 18 cells by a median of +0.047%. By family, S3-FIFO's median reduction against SIEVE is +1.32% on Meta CDN, +1.79% on Wiki and +2.10%
on Twitter. We do not claim to beat it.

Its default can fail badly at small caches, though. On `twitter_cluster26` at 0.1% (12,231 objects) S3-FIFO reads
0.1474 and TwoQ 0.1578, against SIEVE's 0.1013. Raising S3-FIFO's small queue to 0.50 brings it to 0.0934, better
than any of our mechanisms there. The same knob costs 22.6% on `twitter_cluster53` and 15.1% on
`wiki_2019t`. The best setting differs between two clusters of one family, so it cannot be fixed per family either.
The ghost has an analogous cliff in its own table size (`wiki_2019u`). Both mechanisms are sensitive to one
parameter.

## 13. Sensitivity analysis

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
by more than half a point (§11), so the retention policy matters as much as the size.

**The other candidates' parameters.** The probationary segment loses at every fraction tried (0.1, 0.25, 0.5;
@fig:devcand), and its worst cell grows with the fraction (−129.98% on `twitter_cluster26` at 0.5). Adaptive sizing
returned less than the static table it adapts at both ranges tried.

**The comparison policy's parameter.** S3-FIFO's best small-queue size differs between clusters of one family
(§12), so a fair comparison cannot fix it per family.

## 14. Discussion, limitations and future work

**What held.** On held-out data the ghost repairs SIEVE's tiny-cache failure where that failure is early eviction of
returning objects: `twitter_cluster41` goes from worse than FIFO to better, the 0.25 table closes 53-77% of SIEVE's
0.1%-cache gap to the best online policy on Tencent and Twitter 41 (§8), and the 21-trace panel has no losses.

**What did not.** The pre-registered finalist failed Rule A, and Rule B as worded. The Wiki sign reversal was not
predicted, and our pre-stated explanation for it was wrong (§8). The 0.25 table, re-tested on 15 new traces, failed
both rules on the size of its gain, not on losses (§10). Adaptation, the victim rule and the probationary segment are
negatives on traces where SIEVE already works.

**Why a working repair failed the rules.** The ghost targets one failure, but both rules ask for a median gain over
mixed traces. Where the failure is absent there is little to recover, so the median reflects how many traces have it
as much as how well the ghost repairs it. A rule matched to this targeted claim must be pre-registered and tested on
fresh traces; we do not re-read these rules after the fact.

**Our own errors, and how they were caught.** We skipped the protocol's validation step, which held a second Wiki
trace, and froze the finalist from development data with one, without recording the omission (§7). The
generalization caches were sized from the wrong count. The "share of gap" figures first mixed denominators and
traces. The sealed rule script pooled the two cache sizes into one mean and skipped a Rule B condition. An earlier
PDF build dropped every minus sign, a headroom table mis-stated its maximum, and four references were wrong. Each
was found by recomputing from saved records; the artifact's errata file lists every correction.

**Limitations.** Simulation only; object miss ratio with sizes ignored; no throughput or concurrency measurement;
Twitter clusters in both sealed sets are 1-in-10 samples, which can hide SIEVE's tiny-cache failure (§4) and so understate the ghost's gain; the second set's Twitter comparison runs were not made;
the ghost was not evaluated on synthetic workloads; LHD, the 10% Twitter mean and CACHEUS on `wiki_2016u` remain
unexplained (§4).

**Why not a learner.** LHD and CACHEUS are the strongest small-cache competitors, but testing a learned policy
fairly needs a training split this study lacks, and its cost is not a fixed number of bits per slot.

**Future work.** First, a switch that turns the ghost off where it costs. The shares a running ghost cache can count
are nearly equal on the losing and the gaining Wiki trace (@tab:diag); only κ separates them, and κ needs plain
SIEVE's misses on the same requests, so a switch must simulate both policies online, e.g. on sampled keys. Second, a ghost whose
retention is chosen deliberately: the fingerprint table's long-tailed retention beat exact recall on 13 of 16
differing cells, which suggests that retention, not size, is the parameter to design. Third, combining the ghost
with an admission filter in the spirit of TwoQ, the best policy on Twitter 29, where the ghost closes only 3-4%
of the gap (§8).

## 15. Conclusion

A ghost list re-admits recently evicted objects as visited and leaves SIEVE's lock-free hit path intact. Under a
protocol frozen in advance, the finalist failed its sealed test on one Wiki trace, where each wasted re-admission
cost about one other hit; the 0.25 table, re-tested on 15 new traces, gained on 29 of 30 cells and never lost more
than 1.2%, but its median small-cache gain of +0.64% fell short of both rules. What remains is a cheap, safe repair
(8.25 bits per slot) where SIEVE's small-cache deficit comes from evicting objects that return soon: +14% on one
Twitter cluster, +9.1% median on university web caches. It does not make SIEVE better in general, nor reach a
well-tuned S3-FIFO.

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
