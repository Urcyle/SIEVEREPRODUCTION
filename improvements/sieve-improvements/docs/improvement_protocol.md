# SIEVE improvement protocol (frozen 2026-11-10, before any improvement run)

Status: **frozen before any candidate is implemented or run on any trace.** The commit that adds this file is the
freeze point; later edits are additions in a dated "Amendments" section at the end, never silent changes.

Question: can SIEVE be modified so that its object miss ratio improves by a margin that matters, on traces the
design never saw, at a cost that is honestly stated? A well-evidenced negative result is a valid outcome and will be
reported as such.

Everything below the "Evidence" headings is regenerated from saved files by
`python3 -B scripts/improvement_headroom.py table` and `python3 -B scripts/improvement_anatomy.py table|sample|plot`.
No number here is typed by hand; the sources are named next to each claim.

## 1. Evidence that motivates the hypotheses, measured before this protocol

### 1.1 How much room there is against the other online policies

`local_results/improvement/headroom.csv` (83 trace/size cells, 82 non-degenerate; from the saved counters of every
per-cell CSV in `local_results/`, listed in `SOURCES` of `scripts/improvement_headroom.py`).

SIEVE is not the best of the online policies in **67 of 82** cells. But the size of the gap depends on the cache size,
and on full-size traces more than on the sampled ones:

| cache size | n | median gap to the best other policy | mean | cells with a gap above 2% |
|---|---|---|---|---|
| all traces, 0.1% | 42 | **+2.81%** | +6.95% | 27 |
| all traces, 10% | 40 | **+0.54%** | +2.63% | 14 |
| full-size traces only, 0.1% | 22 | **+2.76%** | +5.46% | 13 |
| full-size traces only, 10% | 20 | **+0.00%** | +0.80% | 2 |

The last two rows are the ones that matter for the test set, which is four full-size traces and one sampled cluster.
The sampled Twitter files widen the 10% picture (+0.54% median) because they are smaller footprints where a 10% cache
is a different regime; they do not change the conclusion below, which the sealed test set's own ceiling (§3.1)
confirms directly.

Per family, at 0.1%: Meta CDN +1.03%, Meta KV +2.81%, Tencent +3.97%, Twitter +5.56%, Wiki +0.82% (medians).

**Consequence, declared now: at a 10% cache the best of eleven policies is essentially at SIEVE's miss ratio.** On
full-size traces the median gap is 0.00% and only 2 of 20 cells exceed 2%. A bar of the form "median improvement ≥ 2%
at both sizes" is not reachable by *any* online policy on that population, so it is not used. Section 5 states a bar
that is reachable and still meaningful.

Two cells are excluded from every count as degenerate, by a rule fixed in the script (`DEGENERATE_SPREAD`): a cell
where the best and worst online policy differ by less than 0.1% of the miss ratio cannot separate policies. Twitter
cluster 10 at 10% is such a cell (a cache larger than the working set; a 2e-7 "gap" that is rounding).

### 1.2 How much room there is against the offline optimum

`local_results/improvement/belady_prefix.csv`. Belady needs a populated next-access field and every public trace
carries the `-2` "unknown" sentinel that `Belady.c:113` rejects, so the field was derived for a **declared 20-million
request prefix** (numpy stable sort, `next_access_for_prefix`), and Belady, SIEVE and FIFO were all re-run on that
same prefix so the comparison is prefix-to-prefix. The derived file is deleted after each cell; its SHA-256 is
recorded.

| trace | cache | Belady | SIEVE | SIEVE above offline | FIFO above offline |
|---|---|---|---|---|---|
| meta_reag | 0.1% | 0.3831 | 0.4413 | **+15.2%** | +19.2% |
| meta_reag | 10% | 0.3069 | 0.3386 | **+10.3%** | +13.3% |
| meta_rprn | 0.1% | 0.5280 | 0.6005 | **+13.7%** | +17.5% |
| meta_rprn | 10% | 0.4285 | 0.4570 | **+6.6%** | +9.9% |
| meta_rnha | 0.1% | 0.5637 | 0.6414 | **+13.8%** | +16.1% |
| meta_rnha | 10% | 0.4617 | 0.4885 | **+5.8%** | +8.7% |

So there *is* real headroom on CDN-like traces — 6–15% of SIEVE's misses — and it is much larger than the gap to the
best online policy. SIEVE captures more of it than FIFO does at every one of these six cells (SIEVE's gap is 4 points
smaller). **No variant is expected to close a 6–15% offline gap with one bit of extra state**; this table bounds
ambition, it does not promise anything.

### 1.3 What the failures look like

`local_results/improvement/anatomy.csv`. Of the 82 non-degenerate cells:

* **59** have SIEVE beating FIFO but losing to the best other policy. This is the admission / reuse-distance problem
  that ghost history and a probationary segment address.
* **8** have SIEVE *worse than plain FIFO*. The hand is actively harming retention there, and a doorkeeper cannot
  help: the object is evicted for being unvisited, not for being a one-hit wonder. The extreme case is
  `twitter_cluster49` at 0.1%: SIEVE 0.9189 against FIFO 0.4960, **+85% worse than FIFO**. `twitter_cluster50` is
  +22% worse at the same size, and `twitter_cluster41_sample10` — which is in the sealed test set — is +7.1% worse.

`local_results/improvement/sample_anatomy.csv`, a deterministic 1/1024 object-key hash sample (SplitMix64 seed 42,
the method of `scripts/trace_key_frequency_sample.py`), one streaming pass per trace:

| trace | singleton keys | repeats within 0.5C | within 1C | within 2C |
|---|---|---|---|---|
| meta_reag | 61.4% | 54.8% | 56.8% | 59.4% |
| meta_rprn | 62.5% | 49.4% | 51.6% | 54.1% |
| meta_rnha | 60.7% | 41.1% | 43.2% | 45.7% |
| wiki_2019t | 56.2% | 19.7% | 25.0% | 30.9% |
| twitter_cluster26 | 0.07% | — | 55.4% (0.1%), 99.9% (10%) | — |
| twitter_cluster50 | 6.0% | — | 27.7% (0.1%), 70.6% (10%) | — |

The column that matters for the ghost mechanism is "repeats within 1C". On the three Meta CDN traces 43–57% of a
sampled object's repeats come back within one capacity of its previous appearance, so a ghost list has something to
find; on `wiki_2019t` only 25% do, which is the measured reason ghost should help CDN-like traces more than Wiki.
This is the basis for expecting a family-dependent result and for putting Wiki in the sealed test set.

## 2. Candidates

All are opt-in `--eviction-params` parameters of the SIEVE policy. With no parameter the behavior must be bit-identical
to the pinned artifact; that is a test, not a claim.

| name | mechanism | hypothesis it addresses (§1) | extra state per cache slot |
|---|---|---|---|
| **`gf`** fingerprint ghost | Fixed ring of `floor(g*C)` 16-bit fingerprints of evicted object IDs. A miss whose fingerprint is in the ring is inserted already `visited`; the ring entry is consumed. | The only mechanism that survived the earlier study (`ghost0.5`) worked but cost an 8-byte ID plus hash-table overhead per entry. This keeps the mechanism and cuts the state to 2 bytes/entry with no allocation. Motivated by §1.3 (43–57% of repeats return within 1C on CDN-like traces). | `2·g` bytes + 1 occupancy flag ≈ 17 bits at g=0.5 |
| **`gfa`** adaptive ghost | The same ring, but the effective size is a fraction `p` of `floor(g*C)`, with `p ∈ [p_min, p_max]` moved multiplicatively by the measured ghost hit rate against the measured rate at which a ghost hit is followed by a real hit. | Ghost helps at 0.1% and loses at 10% (median +0.38% vs +0.01%, worst −6.6% over 17 held-out files). The losses are objects admitted visited that never return; shrinking the ring where ghost hits are not followed by hits addresses exactly that. | as `gf` + one 16-bit counter pair |
| **`k2`** hand-aware victim choice | At eviction the sweep examines the next **two** unvisited objects and evicts the one with no ghost evidence; on a tie it takes the first, i.e. the hand's own choice. | The hand walks tail→head (`Sieve.c:224-227`, `queue.prev`), so "oldest first" is degenerate. Evidence-ranked choice lets one eviction skip an object that is about to return. Motivated by the 25 cells where SIEVE beats FIFO but loses to admission-aware policies. | none (reads the `gf` ring) |
| **`pf`** probationary front segment | A FIFO `P` of `floor(α*C)` objects in front of the SIEVE queue; misses enter `P`; `P` overflow demotes to the SIEVE head unvisited; a hit in `P` promotes to the SIEVE head visited; the SIEVE queue keeps its own retain-in-place eviction. | Directly targets the 7 cells where SIEVE is worse than FIFO (§1.3): transient scan objects never enter the retained queue. Same family as S3-FIFO, judged against `s3fifo` and `twoq` run in the same simulator. | one list pointer + one bit per object in P |

Each candidate has an **off control that must equal plain SIEVE bit-for-bit**: `gf`/`gfa` with `g=0`, `gfa` with
`p_min=p_max=p_initial` must equal `gf`, `k2` with `k=1`, `pf` with `α=0`.

**Dropped, with the measurement that drops it:** a multi-bit counter as a frequency tie-breaker (`ctr3` scored
−0.76% mean over 23 real traces); exact-history or doorkeeper admission (`bloom` −11.4%, `door1` −26.0%, because they
need two misses before an object can hit); periodic visited-bit aging (all four periods negative on synthetic and
real data); any rule that needs next-access at run time (oracle-assisted, a separate study that this protocol does not
touch).

## 3. Data split

Whole traces and whole clusters are assigned to one split; a cluster never appears in two. The split is fixed here
and its file hashes are committed with this protocol. "Spent" means an earlier study already ran a policy on it, so it
cannot serve as a blind test.

| split | traces | why this assignment |
|---|---|---|
| **development** | `meta_reag`, `meta_rprn`, `meta_rnha`, `wiki_2019t`, `metakv_trace1..5`, Twitter clusters 3, 7, 8, 10, 13, 21, 26, 31, 35, 38, 39, 45, 48, 49, 50, 53 | All spent by `docs/variant_protocol.md` and the Figure 12 studies. Nothing here can be called blind, so it is used only for tuning. |
| **validation** | `wiki_2016u`, the sampled files of clusters 25, 37, 40, 43, 46, 52, 54 | Spent by the ghost held-out checks or the Figure 12 extension. Used to choose among finalists; **never counted in the verdict.** |
| **test (sealed, run once)** | `wiki_2019u`, `tencent_photo1`, `tencent_photo2`, `twitter_cluster29_sample10`, `twitter_cluster41_sample10` | Five traces, three families. None has ever had a variant run on it; only cluster 32 among the sampled files has (by ghost held-out-2), and it is therefore **excluded** even though it is cheap. |
| **synthetic** | Zipf α∈{0.8,1.0,1.2} and phase-change, seeds 42–44 (development), seeds 45–47 (reserved) | Expected to disagree with the real traces. Reported, never decisive. |

Consequence of the small test set, stated now: **five traces × two sizes = 10 cells**, three families. It is a
pre-declared narrow test, not a population claim; the report says so next to every aggregate.

The split is recorded with file identities in `config/improvement_split.json` and
`local_results/improvement/split.json` (`python3 -B scripts/improvement_split.py check`, committed with this
protocol). The five sealed test traces, byte sizes and SHA-256 prefixes:

| trace | bytes | SHA-256 (first 32 hex) |
|---|---|---|
| wiki_2019u | 27,328,797,214 | 271294871178c0ee999989d08e4a4ecf… |
| tencent_photo1 | 37,266,649,360 | fd0f256e3b28d53dde159c7ac3fe557e… |
| tencent_photo2 | 34,865,523,550 | 876237cb4668125e7c1c7a1aa700081b… |
| twitter_cluster29_sample10 | 4,346,670,139 | 5ec5264ddf52661d9579c6362096b295… |
| twitter_cluster41_sample10 | 2,039,747,026 | 61801089c7d7bc7ba5319d2bff37ec98… |

`twitter_cluster32_sample100` is deliberately **not** in the test set: it is cheap and untouched by the variant study,
but ghost held-out-2 already ran on it (`docs/variant_protocol.md` amendment 6). The exclusion is recorded in
`EXCLUDED` of `scripts/improvement_split.py` so a later reader cannot "discover" it as a spare trace.

### 3.1 What the sealed test set can possibly show

`scripts/improvement_headroom.py table` gives, for the five test traces, the gap from SIEVE to the best of the eleven
policies already run on them. No online variant can do better than that gap:

| test trace | 0.1% ceiling | 10% ceiling |
|---|---|---|
| tencent_photo1 | +4.01% | −0.19% (SIEVE already best) |
| tencent_photo2 | +3.94% | +0.02% |
| twitter_cluster29_sample10 | +15.75% | +2.23% |
| twitter_cluster41_sample10 | +26.40% | +1.20% |
| wiki_2019u | +0.82% | −2.26% (SIEVE already best) |
| **median** | **+4.01%** | **+0.02%** |

**This table is the honest ceiling.** At 10%, three of five test traces are already at the best available online
result and the median ceiling is +0.02%. So at 10% the only reachable statement is "matches the best available and
loses nothing"; the bar in §5 is written that way. Anyone reading the verdict must read it against this table.

## 4. Metrics

* Object miss ratio (sizes ignored, as in the paper's §4.2) and the paper's FIFO-normalized reduction.
* Per cell: `rel = (m_SIEVE − m_candidate) / m_SIEVE`, positive is better. Exact integer miss counts decide ties.
* Aggregates: win/tie/loss counts, median, mean, worst cell, and the full per-cell table. Negative values are shown,
  never clipped.
* Cost: metadata bits per cache slot, measured peak-RSS delta against the same-trace SIEVE run, and simulator wall
  time. Simulator wall time is labelled "simulator wall time", never throughput. Real throughput is measured only for
  a finalist, with `scripts/build_throughput.sh` on a quiet machine with background load recorded.
* Context, not part of any decision: where the eleven-policy baselines exist, whether the candidate also beats TwoQ,
  LHD, TinyLFU, ARC or the `s3fifo` baseline on the same cell.

## 5. Decision rules, fixed before the test run

Two rules, applied mechanically by `sieve_repro/improve_analysis.py` to the sealed test set. Both are evaluated on
each candidate separately at each cache size.

**Rule A (the claim "improves SIEVE"), all six conditions:**

1. median `rel` ≥ **+2.0%** at 0.1%;
2. median `rel` ≥ **0.0%** at 10% — "no worse than SIEVE where the best of eleven is already at SIEVE";
3. mean `rel` > 0 at both sizes;
4. no cell worse than **−2.0%**;
5. losses on at most **one quarter** of the cells;
6. extra metadata ≤ **8 bits per cache slot**, or the claim is reported with its true cost.

Condition 2 is deliberately weaker than condition 1 because §1.1 and §3.1 measure that a 2% median at 10% is
unreachable by any online policy. Writing the same number twice would guarantee a false negative.

The bar is *not* lowered after seeing results. If it is met, the claim is "reduces misses against SIEVE by a median of
X% at a 0.1% cache and does not lose at 10% on five held-out traces", with the per-trace table beside it.

**Rule B (the narrow claim), so a partial result is reported rather than discarded:** median `rel` ≥ +1.0% and mean
`rel` > 0 at 0.1%, no cell worse than −3.0%, and fewer losing cells than the number of cells where SIEVE itself loses
to the best other policy. Reported as "narrow: <the exact conditions that hold>", never as "improves SIEVE".

If neither rule passes, the deliverable is the negative result plus whichever descriptive finding the data supports.

## 6. Costs and resources

* Metadata is computed analytically and checked against measured RSS; both are reported. No candidate is described as
  "one bit" if it is not.
* One simulator job at a time while the Twitter-remainder and Figure 12 extension drivers run; two only after both
  have exited. The existing gates are unchanged: estimate 0.5 GiB + bytes-per-cached-object, the 12 GiB soft cap, at
  least 4 GiB available before launch, the live RSS/headroom guard, and a 4 GiB disk reserve.
* A cell the gate or the guard stops is an omission with its reason and its saved failed attempt. It is not retried
  with a changed allowance except by a dated amendment written before the retry.
* Disk: the project aggregate cap is 128 GiB. The prefix-Belady derived files are transient (deleted per cell, capped
  at 4 GB, SHA-256 recorded) and are accounted in `docs/data_manifest.md`.

## 7. Outputs

`local_results/improvement/` holds run records in the existing `complete.json` convention (own namespace), the tidy
CSVs, the verdict, every omitted cell, and plots built only from saved counters. Reports:
`docs/improvement_report.md` (results and claims), `docs/IMPROVEMENTS_WALKTHROUGH.md` (the generated toy example and
the end-to-end procedure). Baseline plots and audits must keep working unchanged: their selection filters exclude any
run carrying `eviction_params`, and `tests/` enforces it.

## Amendments

### Amendment 1 (2026-11-17, after the implementation and its differential tests, before any development run)

Written after building the candidates and before running any of them on a development trace. It records two
implementation facts that change what the protocol can claim, and it does **not** change the split, the metrics, the
decision rules or the test set.

**1. `victim-k` is implemented but is effectively inert, and it is demoted from a candidate to a diagnostic.**
The rule only acts when the hand's own first unvisited victim is one the fingerprint table remembers, and then only
if a later unvisited object is not remembered. Measured on `meta_reag` at 0.1% over the full 45,623,306 requests with
`ghost-fp=0.5,victim-k=2`:

```
SIEVE_IMPROVE_K probe=21 switch=21
```

Twenty-one evictions out of roughly 19.4 million, and the miss count moved by 9 (19,385,055 to 19,385,046). The
reason is structural: the fingerprint table holds `0.5·C` entries while the queue holds `C`, so the chance that the
hand's victim is remembered is small, and when it is, the very next unvisited objects are drawn from the same
population. **`victim-k` is therefore reported as a measured negative, not as a candidate**, and no configuration
built only on it is run. `k=1` remains an exact off-control and the differential test still covers it.

**2. The adaptive ghost (`ghost-adapt`) is implemented and tested, but it underperforms the static ghost it adapts.**
Measured during implementation on the three Meta CDN traces at 0.1%, all at the point the protocol was frozen:

| trace (0.1%) | `ghost-fp=0.5` | `ghost-fp=0.5,ghost-adapt=0.25:1.0` |
|---|---|---|
| meta_reag | +0.47% | +0.27% |
| meta_rnha | +0.43% | +0.14% |
| wiki_2019t | +0.21% | +0.11% |

Adaptation loses to the fixed size on all three, which is the opposite of what it was built for: the 10% losses come
from admitting transients, and this rule's confirmation signal is too noisy at a window of `C` requests to shrink the
table fast enough to matter.

These are implementation-time readings on development traces, not development results, and they are listed so the
decision below is not made silently. Because the adaptive rule is a mechanism the protocol named, it is still carried
into the development grid; if it also loses there it is dropped by the ordinary selection rule, which is what the
rule is for.

**3. A defect found and fixed in the C implementation, caught by the differential test.** `Sieve_init` set the
adaptive limit in the parameter struct without syncing the table's own limit field, so the push guard admitted
buckets the reported limit said were out of range. The Python model disagreed at the request where it mattered; the
C was wrong. Fixed by routing initialization through the same setter the adaptation uses. This is recorded because it
is the one case where the model, not the build, was right, and it is the reason the per-request equality test exists.

**4. The fingerprint is 32 bits, not 16.** A 16-bit fingerprint at a 6,000-entry table has a false-positive rate near
9%, and every false positive inserts an object visited that should not be; measured, that version was *worse* than
plain SIEVE on every development cell tried (+0.07% on `meta_reag` at 0.1% where the 32-bit version gave +0.47%).
The cost is stated honestly in section 2 and on every report table: 4 bytes plus one bit per remembered object, so
about 4.1 bytes per entry at `ghost-fp=0.5`, i.e. roughly 2 bytes per cache slot at that setting.

### Amendment 5 (2026-12-04, before any sealed-test run; written after 22 development cells)

**1. `pf` is implemented, and the candidate list is now four mechanisms with one implementation each.** Section 2
listed `pf` (probationary front segment) as a candidate but only `gf`, `gfa` and `k2` had code. `probation=a` now
exists in the C build and in the Python model, with the off control `probation=0` and the per-request differential
test required by section 2. The mechanism, unchanged from section 2: a FIFO segment of `floor(a*C)` objects in front
of the SIEVE queue; a miss enters it, a hit inside it promotes to the main queue already visited, and while the
segment is full its oldest object is the victim, so a one-hit wonder never displaces a retained object. This adds
**one list pointer and one bit per probationary slot** (about 65 bits per slot at `a=1`), and `a=0` is exactly SIEVE
by construction, which the tests check rather than assume.

**2. The memory gate is recalibrated, and the reason is a measurement.** Section 6's gate estimated a run at
"0.5 GiB + bytes-per-cached-object x capacity" and then required that estimate plus 4 GiB of headroom to be
available. Across the first 22 completed development cells the **measured peak RSS was 155-377 MiB**, and the
estimate was 0.50-0.57 GiB — but with other applications holding about 20 GiB of this 24 GB machine, "available"
fluctuated around 4.2-6.4 GiB, so cells that need 400 MiB were being omitted by a rule written for gigabyte-scale
runs. Three cells were omitted this way and are listed in `local_results/improvement/omitted.csv`. The gate now
requires `max(measured peak of the plain-SIEVE control x 2.0, 1.5 GiB)` to be available, which still leaves the
4 GiB machine headroom of section 1 untouched, and the live guard (kill at 12 GiB RSS, or below 4 GiB available)
is unchanged. This is a correction of an over-strict estimate against measured data, written before the test run;
it does not relax any correctness or memory-safety rule, and every omitted cell keeps its record.

**3. The sealed test set is unchanged.** Five traces, three families, run once. Nothing in this amendment touches
the split, the metrics or the decision rules.

### Amendment 6 (2026-12-04, same day, before any sealed-test run): two `pf` defects, found by the differential test

`pf` was written, built, and then measured against the Python model before any study cell used it. Two real defects
came out, and both are recorded because the model, not the build, was right in each case.

1. **The segment object was also linked into the main queue.** The pinned `Sieve_insert` prepends the new object to
   the queue, and the `pf` path added it to the segment as well without removing it from the queue, so one object sat
   in two lists at once and both lists were corrupted. Measured on `meta_reag` at 0.1% with `probation=0.1` the miss
   ratio was **0.6396** against SIEVE's 0.4457, i.e. 43% worse, while the model on the same algorithm gave +0.2%.
   Fixed by making the two cases exclusive: with `pf_cap > 0` the object is linked only into the segment, otherwise
   only into the main queue. After the fix the same cell is 0.4553.
2. **The hand walk ran before the segment test, and followed a NULL tail.** With every resident object in the
   segment there is no main queue, so `q_tail` is NULL and the pinned walk dereferences it. On a 3-object cache this
   hung the simulator. Fixed by deciding the segment victim before any walk of the main queue, which also means a
   segment eviction does not clear visited bits in the main queue for an object no one examined.

After both fixes the C build and `sieve_repro/improve.py` agree on the final main queue, the segment contents and
the exact integer miss count at capacities 2, 4 and 7 and `probation` in {0.25, 0.5}, and `probation=0` reproduces
plain SIEVE exactly. `tests/test_sieve_improve_mutants.py` now carries a mutant for each defect class, so the test
that caught these can be shown to still catch them.

### Amendment 7 (2026-12-04, before any sealed-test run): one sealed trace re-fetched, with a hash discrepancy recorded

The sealed set is being re-fetched because the 2026-11-17 deletion removed every trace. `twitter_cluster29_sample10`
downloaded successfully at exactly the recorded byte size, 4,346,670,139 bytes, but its stored SHA-256 is
`a4fac573c25db8bd…`, while §3 of this protocol and
`local_results/twitter_gated_extension/cluster29_sample10_identity.json` both record `5ec5264ddf52661d…`.

What is established and what is not:

* The source has not changed: a HEAD request on 2026-12-04 returns the same `ETag`
  (`"10314ec3b-5fc34b7cfb21e"`) and `Last-Modified` (Sun, 21 May 2023 14:10:35 GMT) as the original download,
  and the same `Content-Length`.
* The original identity record also stores a decompressed stream hash, `f893f69574e11ce4…`, which is the value
  that actually identifies the *content*. The re-fetched copy is being checked against that value.
* Until that check finishes, **no sealed cell is run on this trace.** A trace whose identity does not match the
  frozen record cannot enter a pre-registered verdict, and substituting it silently would invalidate the test.

If the stream hash matches, the stored-file hash difference is a compression-frame artifact and the trace is the
same content; the protocol records that and the verdict proceeds. If it does not match, the trace is replaced by a
written note that the sealed set has four usable traces and the fifth could not be verified, and the verdict is
reported on the traces that are verifiably the frozen ones. Neither outcome is decided by convenience.

The other four sealed traces (`wiki_2019u`, `tencent_photo1`, `tencent_photo2`, `twitter_cluster41_sample10`) are
being verified against the same recorded values before use.

### Amendment 8 (2026-12-04, before any sealed-test run): the finalist is frozen

This is the selection §5 of the protocol asked for, made on development data only. Nothing here was chosen after
seeing a sealed cell, because no sealed cell has run.

**Selected: `ghost-fp=0.5`.** It is the only configuration that is both inside the declared cost budget and
lossless on every development cell where it was run.

The evidence, from `local_results/improvement/summary.csv`:

| configuration | bits/slot | median at 0.1% | losses at 0.1% | median at 10% | losses at 10% |
|---|---|---|---|---|---|
| `ghost-fp=0.25` | 8.2 | +0.31% | 0/7 | +1.10% | 0/5 |
| **`ghost-fp=0.5`** | **16.5** | **+0.47%** | **0/7** | **+1.63%** | **0/5** |
| `ghost-fp=1.0` | 33.0 | +0.60% | 1/6 | +1.09% | 0/5 |
| `ghost-fp=2.0` | 66.0 | +0.75% | 1/6 | +0.72% | 1/6 |
| `ghost-fp=4.0` | 132.0 | +0.85% | 1/6 | +0.85% | 1/6 |
| `ghost-adapt` (either size) | as above | lower than the static table it adapts in every cell | | | |
| any `probation=*` | 6.5–32.8 | negative in every cell | | | |

**Why not the largest ghost**, which has the largest single-trace gains (+2.38% on `meta_rprn` at 10%): it costs
132 bits per cache slot, sixteen times the budget this protocol fixed in §5 before any run, and it *loses* on
`wiki_2019t` at both sizes. Selecting it after seeing the development numbers would be exactly the kind of
post-hoc tuning the protocol exists to prevent. It is reported as the cost curve in the record and is not the
finalist.

**Why 16.5 bits when the bar says 8**: the cost condition in §5 is a condition on the *claim*, not a veto on the
candidate. `ghost-fp=0.5` exceeds 8 bits, so if it passes Rule A it passes conditions 1–5 and fails condition 6;
the protocol says that case is "reported with its true cost", which is what will happen. `ghost-fp=0.25` at 8.2
bits is the setting to cite if a reader needs one that is at the boundary, and it is also reported.

**Not selected and why:** `ghost-adapt` (worse than static at every size on every cell), `victim-k`
(inert: 21 victim switches in 19.4 million evictions), `probation` (worse than SIEVE on every cell where SIEVE
already wins; it was aimed at the FIFO-loss cells and that is where it will be judged if it is judged at all).

The sealed run will use exactly `--eviction-params ghost-fp=0.5`, one cell per sealed trace per cache size, and
`scripts/improve_analysis.py` will apply Rule A and then Rule B to the result without any further choice.

### Amendment 9 (2026-12-04): the cluster29 download was corrupt, and what that proves about the check

Amendment 7 recorded that the re-fetched `twitter_cluster29_sample10` had the right byte count but a stored
hash that did not match the frozen record. The outcome is now known, and it was the file, not the record.

* `zstd -t` on the re-fetched file reported **"Data corruption detected"**. The download was truncated-and-
  filled, not a valid stream.
* The decompressed-stream hash of the corrupt file was `c1bd1943eb87f471…`, against the frozen
  `f893f69574e11ce4…`. The stream hash caught it; the byte count did not.
* The cause is in our own downloader: it pre-truncates the `.part` file to its final length so segments can
  be written out of order, so a run killed mid-transfer leaves a file of exactly the right LENGTH with holes
  in its CONTENT. A length check cannot see that.
* **Fixed**: `download_to` now runs a zstd frame test before renaming a download into place, and refuses a
  file that fails it; it also verifies the expected decompressed-stream hash when one is known. A holey
  `.part` is deleted rather than resumed, because resuming ranges cannot find the holes.
* `twitter_cluster29_sample10`'s corrupt copy and its receipt were deleted. It is re-fetched under the fixed
  code before any sealed cell uses it.

**`twitter_cluster41_sample10` is verified**: its decompressed-stream hash equals the frozen
`fe9dd714427ddab8d91d2a2b7abdfe1fb24ed3f42fb7c8125f6a8c9da23d7f60` exactly, and `zstd -t` reports
7,688,630,592 uncompressed bytes with no error. It is the first sealed trace confirmed against the frozen
record.

**This is why the check exists.** A sealed verdict is only as good as the claim that the sealed traces are the
traces the protocol named. A byte count would have passed a corrupt file into the test set, and the verdict
would have been computed on data that was never the frozen trace.

### Amendment 10 (2026-12-04, before the reduced sealed run): the sealed verdict is reduced, and why

The five-trace sealed set of §3 requires 105.85 GB of download. Two of those traces are present and identity-
verified: `twitter_cluster41_sample10` (stream hash matches the frozen record exactly) and
`twitter_cluster29_sample10` (being re-fetched under the fixed downloader after amendment 9). The other three
are not: `wiki_2019u` (27 GB) and the two Tencent files (72 GB) remain unfetched, and this amendment
recorded at the time that the link had measured **45 KiB/s**, which would put them ~27 hours away.

> **Correction, amendment 13.** That 45 KiB/s figure was a measurement bug - an `awk` read of the wrong
> `/proc/net/dev` field - and the real link was 9-13 MB/s. The transfers had stalled on the USB drive, not on
> the network. Amendment 12's "four of five traces not evaluated" was therefore a statement about what had been
> measured, not about what was available, and it is superseded: **all five sealed traces were subsequently
> fetched and all forty sealed cells were run.** This text stays in place so the reasoning error remains
> visible rather than erased.

**What is run, declared before the run.** The sealed evaluation is performed on the **two Twitter traces of
the frozen set that can be verified** — `twitter_cluster29_sample10` and `twitter_cluster41_sample10` — at both
cache sizes, with the same finalist (`ghost-fp=0.5`), the same plain-SIEVE control, and the same Rule A and
Rule B applied unchanged. `ghost-fp=0.25` and `ghost-fp=1.0` are added so the size curve is measured on held-
out data rather than only on development data; this is a reported sensitivity, not a candidate selection, and
it cannot change the verdict for the frozen finalist.

**What this does and does not license.** It licenses a verdict about **two held-out Twitter traces**, which is
a weaker claim than §3's five traces across three families, and every statement of the verdict says so. It
does **not** license any claim about Tencent Photo or Wiki, and those families are marked "not evaluated" in
the verdict. A reader comparing this against §3 must treat "Rule A passes on two traces" as narrower evidence
than "Rule A passes on five", not as the same result.

**The budget is still the reported limit.** If the two traces cannot be downloaded at all in the time
available, the deliverable is the development and cost evidence of §2 with the sealed test explicitly
**not run**, which is a negative result about the evaluation, not a positive claim about the mechanism.

This amendment is written before any sealed cell for these traces has run. The earlier sealed grid
(`config/improvement_test_grid.json`) stays in the repository as the declared full set for a machine with the
bandwidth; the reduced grid is `config/improvement_test_reduced_grid.json`.

### Amendment 11 (2026-12-04): sealed traces are read from local disk, and why

Reading the sealed traces directly from the archive drive produced a measurement artifact that had to be
fixed before any sealed cell counted.

* Running a sealed cell from `/mnt/EXTERNAL_USB` while a download wrote to the same NTFS volume left the
  simulator in uninterruptible disk sleep (`State: D`), with **1 second of CPU time in 4 minutes of wall
  time**. The run was not slow; it was blocked.
* The mount was then unresponsive to a 20 MB `dd` read for over 40 seconds while `stat` on the same file
  succeeded, and a process in `D` state could not be killed, so the failure mode also makes cleanup
  unreliable.
* After the competing download stopped, sequential read speed was 4.1 MB/s. The same file hashed in **2.5
  seconds** from the local NVMe against a timeout of more than 200 seconds over USB.

**Rule adopted:** a sealed cell is run only from local storage, and no other bulk I/O runs concurrently. The
archive copy remains the durable record and the identity is unchanged — the local file's SHA-256 was verified
against the frozen identity record (`61801089c7d7bc7ba5319d2bff37ec9842d860ebbc12fa63e3e9c11fb03ee4fa` for
`twitter_cluster41_sample10`) before the first sealed cell ran, so the local copy is provably the same file.

This does not change any cell's definition, capacity or control. It changes only where the bytes are read
from, and it is recorded because a reader reproducing this work would otherwise hit the same stall and might
mistake it for a slow simulator.

### Amendment 12 (2026-12-04): the sealed set's final state, recorded so the gap cannot be misread

> **Superseded by amendment 13.** Everything below was true when written and is kept for the record. All five sealed traces were subsequently fetched and all forty sealed cells run; the sealed verdict is in `sealed_verdict.md`.

`twitter_cluster29_sample10` is **not evaluated** at the time of this amendment, and the reason is recorded here rather than left to a log.

* The re-fetch under the fixed downloader reached 40 of 173 segments and then the link dropped to **0 KiB/s**.
  It was killed rather than left running, so no partial file can be mistaken for a complete one.
* The corrupt copy was deleted, which leaves the `data/` symlink **dangling** — verified with `test -e`, which
  reports false. That is deliberate: a dangling link fails loudly, whereas a stale corrupt file would fail
  silently and produce a wrong sealed number. `scripts/sealed_cell.py` refuses to run when the trace path does
  not exist, so the failure is an error and not a result.
* `wiki_2019u` and the two Tencent files were never fetched. Four of the five sealed traces are therefore
  **not evaluated**.

**The sealed evidence in this study is one trace: `twitter_cluster41_sample10`.** Every statement about the
sealed verdict says so. No result in this repository depends on cluster29, wiki_2019u or the Tencent sealed
files, and a reader who sees "sealed" in a table should check the trace name against this amendment before
reading it as a five-trace claim.

### Amendment 13 (2026-12-04): the bandwidth figures in amendments 10 and 12 were wrong

Amendments 10 and 12 said the link had fallen to **45 KiB/s** and then **0 KiB/s**, and used that as
justification for not fetching the sealed set. **Those measurements were broken and the justification was
therefore false.** The record has to say so rather than leave a wrong reason standing.

What was actually wrong:

* The rate was computed with `awk '/wlan0|eth0|enp/{print $2; exit}' /proc/net/dev`, which matched a line
  and printed the wrong field on this machine. It reported zero because it was reading a constant, not
  because no bytes moved. A background `curl` measured **9-13 MB/s** from the same server over the same
  link in the same minute.
* The stalled transfers were real, but the cause was not the network. All six download threads were blocked
  in `ntfs_file_write_iter` / `balance_dirty_pages` — the USB target could not absorb the writes. The drive
  is a Toshiba MQ04UBD200, a 5400 rpm SMR disk that was 90% full, and it measured **under 1 MB/s** on a
  write that is **14-19 MB/s** on either Kingston stick. It also stalled on reads and on `rm`, and a
  process in `D` state could not be killed.
* A third error compounded it: the archive root was hardcoded to prefer that drive, on a FAT32 4 GiB
  per-file cap argument that was itself wrong. The cap is real but per file, and `/dev/sdj1` was later
  formatted exFAT, removing it.

What the record now says:

* The sealed set **was fetchable all along**. With the archive pointed at the Kingston drives and the host
  filesystem no longer the bottleneck, `twitter_cluster29_sample10` resumed at roughly **8 segments per
  minute** (24 -> 45 segments in 42 seconds) instead of stalling indefinitely.
* Amendment 12's conclusion that four of five sealed traces are "not evaluated" is **a statement about what
  has been measured so far, not a claim that the data is unavailable**. It is superseded as each trace
  arrives, and the sealed verdict is recomputed from whatever is identity-verified at that point.

The lesson recorded for the next run: a bandwidth number must come from a transfer that is observed to
move bytes, not from a counter whose field position was assumed, and a stalled transfer must be diagnosed
by its thread states before the network is blamed.

### Review note (2026-12-06, after every sealed and panel cell had run): gaps in this record, stated plainly

This is not an amendment. Nothing here changes a rule, a candidate or a trace, and it is written after the
results it concerns. It records gaps in the protocol's own history so that a reader does not have to find them.
The reasoning and the recomputed numbers are in `docs/review_20261206_errata.md`.

* **Amendments 2, 3 and 4 do not exist.** The sequence jumps from amendment 1 (2026-11-17) to amendment 5
  (2026-12-04). No deleted or unrecorded text was found in the git history of this file. The gap is a numbering
  gap, but the record never said so.
* **The validation split in §3 (`wiki_2016u` and seven sampled Twitter clusters) was never run.** Amendment 8
  froze the finalist straight from development cells and did not record that the validation step was skipped.
  A Wiki validation trace is the step most likely to have exposed the sealed Wiki failure before the seal.
* **The rule scripts did not match §5 exactly.** `scripts/sealed_verdict.py` pooled the two sizes into one mean
  for Rule A condition 3, and omitted Rule B's fourth condition. The pre-seal `scripts/improve_analysis.py` scoped
  Rule B's −3.0% bound to 0.1% cells, and also omitted the fourth condition. §5's text is treated as
  authoritative. Under it, the frozen finalist fails Rule A (conditions 3 and 4) and Rule B (worst cell). The
  alternative reading of Rule B is reported beside the verdict (errata E3).
* **Rule A condition 6 is a disclosure condition.** "≤ 8 bits per cache slot, or the claim is reported with its
  true cost". No setting measured on the sealed traces is within 8 bits: 0.25 costs 8.25.

### Amendment 14 (2026-12-06, written and committed before any trace below was downloaded or run): a second sealed test, of `ghost-fp=0.25`

**Why.** The frozen finalist (`ghost-fp=0.5`) failed Rule A, and Rule B as worded, on the first sealed set
(§8 of the paper, `docs/sealed_verdict.md`). That verdict stands and is not revisited. `ghost-fp=0.25` met Rule B on
the first sealed set, but it was chosen after seeing that set, so it is a hypothesis, not a result. This amendment
tests it once, on traces that no variant of SIEVE has ever been run on, in either round of this study.

**Candidate (one, fixed now).** `ghost-fp=0.25`: a direct-mapped table of floor(0.25·C) 32-bit fingerprints,
8.25 extra bits per cache slot, with the study binary `build/sieve-improve/bin/cachesim` (SHA-256 `a3af37bb5d37…`)
that produced every sealed and panel cell. Baseline: the same binary with no parameter (plain SIEVE). Nothing else is
run under the verdict.

**Sealed set 2 (fixed now by the rules below, before any download).**

* **Wiki: `wiki_2016u`.** It was the validation trace in §3 and was never run (review note of 2026-12-06), so no
  variant has touched it. It is the one public Wiki trace left, and Wiki is the family where the first sealed test
  failed. Identity must match the replication's record (`local_results/wiki_2016u_extension/wiki_2016u_identity.json`:
  24,283,806,419 bytes, SHA-256 `25d50ca53c22dfca…`, 37,197,832 distinct objects).
* **Twitter: the six smallest `sample10` files among the clusters no variant has run on.** Round one used clusters
  1, 8, 12, 13, 23 and 49 for development and 25-54 as held-out; round two's development set is in §3. The clusters
  never run under any variant are 2, 4, 5, 6, 9, 11, 14, 15, 16, 17, 18, 19, 20, 22 and 24. Ordered by the mirror's
  byte size (HTTP Content-Length, read 2026-12-06), the six smallest are **20, 22, 24, 2, 19, 14** (1.40-1.93 GB).
  Size is used because it is the only criterion that is unrelated to any result and that fits the time available.
  The replication ran baseline policies (never a variant) on scaled copies of some of these clusters; that is
  recorded here and does not make them spent for a ghost test.
* **CloudPhysics: eight traces drawn at random from `w02`-`w106`** (`w01` was spent by the beyond-the-paper probe).
  The draw is `random.Random(20261206).shuffle` of the sorted list; its order begins `w106, w80, w59, w39, w76, w86,
  w18, w74, w48, w77, w45, w22, ...`. The first eight in that order whose 0.1% cache holds at least 100 objects
  (at least 100,000 distinct objects) are used; a trace below the floor is skipped and the skip is recorded.

That is 15 traces in three families, 30 cells, three times the first sealed set.

**Measurement.** Capacity = floor(exact distinct objects × fraction), fractions 0.001 and 0.1, sizes ignored, cold
start, one thread. Distinct objects are counted exactly from each file before any simulation. Each file's SHA-256 is
recorded at download, before it is simulated. `rel` = (SIEVE misses − candidate misses) / SIEVE misses, from exact
miss counts. Every cell is run once; a cell is re-run only if the process fails, and the failure is recorded.

**Rules: §5, unchanged and as worded.** Rule A, all six conditions (condition 3 at each size separately; condition 4
over every cell; condition 6 is met by reporting the cost, 8.25 bits). Rule B, all four conditions, with the −3.0%
bound over every cell. For Rule B condition 4, "cells where SIEVE loses to the best other policy" is counted against
FIFO, LRU, CLOCK, ARC, TwoQ, LIRS, LHD, CACHEUS (seed 42), Hyperbolic (seed 42), B-LRU and W-TinyLFU, run with
`build/seeded-baselines` (the pinned artifact plus `exact-counters.patch` and `controlled-seed.patch`). W-TinyLFU here
is the pinned artifact's own, not the snapshot build the replication used; this is stated, not hidden. These
comparison runs are ordered after the 30 verdict cells. If any is missing when the verdict is computed, Rule B is
reported as incomplete for that condition, not as passed.

**Claim if Rule A passes:** "`ghost-fp=0.25` reduces misses against SIEVE by a median of X% at a 0.1% cache and does
not lose at 10%, on 15 traces in three families that no variant had been run on", with the per-trace table. If only
Rule B passes, the narrow claim with its conditions. If neither passes, that is the result, and it is reported in
the paper's abstract and conclusion.

**What this does not change.** The first sealed verdict, the frozen finalist, and every earlier number.

**Amendment 14a (2026-12-06, 10:30 MST, after the downloads and before any sealed-set-2 result was read).**
(1) For `wiki_2016u`, Rule B condition 4 uses the comparison runs the replication already made at the same
capacities (37,197 and 3,719,783; `local_results/wiki_2016u_extension/wiki_2016u_extension.csv`), whose W-TinyLFU is
the snapshot build. Re-running eleven policies on 2.8 billion requests would take about 20 hours. (2) All downloaded
files and their SHA-256 are listed in `local_results/closing/identity/`; `wiki_2016u` matched its recorded hash and
byte length. (3) Exact distinct-object counts are computed with the panel's counters
(`local_results/improvement/review_20261206/count_unique.py` and `count_big.py`).

**Amendment 14b (2026-12-06, 12:05 MST, after all 30 verdict cells had run): what was not run, and why.** Rule B fails
on its condition 1 (median at 0.1% is +0.642%, below +1.0%), so its condition 4 cannot change the verdict. The
Twitter comparison runs, which existed only for condition 4 and are the slowest part of the plan, were therefore
stopped and not run. The CloudPhysics comparison runs, which are seconds each, were completed and are reported
descriptively. Nothing about the verdict cells, the candidate or the rules changed.

### Amendment 15 (2026-12-07, written and committed before any trace below was downloaded or simulated): a third sealed test, of a consistency claim, and the descriptive studies asked for by review

**Why.** Both earlier confirmatory tests failed and stand (amendment 8's finalist on sealed set 1; `ghost-fp=0.25` on
sealed set 2, amendment 14). Both rules tested a *magnitude* claim: a median gain of at least +2.0% (Rule A) or +1.0%
(Rule B) at the 0.1% cache. Sealed set 2 suggested a different claim: the table gains on almost every workload and
rarely loses much (29 of 30 cells gained, worst −1.21%). That hypothesis came from sealed set 2, so it can only be
tested on new traces. This amendment tests it once. It does not re-read Rules A or B, and it does not change either
earlier verdict. The paper reports all three tests in one table, failures first, each with the claim it tested.

**Candidate (one, unchanged).** `ghost-fp=0.25` with the study binary `build/sieve-improve/bin/cachesim`
(SHA-256 `a3af37bb5d373285…`), the same binary as sealed sets 1 and 2. Baseline: the same binary with no parameter.

**Sealed set 3 (fixed now, before any download).** Every public family in the cache-dataset collection with traces
that no variant of SIEVE has been run on, in either round:

* **CloudPhysics, 6 traces: `w48, w77, w45, w22, w68, w15`.** These are positions 9-14 of amendment 14's draw order.
  They were downloaded and counted on 2026-12-06 as reserves for that draw and were never simulated (no run record
  names them). All hold at least 100,000 distinct objects (`local_results/closing/identity/unique_counts.csv`).
* **Alibaba block, 6 traces; Tencent block, 6 traces.** Neither family has been used in this study. From the top-level
  files of `2020_alibabaBlock/` and `2020_tencentBlock/` in the saved listing
  (`public_s3_key_inventory_oracleGeneral_20261018.json`), keep files of 10 MB to 1.5 GB, sort by key, and shuffle with
  `random.Random(20261207)`. Take files in that order; a file with fewer than 100,000 distinct objects is skipped and
  the skip recorded, until six are kept. The orders begin:
  Alibaba `76, 47, 746, 113, 193, 157, 466, 28, 68, 730, 336, 354, 311, 751, …`;
  Tencent `5334, 1148, 9673, 8526, 11887, 9372, 12973, 4833, 16923, 4620, 11669, 2771, 5369, 12200, …`.
  The size window is a time limit chosen before any distinct-object count is known.
* **Twitter, 2 traces: clusters 4 and 11 (`sample10`).** The two smallest of the clusters never run under any variant
  (4, 5, 6, 9, 11, 15, 16, 17, 18), by listed size (1.97 GB and 2.18 GB). Only 1-in-10 samples are published; they can
  hide SIEVE's tiny-cache failure (paper §4), which works against the candidate, not for it.
* **metaStorage, 4 traces: `block_traces_2` to `block_traces_5`.** `block_traces_1` was used by the panel; the other
  four were never run.
* **Excluded, with reasons.** Wiki, Meta CDN, Tencent photo, MSR and FIU: every public trace already used. Meta KV:
  provenance of the merged files is unresolved (`docs/metakv_provenance_audit.md`) and trace 1 was in the round-two
  split. `2026-alibaba-thinkahead` and `other`: not cache-trace collections of the same kind.

That is 24 traces in five families, 48 cells. If a download fails three times, the next file in the same family's
draw order replaces it and the replacement is recorded.

**Measurement.** As amendment 14: capacity = floor(exact distinct objects × fraction), fractions 0.001 and 0.1,
sizes ignored, cold start, one thread, SHA-256 recorded at download, exact distinct counts before any simulation,
`rel` = (SIEVE misses − candidate misses) / SIEVE misses. Each cell runs once; only a failed process is re-run.

**Rule C (the consistency claim), fixed now.** Over the 48 cells:

1. `rel > 0` on at least 80% of cells (a cell with `rel = 0` exactly is not a gain).
2. No cell below −3.0%.
3. At each cache size separately, over its 24 cells: the median `rel` is positive, and the distribution-free
   one-sided 95% lower confidence bound for the median is positive. The bound is the k-th smallest value, with k the
   largest integer such that P(Binomial(24, 0.5) ≤ k − 1) ≤ 0.05 (k = 8 for n = 24).
4. No family whose median `rel` is below −1.0% at either size.
5. Cost: 8.25 extra bits per slot, reported.

Rule C passes only if conditions 1-4 all hold. The verdict is computed by `scripts/sealed3_verdict.py`, committed with
this amendment and tested on hand-computed examples. If the script and this text disagree, the text decides and the
disagreement is reported.

**Claim if Rule C passes:** "on 24 traces in five families that no variant had been run on, `ghost-fp=0.25` reduced
misses against SIEVE on X of 48 cells, lost at most Y%, with a median of Z% at a 0.1% cache and W% at 10%; two earlier
sealed tests of larger-gain claims failed." If it fails, that is reported in the abstract and conclusion.

**Comparison policies on the same cells (descriptive; cannot change the verdict).** S3-FIFO at its defaults
(`fifo-size-ratio=0.10, ghost-size-ratio=0.90, move-to-main-threshold=2`), S3FIFOd at its defaults, TwoQ and FIFO, all
from the same binary, run after the 48 verdict cells. Reported per policy: cells below SIEVE, worst cell, median at
each size. Stated expectation, not a rule: S3-FIFO has the higher median, and the ghost has the better worst cell.

**Descriptive studies (no pass/fail rule; each reported in full).** Gaps G1-G11 are in
`docs/ispass_review_response_plan.md` §7.

* **D1, throughput and miss-path cost.** `throughput/cache_bench.cpp` gains `sieve_ghost` (fingerprint table of
  0.25·C, probed on a miss and written on an eviction, both under the queue lock) and `s3fifo` (as in the pinned
  build). Gates before any timing: single-thread miss counts equal libCacheSim's on two traces (a difference must be
  traced to a fingerprint collision and reported); the existing structural stress test; ThreadSanitizer clean.
  Protocol otherwise as `docs/throughput_protocol.md` round 2: 1, 2, 4, 8 threads (this machine has 4 cores, 8 SMT
  threads; 16 is not run), 7 passes, shuffled order, quiet-run table. Also single-thread ns per hit and per miss.
  No sentence about a cost advantage over S3-FIFO is written before this is measured.
* **D2, byte miss ratio.** A new parameter `ghost-fp-n=N` sets the table to N entries;
  N = floor(0.25 × B / s̄), with B the cache in bytes and s̄ the trace's footprint bytes over distinct objects
  (first-seen size). Off control (`N = 0` equals SIEVE) and the differential test re-run before any study cell, plus
  a sized random-stream test. Traces: Meta CDN (3), Tencent photo (2), `wiki_2019t`, `wiki_2019u`. Policies: SIEVE,
  ghost, S3-FIFO, S3FIFOd. B = 0.1% and 10% of footprint bytes. Report byte and object miss ratio and the count of
  requests too large to insert (the ghost entry such a request consumes is lost; declared, not fixed).
* **D3, S3-FIFO everywhere.** S3-FIFO, S3FIFOd and TwoQ at matched capacity on every earlier cell: development (18),
  sealed set 1 (10), sealed set 2 (30), panel (42). Metadata bits per slot reported for each policy.
* **D4, cache-size sweep.** Fractions 0.001, 0.005, 0.01, 0.02, 0.05, 0.1 on full Twitter clusters 26, 45, 50,
  `tencent_photo1`, `wiki_2019u`, `fiu_webmail`, `fiu_casa`, `msr_prn_0`, `msr_usr_1`; SIEVE, FIFO, ghost, S3-FIFO,
  S3FIFOd. Twitter 41 is only published as a sample, so its +14% cannot be checked on a full trace; stated.
* **D5, where the hand evicts.** The diagnostic build records, for every eviction, the victim's rank from the head
  (number of cached objects inserted after it, kept exactly with a Fenwick tree over insertion order) divided by the
  number of cached objects. Each diagnostic run must reproduce the study binary's miss count exactly. Cells: full
  Twitter 50 and `twitter_cluster41_sample10` at 0.1%, `wiki_2019u` and `wiki_2019t` at 10%, `tencent_photo1` at 0.1%;
  SIEVE and ghost. Prediction, written now: where the ghost gains most (Twitter 50, Twitter 41), plain SIEVE takes a
  large share of its victims from the youngest 1% of the queue, and the ghost lowers that share; on `wiki_2019u` the
  share is small under both and the ghost does not lower it. The prediction is reported as supported or not.
* **D6, intervals.** Every median in the paper gets the order-statistic interval of condition 3 (two-sided 95%),
  resampling traces, not cells; for fewer than 6 values, min-max is reported and labelled as such.

**What this does not change.** Rules A and B, both earlier verdicts, the candidate, and every earlier number.

**Amendment 15a (2026-12-08, before any D2 or D4 cell and before any sealed-set-3 cell was simulated).**
(1) *Downloads.* All 26 files (10 Alibaba, 10 Tencent block, Twitter clusters 4 and 11, metaStorage 2-5) downloaded
on the first attempt; lengths equal the listing; SHA-256 in `local_results/sealed3/identity/downloads.log`.
(2) *Meta CDN sizes (D2).* In the first 4 million requests of `meta_reag`, the 32-bit size field holds
4,294,967,295 (its maximum) on at least 0.1% of requests and the 99th percentile is 454 MB, so the true size of the
largest objects is not recorded. Byte miss ratio on Meta CDN would be dominated by sizes the trace cannot represent.
The three Meta CDN traces are still run for D2 but reported in a separate table labelled "size field saturated",
with the saturated share of requests and bytes, and never pooled with the other D2 traces. The primary D2 traces are
`tencent_photo1`, `tencent_photo2`, `wiki_2019t` and `wiki_2019u` (no saturated values and no size changes in the
same sample). (3) *D2 gates passed* (`scripts/bytes_patch.py`, build `build/sieve-improve-bytes`): with sizes ignored,
`ghost-fp-n=3065` reproduces the study binary's `ghost-fp=0.25` miss count on `meta_reag` at 0.1% exactly
(19,415,096) and `ghost-fp-n=0` reproduces SIEVE (19,476,259); sized, `ghost-fp-n=0` equals the study binary's SIEVE.
(4) *D1 gates passed* (`tests/test_throughput_harness.py`, class `Amendment15D1Gates`). The harness's S3-FIFO caps its
counter at 3; libCacheSim's is unbounded, but every decision reads it as `>= 2` or `min(f, 3)`, so no decision
changes, and miss counts are equal. Concurrent hit updates of that counter (and of SIEVE's bit) are relaxed
load/store, so an update can be lost under contention; this is the same for both policies and is stated.
(5) *D3 paths.* `block_traces_1` and `msr_prn_0` moved to the KINGSTON1 drive after their panel runs; the moved copies
are used only because their SHA-256 equals the recorded one (`scripts/d3_jobs.py`).
(6) *D5 checks.* The hand-rank build reproduced a hand-computed 7-request example and, for every D5 cell so far, the
study binary's miss count exactly.

**Amendment 15b (2026-12-08, after the distinct counts and before any sealed-set-3 cell ran).** Every drawn file holds
at least 100,000 distinct objects, so no file was skipped: Alibaba `76, 47, 746, 113, 193, 157`; Tencent block
`5334, 1148, 9673, 8526, 11887, 9372` (the first six of each declared order). Counts in
`local_results/sealed3/identity/unique_counts.csv`; job list from `scripts/sealed3_jobs.py` (96 verdict runs, then
192 comparison runs).

**Amendment 15c (2026-12-08, 02:35 MST, after all 96 verdict runs and 192 comparison runs): the sealed-set-3
result.** Computed once by `scripts/sealed3_verdict.py`, unchanged since amendment 15; output in
`local_results/sealed3/verdict.txt`. **Rule C passes.** C1: 46 of 48 cells gain (95.8%). C2: worst cell
`cloudphysics_w15` at 10%, −2.153% (29,243,564 → 29,873,235 misses), above −3.0%; the only other loss is
`metastorage_block_traces_3` at 10%, −0.006% (437 misses). C3: at 0.1% the median is +0.832% and the k=8 lower bound
+0.505%; at 10%, median +1.734% and lower bound +0.061%. C4: every family median is positive. The smallest is
metaStorage at 10%, +0.0015%, where the four cells differ from SIEVE by −437 to +196 misses out of about 7 million:
there the ghost has no effect, and that is how it is reported. C5: 8.25 bits per cache slot.
The claim that passed is consistency against SIEVE, not size. The medians are of the same order as sealed set 2's
(+0.64% and +1.39%).
*Comparisons (descriptive, as fixed in amendment 15).* Against the comparison policies at the same capacity, the ghost
has fewer misses than S3-FIFO in 9 of 24 cells at 0.1% (median −0.34%) and 15 of 24 at 10% (median +1.07%). Against
S3FIFOd it has fewer in 1 of 24 at 0.1% (median −0.53%) and 13 of 24 at 10% (median +0.02%). Against TwoQ it has fewer
in 8 of 24 at 0.1% and 14 of 24 at 10%. Signs are "ghost better" when positive. S3FIFOd never loses to SIEVE at 0.1%
here (worst +0.053%). So the paper may say the ghost makes SIEVE consistently better at a small, fixed cost. It may
not say the ghost beats S3-FIFO or S3FIFOd; at small caches S3FIFOd is better on these traces. (The verdict script
prints TwoQ under its parameter string instead of its label. This affects only the printout.)

**Amendment 15d (2026-12-08, 02:40 MST, before the first D2 cell ran).** *D2 gates.* The unsized differential and
mutant suites (`tests/test_sieve_improve.py`, `tests/test_sieve_improve_mutants.py`, 11 tests) pass again. The sized
random-stream test (`tests/test_sized_ghost.py`) passes: an independent sized model of SIEVE with an N-entry ghost
matches the bytes build's object and byte misses in all 180 cases (3 universes x 3 size ranges, including objects
larger than the cache, x 4 capacities x N in {0, 1, 3, 17, 250}). `ghost-fp-n=0` equals the study binary's sized
SIEVE. Three mutants (wrong bucket count, hand reset to the tail, fit check off by one byte) are each caught. In that
test every object keeps one size, so the lost-entry case (a request that consumes a ghost entry and is then too large
to insert) is declared, not tested. D2 jobs come from `scripts/d2_jobs.py`. The two Tencent photo traces are added
when their footprints finish. Requests larger than the cache are counted by `scripts/oversize_count.py`, which was
checked against a direct count on a synthetic 10-million-request trace.

**Amendment 15e (2026-12-08, 03:58 MST): a reboot, and the order of the largest cells.** The machine rebooted at about
03:50 while D2-D5 were running. Records are written atomically on completion; every existing record was checked
(return code 0, miss count present), and the four jobs that were running are re-run from the start. The cells
expected to hold more than 20 million objects (the Tencent photo cells at 10% in D2 and D3, and `tencent_photo1` at
5% and 10% in D4) were moved to `jobs_big.jsonl` in each study's folder by `scripts/split_big_jobs.py`, with memory
estimates taken from measured peak bytes per cached object, and run after everything else. The earlier estimate
(400 B per object) made the largest of them impossible to start on this 23 GB machine. Which cells exist and what
they compute are unchanged; a cell that cannot be run is reported as not run, with the reason.
