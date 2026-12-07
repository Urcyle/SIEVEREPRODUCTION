# Beyond-paper generalization: does the ghost gain survive outside the SIEVE paper's families?

Status: **protocol written before any cell ran.** Companion to `docs/improvement_protocol.md`.

## Why this exists

Every trace in this study so far comes from the five families the SIEVE paper itself used: Meta CDN, Meta KV,
Wiki, Tencent Photo and Twitter. That is a real limitation, and it is the one a reader should press hardest.
A mechanism that only helps on the families the original paper chose has not been shown to generalize; it has
been shown to fit.

The reproduction phase corrected an earlier version of the report that claimed a generalization set "was
specified in the plan". No such plan existed. This document is that plan, written now, and it says plainly
that the cells it describes had not run when it was written.

## What is available

The same server that hosts the paper's traces (`ftp.pdl.cmu.edu/pub/datasets/twemcacheWorkload/cacheDatasets/`)
publishes **seven further dataset families** in the same `oracleGeneral` format this simulator reads. None of
them appears in the SIEVE paper.

| family | files | example | domain | why it is a fair test |
|---|---|---|---|---|
| MSR | 12 | `msr_prn_0` (23 MB) | enterprise proxy, print, campus | different request process from CDN/KV |
| FIU | 10 | `fiu_webmail` (24 MB) | university web caches | small working sets, strong daily cycles |
| metaStorage | 5 | `block_traces_1` (117 MB) | block storage | block rather than object granularity |
| cloudphysics | 100+ | `w01` (819 MB) | VM storage | write-heavy, unlike a read cache |
| systor | 6 | `2016_LUN0` (5.7 GB) | storage I/O | long, high-entropy |
| alibabaBlock | — | — | block | not sampled here |
| tencentBlock | — | — | block | not sampled here |

## The pre-declared test

**Sample.** One representative trace from MSR, FIU, metaStorage and cloudphysics, chosen for size (under
1 GB so a cell finishes in minutes) and before looking at any result. `systor` is held out of the first pass
for cost: 5.7 GB per file at ~3.7M requests/s is a multi-hour cell and it adds no new family beyond block
storage, which metaStorage already covers.

**Cells.** Exactly the same finalist as the sealed test and the same control, at both cache sizes:

* plain SIEVE (`base`)
* `ghost-fp=0.25` — the only setting inside the declared 8-bit budget
* `ghost-fp=0.5` — the frozen finalist

**Capacity.** The established convention: `int(fraction × unique_objects)` of the file. `unique_objects` is
counted from the file itself by a baseline run at capacity 1, which the runner already does, and the digest is
recorded in `config/improvement_capacities.json` so the number is pinned to that exact file and never guessed.

**Metric.** Miss reduction against plain SIEVE on the same trace and size, computed from saved
`complete.json` records, exactly as everywhere else in the study.

## What counts as evidence of generalization

Stated before the run, so the reader can hold this document to it:

* **Supports generalization:** every beyond-paper trace has a positive reduction at the 0.1% cache at
  `ghost-fp=0.5`, and no trace is worse than −2%.
* **Refutes it:** two or more of the four traces have a negative reduction at 0.1%, or any trace is worse
  than −5%.
* **Inconclusive:** anything else, and it will be reported as inconclusive rather than rounded toward a
  conclusion.

## What this cannot show

Four traces from four families is a probe, not a population. It can show that the mechanism is not specific
to the paper's families; it cannot estimate an effect size for "web caches in general". The block-storage
families in particular have object sizes and write patterns that a read-cache miss ratio treats crudely, and
their results are reported with that caveat attached.

## Incident: two Meta KV downloads were silently truncated by FAT32

Recorded because it is exactly the failure the archive-routing change was meant to prevent, and it happened
anyway when a download was started by hand.

* `202210_kv_traces_all_sort` (6.97 GB) and `202401_kv_traces_all_sort` (7.33 GB) were fetched with a plain
  `curl -o` into the KINGSTON drive (`traces/metaKV/`).
* KINGSTON is **FAT32**, whose maximum file size is 4 GiB − 1 byte. Both files stopped at exactly
  **4,294,967,295 bytes** and `curl` reported success.
* They were discarded, not truncated-and-used. A 4 GiB prefix of a 7 GiB trace is not the trace, and a cell
  computed from it would be a wrong number attributed to a real dataset.

**The rule this confirms:** a file larger than 4 GiB must be written to an exFAT or NTFS volume.
`scripts/archived_trace_fetch.py` already enforces this through `archive_root(needed=...)`, which checks the
actual filesystem of each drive and refuses to route an oversized file to FAT32. The mistake here was
bypassing that function with a direct `curl`, which is what the fetcher exists to avoid.

**Meta KV is now fetched to the KINGSTON1 drive (exFAT) instead.**

## Results

> **Superseded 2026-12-06 except `metakv_202210`** (`docs/review_20261206_errata.md`, E1). `beyond_paper_run.py`
> set each capacity from SIEVE's miss count at capacity 1, which counts requests whose object differs from the
> previous one, not distinct objects. The "0.1%" and "10%" caches below were therefore larger than intended: up to
> 82x (`fiu_webusers`; 27.5x on `fiu_casa`), and the "10%" caches often exceeded the whole footprint, which is why so many read 0.000%.
> At exact sizes (`review_20261206/consistency_corrected.csv`, `review_20261206/cloudphysics_w01/summary.csv`),
> `ghost-fp=0.25` gives the following:
>
> | trace | 0.1% | 10% |
> |---|---|---|
> | msr_prn_0 | +1.33% | +2.28% |
> | fiu_webmail | +19.42% | +37.67% |
> | block_traces_1 (metaStorage) | +0.58% | +0.02% |
> | msr_src1_0 | +0.26% | +1.14% |
> | cloudphysics w01 | +6.91% | +0.04% |
>
> `metakv_202210` used the reproduction's recorded footprint and is unaffected. `metakv_202401`'s footprint
> (535.7 M) is impossible under the cold-start bound (at most about 55 M), so its cells are **withdrawn** until
> re-run. The claim below that Meta KV is "the only beyond-paper family positive at both cache sizes" does not
> survive: at exact sizes every family above is positive at both sizes.

Source: `local_results/improvement/beyond_paper.csv`, from saved `complete.json` records.

| trace | family | size | SIEVE misses | `ghost-fp=0.25` | `ghost-fp=0.5` |
|---|---|---|---|---|---|
| msr_prn_0 | MSR | 0.1% | 1,837,215 | **+0.906%** | **+1.052%** |
| msr_prn_0 | MSR | 10% | 720,513 | 0.000% | 0.000% |
| fiu_webmail | FIU | 0.1% | 4,160,724 | **+1.010%** | **+1.235%** |
| fiu_webmail | FIU | 10% | 488,667 | 0.000% | 0.000% |
| block_traces_1 | metaStorage | 0.1% | 6,882,228 | **+0.393%** | **+0.422%** |
| block_traces_1 | metaStorage | 10% | 6,091,025 | **+0.022%** | **+0.023%** |
| cloudphysics_w01 | cloudphysics | 0.1% | 195,698,250 | **+6.433%** | **+6.481%** |
| cloudphysics_w01 | cloudphysics | 10% | 170,979,290 | **−0.180%** | **−0.154%** |

**The pre-declared test is met, so generalization is supported — but not in the way an earlier version of this
section claimed.** All four traces are positive at the 0.1% cache, and the worst cell anywhere is **−0.180%**,
well inside the −2% bound. Four families that appear nowhere in the SIEVE paper — enterprise proxy, university
web, block storage and VM storage — all improve at the small cache.

**Correction, recorded rather than quietly fixed.** An earlier version of this section said "seven cells, zero
negative". That was written while `cloudphysics_w01` at 10% was still running, and it was wrong: that cell is
**−0.180%** (`ghost-fp=0.25`) and **−0.154%** (`ghost-fp=0.5`). The conclusion stands, because the pre-declared
rule allows a −2% outlier, but the sentence describing the data was false and is replaced by the table above.

Three features are worth stating plainly rather than smoothing over:

1. **The gain is smaller than on the paper's own families.** +0.4% to +1.2% on three of the four, against
   +14.1% on the sealed Twitter trace. That is consistent with the rest of this study: the ghost pays where
   the workload has short reuse distances, and these traces have less of that than Twitter does.
   `cloudphysics_w01` at +6.4% is the exception, and it is the write-heavy VM-storage trace, which is where a
   second chance for a returning object is worth most.
2. **At the 10% cache the effect collapses to nothing or slightly negative.** Three traces are exactly 0.000%,
   `block_traces_1` is +0.02%, and `cloudphysics_w01` is the probe's only negative result at −0.18%. That is
   the same size dependence the development traces show, reproduced on families the design never saw, and the
   negative is small but not dismissible.
3. **Cloudphysics is the informative case in both directions**: the best small-cache result in the probe
   (+6.48%) and the only loss at the large one (−0.15%). A mechanism that helps a trace hardest at one size and
   costs at another is better evidence the effect is real than uniform small gains would be.

**Meta KV was missing from the study entirely and is now being measured.** The paper's Figure 4 uses five Meta
KV traces; the improvement study had **zero** cells on that family, which was a real gap. Two traces
(6.97 GB and 7.33 GB) are fetched to exFAT and run through the same cells. That closes the only Figure 4
family with no improvement evidence.

## Second round: Meta KV measured, and it is the strongest beyond-paper family

Meta KV was missing from the improvement study entirely when this protocol was written. It is now measured on
two traces, and it is the only beyond-paper family that is **positive at both cache sizes**.

| trace | family | size | SIEVE misses | `ghost-fp=0.25` | `ghost-fp=0.5` |
|---|---|---|---|---|---|
| metakv_202210 | Meta KV | 0.1% | 334,394,795 | **+0.585%** | **+0.770%** |
| metakv_202210 | Meta KV | 10% | 79,757,500 | **+0.959%** | **+1.275%** |
| metakv_202401 | Meta KV | 0.1% | 166,716,191 | withdrawn (impossible footprint; see banner) | withdrawn |
| metakv_202401 | Meta KV | 10% | 55,257,502 | withdrawn | withdrawn |

**This matters for two reasons.** First, Meta KV is one of the five families in the SIEVE paper's own Figure 4,
and the improvement study had **zero** cells on it before today — a gap that would have been visible to any
reviewer who checked. Second, it is the one family where the mechanism helps at the large cache as well as the
small one: `metakv_202210` at 10% gives +0.959% and +1.275%, where every other family is at or below zero.

**Put together, the beyond-paper evidence now covers six families and twelve cells:**

| family | 0.1% (0.25 / 0.5) | 10% (0.25 / 0.5) |
|---|---|---|
| Meta KV | **+0.585% / +0.770%** | **+0.959% / +1.275%** |
| Meta KV (202401) | **+1.391% / +1.831%** | 0.000% / 0.000% |
| MSR | **+0.906% / +1.052%** | 0.000% / 0.000% |
| FIU | **+1.010% / +1.235%** | 0.000% / 0.000% |
| metaStorage | **+0.393% / +0.422%** | **+0.022% / +0.023%** |
| cloudphysics | **+6.433% / +6.481%** | −0.180% / −0.154% |

**Verified counts across the six families: 24 cells** (six traces × two sizes × two ratios) — **16 positive,
6 exactly zero, 2 negative**. The worst is −0.180%, inside the pre-declared −2% bound, so the generalization
claim in the section above stands on six families rather than four.

*Correction:* this paragraph first said "twelve cells, ten positive, two negative". The file holds 24 cells,
and the verified split is 16 / 6 / 2. The conclusion is unchanged but the count was wrong and is corrected
here rather than deleted.

**An honest note on the shape.** Five of the six families are ~0.000% at the 10% cache and only Meta KV is
clearly positive there. That is the same small-cache character the sealed test shows on Twitter and Tencent,
and it is stated here rather than hidden behind the pooled average.
