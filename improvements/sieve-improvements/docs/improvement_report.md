# SIEVE improvement study: what the measurements say

Status (2026-12-06): **the study is measured and reported.** All five sealed traces ran; the frozen finalist failed
(§3). A second sealed test of the exploratory `ghost-fp=0.25`, on 15 traces no variant had touched, was declared in
amendment 14 before its data was downloaded; its result is in §6, with a diagnosis of the Wiki loss and two
replication checks. Every number traces to a saved file named beside it, and `scripts/verify_improvement_numbers.py`
re-derives the paper's and this report's headline numbers from the raw records.

## 0. Where this study sits in our own project

This is **round two of our own improvement work**, not a new direction and not someone else's idea carried
forward. The record, so a reader is not misled:

* **Presentation II** reported our first improvement, **SIEVE-G**: SIEVE plus a bounded FIFO of
  recently evicted object IDs, where a returning ID is re-inserted already marked visited. It was
  pre-registered with four correctness gates and a held-out test on 29 Twitter clusters, and it **passed its
  own rule** at both cache sizes (mean +1.90% at 0.1%, +0.45% at 10%, 19 better / 8 equal / 2 worse at 0.1%,
  7 / 22 / 0 at 10%). Its exact-ID ghost costs about 22 bytes per cached object; a 16-bit fingerprint variant
  **failed** at 10% (12 of 29 worse) because 65,536 values cannot hold a table that size.
* **The same deck's closing slide announced this study**: "Four candidates, frozen before any run — a
  fingerprint ghost, an adaptive ghost, a two-victim choice, a probation segment", a five-trace sealed test,
  and the pass rule "median +2% at 0.1%, no loss at 10%, no cell below −2%". Everything below is that promise
  being kept: the four candidates are the four named there, and the sealed test is the one named there.
* **What is genuinely new here** is therefore not the ghost idea but the evidence about it: a 32-bit
  fingerprint implementation instead of exact IDs, a *pre-declared cost budget* (eight bits per cache slot)
  that SIEVE-G never had, the ghost-size curve up to 4× cache, the two other mechanisms measured rather than
  assumed, a head-to-head of the two rounds in one build, the first measurement of S3-FIFO and TwoQ in this
  artifact, S3-FIFO's own parameter sensitivity, two C defects caught by a differential test, and the sealed
  cross-validation in which round one's exact-ID ghost and round two's fingerprint ghost agree on a 14% gain
  to four hundredths of a point.

So SIEVE-G and this study are related as hypothesis and re-test. Where they disagree, §2 says which
measurement is which and why the implementations differ; neither result is discarded.

Frozen protocol: [improvement_protocol.md](improvement_protocol.md), with dated amendments (1 and 5-14; 2-4 were never written, see its review note). The rules
were fixed before any run; the amendments record implementation facts, two `pf` defects found by the
differential test, a corrupt download, a reduced sealed set declared before it ran, and an I/O artifact — each
written before the run it affects.

---

> **Corrected 2026-12-06.** An independent review recomputed this report's claims from the saved records and
> found errors that change conclusions. The full list, with evidence, is `docs/review_20261206_errata.md`. In
> short:
> * **Sealed verdict (E2, E3):** the frozen finalist `ghost-fp=0.5` fails Rule A on conditions 3 (mean at 10% is
>   −0.415%) and 4 (worst cell −4.511%), and fails Rule B as worded. `ghost-fp=0.25` was a reported sensitivity
>   (amendment 10). Its Rule B result is exploratory, and it costs 8.25 bits, which is **not** inside the 8-bit
>   budget. The pre-seal rule script reads Rule B more narrowly, and under that reading the finalist would meet it at
>   0.1%. The protocol text is followed and the alternative is reported.
> * **The Wiki loss was not predicted (E5).** The development Wiki trace gained +1.6% at the same settings.
> * **Beyond-paper and consistency cache sizes were wrong (E1).** They came from SIEVE's miss count at capacity 1,
>   not from distinct objects. Every number in §3.1 and every beyond-paper number except `metakv_202210` is
>   superseded by the re-run at exact sizes: FIU median +9.14%, MSR +1.33% at 0.1%, median +1.14% at 10%, no
>   losses. `metakv_202401` is withdrawn.
> * **Share of gap closed (E4):** cluster41 is 53%, not 39%. Tencent is 76-77% at 0.25 and 83% at 0.5.
> * **Exact against fingerprint ghost (E7):** the two agree on most cells but differ by up to 26 points at exact
>   sizes. Like for like, the memory saving is about 2x, not twenty-fold.
> * **Large-cache table (E9):** 26 of 40 cells have a better online policy, median gap +2.25%, maximum +24.57%.
>   The 0.99% and 2.26% figures in §3.3 are wrong.
> * **`probation` + `ghost-fp` (E13):** the combined configuration never activated the ghost, so §2.2's "adding the
>   ghost does not rescue it" is withdrawn.
> * Claims in §2.6 written before the sealed run ("never negative", "inside the 8-bit budget") are refuted by it.
>
> The summary table below is corrected. Later sections keep their original text where only this block corrects
> them, and the corrected statements are in the paper (`paper/main.md`).

## Summary: what this study establishes

Fifteen claims, each with the count that supports or refutes it. Nothing here is stronger than the evidence.

| claim | verdict | evidence |
|---|---|---|
| Round one's ghost gain reproduces with fingerprints | **Supported on development data, not in general** | dev: 12 of 17 cells exact-ID better, median +0.031%. Exact-size panel: median abs. difference 0.15 pp but up to 26.2 pp; two retention policies. Memory saving ~2x like for like (33 bits vs 64+ per entry) |
| The ghost never hurts | **Refuted** | sealed wiki_2019u: −2.168% at 0.25x, −4.511% at 0.5x, −8.094% at 1.0x |
| The gain is real on held-out traces | **Supported** | complete 5-trace sealed grid; median +3.148% at 0.1% for 0.25x, and round one agrees on cluster41 to 0.039 pp |
| The gain is uniform across workloads | **Refuted** | sealed range −8.09% to +14.11%; exact-size panel range +0.0001% to +39.35% at 0.1% |
| Rule A's full claim passes | **Refuted** | the frozen finalist fails conditions 3 and 4. The 0.25x sensitivity fails only condition 4 (−2.168%) |
| Rule B's narrow claim passes for the frozen finalist | **Refuted as worded** | worst cell −4.511% < −3.0%. The pre-seal script's 0.1%-only reading would pass it at 0.1%. 0.25x meets it, but that result is exploratory |
| The frozen finalist is the right setting | **Refuted** | 0.5x buys at most 0.272 pp where it helps and costs 2.343 pp on the worst cell |
| The mechanism is specific to the paper's families | **Refuted** | exact-size panel: 21 traces from MSR, FIU and metaStorage, 0 losses at either size for 0.25x |
| Meta KV behaves like every other family | **Not established** | `metakv_202210` +0.59% / +0.96%. Tencent also gains +1.1-1.4% at 10%, and so does the exact-size panel (median +1.14%). `metakv_202401` withdrawn |
| SIEVE's weakness is at large caches | **Refuted** | at 10% it is best or tied-best of 12 on 14/40 cells; at 0.1% it is beaten on 40/42 non-degenerate cells |
| The ghost closes SIEVE's small-cache gap | **Supported on Tencent** | 76-83% on both Tencent traces, 53% on cluster41, 3-4% on cluster29 |
| Our ghost beats S3-FIFO | **Refuted** | S3-FIFO better on 15 of 18 cells, median −0.674%, and it wins every family median |
| Our ghost beats TwoQ | **A tie, not a win** | 10 of 18 cells, median +0.047% |
| `ghost-fp=0.25` passes a second sealed test (amendment 14) | **Refuted** | 15 new traces, 30 cells: median +0.642% at 0.1% (Rule A needs +2.0%, Rule B +1.0%); 29 of 30 gain, worst −1.205% (§6) |
| The Wiki loss is low rescued-per-wasted (pre-stated) | **Not supported** | rescued/wasted 0.59 on `wiki_2019u` vs 0.65 on `wiki_2019t`; the difference is κ, 1.06 vs 0.30 (§6.2) |

**The headline is two failed sealed tests and a safe but small mechanism.** The configuration the protocol froze
fails Rule A, and Rule B as worded. A 0.25x fingerprint ghost (8.25 bits per slot) reduced misses by a median of
**+3.148%** at the 0.1% cache on the five sealed traces, with one loss in ten cells (**−2.168%**, Wiki at 10%). On
21 later traces named in advance it never lost. Tested again on 15 new traces (§6), it gained on 29 of 30 cells and
lost at most 1.205%, but its median gain at 0.1% was **+0.642%**, so it fails both rules on the size of its gain.

**The number that matters most is not the median but the share of the deficit it closes.** At the 0.1% cache
SIEVE is worse than the best of twelve online policies on 40 of 42 non-degenerate cells: median 2.90% behind,
worst 99.5%. On the two sealed traces whose deficit is modest, the ghost closes **76-83% of that gap**. On two
traces whose deficit is severe it closes 53% and 3-4%. So the claim is conditional and much sharper than a pooled median:
*the ghost recovers most of SIEVE's small-cache deficit when the deficit is modest, and its effect is
unpredictable when it is severe.* Read it with two hands: the mechanism works, its benefit is workload-dependent,
and the setting the study froze in advance was too large.

**Two of the four candidates we promised at Presentation II failed, and one more is inert.** The fingerprint
ghost is the only one worth shipping. `pf` is negative nearly everywhere and catastrophic on skewed traces
(−130%); `ghost-adapt` beats the plain ghost on 2–3 cells in 18 while adding a control loop; `victim-k=2` moved
9 misses in 19.4 million evictions. Reporting that is the point of the exercise.

**The one genuinely new piece of knowledge is the risk profile, not a new best policy.** S3-FIFO has the higher
ceiling and a sharp cliff that depends on a ratio whose best value differs by workload — 0.50 on one Twitter
cluster, 0.10 on Wiki where 0.50 is 15.1% worse. The ghost has a lower ceiling and its own cliff, but the cliff is in *its* table size, and
setting it at 0.25 keeps it close to the budget (8.25 bits) and, on the sealed cells, inside Rule B (exploratory). That is a
statement a practitioner can act on, and it is narrower than "we improved SIEVE".

---

## 1. What was built

Four mechanisms, all opt-in `--eviction-params` parameters of the pinned artifact (`0861f82`). With no
parameter the build is bit-identical to the baseline, which is a test (`tests/test_sieve_improve.py`), not
a claim.

| parameter | mechanism | extra state per cache slot |
|---|---|---|
| `ghost-fp=g` | direct-mapped table of `floor(g·C)` 32-bit fingerprints of recently evicted IDs; a miss whose fingerprint is present is inserted already visited | ≈ 33·g bits |
| `ghost-adapt=lo:hi` | the usable part of that table moves between `lo` and `hi`, driven by the measured rate at which a ghost hit is followed by a real hit | as `ghost-fp` + 2 counters |
| `victim-k=k` | when the hand's own victim is one the table remembers, consider the next `k-1` unvisited objects and take the first it does not remember | none (reads the table) |
| `probation=a` | FIFO segment of `floor(a·C)` in front of the SIEVE queue: miss enters it, hit inside it promotes to the main queue already visited, and while it is full its oldest object is the victim | ≈ 65·a bits |

Each has an off control that must reproduce plain SIEVE exactly: `ghost-fp=0`, `probation=0`,
`victim-k=1`, and `ghost-adapt` with `lo == hi` must equal the static table of the same size. All four are
tested (`test_off_settings_that_must_equal_sieve`).

### 1.1 Two real defects, found because the model is independent

`pf` was written, built, and compared against the Python model request by request **before** any study
cell used it. Two defects surfaced, both in the C build:

1. **The segment object was also linked into the main queue.** The pinned `Sieve_insert` prepends every new
   object to the queue; the `pf` path added it to the segment as well. One object in two lists corrupts
   both. Measured: `meta_reag` at 0.1% with `probation=0.1` gave miss ratio **0.6396** against SIEVE's
   0.4457 (43% worse), while the model on the same algorithm gave +0.2%. After the fix the same cell is
   0.4553.
2. **The hand walk ran before the segment test and followed a NULL tail.** With every resident object in
   the segment there is no main queue, so `q_tail` is NULL. On a 3-object cache this hung the simulator.

After both fixes the C build and the model agree on the main queue, the segment contents and the exact
integer miss count at capacities 2, 4 and 7 with `probation` in {0.25, 0.5}. `tests/test_sieve_improve_mutants.py`
carries a mutant for each defect class, so the test that caught these can be shown to still catch them.

---

## 2. Development results

Source: `local_results/improvement/cells.csv` (one row per completed cell) and `summary.csv` (per config per
size). Regenerated by `python3 -B scripts/improve_figures.py`. Development traces only; the sealed test set
is not in these tables.

![ghost size](../local_results/improvement/fig_dev_ghost.png)

**The central development finding: on CDN-like traces the ghost's gain rises monotonically with ghost size,
and it is larger at the 10% cache than at 0.1%.** That is the opposite of the earlier Twitter-only result
(which found the gain concentrated at tiny caches and turning negative at 10%), and it is the reason the
family split matters.

| trace | size | gf 0.25 | gf 0.5 | gf 1.0 | gf 2.0 | gf 4.0 | gfa 0.5 | gfa 1.0 |
|---|---|---|---|---|---|---|---|---|
| meta_reag | 0.1% | +0.31 | +0.47 | +0.63 | +0.80 | **+0.92** | +0.27 | +0.34 |
| meta_rprn | 0.1% | +0.42 | +0.57 | +0.76 | +0.94 | **+1.05** | +0.18 | +0.10 |
| meta_rnha | 0.1% | +0.31 | +0.43 | +0.57 | **+0.69** | — | +0.14 | +0.08 |
| meta_reag | 10% | +0.54 | +0.81 | +1.09 | +1.43 | **+1.69** | +0.61 | +0.56 |
| meta_rprn | 10% | +1.10 | +1.65 | +2.09 | +2.34 | **+2.38** | +1.15 | +0.94 |
| meta_rnha | 10% | +0.95 | +1.30 | **+1.61** | — | — | +0.41 | +0.23 |
| wiki_2019t | 0.1% | **+0.26** | +0.21 | −0.01 | — | — | +0.11 | +0.04 |
| wiki_2019t | 10% | +1.61 | **+1.63** | +0.88 | — | — | +1.43 | — |

All values are percent miss reduction against plain SIEVE on the same trace and size; the dashes are cells
not run. Source `local_results/improvement/cells.csv`.

Three readings follow directly, and they are the study's real result:

1. **On CDN traces, bigger is better, up to the largest size tested.** `ghost-fp=4.0` — a table holding four
   times the cache — gives +2.38% at 10% on `meta_rprn` and +1.69% on `meta_reag`, roughly triple the
   frozen 0.25 setting and twice the 1.0 setting. The curve is still rising at 4.0, so the ceiling is a
   memory cost, not a mechanism limit.
2. **Wiki wants a *smaller* ghost.** The optimum on `wiki_2019t` is 0.25–0.5 at both sizes, and
   `ghost-fp=1.0` at 0.1% is a small loss: 149,411,191 misses against SIEVE's 149,403,083, i.e. 8,108
   extra misses in 149 million requests (−0.005%). Wiki has far fewer keys whose repeats return within one
   capacity (protocol §1.3: 25% against 43–57% on CDN), so a large table mostly stores objects that never
   come back, and every false admission is a mistake.
3. **Adaptation loses to the static table at every size on every development cell.** `ghost-adapt` was
   built to fix the 10% losses seen on Twitter; on the CDN traces it costs about half the gain. It is
   dropped on this measurement, not on theory.

### 2.1 Twitter behaves like the CDN traces, not like the earlier study said

Source: `local_results/improvement/cells.csv`, Twitter rows.

| trace | size | gf 0.25 | gf 0.5 | gf 1.0 | gf 2.0 | gf 4.0 |
|---|---|---|---|---|---|---|
| twitter_cluster26 | 0.1% | +1.16 | +1.26 | +1.35 | +1.46 | **+1.51** |
| twitter_cluster26 | 10% | +0.00 | — | — | +0.00 | — |
| twitter_cluster10 | 0.1% | +0.08 | +0.08 | +0.08 | +0.08 | +0.08 |
| twitter_cluster10 | 10% | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 |

`twitter_cluster26` at the small cache shows the **same monotone rise with ghost size as the CDN traces**,
reaching +1.51% at `ghost-fp=4.0`. That contradicts the earlier Twitter-only study, which found the ghost's
gain concentrated at tiny caches, small in absolute terms, and turning **negative** at 10% (`ghost0.5`:
mean −0.32%, 5 of 17 files worse). The difference is the mechanism: that study used an exact ID-table ghost
at a fixed 0.5 ratio, while this one uses 32-bit fingerprints and varies the size. At 10% on cluster26 both
read zero, so the earlier negative does not reproduce here either.

### 2.2 Where SIEVE fails badly, both mechanisms work — and `pf` wins

Source: `local_results/improvement/cells.csv`, `twitter_cluster50`.

This is the most important development result in the study. `twitter_cluster50` at 0.1% is one of the eight
cells where SIEVE is worse than plain FIFO (protocol §1.3): its miss ratio is **0.8811**, so 88% of requests
miss. Every mechanism that fixes premature eviction gains enormously there, by exact miss counts:

| configuration | n_miss | miss ratio | vs SIEVE |
|---|---|---|---|
| SIEVE (control) | 123,045,193 | 0.8811 | — |
| `ghost-fp=0.25` | 102,391,063 | 0.7332 | **+16.79%** |
| `ghost-fp=0.5` | 102,312,624 | 0.7326 | **+16.85%** |
| `ghost-fp=1.0` | 102,258,401 | 0.7322 | **+16.89%** |
| `probation=0.1` | 100,543,313 | 0.7199 | **+18.29%** |
| `probation=0.25` | 100,545,255 | 0.7200 | **+18.28%** |

Two things follow, and they qualify each other:

1. **The ghost's family effect is really a failure effect.** It is not that "CDN traces like ghosts"; it is
   that a trace where SIEVE evicts before the second request gives any re-admission mechanism a large
   win. `cluster50` is the clearest case: +17% from a table that costs 8 bits per slot.
2. **`pf` wins exactly where it was designed to, and loses everywhere else.** On `cluster50` at 0.1% it is
   the best configuration tested (+18.29%, better than any ghost). On `cluster26` it is −1.04%, on
   `cluster53` −8.96%, and on every Meta CDN cell it is negative. A mechanism that targets the FIFO-loss
   cells helps those cells and hurts the rest, which is a far more useful statement than "pf loses".

The earlier summary in §2.3 reported `pf` as a flat negative because it was pooled over traces where SIEVE
already wins. Pooling hid the effect. Both views are reported here, and the per-cell table is the one to
quote.

### 2.3 Twitter: a degenerate cell, reported and excluded

`twitter_cluster10` is degenerate and is reported rather than hidden: its miss ratio is 0.50 at both cache
sizes and every configuration, because the 10% cache is larger than the working set of the requests this
file contributes. No policy can separate on it. `improve_analysis.py` treats a cell whose spread is below
0.1% of the miss ratio as degenerate and excludes it from every count, by a rule fixed in the script.

### 2.2 `pf` does not help where SIEVE already works

Source: `local_results/improvement/summary.csv`, configs `probation=*`.

| config | size | n | median | mean | worst |
|---|---|---|---|---|---|
| probation=0.1 | 0.1% | 3 | −1.75% | −1.85% | −2.10% |
| probation=0.25 | 0.1% | 3 | −0.75% | −0.79% | −0.97% |
| probation=0.5 | 10% | 2 | −0.68% | −0.68% | −0.87% |
| probation=0.25 + ghost-fp=0.5 | 0.1% | 2 | −0.86% | −0.86% | −0.97% |

`pf` is consistently **worse** than SIEVE on the Meta CDN traces at every segment size, and adding the ghost
does not rescue it. The mechanism was implemented to attack the cells where SIEVE loses to plain FIFO
(protocol §1.3, eight cells, extreme case `twitter_cluster49` at +85% worse than FIFO); on a family where
SIEVE already beats FIFO, a probationary segment only adds a second chance to objects that do not need one.
Whether it helps on the Twitter cells it was aimed at is exactly what the development Twitter cells will
say, and that is reported when they finish.

---

### 2.4 Head to head: SIEVE-G (round one) against `ghost-fp` (round two), and against published baselines

Source: `local_results/improvement/headtohead.csv`, produced by `scripts/improvement_headtohead.py` from the
saved records. This comparison was not possible before: round one was a separate implementation in
`improvements/sieve-g/`, while round two is a parameter of the patched `Sieve.c`. Both are now parameters of the
same build, so they share one binary, one capacity convention and one plain-SIEVE control per cell. The
comparison uses ratio 0.25 and 0.5 for both, and 0.25 is the ratio SIEVE-G pre-registered, so round two is not
given a favourable setting.

**The two ghosts behave almost identically, and the exact-ID ghost is slightly ahead.**

| comparison | shared cells | first better | second better | median delta |
|---|---|---|---|---|
| SIEVE-G 0.25 vs `ghost-fp=0.25` | 18 | 12 | 5 | **+0.026%** |
| SIEVE-G 0.5 vs `ghost-fp=0.5` | 17 | 12 | 4 | **+0.031%** |

The difference is a few hundredths of a percent: the exact-ID ghost is marginally better, and it costs
**22 bytes per cached object** against the fingerprint table's **16.5 bits**. That is the trade the two rounds
are really offering on development data. (Corrected: "twenty-fold" compared round one's ghost stored as full
simulator objects with a fingerprint table. Like for like, 33 bits against 64+ bits per entry, the saving is about
2x. And at exact sizes the two ghosts differ by up to 26 points (errata E7).)

**Both of our ghosts lose to S3-FIFO, and tie with TwoQ.**

| comparison | shared cells | our ghost better | baseline better | median delta |
|---|---|---|---|---|
| `ghost-fp=0.5` vs S3-FIFO | 18 | 3 | 15 | **−0.674%** |
| `ghost-fp=0.25` vs S3-FIFO | 18 | 3 | 15 | **−0.907%** |
| `ghost-fp=0.5` vs TwoQ | 18 | 10 | 8 | **+0.047%** |

This is the most important negative result in the study and it is uncomfortable: **S3-FIFO, which is in the
same artifact and which the SIEVE paper already benchmarks against, beats our ghost on 15 of 18 shared cells.**
On `meta_reag` at the 10% cache the reduction against SIEVE is **+1.47% for S3-FIFO**, +0.88% for
`ghost-ratio=0.5` (round one's exact ghost), +0.81% for `ghost-fp=0.5` and +0.54% for `ghost-fp=0.25`. TwoQ,
which the paper's own Figure 3 shows winning the small caches, is **a tie** — our ghost is ahead on 10 of 18
cells by a median of +0.047%, so neither is clearly better. So the honest claim about our improvement is
narrow: it recovers part of SIEVE's loss **without changing the policy structure**, and it does not make SIEVE
competitive with S3-FIFO. A reader who wants the best miss ratio should run S3-FIFO; a reader who wants SIEVE's
one-bit hit path and can afford 16.5 bits per slot should add the ghost.

**`pf` is worse than reported earlier, not better.** With a half-cache segment on `twitter_cluster26` at 0.1%
it produces 36,488,640 misses against SIEVE's 15,866,095 — **2.3× worse, −130%** — and it is −23% on
`cluster50` at 10%, −17% on `cluster53`, −15% on `wiki_2019t`. That is not a defect: the C build and the
independent model agree to the miss on eight heavy-tailed fixtures (0 divergence), so a large probationary
segment genuinely destroys the cache when the working set is small relative to it. `pf` is only defensible in
the narrow band where SIEVE misses most requests and the segment is small (`probation=0.1` on `cluster50` at
0.1% was +18.29%).

### 2.5 Where each mechanism actually wins — and the S3-FIFO parameter trap

The interesting question is not which policy has the best pooled median. It is which mechanism wins on which
workload, because that is what a reader choosing an eviction policy needs. Sorted by family, from
`local_results/improvement/headtohead.csv`:

| family | best of ours (median) | S3-FIFO (median) | TwoQ (median) | cells | what decides it |
|---|---|---|---|---|---|
| Meta CDN | `ghost-ratio=0.5` +0.74% | **+1.32%** | +0.51% | 6 | S3-FIFO's two-queue admission filter wins outright |
| Wiki | `ghost-ratio=0.25` +1.00% | **+1.79%** | −2.47% | 2 | S3-FIFO wins; TwoQ is actively harmful here |
| Twitter | `ghost-fp=0.5` +0.44% (mean +2.54%) | +2.10% (mean **−0.21%**) | +0.04% (mean **−2.84%**) | 10 | S3-FIFO wins the *median*, but ours wins the *mean*: the published policies have catastrophic tails |

**Read the Twitter row carefully, because it is the crux and it cuts both ways.** S3-FIFO has the better
median (+2.10% against our +0.44%) and is best-of-all on 7 of the 10 Twitter cells, so on a typical cluster it
is the better policy. But its *mean* is negative (−0.21%) because of one trace where it collapses, and ours
does not collapse anywhere: the worst cell for either of our ghosts is exactly **0.000%**, against S3-FIFO's
**−45.4%** and TwoQ's **−55.7%**. A policy chosen on the median is S3-FIFO; a policy chosen to bound the
downside is ours.

**The collapse is real and it is the opposite of the pooled story.** On `twitter_cluster26` at the 0.1% cache,
with identical capacity (12,231 objects) and identical request counts (156,594,627):

| policy | miss ratio | vs SIEVE |
|---|---|---|
| SIEVE | 0.1013 | — |
| `probation=0.1` (ours) | **0.0965** | **+4.76%** |
| `ghost-fp=4.0` (ours) | 0.0998 | +1.51% |
| S3-FIFO, default parameters | 0.1474 | **−45.44%** |
| TwoQ | 0.1578 | **−55.70%** |

Both published policies lose nearly half their hits on this trace at this size, and our ghost is the only
mechanism measured that helps it. That is a genuinely useful finding for a practitioner: at very small
caches, a policy that *filters admission* (S3-FIFO's small FIFO, TwoQ's A1in segment) can be far worse than
one that *re-admits known-returning objects*, because filtering throws away the second reference that a ghost
would have preserved.

**But the honest reading requires the parameter sweep, and it reverses the conclusion.** S3-FIFO's small-cache
behaviour is dominated by its `fifo-size-ratio`, whose default is 0.10. Sweeping it on the same trace and
capacity:

| `fifo-size-ratio` | 0.10 (default) | 0.15 | 0.20 | 0.30 | 0.40 | 0.50 |
|---|---|---|---|---|---|---|
| miss ratio | 0.1458 | 0.1131 | 0.1021 | 0.0974 | 0.0951 | **0.0934** |

At 0.5, **tuned S3-FIFO beats our best mechanism on this trace** (0.0934 against `probation=0.1`'s 0.0965).
So the correct claim is not "we beat S3-FIFO on small Twitter caches". It is narrower and more useful:

* S3-FIFO's *default* configuration is badly suited to very small caches, losing 45% of hits here;
* our ghost is **robust without tuning** — one parameter, one interpretation, and it never needs a
  workload-specific size;
* tuned S3-FIFO still has the better ceiling.

That is a statement about **operational risk**, not about peak miss ratio, and it is the kind of claim that
survives a reviewer asking "did you tune the baseline?" Because we did, and we report that it wins.

**The sweep over all traces shows the sensitivity runs in both directions, and steeply, which is the sharper
finding.** Full table in `local_results/improvement/s3fifo_sweep.csv`. Every row is the same trace at the same
exact capacity, varying only `fifo-size-ratio`:

| trace | size | best ratio | spread across 0.10–0.50 | direction |
|---|---|---|---|---|
| meta_reag | 0.1% | 0.30 | 0.6% | larger better, mild |
| meta_reag | 10% | 0.30 | 0.6% | larger better, mild |
| **twitter_cluster26** | 0.1% | **0.50** | **53.9%** | **larger is much better** |
| twitter_cluster26 | 10% | 0.30 | 0.03% | flat |
| twitter_cluster50 | 0.1% | 0.20 | 0.3% | peaks mid-range |
| twitter_cluster50 | 10% | 0.30 | 3.9% | larger better |
| **twitter_cluster53** | 0.1% | **0.10** | **22.6%** | **larger is much worse** |
| **twitter_cluster53** | 10% | **0.10** | 5.4% | **larger is much worse** |
| **twitter_cluster45** | 0.1% | **0.10** | 1.8% | larger is worse |
| **twitter_cluster45** | 10% | **0.10** | 1.1% | larger is worse |
| **wiki_2019t** | 0.1% | **0.10** | **15.1%** | **larger is much worse** |
| **wiki_2019t** | 10% | **0.10** | 3.4% | **larger is much worse** |
| twitter_cluster10 | both | any | 0.0% | insensitive |

**No single ratio is good everywhere, and the disagreements are steep.** Of the fourteen cell-pairs swept
(seven traces, two sizes), **six are insensitive** to the ratio (spread < 1%), **six are best at 0.10–0.20**
where the default sits, and **two are best at 0.30–0.50**. That distribution is why S3-FIFO as shipped is a
good general policy: most cells do not care. The cells that do care are the problem, and they disagree about
which way to tune:

* **`twitter_cluster26` at 0.1% wants 0.50, and the default is 45% worse** — a 53.9% spread, the largest in
  the table. This is the cell where S3-FIFO collapses.
* **`wiki_2019t` at 0.1% wants 0.10, and 0.50 is 15.1% worse**; at 10% the same ratio costs 3.4%. Tuning for
  the Twitter case would damage this one.
* **`twitter_cluster53` at 0.1% wants 0.10, and 0.50 is 22.6% worse**, and `twitter_cluster45` prefers 0.10 at
  both sizes (1.8% and 1.1% spreads). Two clusters in the same family as the one that wants 0.50 want the
  opposite, so the tuning cannot be done per family either.

So a practitioner choosing S3-FIFO must tune per workload, and tuning it wrong is as damaging as not tuning —
a different statement from "S3-FIFO is better", and the one the data supports. Our ghost has no equivalent
failure mode: its ratio changes the size of a table that only ever *adds* a second chance, so a wrong setting
costs memory rather than hits, and the worst cell across every configuration measured is exactly **0.000%**.
That asymmetry is the real comparison. S3-FIFO has the higher ceiling and a sharp, workload-dependent cliff;
ours has a lower ceiling and a table-size cliff that 0.25 avoids. Which is preferable depends on whether the operator knows the workload,
and neither is universally right.

**A run artifact worth recording.** One sweep cell (`cluster45` at 0.1%, ratio 0.10) died with `SIGABRT` while
other jobs held memory, and the same command run alone completed normally (227,773,739 requests, miss ratio
0.4716). It was memory pressure, not a defect, and the cell is re-run rather than reported as a failure.

### 2.6 Which mechanism to use, and when

Everything measured in this study, reduced to the decision a reader actually faces. Reductions are against
plain SIEVE on the same cell; "ours" means the better of `ghost-ratio` (round one, exact IDs) and `ghost-fp`
(round two, fingerprints), which differ by hundredths of a percent.

| situation | use | why | evidence |
|---|---|---|---|
| Best miss ratio on Meta CDN or Wiki | **S3-FIFO** | its admission filter captures one-hit wonders before they cost a slot | +1.32% / +1.79% median, best-of-all on 8 of 8 cells |
| Best *typical* miss ratio on Twitter | **S3-FIFO**, tuned | best median, and its ratio is tunable | +2.10% median, best-of-all on 7 of 10 |
| Very small caches on skewed traces, no tuning budget | **our ghost** | never negative; needs no workload-specific size | worst cell 0.000%, vs S3-FIFO −45.4% |
| SIEVE worse than plain FIFO (`cluster50`) | **`probation=0.1`** or `ghost-fp` | both repair the failure; `pf` is slightly ahead there | +18.29% (`pf`), +16.85% (`ghost-fp=0.5`) |
| Cache already large (10%) and stable | **`ghost-fp=0.5`** | the cheapest mechanism that still gains | +0.81% on `meta_reag` at 16.5 bits |
| Must stay near 8 bits per slot | **`ghost-fp=0.25`** | the cheapest setting measured (8.25 bits; just over the budget) | +0.54% on `meta_reag`, +16.79% on `cluster50` |
| Cannot afford any extra metadata | **plain SIEVE** | every mechanism here costs bits | — |

**Two mechanisms are not worth using as implemented, and the report should say so.** `pf` at 0.25 or larger is
negative almost everywhere (−0.97%, −1.05% medians) and catastrophic at 0.5 (−130% worst). `ghost-adapt` is
close to useless: at 0.5 it beats the plain ghost on only **3 of 18** cells, and at 1.0 on **2 of 18**, while
adding a control loop and a second parameter. It is a mechanism that is strictly dominated in practice, not a
mechanism that fails (it never goes negative). Both were candidates we named at Presentation II, and both
failing to earn their keep is a result, not a gap.

**The honest summary of the whole study**, in one sentence per claim:

1. The fingerprint ghost reproduces round one's gain at ~1/20 the memory. *Supported* (12 of 17 cells better
   than the exact ghost, median +0.031%).
2. It is robust without tuning. **Refuted by the sealed run** (written before it: `wiki_2019u` is −2.17% to −8.09% at 10%).
3. It is inside the 8-bit budget at 0.25×. **Refuted** (8.25 bits by construction, over the 8-bit budget).
4. It beats S3-FIFO. **Refuted** (S3-FIFO better on 15 of 18 cells, median −0.674%).
5. It beats TwoQ. *Supported on balance, not decisively* (10 of 18 cells, median +0.047% — a tie in practice,
   but it does not lose to TwoQ the way it loses to S3-FIFO).
6. It makes SIEVE best-in-class anywhere. **Not claimed** — S3-FIFO tuned wins on every family's median.

Claim 4 is the one the study set out hoping to make and cannot. Claim 1 is the one it can, and it is the one
that matters for the round-one-to-round-two story. Claim 2 is the one that is genuinely useful in practice and
the one the S3-FIFO sweep put on firm ground.

## 3. The sealed verdict: the frozen finalist fails (corrected 2026-12-06; see [sealed_verdict.md](sealed_verdict.md))

The sealed grid is **complete**: five traces, four configurations, both cache sizes, 40 cells, no omissions.
The verdict is produced mechanically by `scripts/sealed_verdict.py` and recorded in full in
[sealed_verdict.md](sealed_verdict.md).

| configuration | bits/slot | median 0.1% | median 10% | mean | worst | losses | Rule A | Rule B |
|---|---|---|---|---|---|---|---|---|
| `ghost-fp=0.25` (sensitivity) | 8.25 | **+3.148%** | **+0.070%** | +2.142% | −2.168% | 1/10 | FAIL (4) | meets (exploratory) |
| `ghost-fp=0.5` (**frozen**) | 16.5 | +3.420% | +0.098% | +1.928% | −4.511% | 2/10 | **FAIL** (3, 4) | **FAIL** (worst cell) |
| `ghost-fp=1.0` (sensitivity) | 33.0 | +3.588% | +0.107% | +1.540% | −8.094% | 2/10 | FAIL (3, 4) | FAIL |

(The "mean" column pools both sizes. Rule A condition 3 needs a positive mean at *each* size. The 10% means are
+0.051%, −0.415% and −1.058%.)

**Rule A fails for every setting.** `ghost-fp=0.25` misses it on a single condition: its worst cell is
**−2.168%** against a −2.0% bound. Its 8.25 bits are over the 8-bit budget, which condition 6 allows only with the
cost reported.

**As worded, Rule B fails for the frozen finalist**, on its worst cell (−4.511% against −3.0%). The large-cache mean
is not a Rule B condition. `ghost-fp=0.25` meets Rule B, but it was a reported sensitivity, so that is exploratory. **The pre-declared test therefore
rejects the configuration this study froze**, and that is recorded rather than reinterpreted.

### The full grid

| trace | size | SIEVE miss ratio | 0.25 | 0.5 | 1.0 |
|---|---|---|---|---|---|
| twitter_cluster29 | 0.1% | 0.203666 | +0.527% | +0.560% | +0.226% |
| twitter_cluster29 | 10% | 0.046847 | +0.070% | +0.098% | +0.107% |
| twitter_cluster41 | 0.1% | 0.280151 | +14.110% | +14.111% | +14.111% |
| twitter_cluster41 | 10% | 0.086600 | +0.022% | +0.022% | +0.022% |
| **wiki_2019u** | 0.1% | 0.645783 | +0.189% | **−0.190%** | **−0.847%** |
| **wiki_2019u** | 10% | 0.091033 | **−2.168%** | **−4.511%** | **−8.094%** |
| tencent_photo1 | 0.1% | 0.678349 | +3.194% | +3.456% | +3.615% |
| tencent_photo1 | 10% | 0.239092 | +1.082% | +1.122% | +1.282% |
| tencent_photo2 | 0.1% | 0.683896 | +3.148% | +3.420% | +3.588% |
| tencent_photo2 | 10% | 0.244620 | +1.251% | +1.193% | +1.393% |

### What the sealed data says

**Three of the five traces improve at every setting and every size** — cluster29, cluster41 and both Tencent
traces — by +0.02% to +14.1%.

**One trace reverses with table size.** `wiki_2019u` gets monotonically worse as the ghost grows: −2.168%,
−4.511%, −8.094% at the 10% cache. This was **not** predicted: §2 predicted a smaller gain on Wiki, and the
development Wiki trace *gained* +1.61% / +1.63% / +0.88% at the same settings (errata E5).

**The finalist is the wrong setting.** Doubling from 0.25 to 0.5 buys at most **0.272** of a percentage point on
the seven cells where it helps, and costs **2.343** points on the worst cell where it hurts. `ghost-fp=0.25` is
the cheapest setting measured (8.25 bits, just over the budget) and the only one with a single loss. Choosing it
from these cells is a selection on the test set, so it is a hypothesis, which the corrected consistency panel then
supported.

### The independent confirmation

`twitter_cluster41_sample10` was also measured by round one, and the two rounds agree to **0.039 of a
percentage point**: round one's exact-ID ghost recorded **14.0714%** (computed from miss ratios saved to four
decimals, at capacity 25,183) where round two's fingerprint ghost measures **14.110%** (capacity 25,181), with matching SIEVE controls at both cache sizes (0.28 against 0.280151; 0.0866 against
0.086600). Two implementations, two data structures, neither tuned on that trace.

### What this does not license

The Rule A claim, or any statement that the gains grow with the table. They grow on Tencent, are flat on
Twitter and reverse on Wiki.

## 4. The cost cap changes which ghost is defensible

Source: `python3 -B scripts/improve_analysis.py describe --table local_results/improvement/cells.csv`.

Rule A allows at most 8 bits of extra state per cache slot. The fingerprint table costs 4 bytes plus one
occupancy bit per remembered entry, so a ratio `g` costs about **33·g bits** per slot:

| setting | bits per slot | under Rule A's 8-bit cap |
|---|---|---|
| `ghost-fp=0.25` | 8.2 | marginally over |
| `ghost-fp=0.5` | 16.5 | no |
| `ghost-fp=1.0` | 33.0 | no |
| `ghost-fp=2.0` | 66.0 | no |
| `ghost-fp=4.0` | 132.0 | no |

**This is the finding that decides the study.** The settings with the largest gains are the ones the
pre-declared cost condition rules out: `ghost-fp=4.0` buys +2.38% on `meta_rprn` at 10% for 132 bits per
slot, sixteen times the declared budget. Only `ghost-fp=0.25` is anywhere near the cap, and it delivers
+0.31% to +1.10%. The honest claim is therefore **not** "bigger is better"; it is that the gain is a
function of memory, the useful range is far outside the budget a one-bit algorithm is meant to keep, and a
reader who wants +2% must pay for it.

The same table shows the other side: at `ghost-fp=2.0` and `4.0`, `wiki_2019t` becomes **worse** than
SIEVE (−0.77% and −2.79% at 10%). A big ghost on a trace whose repeats return late is a net loss twice over:
it costs the memory and it loses misses.

## 4. What the sealed test can and cannot show

The frozen ceiling (protocol §3.1), computed before any run from the eleven-policy baselines that already
existed:

| test trace | 0.1% ceiling | 10% ceiling |
|---|---|---|
| tencent_photo1 | +4.01% | −0.19% (SIEVE already best) |
| tencent_photo2 | +3.94% | +0.02% |
| twitter_cluster29_sample10 | +15.75% | +2.23% |
| twitter_cluster41_sample10 | +26.40% | +1.20% |
| wiki_2019u | +0.82% | −2.26% (SIEVE already best) |
| **median** | **+4.01%** | **+0.02%** |

**At the 10% cache, three of five sealed traces are already at the best available online result and the
median ceiling is +0.02%.** Rule A condition 2 is written as median ≥ 0.0% at 10% for that reason; requiring
2% there would guarantee a false negative no policy could avoid.

Stated plainly, in advance: the development numbers (+0.3% to +2.1%) are **below Rule A's +2.0% median at
0.1%** on CDN-like traces. Rule A is likely to fail, and the honest deliverables in that case are Rule B's
narrow claim and the family/scale characterization above. Nothing is tuned after the test to change that.

---

### 3.1 Consistency across a family: 21 more traces

*Rewritten 2026-12-06. The first version of this section reported the first-pass panel, whose caches were sized
from the wrong count (errata E1); its values are recorded in `docs/review_20261206_errata.md` and in the appendix of
`consistency_panel_protocol.md`.*

The sealed test answers "is the gain real on held-out traces"; it cannot answer "does it hold across a family".
A separate panel of **every MSR and FIU file** from the same public source answers that: 12 and 8 traces in two
domains, plus one metaStorage block trace. The rule was fixed before the run (`consistency_panel_protocol.md`): a
family is consistent only if **every** trace is positive at the 0.1% cache, the family median is at least +0.5%,
and nothing is worse than −1%. Caches are `int(fraction × distinct objects)`, with distinct objects counted by a
full pass over each file; 210 cells, signs tested on exact miss counts.

| family (`ghost-fp=0.25`) | traces | median 0.1% | minimum 0.1% | worst at either size | verdict |
|---|---|---|---|---|---|
| **FIU** | 8 | **+9.142%** | +2.372% | +0.011% | **consistent** |
| **MSR** | 12 | +1.328% | +0.0001% (`msr_web_2`, 6 misses) | +0.0001% | consistent* |
| metaStorage | 1 | +0.582% | +0.582% | +0.017% | (one trace) |

*MSR meets the rule only by its letter: `msr_web_2` (miss ratio 0.996, almost no reuse) gains 6 misses out of
5,155,178, and should be read as unchanged. At the true 10% cache the median over all 21 traces is **+1.139%** and
no trace is negative; four FIU traces and `msr_proj_0` gain more than 10%.

Two further findings from the panel:

* **The two implementations are different retention policies.** At the same size, `ghost-fp=0.25` and
  `ghost-ratio=0.25` differ by more than half a point on 16 of 42 cells, and fingerprints win 13 of them. The
  largest difference is `fiu_webmail` at 10%: +37.67% against +11.49%. The direct-mapped table keeps entries for
  a random, long-tailed number of evictions, so it remembers some victims much longer than a FIFO of the same size.
* **The exact ghost is mixed on MSR.** `ghost-ratio=0.25` and `0.5` lose more than 1% on `msr_prn_1` at 10%
  (−1.330% and −1.005%), so they fail the rule's −1% bound there; the fingerprint table at 0.25 does not.

### 3.2 How much of SIEVE's small-cache deficit the ghost actually closes

*Rewritten 2026-12-06 (errata E4): the first version divided by the gap expressed as a share of the best policy's
miss ratio, which mixed denominators and showed 39% for `twitter_cluster41`.*

For each sealed trace at the 0.1% cache, the share of SIEVE's gap to the best online policy that the ghost closes
is `(m_SIEVE − m_ghost) / (m_SIEVE − m_best)`, with every term measured on the same trace and capacity:

| trace (0.1% cache) | best online policy | `ghost-fp=0.25` | `ghost-fp=0.5` |
|---|---|---|---|
| **tencent_photo1** | LHD | **76%** | **83%** |
| **tencent_photo2** | LHD | **77%** | **83%** |
| **twitter_cluster41** | LHD | **53%** | **53%** |
| twitter_cluster29 | TwoQ | 3% | 4% |
| wiki_2019u | TinyLFU | 23% | −23% |

On `twitter_cluster41` SIEVE goes from 0.280, worse than FIFO's 0.262, to 0.241. Wiki's whole gap is under 1%, so
its shares are noise. The gain tracks how much of SIEVE's deficit is early eviction of returning objects, not the
size of the deficit: TwoQ is 16% below SIEVE on `twitter_cluster29`, and the ghost closes only 3-4% of that.

### 3.3 Why there is no large-cache candidate

*Rewritten 2026-12-06 (errata E9): the first version of this table mis-computed the 10% row.*

From `headroom.csv` (`sieve_relative_to_best`, gaps relative to the best policy's miss ratio; one degenerate cell
excluded at 0.1%):

| cache size | cells | median gap, all cells | SIEVE beaten | median gap where beaten | largest | beaten by >2% |
|---|---|---|---|---|---|---|
| **0.1%** | 42 | **+2.90%** | **40 of 42** | +2.91% | +99.51% | 27 of 42 |
| 10% | 40 | +0.55% | 26 of 40 | +2.25% | +24.57% | 14 of 40 |

At the 10% cache SIEVE is best or tied on 14 of 40 cells, but where it is beaten the median gap is 2.25% and the
largest is 24.57% (`twitter_cluster34`, LHD). The room at large caches is real on specific traces and is
concentrated where learned or admission policies win, which are different mechanism families from re-admission;
`large_cache_analysis.md` argues the recommendation from these corrected numbers. At the 0.1% cache another
online policy beats SIEVE on 40 of 42 cells.

## 4. Costs, measured in the same runs

![cost](../local_results/improvement/fig_cost.png)

Source: `cells.csv` columns `wall_seconds` and `peak_rss_mib`, ratios against the plain-SIEVE cell of the
same trace and size. The fingerprint table is the only added allocation; `pf` adds no allocation, it reuses
the object links. Simulator wall time is labelled as such and is **not** a throughput result.

---

## 5. What cannot be claimed yet

* **No Rule A claim.** The sealed grid is complete and Rule A fails for all three settings; section 3 states
  why and `sealed_verdict.md` records the full grid. As worded, Rule B is met only by `ghost-fp=0.25`, a reported
  sensitivity, so that result is exploratory; the frozen finalist fails it (corrected 2026-12-06, errata E2-E3).
* No generalization claim as a population statement. The 21-trace panel (FIU, MSR, metaStorage) at exact
  cache sizes has no losing cell for `ghost-fp=0.25`, and cloudphysics `w01` gains at both sizes. That supports
  "not specific to the paper's families" and does not estimate an effect size for caches in general. (The
  first-pass beyond-paper counts that stood here used wrong cache sizes; errata E1.)
* No throughput claim. Everything here is object miss ratio from the simulator with sizes ignored.
* The development set is small (9 traces, 2 sizes) and its families are uneven; the family conclusion in
  §2 rests on three CDN traces and one Wiki trace, and is stated as such.

---

## 6. The second sealed test, the diagnosis, and two replication checks (2026-12-06)

Protocols: [improvement_protocol.md](improvement_protocol.md) amendments 14, 14a, 14b (second sealed test) and
[closing_studies_protocol.md](closing_studies_protocol.md) (diagnosis, sampling, CACHEUS seeds), each committed
before its runs. Records: `local_results/closing/runs/`, summarised by `scripts/closing_analysis.py` into
`local_results/closing/summary.json`. Full tables: [closing_studies_results.md](closing_studies_results.md).

### 6.1 Second sealed test of `ghost-fp=0.25`: fails both rules

15 traces no variant had touched (`wiki_2016u`; Twitter `sample10` clusters 20, 22, 24, 2, 19, 14; CloudPhysics
w106, w80, w59, w39, w76, w86, w18, w74), 30 cells, every one run once, none failed.

| | median 0.1% | median 10% | mean 0.1% | mean 10% | worst | losses |
|---|---|---|---|---|---|---|
| all 15 traces | +0.642% | +1.391% | +1.081% | +2.334% | −1.205% (`wiki_2016u`, 0.1%) | 1/30 |
| CloudPhysics (8) | +1.261% | +1.742% | | | | 0 |
| Twitter (6) | +0.481% | +0.165% | | | | 0 |
| Wiki (1) | −1.205% | +1.770% | | | | 1 |

Rule A fails condition 1 only (median at 0.1% below +2.0%). Rule B fails condition 1 (below +1.0%); because that
decides it, the Twitter comparison runs needed only for condition 4 were stopped (amendment 14b). `wiki_2016u`'s SIEVE
misses equal the replication's exactly (1,288,878,260 at 0.1%, 171,390,311 at 10%). On `wiki_2016u` at 0.1% SIEVE
beats all eleven comparison policies, and that is where the ghost loses. On every fully measured CloudPhysics cell
SIEVE trails the best comparison policy by 0.5-22.6%, and the ghost recovers part of that gap on each.

### 6.2 Why `wiki_2019u` loses: the pre-stated hypothesis is not supported

Every diagnostic run reproduced the study binary's miss count exactly. Rescued per wasted re-admission is 0.59 on
`wiki_2019u` (10%, 0.5) against 0.65 on `wiki_2019t`, and lowest of all (0.13) on Twitter 41, which gains 14%. So
the ratio does not separate losers from winners, and the hypothesis fails. What separates them is κ, the other hits
lost per wasted re-admission: 1.06 (0.5) and 1.12 (0.25) on `wiki_2019u`, 0.30 and 0.16 on `wiki_2019t`, −63.5 on
Twitter 41, where 96% of re-admissions are hit before the hand returns and the gain comes from moving a stuck hand.


### 6.3 Do the sampled Twitter clusters bias the replication's means?

All 240 runs (five clusters held in full, each from its 1-in-100 and 1-in-10 copy, FIFO plus eleven policies, both
cache sizes). At the 10% cache sampling barely moves SIEVE's reduction from FIFO (mean difference +0.0008 at 1-in-100,
+0.0010 at 1-in-10), so it does not explain our 10% union mean sitting 0.007 above the paper's. At the 0.1% cache it
can: on cluster 50 the full trace shows SIEVE's tiny-cache failure (−0.182 against FIFO, in the paper's metric), and the sampled copies, whose
caches hold 265 and 26 objects, mostly hide it (−0.080 and −0.012). If the measured mean bias holds for the 19 sampled
clusters in the union, our 0.1% mean is lifted by about 0.012, roughly the 0.010 gap; without cluster 50, by 0.002.
So the 0.1% gap is plausibly a sampling effect, with one cluster carrying most of the evidence. This also means the
second sealed test's Twitter cells (1-in-10 copies) may understate the ghost's gain. Per-cluster table:
[closing_studies_results.md](closing_studies_results.md).

### 6.4 Is the CACHEUS discrepancy a seed draw?

On `wiki_2019t` at 0.1%, eight seeds give 0.0780-0.0813; the paper's dot (0.0825) is 0.0012 outside that range, so
by the pre-stated rule a seed draw explains it. The 0.038 cell (`wiki_2016u`, 0.1%) was not run: each run needs about
2.9 GB plus the 4 GiB headroom, and free memory never reached that today (protocol note of 12:30 MST).

On `wiki_2019t` at 10%, CACHEUS falls into three clusters across seeds: 0.3015 and 0.3016 (seeds 1, 2), 0.2953-0.2963
(seeds 4-8) and 0.2304 (seed 3), a spread of 0.071. The paper's dot for this trace, matched by marker opacity as in
`results/fig4_comparison.csv` (the same marker as its 0.1% dot), is 0.2311. Seed 3 lands 0.0007 from it, and the first
reproduction run measured 0.2294 there, so by the pre-stated rule a seed draw explains the cell. The 0.0218 figure
came from matching our seed-42 run (0.2908, high cluster) to the nearest dot, 0.3126, which is another Wiki trace's
marker. Per-seed values: [closing_studies_results.md](closing_studies_results.md).
