# Speaker script: SIEVE-Improvements.pptx (round two, review response)

The talk has 14 slides and a hard limit of 10 minutes, with no Q&A. The time budget is 8:25, which leaves
about 90 seconds of margin. Urcyle presents slides 1 to 7 (4:15). Kevin presents slides 8 to 14 (4:10).

The times are upper limits. At about 130 words a minute, each block below fits its time. Rehearse with a timer: if
Urcyle reaches the handover after 4:30, drop the italic optional sentences on slides 9 to 13.

Every number comes from a saved file, which is named after each slide. The deck builder reads its numbers from
those files and stops if they disagree.

---

## Slide 1: Title (Urcyle, 0:15)

Good afternoon. This is round two of our improvement to SIEVE. We will show what we replicated, what we built, how
we tested it three times, and what held up and what did not.

## Slide 2: The paper and our replicated baseline (Urcyle, 0:50)

The paper is SIEVE, from NSDI 2024. LRU moves an object to the head on every hit, so hits need a lock. SIEVE keeps
one FIFO queue, a hand and a visited bit. A hit only sets the bit. On a miss, the hand evicts the first unvisited
object, and survivors stay where they are.

We reproduced it in the authors' own simulator. On the six public traces of the paper's Figure 4, our SIEVE points
are within 0.0003 of the paper's, once we read the plot at its tick marks rather than its labels. On Twitter, the
ranking of eleven policies matches with rank correlation 0.99.

*Sources: `replication_summary.json`; `config/paper_fig4_digitization.json`.*

## Slide 3: Where round one ended (Urcyle, 0:35)

Our replication found SIEVE's weak spot. In a tiny cache, a new object can be evicted before its second request
arrives.

Round one, SIEVE-G, remembered recently evicted ids, and a returning id goes back in already visited. Round two
makes that memory a table of 32-bit fingerprints whose size g we choose. It costs 33 times g bits per slot.

*Source: `external/sieve-g/results/verdict.md`.*

## Slide 4: Headroom (Urcyle, 0:40)

Before building anything, we measured the room. At the 0.1% cache, another online policy beats SIEVE on 40 of 42
cells, with a median gap of 2.9%. At 10%, the median gap is only 0.55%.

Against Belady's offline optimum, SIEVE is 13.7 to 15.2% above it on the Meta CDN traces. So the room is at small
caches, and that is where we aimed.

*Sources: `headroom.csv`; `belady_prefix.csv`.*

## Slide 5: Candidates and gates (Urcyle, 0:40)

We built five candidates, and each has an off setting that must reproduce SIEVE exactly. After every request, we
compare the C build with an independent Python model, and six deliberately broken copies of the model must each be
caught.

That test caught two defects in the probation code before any study run. One gap got through: with probation on,
the ghost was never consulted.

*Sources: `docs/improvement_report.md` §2; errata E13.*

## Slide 6: Development (Urcyle, 0:35)

On nine development traces, the Meta CDN gain grows with the table, but large tables cost too many bits. The
development Wiki trace was positive up to a table of 1.0. The other three candidates were negative or inert.

We froze a table of 0.5. The protocol's validation split was never run, and that matters next.

*Sources: `figure_data.json` (`dev`); errata E5 and E6.*

## Slide 7: Protocol (Urcyle, 0:40)

The protocol was committed before any candidate ran: develop, freeze one finalist, then test on traces no variant
had seen, verified by hash.

Rule A is the claim "improves SIEVE". It needs a median gain of 2% at the small cache, no loss at the large one, a
positive mean at each size, and no cell below −2%. Rule B is a narrower claim about the small cache. Kevin takes
the three tests.

*Source: `docs/improvement_protocol.md` §5.*

---

## Slide 8: Test 1 against the baseline (Kevin, 0:45)

This table puts every test-1 result next to the replicated SIEVE baseline. Twitter 41 drops from 0.280 to 0.241,
which takes SIEVE from worse than FIFO to better.

But Wiki 2019u at 10% loses 4.5%. So the frozen finalist fails Rule A on its mean at 10% and on its worst cell, and
Rule B as worded. The smaller 0.25 table was a sensitivity setting, so choosing it now would use test data. We made
it the hypothesis for two new tests.

*Sources: `figure_data.json` (`sealed`); `docs/sealed_verdict.md`.*

## Slide 9: Why Wiki 2019u loses (Kevin, 0:45)

We rebuilt the simulator with counters that follow every re-admitted object. We guessed the losing trace wastes
more re-admissions. It does not: both Wiki traces waste about half. What differs is the cost: on Wiki 2019u each
wasted lap costs about one hit elsewhere.

We also recorded where the hand evicts. On Twitter 50, 63% of SIEVE's victims are the newest 1% of the queue, and
the ghost cuts that to 1%. *But Wiki 2019u's hand is pinned too, and it still loses.*

*Sources: `local_results/closing/summary.json` (`diag`); `d5_*.json`.*

## Slide 10: Test 2 (Kevin, 0:30)

Test 2 used fifteen traces committed before download. The 0.25 table gains on 29 of 30 cells and loses at most
1.2%. But the median gain at the small cache is 0.64%, and Rule A needs 2%. So it fails both rules, on the size of
its gain, not on losses.

*Source: `local_results/closing/summary.json` (`sealed2`).*

## Slide 11: Test 3 (Kevin, 0:45)

A median over mixed traces measures how many traces have SIEVE's failure, not how well it is repaired. So after
those two failures we wrote Rule C, a consistency claim, and tested the unchanged table on 24 new traces from five
families.

It passes: 46 of 48 cells gain, the worst loses 2.15%, and both medians and their lower bounds are positive. *The
gain itself is no larger than in test 2.*

*Sources: `sealed3_verdict.py`; `docs/improvement_protocol.md` amendment 15.*

## Slide 12: Against S3-FIFO, and cost (Kevin, 0:40)

On the same 24 traces we ran S3-FIFO and its adaptive variant. The adaptive variant has fewer misses than the ghost
on 23 of 24 small-cache cells. So the ghost is not the better cache.

What it offers is a small change to SIEVE. In our harness it runs at 0.93 of SIEVE's throughput on one thread and
0.90 on eight, and 25 to 48% faster than our port of S3-FIFO. Per request, it adds under a nanosecond to SIEVE.

*Sources: `s3cmp_*.json`; `local_results/throughput/summary_round3.json`.*

## Slide 13: Discussion and conclusion (Kevin, 0:40)

What held: the unchanged table improved SIEVE on 46 of 48 cells it had never seen. What did not: two tests that
asked for a large median gain, our Wiki hypothesis, half our hand prediction, and the race against S3-FIFO.

We also found and fixed errors in our own work, each listed in the errata.

Conclusion: at 8.25 bits per slot, the ghost is a consistent, cheap repair for SIEVE, with typical gains near 1%.

## Slide 14: Thank you (Kevin, 0:05)

Thank you.
