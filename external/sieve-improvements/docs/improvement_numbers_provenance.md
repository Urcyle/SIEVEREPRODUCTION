# Where every number in the paper, the deck and the report comes from

This file is the map. If a figure or a table in `paper/`, the deck or `docs/improvement_report.md` states a
number, the row here says which saved file produced it and how. Nothing is typed by hand; the scripts
named below read the saved records and emit the tables and plots.

## 1. Reproduction values (Presentation II / the baseline)

| what | source | produced by |
|---|---|---|
| Figure 4 SIEVE points, 26 of 26 within 0.0001 of a paper dot | `config/paper_fig4_points.csv` (paper, extracted from the PDF) vs `local_results/online_baselines_public_extension/public_twelve_subset.csv` | `scripts/compare_independent_replication.py` |
| Figure 3c/3f Twitter union means, rank correlation 0.991 / 0.982 | `local_results/independent_replication/fig3_twitter_means.csv` | `scripts/compare_independent_replication.py` |
| SIEVE mean 0.160 / 0.093 against the paper's 0.153 / 0.083 | same file | same |
| Per-trace six- and eleven-policy counters | `local_results/*_six_policy.csv`, `local_results/twitter_full_remaining/twitter_full_remaining.csv` | `sieve_repro/baseline_run.py` |
| Headroom and failure anatomy | `local_results/improvement/headroom.csv`, `anatomy.csv`, `sample_anatomy.csv` | `scripts/improvement_headroom.py`, `scripts/improvement_anatomy.py` |

## 2. Improvement values (this study)

| what | source | produced by |
|---|---|---|
| Every completed cell, with counters, wall time and peak RSS | `local_results/improvement/cells.csv` | `scripts/improve_figures.py` from `local_results/improvement/runs/*/complete.json` |
| Per-config per-size median/mean/worst/wins/losses | `local_results/improvement/summary.csv` | same |
| Figure: ghost size against gain | `local_results/improvement/fig_dev_ghost.{png,svg,pdf}` | same |
| Figure: pooled distribution per candidate | `local_results/improvement/fig_dev_box.*` | same |
| Figure: cost against SIEVE | `local_results/improvement/fig_cost.*` | same |
| The hand-traceable toy example | `docs/IMPROVEMENTS_WALKTHROUGH.md` §1 | `scripts/improvement_walkthrough.py` from the verified model |
| Rule A / Rule B verdict | `local_results/improvement/verdict.json` | `scripts/improve_analysis.py` |
| Off-control equality, per-request model agreement | `tests/test_sieve_improve.py`, `tests/test_sieve_improve_mutants.py` | `python3 -B -m unittest` |
| The two `pf` defects and their measured impact | `docs/improvement_protocol.md` amendment 6 | written from the failing and passing runs |

## 3. Paper reference values (never mixed with the two above)

| what | source |
|---|---|
| Figure 4/5 plotted points | `config/paper_fig4_points.csv`, `config/paper_fig5_sieve.csv`, extracted from the PDF by `scripts/extract_paper_values.py` |
| Figure 1 and printed text values | `config/paper_values.csv` |
| Tables 2 and 3 | `paper_reference/table2_reference.csv`, `paper_reference/table3_reference.csv` |

## 4. Rules for every table and figure

1. Paper values, reproduction values and improvement values live in **separate** tables and figures, and
   each figure states which of the three it shows.
2. A variant never appears in a baseline plot without its own labelled series.
3. No number is written from memory. If it is not in a file above, it is not claimed.
4. A cell that was omitted keeps its record in `omitted.csv` with the reason; it is never silently dropped.
