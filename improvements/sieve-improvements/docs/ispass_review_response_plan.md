# Response plan for the mock ISPASS review (2026-12-07)

Review: overall 1 (Reject), confidence 4. Deadlines: ISPASS abstract 2026-12-11, paper 2026-12-18.
Nothing below is a result. New studies get a dated protocol amendment (amendment 15) committed before any run.

## 1. What the review is really saying

Three objections decide the score; everything else is fixable presentation.

1. **The headline rests on the weakest evidence.** Both confirmatory tests failed, yet the abstract and conclusion
   lead with the 21-trace panel (a rule written after the first failure) and "+9.1% on FIU" (caches of 45-196
   objects). That reads as lowering the bar after two failures.
2. **No performance measurement at a performance venue.** No throughput, no miss-path cost, no byte miss ratio.
   "Leaves the lock-free hit path intact" is asserted. The only argument for SIEVE + ghost over S3-FIFO (which wins
   on miss ratio) is cost, and cost is not measured.
3. **The mechanism is inferred.** "We infer, but did not measure" the stuck hand; κ = −63.5 is printed where the
   paper itself says κ does not apply.

The fix is one clear claim, backed by the measurements the reviewer asked for, with the panel demoted to an
exploratory result.

## 2a. Direction locked (2026-12-07, Kevin: "go")

Option 1: a third pre-registered test of the **unchanged** `ghost-fp=0.25` under Rule C (consistency: gains on at
least 80% of cells, none below −3%, median and its lower bound positive at each size, no family median below −1%) on
24 traces in five families never run under any variant, plus descriptive studies D1-D6. All of it is fixed in
amendment 15 of `docs/improvement_protocol.md`, verdict script `scripts/sealed3_verdict.py`. A new mechanism (an
adaptive SIEVE/S3-FIFO hybrid) is future work: `S3FIFOd` already does that adaptation, and it could not finish its own
development and sealed tests by Dec 18. The claim below is rewritten once Rule C and D1 are known: if Rule C passes,
"a consistent improvement over SIEVE"; if not, the characterization claim.

## 2. Proposed single claim (to confirm with Urcyle before the abstract is rewritten)

> SIEVE's small-cache failure is a stuck hand that evicts new objects before their second request. A 33-bit-per-entry
> ghost table repairs that failure at a measured miss-path cost of X ns and no hit-path cost, but it is not a general
> improvement: two pre-registered tests failed on median gain, and S3-FIFO is better on miss ratio on Y of Z cells.

The title already asks "When do ghosts help?". The paper answers it with mechanism (hand position), where (size
sweep), cost (throughput) and a fair comparison (S3-FIFO everywhere). The confirmatory failures become the
headline result, stated first, not a caveat.

## 3. New studies (amendment 15, descriptive: no pass/fail rule, so no new bar to lower)

| id | answers review | study | cost / risk |
|---|---|---|---|
| E1 | Q1, venue fit, practical case | Extend `throughput/cache_bench.cpp` with `sieve_ghost` (fingerprint probe on miss, insert on eviction, both under the queue lock) and `s3fifo`. Gates as in `throughput_protocol.md`: single-thread miss counts equal libCacheSim's `ghost-fp=0.25` and S3-FIFO exactly; TSan clean. 1/2/4/8 threads, 7 passes, shuffled order. Also ns per miss and ns per hit at 1 thread. | 1-2 days. **Needs a quiet machine** (load was 13 on 8 threads on 2026-12-07). 16 threads impossible here (4 cores / 8 SMT): say so. |
| E2 | Q2, sizes ignored | Byte miss ratio: SIEVE, `ghost-fp=0.25`, S3-FIFO with object sizes on Meta CDN (3), Tencent photo (2), Wiki (4) at 0.1% and 10% of footprint bytes. | **Code change first:** the table is sized `floor(g*C)` and C is bytes in a sized run. Add an entry-count parameter (g × objects that fit at mean size); re-run the differential test and off-control. Memory-heavy for Wiki. |
| E3 | Q3, S3-FIFO too narrow | S3-FIFO (defaults) and TwoQ against `ghost-fp=0.25` on every cell: dev 18, sealed-1 10, sealed-2 30, panel 42. | Cheap, deterministic, existing runner. |
| E4 | Q5, tiny caches | Size sweep 0.1/0.5/1/2/5/10% on full (unsampled) Twitter clusters we hold (26, 45, 50, ...), plus Tencent, `wiki_2019u`, two FIU, two MSR. SIEVE, FIFO, ghost 0.25, S3-FIFO. | Moderate. Shows where the gain lives and whether it survives above 200-object caches. |
| E5 | Q4, mechanism inferred | Diagnostic build logs, at each eviction, the hand's distance from the head and the victim's age in insertions. Compare SIEVE vs ghost on full cluster 50, Twitter 41, `wiki_2019u`, one Tencent. Prediction written in the amendment before the runs. | Small patch on the existing diag build; diag runs already reproduce miss counts exactly. |
| E6 | no CIs | Bootstrap (over traces) 95% intervals for every reported median; per-trace values already in figures. | No runs. |
| E7 | Belady on 3 traces | Either extend the prefix Belady to the six Fig. 4 traces and both sealed sets, or narrow the sentence to "on three Meta CDN traces". | Default: narrow the sentence; extend only if E1-E5 finish early. |

Not planned: the online switch (miniature-cache dueling, `adaptive_ghost_plan.md`). It would need its own sealed
test and cannot be done honestly by Dec 18. The future-work line is cut to one sentence that says what a switch would
need (an online counterfactual), with no claim that it is feasible.

## 4. Text changes

| review point | action |
|---|---|
| Abstract >250 words, list of caveats | Rewrite to ≤200 words around the claim in §2. Lead with both failed tests. No "safe", no FIU median. Submission-form text in `paper/ispass27_abstract.txt` (due Dec 11). |
| Panel rule weaker, written after failure | Keep the panel but label it exploratory in its heading and in the same sentence as its result; drop it from abstract and conclusion. Say plainly its rule is weaker than A/B. |
| "Safe" | Replace with measured statements ("lost at most 1.2% in 30 new cells"). |
| κ = −63.5 for Twitter 41 | Print "n/a" with a footnote; replace with E5's hand measurement. |
| Narrating earlier drafts (§8, §11, §14) | Remove "earlier draft", "twenty-fold figure in earlier drafts", PDF minus signs, wrong references. Keep only errors that bear on the protocol's validity: the skipped validation step and the cache-sizing error, each in one sentence. Full list stays in the artifact errata. |
| Jargon ("Amendment 8/10", "sealed", "round two", "errata document") | Define "sealed" once in §3; replace amendment numbers with "a dated amendment written before the run"; remove "round two" (also Fig. 7 legend). |
| 15 sections in 9 pages, §13 repeats | Fold §13 into §7 (table size), §11 (retention) and §12 (S3-FIFO knob); fold §11 into §9. Target 10-11 sections, freeing space for E1/E2/E5. |
| Policy count | Say once: Figs. 1-2 show SIEVE and ten others (FIFO is the baseline); Fig. 3 compares SIEVE with those ten plus FIFO, i.e. eleven others (`headroom.csv` `online_policies` = 12 incl. SIEVE). |
| Table I: 3 values vs "18 of 18" | Show all 18 [1, Fig. 11] values (6 workloads × 3 policies) in the paper or say where they are; check the count against the saved record. |
| Digitization error | Measure it: digitize the axis ticks and a few printed-label points, report max error; state "agreement within 0.0019 at a digitization error of ±e". |
| Twitter mean mixes scaled/full/sampled copies | Report the mean on the 24 scaled-copy clusters alone beside the union; keep the sampling-bias sentence but give the per-cluster values, not an extrapolated mean. |
| SIEVE-G unreadable, self-citation reveals authors | Describe SIEVE-G fully in §2 so the paper stands alone; cite in third person ("SIEVE-G [15] proposed"), not "the authors of [15]"; upload an anonymized copy as supplementary material if ISPASS allows. |
| Novelty | Do not claim the ghost as new. State contributions as replication, mechanism measurement, cost measurement, and the finding that retention policy (fingerprint vs exact FIFO) changes 16 of 42 cells. |
| Artifact only "on acceptance" | Offer an anonymized artifact at review time (e.g. an anonymizing mirror). **Needs Kevin and Urcyle's decision**: it publishes the code and records. |
| AI acknowledgment | Keep (course requirement). Change "on acceptance" to point at the anonymized artifact if approved. |

## 5. Figure changes (one style module for every figure)

| figure | fix |
|---|---|
| all | One matplotlib style file (font, size, palette, no in-figure titles; captions carry the title). Regenerate every figure through it. |
| Figs. 1-2 | Replace with one scatter: paper value (x) vs reproduced value (y), diagonal, colour by policy, marker by trace family. Saves a column. |
| Fig. 3 | Mark and label the linear band of the symlog axis (or switch to a signed log1p with labelled ticks); unpin the top point (extend the axis or annotate the value). |
| Fig. 7 | Extend the axes so FIU casa 0.1% and FIU webmail 10% (+37.7%) are inside; rename legend "round two" to the setting name. |
| Fig. 8 | Percent ticks in plain numbers; natural sort (Twitter 2 before 14); trim white space; draw a marker for exact-zero cells and state the count in the caption. |
| Fig. 9 | Caption and in-plot label state the table ratio; make it match the 0.25 numbers in the text. |

## 6. Order of work

1. Dec 7-8: amendment 15 committed; E2 table-size code change and differential test; E5 patch; E3 jobs queued.
2. Dec 8-9: E1 bench extension and correctness gates; timed runs on a quiet machine (Kevin to close other workloads).
3. Dec 9-10: E4 sweep; E6 bootstrap; new abstract to Urcyle by Dec 10, submitted Dec 11.
4. Dec 11-15: rewrite and restructure; figure style pass; verifier extended to every new number.
5. Dec 16-17: page count, anonymized build, final read. Dec 18 submit.

## 7. Edge cases and gaps found while locking the plan (2026-12-07, read-only checks)

| # | where | finding | resolution to put in amendment 15 |
|---|---|---|---|
| G1 | E2 | `ghost-fp` sizes the table `floor(g*C)`; in a sized run C is bytes, so the table would hold ~mean-size times too many entries. | New parameter: entries = `floor(g * B / s̄)`, s̄ = mean size over distinct objects (footprint bytes / distinct objects), fixed per trace before the run. Off-control and differential test re-run for the sized path. |
| G2 | E2 | `Sieve_get` takes the table entry before `cache_get_base`; if the object is larger than the cache, `can_insert` refuses it, the entry is consumed and nothing is inserted. | Count oversize requests per cell (same for every policy) and report them; the lost entry is the declared behaviour, not fixed mid-study. |
| G3 | E2 | Byte counters already exist (`n_miss_byte`, `n_req_byte` in run records). Objects whose size changes between requests: libCacheSim keeps the cached size on a hit. | Footprint bytes defined by first-seen size; state it. Check the Python model handles sizes or add a sized random-stream test. |
| G4 | E1 | S3-FIFO's hit path is also lock-free in principle (a hit only increments a small counter). | The throughput result may show no cost advantage for SIEVE + ghost over S3-FIFO. The claim must be written so that outcome is reportable; no "practical case" sentence until measured. |
| G5 | E1 | The libCacheSim ghost probes the table on every request (hits too); a concurrent version would probe on misses only. A hit can consume an entry only on a 32-bit fingerprint collision. | Gate = exact miss-count equality on two traces; any difference must be traced to a fingerprint collision and reported. |
| G6 | E1 | S3-FIFO in the pinned build: small FIFO 0.10, ghost 0.90·C (stored as IDs), move-to-main threshold 2, main = FIFO with reinsertion. The harness copy must match this, gated by miss-count equality. | As stated. |
| G7 | E3 | Only 14 dev cells have a default S3-FIFO run (`meta_rnha`, `meta_rprn`, Twitter 41 missing). S3-FIFO default loses 45% on `twitter_cluster26` at 0.1%. `S3FIFOd` (the S3-FIFO authors' adaptive small queue) ships in the build. | E3 adds S3FIFOd as a baseline. Report metadata bits for every policy (S3-FIFO's ghost is 0.9·C entries). |
| G8 | E6 | Sealed-1 has 5 traces per size; a bootstrap of a median over 5 values is meaningless. | Distribution-free order-statistic interval for the median with its achieved coverage; for n < 6 report min-max and say so. Resample traces, not cells. |
| G9 | E4 | Full Twitter traces held: clusters 26, 45, 50 only; Twitter 41 (the +14% case) exists only as a 1-in-10 sample. | Sweep on the three full clusters; state that the headline Twitter 41 number cannot be checked on a full trace. |
| G10 | §4 text | Reporting the mean over the 24 scaled-copy clusters beside the paper's 54-cluster mean compares different sets. | Report per-source means as descriptive only; no claim of agreement on the mean. |
| G11 | review | The pooled held-out record for `ghost-fp=0.25` (sealed-1, sealed-2, panel; 82 cells) gains on 79, ties 1, loses 2 (−2.17%, −1.21%), median +1.20%. Sealed-1 cells are not clean for 0.25 (chosen after seeing them). | Pooled numbers may be shown as descriptive only, never as a test. |

## 8. Points to answer rather than change

* **Venue fit**: E1 and E2 are the answer; ISPASS publishes simulation-based characterization when cost is measured.
* **Sealed sets small**: true; E3/E4 add breadth, but no third confirmatory test is planned. The paper should say
  the confirmatory claim failed and stop there.
* **Belady on three traces**: narrow the sentence (E7).
