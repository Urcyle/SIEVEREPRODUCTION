# Consistency panel: does the improvement hold across many traces in one family?

Status: **protocol written before any cell ran.**

## The gap this fills

The study's generalization evidence rests on **one trace per beyond-paper family** — one MSR, one FIU, one
metaStorage, one cloudphysics. That answers "is this specific to the paper's families?" and it cannot answer
"does this hold across a family, or did I pick a good trace?" Those are different questions, and only the
second one supports a consistency claim.

The sealed test has the same shape: five traces, but only two per family at most.

## What is measured

The complete set of **MSR** (12 traces) and **FIU** (10 traces) files from the same public source, minus the two
already measured as the generalization probe. These are small — 3 MB to 1.4 GB compressed, about 2.7 GB total —
and they are two genuinely different domains: MSR is enterprise proxy/print/campus/project storage, FIU is
university web caches with strong daily cycles.

**Cells:** plain SIEVE control, `ghost-fp=0.25` (the budget setting the sealed verdict recommends) and
`ghost-fp=0.5` (the frozen finalist), at both cache sizes. Nothing else, because the question is consistency of
the recommendation, not a new search.

**Capacity:** `int(fraction × unique_objects)`, with `unique_objects` counted by the simulator at capacity 1 and
pinned to each file's digest in `config/improvement_capacities.json`, exactly as everywhere else in the study.

## The pre-declared decision rule

Stated here, before any cell runs, so the answer cannot be chosen after seeing it.

**The improvement is judged consistent within a family if:**

1. **every** trace in the family has a positive reduction at the 0.1% cache for `ghost-fp=0.25`; and
2. the family median at the 0.1% cache is at least **+0.5%**; and
3. **no** trace in the family is worse than **−1.0%** at either cache size.

**It is judged inconsistent if** any trace is negative at the 0.1% cache, or two or more traces are worse than
−1.0%.

**Anything else is reported as mixed**, naming the traces that fail and by how much. A family that is "mostly
positive" is not reported as consistent.

## Why this rule and not a pooled average

A pooled mean over a family can be carried by one large-gain trace while other traces lose. The rule above
requires **every** trace to be positive at the small cache, which is the claim a practitioner actually needs:
"if I apply this to a trace from this family, it will not hurt me". The median condition stops a family being
declared consistent on traces that are all barely above zero.

## What this cannot show

Twenty-two traces from two families is still two families. It shows that the mechanism behaves consistently
within MSR and within FIU, and says nothing about a third. It also cannot separate "the family matters" from
"these particular workloads matter", because the families are not matched on any statistic.

## Results (corrected 2026-12-06: re-run at exact cache sizes)

> The first pass sized every cache from SIEVE's miss count at capacity 1, which counts requests whose object
> differs from the previous request, not distinct objects (on `fiu_casa`, 8,972,460 against a true 325,844). Its
> "0.1%" caches were 0.2-8% of the footprint, and its "10%" caches 17-820%. All its numbers are superseded. They
> are kept in the appendix below because they were reported. The correction and its evidence are in
> `docs/review_20261206_errata.md` (E1). The capacity line in "What is measured" above describes what the
> protocol intended; the counts it relied on were wrong.

Source: 210 simulator logs in `local_results/improvement/review_20261206/rerun_logs/`, distinct-object counts
from a full pass over each file (`true_unique_objects.csv`), summarised by `analyze_rerun.py` into
`consistency_corrected.csv`. Same binary and flags as the first pass; capacity = `int(fraction × distinct)`.
Twenty panel traces (12 MSR, 8 FIU) plus the metaStorage block trace, four ghost settings and plain SIEVE, both
sizes. Signs are tested on exact miss counts, not on rounded percentages.

### The pre-declared rule, applied

| configuration | family | traces | median 0.1% | minimum 0.1% | worst at either size | verdict |
|---|---|---|---|---|---|---|
| `ghost-fp=0.25` | FIU | 8 | **+9.142%** | +2.372% | +0.011% | **consistent** |
| `ghost-fp=0.25` | MSR | 12 | +1.328% | +0.0001% (`msr_web_2`, 6 misses) | +0.0001% | consistent* |
| `ghost-fp=0.5` | FIU | 8 | +9.799% | +3.005% | +0.044% | consistent |
| `ghost-fp=0.5` | MSR | 12 | +1.978% | +0.0001% (`msr_web_2`, 7 misses) | −0.804% (`msr_prn_1`, 10%) | consistent* |
| `ghost-ratio=0.25` | FIU | 8 | +5.471% | +1.838% | +0.010% | consistent |
| `ghost-ratio=0.25` | MSR | 12 | +1.348% | +0.0001% | −1.330% (`msr_prn_1`, 10%) | mixed |
| `ghost-ratio=0.5` | FIU | 8 | +7.106% | +2.115% | +0.009% | consistent |
| `ghost-ratio=0.5` | MSR | 12 | +1.788% | +0.0001% | −1.005% (`msr_prn_1`, 10%) | mixed |

*MSR meets the rule only by its letter: every trace has a positive reduction at 0.1%, but on `msr_web_2` (miss
ratio 0.996, almost no reuse) the reduction is 6 or 7 misses out of 5,155,178. A reader should treat that trace as
unchanged.

**FIU is consistent for every configuration, with large gains.** All eight traces gain at the small cache,
by +2.4% to +39.4% for `ghost-fp=0.25`. Caveat: at a true 0.1% cache, four FIU caches hold 45 to 196 objects
(`webresearch`, `madmax`, `webusers`, `online`), a regime where single evictions move the ratio.

**The first pass's MSR failure was an artifact.** It reported `msr_src1_0` negative (−0.35% to −0.52%) for all
four settings. At the true 0.1% cache it gains +0.26% to +0.39%.

### The 10% cache

| configuration | median over 21 traces | negative cells | worst |
|---|---|---|---|
| `ghost-fp=0.25` | **+1.139%** | **0/21** | +0.007% |
| `ghost-fp=0.5` | +1.422% | 1/21 | −0.804% (`msr_prn_1`) |
| `ghost-ratio=0.25` | +0.944% | 1/21 | −1.330% (`msr_prn_1`) |
| `ghost-ratio=0.5` | +1.311% | 1/21 | −1.005% (`msr_prn_1`) |

The first pass's "eleven traces read exactly 0.000% at 10%" came from caches larger than the footprint. At the
true 10% cache the ghost gains on every trace for `ghost-fp=0.25`, and by more than 10% on four FIU traces
(`casa`, `homes`, `ikki`, `webmail`) and on `msr_proj_0`. The summary "this is only a small-cache effect" is
contradicted on both families.

### The two implementations are different retention policies

| comparison | cells | median abs. difference | cells > 0.5 pp | largest difference |
|---|---|---|---|---|
| `ghost-fp=0.25` vs `ghost-ratio=0.25` | 42 | 0.150 pp | 16 | 26.19 pp (`fiu_webmail`, 10%: +37.67% vs +11.49%) |
| `ghost-fp=0.5` vs `ghost-ratio=0.5` | 42 | 0.250 pp | 15 | 29.75 pp (`fiu_webmail`, 10%: +42.33% vs +12.58%) |

The direct-mapped fingerprint table keeps entries for a random, long-tailed number of evictions, so it remembers
some victims far longer than a FIFO of the same size. On traces whose reuse distances exceed `g·C`, such as the
FIU web traces at 10%, that is worth much more than exact recall. Of the 16 cells at 0.25 that differ by more than
half a point, the fingerprint table wins 13. The exact ghost wins 3: `fiu_homes`, `msr_prn_0` and `msr_usr_1`, all
at 10%. "The same policy" is not a defensible description.

## Appendix: superseded first pass at wrong cache sizes (kept for the record)

Source: 200 saved `complete.json` records from `scripts/beyond_paper_run.py run --consistency`. All four
configurations across 20 traces, both sizes, no omissions.

#### The pre-declared rule, applied

| configuration | family | traces | median 0.1% | minimum | negatives | worse than −1% | verdict |
|---|---|---|---|---|---|---|---|
| `ghost-fp=0.25` | MSR | 12 | +1.375% | −0.517% | 1 | 0 | **mixed** |
| `ghost-fp=0.25` | FIU | 8 | +1.066% | +0.024% | **0** | 0 | **consistent** |
| `ghost-fp=0.5` | MSR | 12 | +1.568% | −0.486% | 1 | 0 | **mixed** |
| `ghost-fp=0.5` | FIU | 8 | +1.476% | +0.055% | **0** | 0 | **consistent** |
| `ghost-ratio=0.25` | MSR | 12 | +1.382% | −0.465% | 1 | 0 | **mixed** |
| `ghost-ratio=0.25` | FIU | 8 | +0.812% | +0.022% | **0** | 0 | **consistent** |
| `ghost-ratio=0.5` | MSR | 12 | +1.596% | −0.348% | 1 | 0 | **mixed** |
| `ghost-ratio=0.5` | FIU | 8 | +1.074% | +0.030% | **0** | 0 | **consistent** |

**FIU is consistent for every configuration: eight of eight traces positive at the small cache, and nothing
worse than −1% anywhere.** The median is +0.81% to +1.48%.

**MSR is mixed, and the reason is one trace.** `msr_src1_0` is negative at the small cache for all four
configurations, between −0.348% and −0.517%. Eleven of twelve MSR traces are positive; the rule as written
requires every trace, so MSR cannot be called consistent, and it is not called consistent.

That is the honest answer and it is also a useful one: the failure is **one trace out of twenty**, it is the
same trace for both implementations and both ratios, and it is small in every case (−0.35% to −0.52%). A rule
that declared MSR consistent on eleven of twelve would not be a rule.

#### The two implementations agree across the panel

This panel was designed to test the claim that the exact-ID ghost and the fingerprint ghost are the same policy,
which rested on 9 development traces. Across 20 unseen traces from two families:

| comparison | cells | median difference | largest difference |
|---|---|---|---|
| `ghost-fp=0.25` vs `ghost-ratio=0.25` | 40 | **0.000 pp** | **3.25 pp** |
| `ghost-fp=0.5` vs `ghost-ratio=0.5` | 40 | **0.000 pp** | **7.49 pp** |

**The median difference is zero, and that hides the interesting part.** On most cells the two are identical to
three decimals. On one they are not: `msr_web_2` at the 10% cache gives **+0.00%** for exact IDs at ratio 0.25
against **+3.26%** for fingerprints, and at ratio 0.5 the ordering reverses (**+3.24%** exact against
**+10.74%** fingerprint). That single trace accounts for the 7.49 pp maximum.

So the honest form of the claim is narrower than "they are the same policy". **They agree to within 0.5 pp on
36 of 40 cells at ratio 0.25 (34 of 40 at ratio 0.5), and on one read-heavy trace with a large working set the
fingerprint ghost is materially better** — 3.26 points better at ratio 0.25, 7.49 at ratio 0.5.
`msr_src1_0` is negative for both, which is evidence of agreement on a failure rather than a success.

#### Where the large gains are

The panel also contains this study's largest single result: `fiu_casa` at +22.7% (`ghost-fp=0.25`) and +23.6%
(`ghost-fp=0.5`), with `msr_proj_0` at +12.9% / +13.5% and `msr_proj_4` at +10.3% / +15.5% at the large cache.

The distribution is therefore heavily skewed: most traces gain 0 to 3%, a few gain 10 to 24%, and one loses
0.5%. **A mean over this panel would be dominated by the tail**, which is exactly why the pre-declared rule used
per-trace signs and a median rather than an average.

#### The 10% cache

Eleven of the twenty traces show **exactly 0.000% for all four configurations** at the 10% cache, because
their working set fits or the ghost table is irrelevant at that size. The exceptions are informative rather
than noise:

* `msr_proj_4` gains **+10.3% / +15.5%** at 10%, a trace where the small cache barely moved (+0.29% / +0.22%)
* `msr_proj_2` gains +0.71% / +1.12%
* `msr_web_2` gains +0.00% with the fingerprint ghost but **+3.4%** with exact IDs at ratio 0.25 — the one cell
  in the panel where the two implementations diverge materially, and it favours round one's implementation

The 10% story is therefore the same as everywhere else in this study: usually nothing, occasionally large, and
not predictable from the small-cache result. `msr_proj_4` and `msr_web_2` are the counter-examples to "this is
only a small-cache effect" that are worth naming.
