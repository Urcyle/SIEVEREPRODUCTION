# Protocol: three closing studies (written 2026-12-06, before their runs)

These studies explain or bound results that are already reported. None of them changes a verdict. The second sealed
test of `ghost-fp=0.25` is a separate, confirmatory study: `docs/improvement_protocol.md` amendment 14.

What had already been run when this was written, stated so that nothing below looks predicted after the fact:

* One diagnostic run, used to check that the diagnostic binary reproduces the study binary: `wiki_2019t`, 10% cache,
  `ghost-fp=0.5`. 38,106,881 misses, equal to the saved development cell. Counters: 3,770,362 re-admissions; 598,562
  redundant, 1,177,135 rescued, 1,821,073 wasted (definitions in study 1).
* One CACHEUS run with the rebuilt seeded binary, to check that it reproduces the saved seed-42 run on `wiki_2019t`
  at the 0.1% cache (156,051,892 misses). Its result is recorded with study 3.

## Study 1: why the ghost loses on `wiki_2019u` at the 10% cache

**Question.** On the first sealed set, every ghost size lost on `wiki_2019u` at the 10% cache (−2.17%, −4.51%,
−8.09% for 0.25, 0.5 and 1.0), and the exact FIFO ghost lost too. The development Wiki trace `wiki_2019t` gained at
the same settings. What differs?

**Instrument.** `scripts/ghost_diag_patch.py` builds `build/sieve-improve-diag`, a copy of the study binary that
classifies every re-admitted object (a miss whose ID the ghost remembers, inserted already visited):

* *redundant*: hit before the hand first reaches it. Plain SIEVE would also have held it, so the bit did nothing.
* *rescued*: the hand cleared its bit (the extra lap the ghost bought) and it was then hit before eviction. This
  is the ghost's gain.
* *wasted*: the hand cleared its bit and it was evicted without a hit. It held a slot for a lap for nothing, and that
  slot came from some other object. This is the ghost's cost.

A diagnostic run is valid only if its miss count equals the saved study-binary cell exactly.

**Runs.** `wiki_2019u` at 10% with `ghost-fp=0.25` and `0.5`, and at 0.1% with `0.5`; `wiki_2019t` at 10% with
`0.25` (0.5 is done) and at 0.1% with `0.25` and `0.5`; `twitter_cluster41_sample10` (the largest sealed gain) at
0.1% and 10% with `0.5`.

**Hypothesis, stated before the runs.** The ghost loses where a re-admission is rarely worth its lap: the ratio
rescued / wasted on `wiki_2019u` at 10% is lower than on `wiki_2019t` at 10% (0.65 at `0.5`), and lower than on
`twitter_cluster41_sample10` at 0.1%. *Supported* if both hold for `0.5`; otherwise *not supported*, and reported as
such. We also report, descriptively, the implied cost of one wasted re-admission,
κ = (rescued − (SIEVE misses − ghost misses)) / wasted, the number of other hits lost per wasted lap.

## Study 2: how much the 1-in-100 Twitter samples move the Twitter means

**Question.** The replication's Twitter union mean (SIEVE reduction from FIFO, 0.160 / 0.093 against the paper's
0.153 / 0.083) includes 20 / 19 clusters available to us only as 1-in-100 spatial samples. Their full traces total
about 860 GB, which does not fit on our drives or in the time available. Does sampling bias the reduction, and in
which direction?

**Design.** For the five clusters whose full traces we hold and have run (10, 26, 45, 50, 53), download the mirror's
`sample100` and `sample10` copies and run FIFO and the eleven policies at both cache sizes, with capacity =
floor(exact distinct objects of the sampled file × fraction), seed 42, the same seeded binary as the replication.
Compare each policy's reduction from FIFO on each sample with the full-trace value.

**Reported.** Per sampling rate: SIEVE's signed difference (sample − full) per cluster and its mean; the mean absolute
difference over the eleven policies; the Spearman correlation of the policy ordering, sample against full. Then the
shift the measured SIEVE bias would cause in the union mean, given that 20 / 19 of its 47 / 48 clusters are sample100.
No pass or fail rule; a bias of either sign is reported as measured.

## Study 3: is the CACHEUS discrepancy a seed draw?

**Question.** Our CACHEUS points differ from the paper's by up to 0.038 (`wiki_2016u`, 0.1% cache) and 0.0218
(`wiki_2019t`, 10% cache); all other CACHEUS cells are within 0.0045. The artifact seeds its generator from the
clock, so every run of CACHEUS, including the authors', is a different draw. `docs/cacheus_seed_spread_protocol.md`
found CACHEUS seed-sensitive and bimodal on `meta_rnha`, with the paper's value as the common mode.

**Runs.** CACHEUS with `build/seeded-baselines`, seeds 1-8, on `wiki_2019t` at both cache sizes (16 runs), and on
`wiki_2016u` at the 0.1% cache with seeds 1, 2, 3 and as many more, in seed order, as finish today (each run is about
an hour). Capacities as in the replication (`wiki_2019t`: 18,394 and 1,839,448; `wiki_2016u`: 37,197).

**Rule, stated before the runs.** For each cell: *explained by seed* if the paper's value lies within the min-max of
the seeds run, widened by 0.002 on each side; *not explained* otherwise. A pass shows that seed draws can produce the
paper's value, not which seed the authors had.

## Correction (2026-12-06, 10:30 MST, before any study 2 run)

Study 2's question misstates the sampled clusters. Of the 20 / 19 clusters in the Twitter union available to us only as
samples, **8 are 1-in-100** (27, 32, 37, 40, 43, 46, 52, 54) and **12 / 11 are 1-in-10** (25 at 10% only; 28, 29, 30,
33, 34, 36, 41, 42, 44, 47, 51), per `scripts/compare_independent_replication.py` and its three input files. The design
already measures both rates, so nothing else changes; the shift in the union mean is computed with this split.

## Note (2026-12-06, 12:30 MST, after study 2 finished and before any study 3 result at the 10% cache was read)

Study 3's `wiki_2016u` runs were **not run**. Each CACHEUS run on that trace peaked at 2.9 GB in the replication
(`wiki_2016u_extension.csv`, `peak_rss_kib` 2,907,852), so with the 4 GiB headroom rule it needs about 7.2 GB
free. Free memory stayed between 3 and 6 GB all day, and the runner never started one. That cell is reported as
untested, not as explained or unexplained. Study 2 completed all 240 runs with no failures. The replication never ran
cluster 53's full trace at the 10% cache, so that comparison has four clusters instead of five.

## Note (2026-12-06, 17:33 MST, after study 3 finished)

The rule's "paper's value" is taken as the paper's dot nearest the seeds' range (`scripts/closing_analysis.py`).
For both `wiki_2019t` cells this is also the dot matched to that trace by marker opacity in the first reproduction
(`results/fig4_comparison.csv`: 0.0825 at 0.1%, 0.2311 at 10%), so the two matchings give the same verdict. The
0.0218 discrepancy in the question above came from matching our seed-42 run (0.2908) to the nearest dot, 0.3126,
which by opacity is another Wiki trace's marker.
