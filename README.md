# SIEVE (NSDI'24): reproduction, and two rounds of improving it with a ghost list

This repository holds a CSCI 7645 project on *SIEVE is Simpler than LRU: an Efficient Turn-Key Eviction Algorithm for
Web Caches* (Zhang et al., NSDI'24), run with the simulator of the authors' artifact, in three stages:

1. **Reproduction** of the paper's efficiency results (Figures 3, 4, 5, 8, 9), each figure in its own folder, and a
   cross-check of those results.
2. **Round one, SIEVE-G**: SIEVE plus a list of recently evicted ids, pre-registered and tested on held-out Twitter
   clusters.
3. **Round two**: a sized fingerprint ghost under a stricter sealed protocol, with a final paper and a talk.

## Start here

| what | where |
|---|---|
| Final paper (round two, includes the replication results) | [paper/SIEVE-improvements.pdf](paper/SIEVE-improvements.pdf) (source: [improvements/sieve-improvements/paper/](improvements/sieve-improvements/paper/)) |
| Final talk and its timed speaker script | [presentation/SIEVE-Improvements.pptx](presentation/SIEVE-Improvements.pptx), [presentation/Speaker-Script.md](presentation/Speaker-Script.md) |
| Round-two code, protocol, results and verifier | [improvements/sieve-improvements/](improvements/sieve-improvements/README.md) |
| The SIEVE paper itself | [paper/nsdi24-sieve.pdf](paper/nsdi24-sieve.pdf) |

## Map of the repository

| stage | folder | what | result |
|---|---|---|---|
| 1 | [reproduction/sieve-fig3](reproduction/sieve-fig3/README.md) | Figure 3c/3f: miss ratio reduction from FIFO on the Twitter traces (24 of 54 clusters, scaled down) | rank correlation with the paper 0.96 (large cache) and 0.98 (small); SIEVE's mean within 0.003 |
| 1 | [reproduction/sieve-fig4](reproduction/sieve-fig4/README.md) | Figures 4a/4b: per-trace reduction on Meta KV, Meta CDN, Tencent Photo, Wiki (whole traces) | SIEVE equal to the paper to 4 decimals on all 26 points; its rank the paper's on 25 |
| 1 | [reproduction/sieve-fig4/fig5](reproduction/sieve-fig4/fig5/README.md) | Figure 5: best algorithm per dataset | 7 of the 8 public-dataset bars exact; Twitter close |
| 1 | [reproduction/fig8](reproduction/fig8/README.md) | Figure 8: miss ratio and popular object ratio over cache size, Zipf α = 1 | miss ratios within 0.0014 (LRU, ARC, SIEVE) |
| 1 | [reproduction/fig9](reproduction/fig9/README.md) | Figure 9: the same over the Zipf skew, and SIEVE's hand over time | miss ratios within 0.003; hand wraps 0 / 1–2 / 5–7 vs the paper's 0 / 2 / 7 |
| 1 | [external/crosscheck-results](external/crosscheck-results/README.md) | an independent re-run of Figures 8–11 and a comparison of Figures 3–5, plus 20 more Twitter clusters from sampled files | Twitter policy ordering matches the paper (rank correlation 0.991 / 0.982 over 47 / 48 clusters) |
| 2 | [improvements/sieve-g](improvements/sieve-g/README.md) | **SIEVE-G**: SIEVE + a ghost list of evicted ids; pre-registered held-out test on Twitter clusters 25–54 | held-out verdict **PASS** at both cache sizes (0.1%: +1.9% mean vs SIEVE) |
| 3 | [improvements/sieve-improvements](improvements/sieve-improvements/README.md) | **Round two**: fingerprint ghost of ⌊g·C⌋ entries, frozen on development data and tested on sealed traces | frozen finalist **FAIL**; the smaller 0.25 table **FAIL** on a second sealed test (median +0.64% at 0.1%), though it lost at most 1.2% on 30 new cells; it **PASSES** a third, consistency test written after those failures (24 new traces: 46 of 48 cells gain, worst −2.15%). S3-FIFO's adaptive variant still has fewer misses at small caches |

Panels a, b, d and e of Figure 3 use proprietary traces (CDN1, CDN2) and are not reproduced.

## Layout

```
paper/                       the final paper (PDF and LaTeX) and the SIEVE paper, nsdi24-sieve.pdf
presentation/                the final talk and its timed speaker script
reproduction/                stage 1: the SIEVE paper's figures, re-run
  sieve-fig3/                Figure 3c/3f     copy of Urcyle/sieve-fig3 @ 1d318f4
  sieve-fig4/                Figures 4 and 5  copy of Urcyle/sieve-fig4 @ 6271e61
  fig8/                      Figure 8         copy of Urcyle/fig8 @ 2245a86
  fig9/                      Figure 9         copy of Urcyle/fig9 @ 7d4169e
improvements/                stages 2 and 3: our own work on SIEVE
  sieve-g/                   round one, SIEVE-G (new work in this repository)
  sieve-improvements/        round two, the fingerprint ghost: code, protocols, results, paper source, verifier
external/
  NSDI24-SIEVE/              the authors' artifact (simulator: libCacheSim), git submodule,
                             github.com/cacheMon/NSDI24-SIEVE @ 0861f82
  crosscheck-results/        the independent cross-check of the reproduction (moves to reproduction/ once
                             pull request #2, which adds to it, is merged)
patches/                     NSDI24-SIEVE-build-fix.patch: lets it build with newer compilers;
                             SIEVE-G.patch, SIEVE-G-fp.patch: the SIEVE-G algorithm (improvements/sieve-g)
scripts/setup_simulator.sh   fetches the submodule and applies the patches
requirements.txt             the Python packages of the figures' scripts
```

**Folders moved on 2026-12-07.** `external/sieve-fig3`, `sieve-fig4`, `fig8` and `fig9` are now under
`reproduction/`, and `external/sieve-g` and `external/sieve-improvements` under `improvements/`, so that
`external/` holds only third-party code. Dated records written before the move (protocols, the SIEVE-G
pre-registration, errata, run logs, the presented deck) keep the old paths; read `external/<folder>` there as the
new location above. Nothing else changed: the move is a `git mv`, so `git log --follow` shows each file's history.

Each folder under `reproduction/` is a copy of the committed files of that repository at the commit
shown, unchanged except for one line in its build script (below). Inside a copy:

* `external/NSDI24-SIEVE` is a link to the shared top-level `external/NSDI24-SIEVE` (each original
  repository had the simulator as its own submodule);
* in `fig9`, `external/fig8` is a link to `reproduction/fig8` (the original used the Figure 8
  repository as a submodule).

* files that were identical in several repositories are stored once and linked from the others:
  `paper/nsdi24-sieve.pdf` and `requirements.txt` (top level), and in `sieve-fig4`
  `results/fig5_inputs/twitter_fig3.csv` (Figure 3's `results/twitter.csv`, the Twitter input of
  Figure 5) and `scripts/download.sh` (the same as Figure 3's).

So every script finds its files at the paths it was written for, and nothing is stored twice.
On Windows, clone inside WSL2 so that these links work.
The one change in each build script (`sieve-fig3/scripts/build.sh`, `sieve-fig4/scripts/build.sh`,
`fig8/fig8/build.sh`; `fig9/fig9/build.sh` builds through Figure 8's) replaces
`git submodule update` with `scripts/setup_simulator.sh`.

**The simulator.** The figures were run with `Urcyle/NSDI24-SIEVE @ 0346336`: the authors'
artifact plus a build fix for GCC 15 / CMake 4 that changes no simulator code (three build
files: `robin_hood.h` gains a missing `#include`, the dependency and install scripts). Here the
artifact comes from its public origin and the fix is the patch; artifact + patch is exactly the
source tree of `0346336` (same git tree hash). Where the figures' READMEs say "@ 0346336", this
is that source.

## How to reproduce

Requirements: Linux or WSL2, cmake, a C/C++ compiler, glib2 and zstd development headers,
python3 with venv. Then, per figure, from its folder (the README of each figure has the details
and the run times; Figures 3 and 4 download tens to hundreds of GB of traces and run for many
hours, Figures 8 and 9 take minutes):

```bash
git clone --recurse-submodules https://github.com/Urcyle/SIEVEREPRODUCTION.git
cd SIEVEREPRODUCTION
scripts/setup_simulator.sh

cd reproduction/fig8 && fig8/build.sh && fig8/run.sh && .venv/bin/python -I fig8/plot_fig8.py   # Figure 8
cd ../fig9 && fig9/build.sh && fig9/run.sh                                                 # Figure 9 (needs fig8 built)
cd ../sieve-fig4 && scripts/build.sh                                                       # Figures 4, 5: see fig4/README.md
cd ../sieve-fig3 && scripts/build.sh                                                       # Figure 3: see its README.md
```

Traces, Python environments, compiled tools and run scratch files are not part of the repository
(`.gitignore`); the scripts download or generate them.
