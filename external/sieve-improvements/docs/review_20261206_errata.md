# Review and errata for the round-two improvement study (2026-12-06)

This is an independent review of the round-two study (`improvement_protocol.md`, `sealed_verdict.md`,
`improvement_report.md`, `small_cache_analysis.md`, `consistency_panel_protocol.md`, `beyond_paper_protocol.md`,
the paper and the deck), done after all 40 sealed cells and the 20-trace panel had run. Every number below is
recomputed from saved `complete.json` counters or from the new records in
`local_results/improvement/review_20261206/`. Nothing in the earlier records was edited or deleted; the
documents are corrected in place and point here for the reasoning.

Findings are ordered by how much they change a conclusion.

## E1. The beyond-paper and consistency-panel cache sizes were wrong (critical)

`scripts/beyond_paper_run.py count_unique()` sets `unique_objects` to SIEVE's **miss count at capacity 1**.
That is the number of requests whose object differs from the previous request, not the number of distinct
objects. Its docstring says this is how every other capacity in the study was set; it is not (the sealed and
development capacities come from the reproduction's footprint records).

The exact distinct counts (`review_20261206/true_unique_objects.csv`, `count_unique.py`, a full pass over each
file) show the error is large:

| trace | requests | capacity-1 misses (used) | true distinct objects | factor |
|---|---|---|---|---|
| fiu_casa | 8,973,201 | 8,972,460 | 325,844 | 27.5x |
| fiu_webresearch | 3,274,061 | 3,273,616 | 45,383 | 72x |
| msr_prxy_0 | 12,518,968 | 12,413,463 | 155,681 | 80x |
| msr_hm_0 | 3,993,316 | 3,486,044 | 439,187 | 7.9x |
| block_traces_1 | 13,245,186 | 10,287,883 | 6,014,438 | 1.7x |

So every "0.1%" cell in the panel and probe was really 0.2% to 8% of the footprint, and every "10%" cell was
17% to 800%. That is why 11 of 20 panel traces showed exactly 0.000% "at 10%": the cache held the whole
footprint. The documents explained that as "the working set fits", which cannot happen at a true 10% cache.

A cold-start miss ratio can never be below distinct/requests, which gives an independent check on the two
traces too large to count in memory: `metakv_202401` reports 0.0464 at its "10%" cache, so it has at most
about 55 M distinct objects, not the 535,700,247 the probe used. `cloudphysics_w01` (0.792 at "10%") has at most
171 M, not 215.7 M. Their exact counts and re-runs are in progress (`count_big.py`). `metakv_202210` is not
affected: its count comes from the reproduction record.

**Corrected panel** (same binary, same flags, capacity = `int(f x true distinct)`; 210 records,
`review_20261206/consistency_corrected.csv`, `analyze_rerun.py`):

| setting | family | median at 0.1% | minimum at 0.1% | pre-declared verdict |
|---|---|---|---|---|
| `ghost-fp=0.25` | FIU (8) | **+9.14%** | +2.37% | consistent |
| `ghost-fp=0.25` | MSR (12) | +1.33% | +0.0001% (msr_web_2, 6 misses) | consistent (by the letter) |
| `ghost-fp=0.5` | FIU | +9.80% | +3.01% | consistent |
| `ghost-fp=0.5` | MSR | +1.98% | +0.0001% (msr_web_2, 7 misses) | consistent (by the letter) |

At the true 10% cache over the 21 re-run traces, `ghost-fp=0.25` has a median of **+1.14%** and **no negative
cell** (worst +0.007%); `ghost-fp=0.5` has median +1.42% and one negative (msr_prn_1, −0.80%).

What changes: the old "MSR fails on msr_src1_0 (−0.52%)" was an artifact; at the true 0.1% cache msr_src1_0 is
**+0.26%**. A first draft of this entry called MSR "mixed" because `msr_web_2` read 0.000%. That was a rounding
artifact: the analyzer rounded to three decimals before testing the sign. With exact miss counts `msr_web_2` gains
6 misses out of 5,155,178 (+0.0001%), so every MSR trace is positive and MSR meets the frozen rule by its letter.
The gain on `msr_web_2` is negligible: its miss ratio is 0.996, so there is almost no reuse for anything to exploit.
`analyze_rerun.py` now tests signs on exact counts and names near-zero traces. For the exact ghost
(`ghost-ratio`) MSR is mixed, because `msr_prn_1` is below −1% at 10%. The claim "the ghost is a small-cache effect
that vanishes at 10%" is contradicted on both families. Caveat: at a true 0.1% several FIU caches are tiny
(45 to 196 objects for webresearch, madmax, webusers, online), a regime where single evictions move the ratio.

**Cloudphysics `w01`, re-run at exact sizes** (`review_20261206/cloudphysics_w01/`; 122,804,013 distinct objects
from a full pass, against about 215.7 M used before): SIEVE 0.9207 at 0.1% and 0.7958 at 10%. `ghost-fp=0.25`
gains +6.908% / +0.039%, `ghost-fp=0.5` +7.079% / +0.043%, `ghost-ratio=0.25` +7.069% / +0.033%, and
`ghost-ratio=0.5` +7.255% / +0.051%.

## E2. The sealed verdict: the confirmatory result is negative, and the 0.25 "pass" is exploratory

Amendment 8 froze `ghost-fp=0.5` as the single finalist. Amendment 10 added 0.25 and 1.0 to the sealed run and
says, in its own words, that this "is a reported sensitivity, not a candidate selection, and it cannot change the
verdict for the frozen finalist". The verdict documents then headline "Rule B passes for `ghost-fp=0.25`" and
recommend 0.25 on the strength of the sealed cells. That is a selection made on the test set.

Correct statement: **the pre-registered finalist fails Rule A on the sealed set (and Rule B as worded; see E3 for
a reading of Rule B under which it would pass at 0.1%); the confirmatory result is negative.** Among the three sizes measured on the sealed traces, 0.25 is the only one that would meet
Rule B; that is an exploratory observation that needs data the selection never saw. The consistency panel, whose
protocol (`36362c60`) named 0.25 before it ran, is such data, and with corrected capacities it supports 0.25 on
FIU and on MSR, where MSR passes only by the letter of the rule, with `msr_web_2` at +0.0001% (E1).

## E3. `ghost-fp=0.25` is not inside the 8-bit budget, and the Rule A and Rule B arithmetic was wrong

It costs 8.25 bits per cache slot (33 bits per entry x 0.25). So the repeated phrase "the only setting inside the
8-bit budget" is false. Amendment 8 has the same problem in the other direction: it calls 0.5 (16.5 bits) "inside
the declared cost budget" and in the next paragraph explains why it is not.

Rule A condition 6 reads "extra metadata ≤ 8 bits per cache slot, **or the claim is reported with its true
cost**". Being over budget is therefore a disclosure duty, not a failure on its own. (A first draft of this entry
said 0.25 fails condition 6. That was too strict and is withdrawn.)

Rule A condition 3 reads "mean `rel` > 0 **at both sizes**". `scripts/sealed_verdict.py` pooled the two sizes into
one mean, which is positive for every setting. Applied per size (`scripts/sealed_verdict.py`, corrected
2026-12-06):

| setting | mean 0.1% | mean 10% | worst cell | Rule A fails on | Rule B (as worded) |
|---|---|---|---|---|---|
| `ghost-fp=0.5` (frozen) | +4.271% | **−0.415%** | −4.511% | 3, 4 | fails 3 (worst cell) |
| `ghost-fp=0.25` | +4.234% | +0.051% | −2.168% | 4 only | meets all four |
| `ghost-fp=1.0` | +4.138% | **−1.058%** | −8.094% | 3, 4 | fails 3 |

The pooled mean hid the frozen finalist's condition 3 failure. `ghost-fp=0.25` misses Rule A only on condition 4,
by 0.168 points.

The script also omitted Rule B's fourth condition ("fewer losing cells than the number of cells where SIEVE itself
loses to the best other policy"). SIEVE trails the best other policy on 7 of the 10 sealed cells (`headroom.csv`
for Twitter and Wiki; `tencent_full.csv` for Tencent, which has ten policies at 0.1% but four at 10%). Every
setting loses on at most 2, so the condition holds for all three and changes no verdict. The script also called
`main()` twice. Both are fixed.

`sealed_verdict.md` said the finalist fails Rule B "because its mean at the large cache is negative". The
large-cache mean is not a Rule B condition. As worded, Rule B fails only on the worst cell (−4.511% < −3.0%).

**An unrecorded ambiguity in Rule B.** The protocol (frozen 2026-11-10) says "median `rel` ≥ +1.0% and mean `rel` >
0 at 0.1%, no cell worse than −3.0%, and fewer losing cells than …". The rule script committed before the first
sealed run (`improve_analysis.py`, 2026-12-04 03:47; first sealed cell 12:14) applies the −3.0% bound to 0.1% cells
only, and omits the fourth condition. Under that reading the frozen finalist would meet Rule B at the 0.1% cache
(worst 0.1% cell −0.190%; 1 losing 0.1% cell against 5 where SIEVE trails). `sealed_verdict.py`, written after the
sealed cells had been seen, applies the bound to all cells. We treat the protocol text as authoritative ("no cell"
carries no qualifier), so Rule B fails as worded. The alternative is reported in the paper and verdict so that
no one has to discover it. Rule A fails under either reading.

## E4. "Share of the gap closed": mixed denominators, a different trace, and the wrong setting

`small_cache_analysis.md` divides the ghost's gain, (SIEVE − ghost)/SIEVE, by `sieve_relative_to_best` from
`headroom.csv`, which is (SIEVE − best)/best. For Tencent it also takes SIEVE and the best policy from the
**10%-sampled** trace (capacity 52,945), while the ghost ran on the **full** trace (529,266). The headline then
uses `ghost-fp=0.5` while the same document recommends 0.25.

Recomputed as (SIEVE − ghost)/(SIEVE − best) on the same trace and capacity (full-trace Tencent policies from
`tencent_full/tencent_full.csv`):

| trace (0.1%) | best online | share closed, 0.25 | share closed, 0.5 | documents said |
|---|---|---|---|---|
| tencent_photo1 | LHD | **76.3%** | 82.6% | 83% |
| tencent_photo2 | LHD | **76.7%** | 83.3% | 83% |
| twitter_cluster41_sample10 | LHD | **53.4%** | 53.4% | 39% |
| twitter_cluster29_sample10 | TwoQ | 3.3% | 3.6% | 3% |
| wiki_2019u | TinyLFU | **+23.1%** | −23.2% | −23% |

The text also called cluster41's and cluster29's deficits "similar"; they are 26.4% and 15.8% of SIEVE's misses.
Tencent photo1 and photo2 are two days of the same system, so "83%, twice" is one family, not two
confirmations.

## E5. The Wiki failure was not predicted by development data

`sealed_verdict.md` and the paper say wiki_2019u's loss is "exactly the condition the development analysis
predicted". The development Wiki trace (`wiki_2019t`, saved records) **gained** at the 10% cache for every
budget-scale size: +1.61% (0.25), +1.63% (0.5), +0.88% (1.0); it lost only from 2.0 up. The sealed wiki_2019u lost
−2.17%, −4.51%, −8.09% at the same sizes. The anatomy analysis predicted a *smaller* gain on Wiki, not a loss,
and it measured wiki_2019t, not wiki_2019u. The honest finding is a sign reversal between two Wikimedia traces,
which says the ghost's sign on that family cannot be predicted from a sibling trace.

## E6. The validation split was never run

§3 of the protocol assigns `wiki_2016u` and seven sampled Twitter clusters to validation, "used to choose among
finalists". No record exists for any of them. Amendment 8 chose the finalist on development data alone without
recording that validation was skipped. `wiki_2016u` is a Wiki trace; running it is the step most likely to have
exposed E5 before the seal.

## E7. The fingerprint ghost is a different retention policy from the exact ghost

The protocol describes `gf` as "a fixed ring of fingerprints". The implementation (`sieve_repro/improve.py`
`_bucket/_push/_take`, matched request-for-request by the C build) is a **direct-mapped table**: an evicted id
goes to bucket `fp mod ⌊g·C⌋` and overwrites whatever is there. An entry survives for a random, memoryless time
instead of exactly the last g·C evictions, as the exact FIFO ghost (`ghost-ratio`) does. The two are therefore
not "the same policy": on the corrected panel they differ by a median of 0.15 pp but by up to **26.2 pp** at 0.25
(fiu_webmail at 10%: +37.67% fingerprint, +11.49% exact) and 29.8 pp at 0.5, more than 0.5 pp on 16 of 42 cells.
The fingerprint table is usually the better one where reuse distances are long, which is consistent with its
longer-tailed retention. It is also close to S3-FIFO's own ghost design, which the report already notes.

The memory claim "22 bytes per object against 16.5 bits, roughly twenty-fold" compares round one's ratio-0.25
ghost stored as full libCacheSim objects (an implementation artifact; `external/sieve-g/README.md` itself says a
plain id set needs about 2 bytes per cached object) with round two's ratio-0.5 table. Like for like, a plain
id set at 0.25 costs about 16 bits plus hash overhead against 8.25 bits for the table: about **2x**, not 20x.

## E8. Smaller corrections

* **Cross-round agreement precision.** Round one saved miss ratios to four decimals; its "14.0714%" is
  (0.28 − 0.2406)/0.28 from those rounded values, at capacity 25,183 (round two: 25,181). "Agree to 0.039 pp" is
  below the ±0.03 pp rounding of the round-one record. The agreement at about 14.1% stands; the precision does not.
* **Sealed large-cache capacities** were derived from a rounded footprint: 52,926,600 vs the true 10% of
  529,266,506 (52,926,650) for tencent_photo1, 50,861,400 vs 50,861,475 for photo2, 4,970,700 vs 4,970,746 for
  wiki_2019u. The effect on any ratio is below 1e-5, but the SIEVE controls are not bit-identical to the
  reproduction counters at those cells, as the documents imply.
* **`consistency_panel_protocol.md` contradicts itself** on msr_web_2 at 10% (one section says the fingerprint
  ghost won 3.26 vs 0.00, another says exact IDs won 3.4 vs 0.00). The saved records say fingerprint 3.26, exact
  0.00 (both at the wrong capacity; at the true capacity both are ≤ 0.07%).
* **Amendment numbering** goes 1, 5, 6, ... Amendments 2-4 never existed (checked in every committed version);
  nothing was removed, but the gap should be stated.
* Protocol items still not done: throughput of a finalist (§4), the reserved synthetic seeds (§3), the
  `patches/sieve-improve-*.patch` file (the patch is generated by `scripts/improve_patch.py`), byte miss ratio.
* Checked and **sound**: S3-FIFO and TwoQ baselines ran at exactly SIEVE's capacity in every cell; every sealed
  trace's identity matches the frozen hashes; the 40 sealed counters reproduce the verdict table's percentages.

## E9. The large-cache "no room" table is mis-computed

`large_cache_analysis.md` (and the paper's §7.5) say that at the 10% cache "some policy beats SIEVE on 12 of 40
cells", "the winner's median advantage is +0.99%" and "the largest advantage of any winner anywhere is +2.26%".
The same document, three paragraphs earlier, gives the maximum as 24.57% (`twitter_cluster34`, LHD). From
`headroom.csv` (`sieve_relative_to_best`, 40 non-degenerate 10% cells): a better online policy exists on **26 of
40** cells, the median gap on those cells is **+2.25%**, 14 cells exceed 2%, and the maximum is **+24.57%**.
The −2.21% figure is `wiki_2019u`, where SIEVE *beats* the best other policy. At the 0.1% cache the count is
**40 of 42** non-degenerate cells (the documents say 41 of 43, which counts the degenerate cell). The decision not
to build a large-cache candidate can still be argued (the median gap over all 40 cells is +0.55%), but not with
"the largest gap anywhere is 2.26%"; and the corrected panel (E1) shows the ghost itself gaining a median +1.1%
at true 10% caches.

## E10. Four references were wrong

Checked against the publishers' pages: [6] S3-FIFO is by J. Yang, Y. Zhang, Z. Qiu, Y. Yue, K. V. Rashmi (SOSP
2023), not the author list given; [9] LHD is N. Beckmann, H. Chen, A. Cidon, "LHD: Improving Cache Hit Rate by
Maximizing Hit Density" (NSDI 2018), not the authors and title given; [10] CACHEUS is "Learning Cache Replacement
with CACHEUS" (FAST 2021); [14] "F. T. Hady, T. R. Cummins, CLOCK: The Clock-Pro Replacement Policy" does not
exist; the CLOCK source is F. J. Corbató, "A Paging Experiment with the Multics System" (1969). TinyLFU [7] is
ACM TOS 13(4), 2017. A source that cannot be verified cannot count toward the ten-source requirement.

## E11. The earlier PDF dropped every minus sign

`paper/build_paper.py` passed the Unicode minus (U+2212) straight to IEEEtran's Times and Courier fonts, which have
no glyph for it. tectonic printed a warning and **omitted the character**. In the previous PDF the frozen finalist
"fails it, at 4.511%", and the verdict table lists the worst cell as "4.511%", both where the source has −4.511%.
The text extraction of the old PDF shows 4.511% with no sign in three places. The converter now maps U+2212 to
`\textminus`, and the build fails if tectonic reports any character it cannot draw.

## E12. Figure and table rendering

The old converter kept only the first line of a wrapped list item or reference, so four references and two
contribution bullets were cut off mid-sentence. Tables wider than a column overran into the next. The development
figure's right-edge labels were pushed apart one way only, so "Twitter 26" sat beside a CDN line. All three are
fixed, and the figures are regenerated from saved records by `scripts/improvement_figures_v2.py`.

## E13. The `probation` + `ghost-fp` combination never ran the ghost

`improvement_report.md` §2.2 says "adding the ghost does not rescue" the probationary segment, citing
`probation=0.25,ghost-fp=0.5`. In the binary that ran it (`build/sieve-improve-pf`, source
`build/improve-src-pf/.../Sieve.c`), `Sieve_insert` takes the probation branch whenever `probation > 0`. It sets
`freq = 2` on every new object and never reads the ghost-hit flags, which are only applied on the non-probation
branch. The ghost table is filled and consumed but never changes a decision. Every one of the 18 combined cells
has a miss count identical to `probation=0.25` alone (`local_results/improvement/runs`, checked cell by cell). The
combination is therefore untested. The statement is withdrawn. It is not a bug in any other configuration: no
other cell sets both parameters.

## What the corrected evidence supports

1. The pre-registered finalist (`ghost-fp=0.5`) **fails** the sealed test: Rule A on conditions 3 and 4, and Rule B
   as worded, because of one Wiki trace that the development data did not foresee. Under the pre-seal script's
   narrower reading of Rule B it would meet the narrow claim at the 0.1% cache only (E3).
2. A ghost of 0.25 x C helps on 4 of 5 sealed traces and loses 2.2% on the large-cache Wiki cell. On 21 later
   traces named in advance (corrected sizes) it never loses, gains a median +9.1% on FIU and +1.3% on MSR at the
   0.1% cache, and gains a median +1.1% at the 10% cache.
3. The exact and fingerprint ghosts agree on most cells but not all; they should be described as two retention
   policies, and the memory saving is about 2x like for like.
