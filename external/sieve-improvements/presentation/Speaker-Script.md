# Speaker script: SIEVE-Improvements.pptx (round two)

Twelve slides, about twelve minutes, two speakers. Urcyle gives slides 1 to 5 and Kevin gives slides 6 to 12.
The times are upper limits. Aim to finish at about 11:30.

Every number below comes from a saved file, and the file is named after each slide. The deck builder reads the
sealed, development, share-of-gap, headroom and panel numbers directly from those files and stops if they
disagree with the text. `scripts/verify_improvement_numbers.py` checks the rest.

This script replaces the version of 2026-12-05. That version was written before our review of 2026-12-06 and
reported several numbers that are wrong (see `docs/review_20261206_errata.md`).

---

## Slide 1: Title (Urcyle, ~30 s)

Good afternoon. This is round two of our improvement work on SIEVE.

In round one, SIEVE-G, we added a ghost list of recently evicted ids, and it passed its pre-registered rule on
29 held-out Twitter clusters. Round two asked whether a cheaper ghost, whose size we can choose, holds up on
sealed traces under a stricter protocol.

The short answer has three parts. The finalist we froze failed. A smaller setting held up on 21 later traces.
And our own review found errors in our work, which we corrected and will show you.

## Slide 2: Where round one ended (Urcyle, ~60 s)

SIEVE keeps one FIFO queue, a hand and a visited bit. A hit sets the bit. On a miss the hand walks from the
tail, clears bits as it goes, and evicts the first unvisited object.

Its weak spot is the tiny cache. A new object can be evicted before its second request arrives. SIEVE-G
remembers the last quarter-cache of evicted ids. When one of those ids returns, it is inserted already visited.

SIEVE-G passed on 29 held-out clusters, with a mean of +1.90% at the 0.1% cache and +0.45% at 10%. Its 16-bit
fingerprint variant failed at 10%, because 65,536 values are too few for a large table.

Round two uses 32-bit fingerprints in a direct-mapped table. The table size g is a parameter, and the cost is
33 g bits per cache slot: 8.25 bits at g of 0.25, and 16.5 bits at 0.5.

*Sources: `external/sieve-g/results/verdict.md`; `docs/improvement_report.md`.*

## Slide 3: Headroom before building (Urcyle, ~60 s)

Before writing any variant, we measured how much room there was. We compared SIEVE with eleven other online
policies on every reproduced trace. The gap is SIEVE's miss ratio above the best of those policies, as a
percentage of the best policy's miss ratio.

At the 0.1% cache, another policy beats SIEVE on 40 of 42 cells. The median gap over all 42 cells is 2.90%,
and 27 cells exceed 2%.

At 10% the median gap over all cells is 0.55%. SIEVE is beaten on 26 of 40 cells. Where it is beaten, the
median gap is 2.25%. The largest gap is 24.57%, on Twitter cluster 34, where LHD is best.

On the three Meta CDN traces, SIEVE is 13.7 to 15.2% above Belady's offline optimum at the small cache. The
room is real, but it is much larger than one extra bit can close.

*Sources: `headroom.csv` (`sieve_relative_to_best`); `belady_prefix.csv`; `docs/small_cache_analysis.md`;
`docs/large_cache_analysis.md`.*

## Slide 4: Candidates and correctness gates (Urcyle, ~60 s)

We built five candidates. The fingerprint table is the main one. The exact FIFO ghost is round one's
mechanism, kept as a comparison. The other three are an adaptive table, a victim rule and a probationary
segment.

Each candidate has an off setting, and that setting must reproduce plain SIEVE exactly. After every request we
compare the C build with an independent Python model. The comparison covers the hit, the queue order, the
hand, the table and the segment. We also wrote six deliberately broken copies of the model, and the check
caught each one.

The differential test caught two probation defects before any study cell ran.

Our review found one gap that the gates missed. When probation is on, the ghost-hit flag is never applied. So
the combined configuration never ran the ghost, and its 18 cells are identical to probation alone.

*Sources: `docs/improvement_report.md` §2; errata E13.*

## Slide 5: Development (Urcyle, ~60 s)

We developed on nine traces. On the three Meta CDN traces at the 10% cache, the gain grows with the table. It
reaches +2.38% at four times the cache, but that costs 132 bits per slot.

The development Wiki trace gains 1.61, 1.63 and 0.88% at tables of 0.25, 0.5 and 1.0, and loses at tables of
2 and 4.

The other candidates did less well. The adaptive table returned about half the gain of the static one. The
victim rule moved 21 victims in 19.4 million evictions. Probation lost 0.4 to 3.1% on every CDN cell. It
helped only on Twitter cluster 50, by 18.3%, where SIEVE loses to FIFO.

Amendment 8 froze ghost-fp=0.5. The protocol also required a validation split, with a second Wiki trace and
seven clusters. That split was never run, and the omission was not recorded at the time.

*Sources: `local_results/improvement/figures_v2/figure_data.json` (`dev`); `docs/improvement_protocol.md`
(amendment 8 and the review note); errata E5, E6.*

---

## Slide 6: Protocol (Kevin, ~60 s)

We committed the protocol before any candidate ran. It had three steps: develop on nine traces, freeze one
finalist, then run five sealed traces once. We verified each sealed trace with SHA-256 and with a hash of the
decompressed stream. That check caught one corrupt download whose length was correct.

Rule A is the claim that the variant improves SIEVE, and it has six conditions:

1. The median gain is at least 2% at 0.1%.
2. The median is at least 0 at 10%.
3. The mean is positive at each size.
4. No cell is below −2%.
5. At most a quarter of cells lose.
6. The cost is at most 8 bits per slot, or the true cost is reported.

Rule B is a narrower claim about the small cache only.

Our review found two problems with the rule script. It pooled the two cache sizes into one mean, and it
skipped one Rule B condition. The script committed before the seal also read Rule B more narrowly than the
protocol text. We follow the text.

*Sources: `docs/improvement_protocol.md` §5; `scripts/sealed_verdict.py`; errata E3.*

## Slide 7: Sealed verdict (Kevin, ~75 s)

There are five sealed traces, each run with three table sizes and with plain SIEVE at both cache sizes. That
makes 40 runs, with none missing.

Three traces gain at every setting. Twitter 41 gains 14.1% at 0.1%, which takes SIEVE from worse than FIFO to
better than FIFO. Wiki 2019u loses at 10% at every table size, and the loss grows with the table: −2.17,
−4.51 and −8.09%.

The frozen finalist, 0.5, fails Rule A on two conditions. It fails condition 3 because its mean at 10% is
−0.415%. It fails condition 4 because of that Wiki cell. Read as written, it also fails Rule B on the same
cell.

The script committed before the seal applied Rule B's worst-cell bound to the 0.1% cells only. Under that
reading, 0.5 would pass Rule B at the small cache. We follow the protocol text and report the alternative.

The 0.25 table misses Rule A only on its worst cell and meets Rule B. It was a reported sensitivity, though,
and 8.25 bits is just over the budget, so that result is exploratory.

We did not predict the Wiki loss. The development Wiki trace had gained 1.6% at the same setting.

*Sources: `local_results/improvement/figures_v2/figure_data.json` (`sealed`); `docs/sealed_verdict.md`;
`scripts/sealed_verdict.py` output; errata E2, E3.*

## Slide 8: Share of the gap closed (Kevin, ~60 s)

This slide uses the small cache only. For each sealed trace, it shows how much of SIEVE's gap to the best
online policy the ghost closes. Every term is measured on the same trace at the same capacity.

On the two Tencent days, LHD's miss ratio is about 4% below SIEVE's. There the ghost closes 76 to 77% of the
gap at 0.25 and 83% at 0.5.

On Twitter 41 it closes 53%. SIEVE goes from 0.280, which is worse than FIFO's 0.262, to 0.241.

On Twitter 29 it closes only 3 to 4%, although TwoQ is 16% below SIEVE there. Wiki's whole gap is under 1%,
so its percentages are noise.

So the gain tracks how much of SIEVE's deficit comes from evicting returning objects too early, not how large
the deficit is. An earlier version of this table mixed denominators and showed 39% for Twitter 41.

*Sources: `figure_data.json` (`share_of_gap`); `docs/small_cache_analysis.md`; errata E4.*

## Slide 9: The 21-trace panel at exact sizes (Kevin, ~75 s)

After the verdict we declared a panel in advance. It holds every MSR and FIU trace in the public collection,
plus one metaStorage block trace. We named the 0.25 table before the panel ran.

Our first pass sized the caches from the wrong count. We used SIEVE's misses at capacity 1, which counts every
request whose object differs from the previous request's object. That overstated the footprint by up to
82 times. We then counted distinct objects exactly and re-ran all 210 cells.

At the exact sizes, FIU gains a median of 9.14% at 0.1%, and all eight FIU traces gain. MSR gains a median of
1.33%. It meets the rule only by the letter, because msr_web_2 saves 6 misses out of 5.2 million. At the 10%
cache the median is +1.14%, and no trace is negative at either size.

We also re-ran the cloudphysics trace at its exact footprint. It gains 6.91% at 0.1% and 0.04% at 10%.

*Sources: `local_results/improvement/review_20261206/consistency_corrected.csv`;
`review_20261206/cloudphysics_w01/summary.csv`; errata E1.*

## Slide 10: Fingerprints vs the exact ghost, and S3-FIFO (Kevin, ~60 s)

At the same table size the two ghosts agree on most cells. But 16 of the 42 panel cells differ by more than
half a point, and fingerprints win 13 of those 16. The largest difference is FIU webmail at 10%, where
fingerprints save 37.7% of misses and exact ids save 11.5%.

The reason is how long each one remembers. A FIFO forgets after a fixed number of evictions. A direct-mapped
table keeps each entry until a new victim lands in its bucket, which takes a random, long-tailed number of
evictions. So it remembers some victims much longer.

Compared like for like, the memory saving is about 2×, 33 bits against 64 or more per entry. It is not the
twenty-fold saving an earlier draft claimed.

S3-FIFO at its defaults beats ghost-fp=0.5 on 15 of 18 development cells, by a median of 0.674%. Against TwoQ
we are ahead on 10 of 18 cells, by a median of 0.047%. S3-FIFO's default does fail badly on Twitter 26 at the
small cache.

*Sources: `consistency_corrected.csv`; `docs/consistency_panel_protocol.md`; `docs/improvement_report.md`
(S3-FIFO sweep).*

## Slide 11: Discussion and conclusion (Kevin, ~60 s)

What held: the ghost repairs SIEVE's tiny-cache failure where that failure comes from evicting returning
objects too early. On 21 later traces it never lost.

What did not hold: the finalist we froze failed, we did not foresee the Wiki loss, and the other three
candidates were negative or inert.

We also found errors in our own work:

- the panel cache sizes;
- the share-of-gap table;
- the rule script;
- a PDF build that dropped every minus sign;
- four wrong references;
- the inert probation-plus-ghost cells.

We found each one by recomputing a claim from saved records. The errata lists each with its correction.

Our conclusion: the pre-registered finalist failed. The 0.25 setting is the one to test next, but it is not
yet a proven improvement.

## Slide 12: Thank you (Kevin, ~10 s)

Thank you. We are happy to take questions.
