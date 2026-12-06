# Large caches: what the data says is actually missing, before anything is built

Written before any code. This document exists so the next candidate is aimed by measurement rather than by
intuition, and so that a negative result here is a result rather than a surprise.

> **Correction, 2026-12-06.** The table under "The measurement that decides whether `freq2` is worth building"
> was mis-computed: it said some policy beats SIEVE on 12 of 40 cells at the 10% cache, by a median +0.99% and
> at most +2.26%. Recomputed from `headroom.csv` (`sieve_relative_to_best`, 40 non-degenerate cells), a better
> online policy exists on **26 of 40** cells, the median gap on those cells is **+2.25%**, 14 exceed 2%, and
> the maximum is **+24.57%**. The section below is corrected in place, and so are the conclusions drawn from
> it. All headroom percentages here are relative to the *best policy's* miss ratio, `(m_SIEVE − m_best)/m_best`.
> The ghost's 10% figures quoted below came from the sealed traces. The 21-trace panel re-run at exact cache
> sizes gives a median of +1.14% at 10% for `ghost-fp=0.25` (`docs/review_20261206_errata.md`, E1 and E9).

## The premise needs correcting

"Cache size" in this study is a fraction of the trace's **object footprint**, not an absolute byte count. A 10%
cache on `meta_reag` holds 1.2 million objects; on `twitter_cluster49` it holds 2.2 million. So "large cache"
already appears in the grid as the 10% column, and the ghost has been measured there all along.

## What the measurements actually show at the 10% cache

From `local_results/improvement/headroom.csv` (40 cells, 12 online policies each):

| comparison at the 10% cache | median | what it means |
|---|---|---|
| SIEVE vs **best online policy** | **+0.55%** | SIEVE is already within a rounding error of the best competitor |
| SIEVE vs **Belady (offline optimum)** | **+6.64%** | there is real room, but not against any online policy |
| SIEVE vs **LRU** | +2.64% | and it loses outright on 10 of 40 cells |
| SIEVE vs **FIFO** | **+16.27%** | loses on only 1 of 40 |

Three consequences follow, and they change what a large-cache candidate should try to do.

**1. The room is against the offline optimum, not against competitors.** A candidate that beats TwoQ or LHD by a
tenth of a point at the 10% cache has achieved very little, because SIEVE is already 0.55% from the best of
twelve. The 6.64% gap to Belady is the actual opportunity, and closing it requires information no online policy
has — which is why the ghost returned +0.02% to +0.11% at that size and −4.5% on Wiki.

**2. SIEVE is not weak at large caches; it is weak at large caches on specific traces.** The median gap to the
best online policy is 0.55%, but the maximum is 24.57% (`twitter_cluster34`, where LHD wins) and the top six are
all Twitter clusters with a learner or reuse-distance policy winning. That is a **tail** problem, and a
mechanism aimed at the median will not touch it.

**3. The losses are to LRU, not to exotic policies.** SIEVE loses to plain LRU on 10 of 40 cells at 10%, and to
FIFO on only 1. That is the opposite of the paper's framing: at small caches SIEVE's problem is that the hand
sits behind the head and evicts new objects; at large caches its problem is that **an object hit once is
protected as strongly as an object hit a hundred times**, because one bit cannot distinguish them.

## Therefore the candidate must add recency-or-frequency discrimination at low cost

The ghost cannot do this. A ghost remembers *that* an object was seen recently, not *how often*, and at a large
cache almost everything is seen recently, so the table mostly records noise. That is exactly the behaviour
measured: +0.02% to +0.11% at the 10% cache.

What is missing is the thing LRU has and SIEVE deliberately gave up: **recency ordering among objects already in
the queue**. SIEVE's claim is that this is unnecessary because the hand's position encodes it. At a large cache
the hand moves rarely relative to the number of objects, so the encoding breaks down.

So the candidate is a **second bit, used as a frequency counter, spent only where it buys discrimination**:

* **Named:** `freq2` — promote the visited bit to a 2-bit saturating counter.
* **Mechanism.** The `Sieve_evict` hand already reads the bit. With two bits, a first reference sets counter 1
  and a second sets 2; the hand clears 2→1 and 1→0 before evicting, so an object hit twice survives two hand
  passes instead of one. Objects hit once are unchanged, so the small-cache behaviour is preserved exactly.
* **Cost:** **1 extra bit per cache slot**, 2 bits total against SIEVE's 1. That is inside every budget this
  study has declared, including the 8-bit cap, and it is *less* than the ghost's 8.25 at its smallest setting.
* **Off control:** `freq2=0` must be bit-identical to plain SIEVE, enforced by the same differential test that
  caught the two `pf` defects.
* **Why it might work at large caches specifically.** At a 10% cache an object's second reference is far more
  informative than at a 0.1% cache, where a returning object usually returns after being evicted. So the same
  bit should matter more at the larger size, which is the size the ghost could not help.
* **Why it might not.** Two bits is still a coarse counter, and the paper's own Figure 8/9 sweeps show SIEVE
  already handles Zipf skew well; a 2-bit CLOCK variant is close to a known algorithm and may simply reproduce
  CLOCK's numbers, which SIEVE beats.

## The test, fixed before implementation

Both cache sizes on the nine development traces, then the five sealed traces, then the 20-trace consistency
panel. The bar, stated now:

* **Success at large caches:** the 10% median reduction against SIEVE is at least **+1.0%**, no trace is worse
  than −1.0%, and it is better than the ghost's 10% result on the same cells.
* **Failure:** the 10% median is below +0.3%, or any trace is worse than −2%.
* Anything between is reported as a marginal result, not rounded to either side.

**And the honest prior, written down so it can be checked later:** the headroom analysis says SIEVE is 0.55% from
the best of twelve online policies, so a candidate that gains more than 1% at the 10% cache is claiming to beat
the best published policies by roughly double their distance from each other. That is unlikely, and the likely
honest outcome is that `freq2` is marginal at 10% and neutral at 0.1%.

## The measurement that decides whether `freq2` is worth building

Before writing any C, one more number from the same table settles the design question.

| at the 10% cache (corrected 2026-12-06) | value |
|---|---|
| cells where **SIEVE is already the best or tied-best** of twelve online policies | **14 of 40** |
| cells where some policy beats SIEVE | **26 of 40** |
| median gap on those 26 cells | **+2.25%** |
| cells where the gap exceeds 2% | 14 of 40 |
| largest gap anywhere | **+24.57%** (`twitter_cluster34`, LHD) |
| median gap over all 40 cells | +0.55% |

**SIEVE is the best online policy on 14 of 40 large-cache cells. On the other 26 the best competitor beats it
by a median of 2.25%, and by more than 9% on six Twitter clusters.** The earlier version of this table claimed a
hard ceiling of about one percent. The data does not support that claim: the room against the published field
is small in the median but substantial on a minority of traces.

SIEVE is not weak at large caches in general: it is competitive on most traces. The weakness that does appear
is a **tail** of six Twitter clusters where LHD, LIRS or TinyLFU win by 9% to 25%, plus a middle band of about
eight cells at 2-9%. Those cells pull the mean up while the median over all 40 stays at 0.55%.

## What that means for `freq2`

`freq2` was designed against a premise the data does not support. Reframed honestly:

* **As a general improvement, it is unlikely to be worth building.** On the median cell the room is 0.55%,
  and the baseline already includes TwoQ and CLOCK, the closest existing implementations of a small frequency
  counter. `freq2` would most likely land near CLOCK's numbers. (The original argument here relied on the
  mis-computed "0.99% field". With the corrected table, the case against `freq2` rests on its closeness to
  CLOCK, not on the absence of room.)
* **As a tail-targeted mechanism it could still be worth measuring**, but only if aimed at the six traces where
  the gap is 9-25%, and those are Twitter clusters where the winner is a *learner* (LHD, LIRS) rather than a
  counter. A 2-bit counter is not a learner and would probably not close a 25% gap.

**Recommendation, stated plainly: do not build `freq2` as a general large-cache improvement.** The median prize
is small, the prize on 26 cells is real but sits mostly on traces where a learner or a reuse-distance policy
wins, and the two counter-like candidates that would compete for it, CLOCK and TwoQ, are already in the
baseline.

## What would actually be worth trying instead

Three options, in order of how much the data supports them:

1. **Keep the ghost and accept its size limit.** On the sealed traces it is +3.148% median at the small cache
   and +0.070% median at the large one, at 8.25 bits, with one loss (`wiki_2019u`, −2.17% at 10%). On the
   21-trace panel at exact sizes it is +1.14% median at 10% with no losses. It is mainly a small-cache
   mechanism that rarely hurts at large caches. That last point is a hypothesis, given the sealed Wiki loss.
2. **Attack the tail, not the median.** The six cells with 9-25% gaps are the only place a large-cache gain
   exists. That needs the mechanism that wins there — a learner or a reuse-distance structure — not a counter.
   That is a different study, and this one has no training split to evaluate a learner honestly.
3. **Report the finding.** "At the 10% cache SIEVE is best or tied-best of twelve online policies on 14 of 40
   cells, and the median gap is 0.55%. Where it is beaten (26 cells), the median gap is 2.25% and the largest
   is 24.6%" is a more useful result than a marginal candidate.

## What is being done rather than proposed

Nothing in this document is implemented. `freq2` is **not** being added to the codebase, because the measurement
removed the premise for it. If the decision changes, this document is the specification and the test bar is
already written above.
