# Sampled frequency features across the 16-trace Twitter subset

## Question

The selected six-policy 0.1% summary contains both small and large SIEVE
improvements and regressions against FIFO. This analysis checks whether one
simple workload feature—the share of sampled object keys seen exactly once—
tracks SIEVE's per-trace FIFO-normalized outcome.

The 16 traces are the complete local set with six-policy 0.1% counters. The
sample is still selected from the authors' 54-file public Twitter directory;
it is not a random sample of that directory or of the paper's full trace set.
It cannot establish a paper-wide relationship or a cause of policy behavior.

## Method and validation

For each trace, object IDs were deterministically sampled at nominal rate
1/1,024 (0.09765625%) using SplitMix64 hashes and seeds 42, 43, and 44. The
analysis scanned the complete trace in its original order and counted
**every occurrence** of each selected key. It did not subsample requests,
shorten the trace, or modify the simulator input. Its stored output contains
whole-trace frequency aggregates; it does not retain sampled access sequences,
timestamps, reuse distances or phase boundaries. Therefore it does not measure
temporal locality or phase detection. Zero-size rows were excluded to match
the pinned artifact reader.

All 16 compressed source hashes were revalidated. Their full record and
zero-size counts matched the validated source receipts; exact WSS values and
previously measured stream hashes matched passed scan receipts. The new scan
did not recompute the decompressed stream hash: matching compressed content
binds it to the previously validated stream. The counter join used the 96
saved FIFO/LRU/CLOCK/SIEVE/ARC/LFU exact counters and checked them against the
successful run receipts. The SIEVE reduction was independently recalculated
as `(FIFO misses − SIEVE misses) / max(FIFO misses, SIEVE misses)` for each
trace.

The serial feature pass took 2,284.725 seconds (38 minutes 4.7 seconds), peaked
at 640,996 KiB RSS, and created no scratch files. It processed 48 distinct
seed/trace samples. The machine-readable frequency output, including all
per-seed values, trace hashes, receipt hashes, and source script hash, is
[`trace_frequency_all16.json`](../local_results/trace_frequency_all16.json).
The joined 16-row table is
[`trace_frequency_all16_summary.csv`](../local_results/trace_frequency_all16_summary.csv).

## Result

Across the 16 traces, sampled singleton-object share has Pearson `r = 0.077`
and Spearman `rho = −0.176` against SIEVE's FIFO-normalized reduction. The
sampled fraction of accesses directed to singleton objects has Pearson
`r = 0.030` and Spearman `rho = −0.088`. These are small descriptive
associations. Near-zero Pearson/Spearman values do not prove absence of a
nonlinear relationship, nor do they evaluate a threshold or an online trigger.
No p-values or confidence intervals are reported: the local
trace set is selected, there are only 16 traces, and the three hash seeds
measure sensitivity of the key sample rather than independent workloads.

The trace rows show why singleton share alone is insufficient as a system
trigger. For example, cluster21 has a 98.80% mean sampled singleton-object
share and SIEVE improves on FIFO by only 0.068%; clusters31, 38, and 39 have
about 93.4% singleton shares and SIEVE loses to FIFO by roughly 0.19–0.20%.
Cluster13 has a 64.7% singleton share and a small SIEVE regression, while
cluster3 and cluster53 have singleton shares below 10% and large SIEVE
improvements. These observations support reporting per-trace dispersion;
they do not establish that one-hit accesses cause the measured differences.

![Sampled singleton-object share versus saved SIEVE result](../local_results/trace_frequency_all16_scatter.png)

The plot is derived only from the saved feature sample and exact local
counters; it contains no published reference values. It shows all trace points
with trace labels, a zero line, and the two descriptive correlations. It was
regenerated twice byte-identically and visually inspected; see
[`trace_frequency_all16_regeneration_20261019.json`](../local_results/verification/trace_frequency_all16_regeneration_20261019.json)
and the [visual inspection receipt](../local_results/verification/trace_frequency_all16_visual_inspection_20261019.json).

## Paper and system implications

For paper review, this analysis has not established a predictive or causal
explanation of SIEVE's per-trace differences from singleton share. Report per-trace results and population coverage
alongside aggregate means and winner shares, and avoid a causal workload claim
based on this feature.

For system work, a one-hit threshold by itself is not a supported trigger for
an adaptive reset. Keep phase-adaptive aging as a separate hypothesis and
test it against the pinned, unchanged baseline on held-out traces. Additional
candidate features should be defined before analysis and evaluated jointly on
more than this selected 16-file subset.

These 16 Twitter traces have already been inspected and informed the research
discussion; a future evaluation on them must be described as retrospective.
An untouched validation set or prospectively reserved synthetic seeds are
needed for a confirmatory improvement claim.

## Reproduction

These scripts, and the trace and run receipts they validate against, are not included in this bundle; the saved
output, summary table, figure and verification receipts linked above are. The commands as originally run:

```bash
python3 -B scripts/trace_key_frequency_sample.py
python3 -B scripts/plot_trace_frequency_diagnostic.py
python3 -m unittest discover -s tests -p 'test_trace_key_frequency_sample.py'
python3 -m unittest discover -s tests -p 'test_trace_frequency_plot.py'
```

The first command reads and validates all complete input streams. The second
uses only its saved output and the exact-counter summary, verifies each
counter against its completed run receipt, and writes the CSV and figure
exports.
