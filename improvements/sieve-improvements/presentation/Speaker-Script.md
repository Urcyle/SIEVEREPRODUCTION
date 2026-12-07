# Speaker script: SIEVE-Improvements.pptx (round two)

The talk has 13 slides and a hard limit of 10 minutes, with no Q&A. The speaking time is 9:10, which leaves about
50 seconds of margin. Urcyle presents slides 1 to 6 (4:15). Kevin presents slides 7 to 13 (4:55).

The times are upper limits. At about 130 words a minute, each block below fits its time. Rehearse with a timer: if
Urcyle reaches the handover after 4:30, drop the italic optional sentences on slides 9 to 12.

Every number comes from a saved file, which is named after each slide. The deck builder reads its numbers from
those files and stops if they disagree.

---

## Slide 1: Title (Urcyle, 0:15)

Good afternoon. This is round two of our improvement to SIEVE. We will show what we replicated, what we built, how
we tested it, and what held up and what did not.

## Slide 2: The paper and our replicated baseline (Urcyle, 0:55)

The paper is SIEVE, from NSDI 2024. LRU moves an object to the head on every hit, so hits need a lock. SIEVE keeps
one FIFO queue, a hand and a visited bit. A hit only sets the bit. On a miss, the hand evicts the first unvisited
object, and survivors stay where they are.

In Presentation II we reproduced it in the authors' own simulator. On the six public Meta CDN and Wiki traces of the
paper's Figure 4, our SIEVE points are within 0.002 of the paper's. On Twitter, the ranking of eleven policies
matches with rank correlation 0.99. Everything today is measured against this reproduced SIEVE.

*Sources: `replication_summary.json`; `config/paper_fig4_points.csv`; our runs.*

## Slide 3: Where round one ended (Urcyle, 0:45)

Our replication found SIEVE's weak spot. In a tiny cache, a new object can be evicted before its second request
arrives.

Round one, SIEVE-G, remembered recently evicted ids. A returning id goes back in already visited. It passed on 29
held-out clusters, with +1.90% at the small cache and +0.45% at the large one.

Round two makes the ghost a table of 32-bit fingerprints whose size g we can choose. It costs 33 times g bits per
cache slot.

*Source: `external/sieve-g/results/verdict.md`.*

## Slide 4: Headroom (Urcyle, 0:45)

Before building anything, we measured the room. At the 0.1% cache, another online policy beats SIEVE on 40 of 42
cells, with a median gap of 2.9%. At 10%, the median gap is only 0.55%, although it reaches 24.6% on one Twitter
cluster.

Against Belady's offline optimum, SIEVE is 13.7 to 15.2% above it on the Meta CDN traces. So there is real room at small
caches, and that is where we aimed.

*Sources: `headroom.csv`; `belady_prefix.csv`.*

## Slide 5: Candidates and gates (Urcyle, 0:50)

We built five candidates, and each has an off setting that must reproduce SIEVE exactly. After every request, we
compare the C build with an independent Python model. Six deliberately broken copies of the model must each be
caught.

The differential test caught two defects in the probation code before any study run.

Our review found one gap that the gates missed. With probation on, the ghost was never consulted, so that combined
configuration never ran the ghost.

*Sources: `docs/improvement_report.md` §2; errata E13.*

## Slide 6: Development (Urcyle, 0:45)

On nine development traces, the Meta CDN gain grows with the table, but large tables cost too many bits. The
development Wiki trace was positive up to a table of 1.0. The adaptive table, the victim rule and probation were
negative or inert.

We froze a table of 0.5 as the single finalist. The protocol's validation split was never run. We say so here
because it matters on the next slide.

*Sources: `figure_data.json` (`dev`); errata E5 and E6.*

---

## Slide 7: Protocol (Kevin, 0:40)

The protocol was committed before any candidate ran: develop, freeze one finalist, then test once on five sealed
traces verified by hash.

Rule A is the claim "improves SIEVE". It needs a median gain of 2% at the small cache, no loss at the large cache, a
positive mean at each size, and no cell below −2%.

Rule B is a narrower claim about the small cache only.

*Source: `docs/improvement_protocol.md` §5.*

## Slide 8: Sealed results against the baseline (Kevin, 0:55)

This table puts every sealed result next to the replicated SIEVE baseline. Twitter 41 drops from 0.280 to 0.241,
which takes SIEVE from worse than FIFO to better. Both Tencent days gain at both sizes.

But Wiki 2019u at 10% goes from 0.091 to 0.095, a loss of 4.5%. So the frozen finalist fails Rule A on its
mean at 10% and on its worst cell. Read as written, it fails Rule B too.

The smaller table, 0.25, misses only on that one cell, but it was a sensitivity setting, so we call it
exploratory.

*Sources: `figure_data.json` (`sealed`); `docs/sealed_verdict.md`; errata E2 and E3.*

## Slide 9: Why Wiki 2019u loses (Kevin, 0:45)

Why did Wiki 2019u lose? We rebuilt the simulator with counters that follow every re-admitted object, and each run
reproduces the study's miss count exactly. A re-admission is rescued if it is hit after the extra lap the ghost
bought, and wasted if it is evicted without a hit.

We guessed in advance that the losing trace wastes more. It does not: both Wiki traces waste about half. What
differs is the cost of a wasted lap. On Wiki 2019u at 10% each one costs about one hit elsewhere; on 2019t, 0.3.
*On Twitter 41 the gain comes from moving SIEVE's stuck hand, and on Tencent the ghost closes 76 to 83% of the gap to
LHD.*

*Sources: `local_results/closing/summary.json` (`diag`); `docs/closing_studies_protocol.md`, study 1.*

## Slide 10: Generalization panel (Kevin, 0:50)

After the verdict, we named 21 new traces in advance: every FIU and MSR trace, plus one metaStorage trace.

Our first pass sized those caches from the wrong count, so we recounted distinct objects exactly and re-ran all 210
cells.

At exact sizes the 0.25 table never loses. The median gain is 9.1% on FIU and 1.3% on MSR at the small cache, and
1.1% at 10%. *One MSR trace gains only 6 misses, so MSR passes only by the letter of the rule.*

*Sources: `consistency_corrected.csv`; errata E1.*

## Slide 11: Second sealed test (Kevin, 0:45)

Because 0.25 was chosen after we saw the sealed data, we tested it once more. Before downloading anything, we
committed fifteen traces no variant had ever touched: the unused Wiki 2016 trace, six Twitter clusters and eight
CloudPhysics traces.

It gains on 29 of 30 cells and loses at most 1.2%. But the median gain at the small cache is 0.64%, and Rule A
needs 2%. So it fails both rules, on the size of its gain, not on losses. *The one loss is Wiki 2016u, where SIEVE
already beats all eleven other policies.*

*Sources: `local_results/closing/summary.json` (`sealed2`); `docs/improvement_protocol.md` amendment 14.*

## Slide 12: Discussion and conclusion (Kevin, 0:50)

What held: the ghost repairs SIEVE's tiny-cache failure, and it almost never loses.

What did not hold: the finalist we froze failed, the second sealed test failed, and our guess about the Wiki loss
was wrong. S3-FIFO still beats us.

We also found and fixed errors in our own work. Each is listed with its evidence in the errata.

Conclusion: the 0.25 table is a safe, cheap repair where SIEVE evicts returning objects too early. It is not a
general improvement.

## Slide 13: Thank you (Kevin, 0:10)

Thank you.
