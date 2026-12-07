# Small caches: where the real prize is, and how much the ghost actually took

Companion to `large_cache_analysis.md`. Same method: measure the headroom before proposing anything.

> **Corrected 2026-12-06** (`docs/review_20261206_errata.md`, E4 and E9). The "share of gap closed" table divided
> a gain measured as a share of SIEVE's miss ratio by a deficit measured as a share of the *best* policy's miss
> ratio. That understated cluster41 (39% shown; 53% on one denominator). The cell counts also included one
> degenerate cell (`twitter_cluster35`, where every policy is within the compulsory floor), which the rest of the
> study excludes. Both are corrected in place below. Headroom percentages in the first two tables are relative to
> the best policy, `(m_SIEVE − m_best)/m_best`, which is the definition `headroom.csv` uses.

## The contrast between the two sizes

From `local_results/improvement/headroom.csv`, using its own `sieve_relative_to_best` column (positive means
SIEVE is that much **worse** than the best of twelve online policies):

| cache size | cells | median SIEVE deficit | worst deficit | cells losing by >2% |
|---|---|---|---|---|
| **0.1%** | 42 | **+2.90%** | **+99.51%** | **27 of 42** |
| 10% | 40 | +0.55% | +24.57% | 14 of 40 |

**At the small cache SIEVE is worse than the best online policy on 40 of 42 non-degenerate cells** (it ties on
`twitter_cluster32_sample100` and wins on `wiki_2016u`). At the large cache it is best or tied-best on 14 of 40. The small cache is where the mechanism has room, and it is not close.

## Who wins, and by how much

| rank | winner at the 0.1% cache (the 40 cells where SIEVE is beaten) | cells |
|---|---|---|
| 1 | **TwoQ** | 19 |
| 2 | LHD | 12 |
| 3 | TinyLFU | 7 |
| — | CACHEUS, CLOCK | 1 each |

The ten largest losses are all Twitter clusters, and they are large in absolute terms:

| trace | SIEVE worse than the winner by | winner |
|---|---|---|
| twitter_cluster49 | **+99.51%** | LHD |
| twitter_cluster41.sample10 | **+35.88%** | LHD |
| twitter_cluster43.sample100 | +31.29% | TinyLFU |
| twitter_cluster50 | +25.48% | LHD |
| twitter_cluster42.sample10 | +22.61% | TinyLFU |
| twitter_cluster29.sample10 | +18.70% | TwoQ |
| twitter_cluster33.sample10 | +17.67% | TwoQ |
| twitter_cluster40.sample100 | +15.68% | TwoQ |
| twitter_cluster36.sample10 | +12.45% | TwoQ |
| twitter_cluster51.sample10 | +11.52% | TwoQ |

`twitter_cluster49` at +99.51% is the case the whole study is built on: SIEVE misses nearly **twice** as often
as LHD there.

## How much of that gap the ghost actually closed

This is the part that matters, and it is uncomfortable. On the sealed traces, comparing the ghost's measured
gain against how far behind SIEVE was on that same trace:

Share of gap closed = (m_SIEVE − m_ghost) / (m_SIEVE − m_best), every term on the same trace and capacity.
The deficit column here is a share of **SIEVE's** miss ratio, so it is on the same footing as the gain.

| trace (0.1% cache) | best policy | deficit (% of SIEVE) | `ghost-fp=0.25` gain | closed | `ghost-fp=0.5` gain | closed |
|---|---|---|---|---|---|---|
| **tencent_photo1** | LHD | 4.18% | +3.194% | **76%** | +3.456% | **83%** |
| **tencent_photo2** | LHD | 4.11% | +3.148% | **77%** | +3.420% | **83%** |
| twitter_cluster41.sample10 | LHD | 26.40% | +14.110% | 53% | +14.111% | 53% |
| twitter_cluster29.sample10 | TwoQ | 15.75% | +0.527% | 3% | +0.560% | 4% |
| wiki_2019u | TinyLFU | 0.82% | +0.189% | 23% | −0.190% | −23% |

Tencent's best policy comes from `tencent_full.csv` (ten policies at 0.1%); the others from `headroom.csv`.

**This table is the most useful result in the study, and it cuts both ways.**

Where the deficit is modest (Tencent, 4.1% and 4.2%), **the ghost closes 76-77% of it at 0.25 and 83% at 0.5,
on both traces.** That is the strongest positive statement the measurements support.

Where the deficit is large the picture is mixed. cluster41 has the largest deficit on the sealed set (26.4% of
SIEVE's misses) and the ghost closes **53%** of it. cluster29 (15.8%) is closed by only **3-4%**. Two traces with
large deficits give very different outcomes, and nothing measured here predicts which.

So the summary has three parts. **The ghost repairs most of SIEVE's small-cache deficit on the Tencent traces
(76-83%), about half of it on cluster41, and almost none on cluster29. On Wiki, whose deficit is under 1%, it
closes 23% at 0.25 and widens the gap at 0.5.** The gain tracks how much of the deficit is early eviction of
returning objects, not the size of the deficit.

## What this implies for a small-cache candidate

**The prize is real and large**: a median deficit of 2.90%, a worst case of 99.5%, and 27 of 42 cells losing by
more than 2%. Unlike the large cache, there is room here that dwarfs the ghost's 8.25-bit cost.

**But the mechanisms that win are not the ghost's kind.** TwoQ wins 19 cells and LHD 12. TwoQ is an *admission*
policy with a probationary segment; LHD is a *learner* on reuse distance. The ghost is a *re-admission* policy,
and the measurements show it captures a variable fraction of the gap depending on the trace.

What this suggests, stated as a hypothesis rather than a plan, is that the two failure modes at small caches are
separable:

* **objects evicted before their second request** — what the ghost addresses, and it works;
* **one-hit wonders displacing retained objects** — what TwoQ's admission filter addresses, and `pf` was meant
  to address but failed because it used the wrong segment behaviour.

The `pf` result (−1.0% median, −130% worst) says that a probationary segment implemented as a plain FIFO in
front of the queue is not the answer. TwoQ's advantage comes from **admission control with a bounded A1in
queue**, which is a different design: it decides *whether to admit* rather than *where to insert*.

## What is not being built, and why

No new candidate is added here. The reasons are specific:

1. **The ghost already occupies the re-admission role** and is measured across 50+ traces. A second mechanism
   aimed at the same failure would need to beat it, and the sealed data says the ghost's gain is already
   variable enough that a competitor's win would be hard to attribute.
2. **The admission role is where the winning policies live**, and a TwoQ-like segment has already been tried in
   this codebase as `pf` and failed. A second attempt would need a different mechanism, not a retune.
3. **A learner is out of scope** for the reason given in the paper: no training split, and its cost is not a
   fixed number of bits per slot.

**The defensible finding to report instead:** at the 0.1% cache SIEVE is worse than the best of twelve online
policies on 40 of 42 non-degenerate cells, by a median of 2.90% and a worst case of 99.5%. The ghost closes
**76-83% of that gap on both Tencent traces**, 53% on cluster41 and 3-4% on cluster29, which is the strongest and most informative result
in the study and is reported as a range rather than an average. The remaining room is concentrated where TwoQ
(admission) and LHD (learning) win, which are different families of mechanism from re-admission.

That reframes what this study established. It is not "the ghost gives +3.1% at small caches"; it is **"the ghost
recovers most of SIEVE's small-cache deficit on the workloads where that deficit is modest, and its effect is
unpredictable where the deficit is severe"** — which is a sharper, more testable and more honest claim.
