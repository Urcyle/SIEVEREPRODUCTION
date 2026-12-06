# Sealed verdict: the frozen finalist fails Rule A, and Rule B as worded

Written from saved `complete.json` records by `scripts/sealed_verdict.py`. The grid is **complete**: five traces,
three configurations plus plain SIEVE, both cache sizes, 40 cells, no omissions.

> **Corrected 2026-12-06** (`docs/review_20261206_errata.md`, E2, E3 and E5). The first version of this page said
> `ghost-fp=0.25` is "inside the budget" (it costs 8.25 bits against 8), said it "passes" Rule B as though that
> were a confirmatory result (amendment 10 makes 0.25 a reported sensitivity), pooled the two cache sizes into
> one mean for Rule A condition 3, omitted Rule B's fourth condition, gave a wrong reason for the finalist's
> Rule B failure, and said the Wiki loss had been predicted. All six are corrected below.

## The verdict

| configuration | role | bits/slot | median 0.1% | median 10% | mean 0.1% | mean 10% | worst | losses | Rule A | Rule B (as worded) |
|---|---|---|---|---|---|---|---|---|---|---|
| `ghost-fp=0.5` | **frozen finalist** | 16.5 | +3.420% | +0.098% | +4.271% | **−0.415%** | −4.511% | 2/10 | **FAIL** (3, 4) | **FAIL** (3) |
| `ghost-fp=0.25` | sensitivity | 8.25 | +3.148% | +0.070% | +4.234% | +0.051% | −2.168% | 1/10 | FAIL (4) | meets |
| `ghost-fp=1.0` | sensitivity | 33.0 | +3.588% | +0.107% | +4.138% | −1.058% | −8.094% | 2/10 | FAIL (3, 4) | FAIL (3) |

Rule A's six conditions are: (1) median ≥ +2.0% at 0.1%; (2) median ≥ 0.0% at 10%; (3) mean > 0 at both sizes;
(4) no cell below −2.0%; (5) losses on at most a quarter of cells; (6) ≤ 8 bits per slot, or the claim reported
with its true cost. All three settings exceed 8 bits, so condition 6 holds only because the cost is reported.
Rule B's four conditions are: median ≥ +1.0% and mean > 0 at 0.1%; no cell below −3.0%; fewer losing cells than
cells where SIEVE itself trails the best other policy. SIEVE trails on 7 of the 10 sealed cells.

**The pre-declared test rejects the configuration this study froze.** `ghost-fp=0.5` fails Rule A because its
10% mean is negative and its worst cell is −4.511%. As worded, it fails Rule B on the same worst cell. That is
the confirmatory outcome.

**One ambiguity, reported rather than resolved in our favour.** The rule script committed before the first
sealed run (`scripts/improve_analysis.py`) applies Rule B's −3.0% bound to 0.1% cells only. Under that reading
the finalist meets Rule B at the 0.1% cache (worst 0.1% cell −0.190%). The protocol text says "no cell", with
no qualifier, and we follow the text.

**`ghost-fp=0.25`** misses Rule A only on condition 4, by 0.168 points, and meets every Rule B condition. Because
amendment 10 added it as a sensitivity that "cannot change the verdict for the frozen finalist", that is an
exploratory observation. It was later tested on new traces named in advance (`consistency_panel_protocol.md`,
corrected results in the errata, E1).

## The full grid

| trace | size | SIEVE miss ratio | 0.25 | 0.5 | 1.0 |
|---|---|---|---|---|---|
| twitter_cluster29 | 0.1% | 0.203666 | +0.527% | +0.560% | +0.226% |
| twitter_cluster29 | 10% | 0.046847 | +0.070% | +0.098% | +0.107% |
| twitter_cluster41 | 0.1% | 0.280151 | +14.110% | +14.111% | +14.111% |
| twitter_cluster41 | 10% | 0.086600 | +0.022% | +0.022% | +0.022% |
| **wiki_2019u** | 0.1% | 0.645783 | +0.189% | **−0.190%** | **−0.847%** |
| **wiki_2019u** | 10% | 0.091033 | **−2.168%** | **−4.511%** | **−8.094%** |
| tencent_photo1 | 0.1% | 0.678349 | +3.194% | +3.456% | +3.615% |
| tencent_photo1 | 10% | 0.239092 | +1.082% | +1.122% | +1.282% |
| tencent_photo2 | 0.1% | 0.683896 | +3.148% | +3.420% | +3.588% |
| tencent_photo2 | 10% | 0.244620 | +1.251% | +1.193% | +1.393% |

## What the data actually says

**Three of the five traces improve at every setting and every size**: cluster29, cluster41 and both Tencent
traces. They gain +0.5% to +14.1% at the small cache and +0.02% to +1.4% at the large one.

**One trace, wiki_2019u, gets monotonically worse as the table grows**: −2.168%, −4.511%, −8.094% at the 10%
cache as the ratio rises from 0.25 to 1.0, and −0.190% / −0.847% at the small cache for the two larger
settings. The ghost's cost scales with the table, and on a trace where its re-admissions are wrong a larger
table does more harm.

**This was not predicted.** The development analysis predicted a *smaller gain* on Wiki, because only 25% of
its repeats return within one capacity. It did not predict a loss: the development Wiki trace (`wiki_2019t`)
*gained* +1.61%, +1.63% and +0.88% at the 10% cache for tables of 0.25, 0.5 and 1.0. The sealed Wiki trace
reverses that sign. The validation split, which held `wiki_2016u`, was never run (errata E6), and it is the
step most likely to have exposed this before the seal.

**On the sealed cells, the smaller table looks better.** `ghost-fp=0.5` beats `ghost-fp=0.25` on 7 of the 10
cells, but the margins are small except where it loses:

| cell | 0.25 | 0.5 | 0.5 minus 0.25 |
|---|---|---|---|
| tencent_photo1 0.1% | +3.194% | +3.456% | +0.262 |
| tencent_photo1 10% | +1.082% | +1.122% | +0.040 |
| tencent_photo2 0.1% | +3.148% | +3.420% | +0.272 |
| tencent_photo2 10% | +1.251% | +1.193% | −0.058 |
| cluster29 0.1% | +0.527% | +0.560% | +0.033 |
| cluster29 10% | +0.070% | +0.098% | +0.028 |
| cluster41 0.1% | +14.110% | +14.111% | +0.001 |
| cluster41 10% | +0.022% | +0.022% | +0.000 |
| **wiki_2019u 0.1%** | +0.189% | −0.190% | **−0.379** |
| **wiki_2019u 10%** | −2.168% | −4.511% | **−2.343** |

Doubling the table buys at most 0.272 of a point where it helps and costs 2.343 points where it hurts.
Choosing 0.25 *because of* these cells would be a selection on the test set. So it is stated as a hypothesis,
and the consistency panel was declared to test it.

## What this does and does not license

**Licensed:** the pre-registered finalist fails. Also licensed, as a descriptive sealed observation: a 0.25 × C
fingerprint ghost (8.25 bits per slot, just over the 8-bit budget) reduced misses by a median of +3.15% at the
0.1% cache on five held-out traces across three families, with one loss in ten cells (−2.17%).

**Not licensed:** any Rule A claim, or a confirmatory claim for 0.25.

**Not licensed either:** any statement that the gains grow with the table. They grow on Tencent, are flat on
Twitter, and reverse on Wiki.

## Other families measured after the verdict

These cells are outside the sealed test and cannot change it.

| trace | 0.1% (`ghost-fp=0.25` / `0.5`) | 10% | status |
|---|---|---|---|
| metakv_202210 | +0.585% / +0.770% | +0.959% / +1.275% | valid: capacity from the reproduction record |
| metakv_202401 | — | — | **withdrawn**: capacity came from a count that is impossible under the cold-start bound (errata E1) |

The earlier claim that Meta KV is "the only family clearly positive at the large cache" was wrong even on the
sealed data: both Tencent traces gain +1.08% to +1.39% at 10%. The corrected 21-trace panel gains a median
+1.14% at the true 10% cache (errata E1).

## A note on the two settings, for a reader deciding what to use

`ghost-fp=0.25` costs 8.25 bits per cache slot and `ghost-fp=0.5` costs 16.5. On the sealed cells the extra
8.25 bits buy 0.04 to 0.27 of a point where they help and cost 0.38 to 2.34 points on the trace where they hurt.
That favours 0.25, and the corrected consistency panel supports it on new data. It is a well-supported setting
to evaluate next, not a pre-registered result.
