# SIEVE improvement, round two: a sized fingerprint ghost

Round one ([`improvements/sieve-g/`](../sieve-g/)) added a ghost list of recently evicted ids to SIEVE. It passed its
pre-registered rule on 29 held-out Twitter clusters. Round two asks a follow-up question: does a cheaper ghost whose
size is a parameter hold up on sealed traces under a stricter protocol? The ghost here is a direct-mapped table of
⌊g·C⌋ 32-bit fingerprints, costing 33·g bits per cache slot.

Every number below is checked against saved records by `scripts/verify_improvement_numbers.py` (315 checks, all
passing).

## Replication baseline

The improvement is measured against SIEVE as reproduced in the authors' simulator (commit `0861f82`). On the six public
Meta CDN and Wiki traces of the SIEVE paper's Figure 4, our SIEVE points lie within 0.0003 of the paper's (0.0019 with our earlier label
calibration of the plot). On Twitter,
the ranking of eleven policies matches the paper's (rank correlation 0.991 at 10%, 0.982 at 0.1%). All 18 printed miss
ratios in its Figure 11 are reproduced at two decimals. The paper's values and ours are drawn in separate figures
(`paper_fig4_points`, `repro_fig4_points`) by `scripts/replication_for_paper.py`.

## Results (corrected on 2026-12-06; third test and descriptive studies added on 2026-12-11)

| question | answer | where |
|---|---|---|
| Did the frozen finalist (`ghost-fp=0.5`) pass the sealed test? | **No.** It fails Rule A on condition 3 (mean at 10% is −0.415%) and condition 4 (Wiki 2019u at 10%: −4.511%). Read as written, it also fails Rule B. | `docs/sealed_verdict.md` |
| What about the smaller table, `ghost-fp=0.25` (8.25 bits)? | On the first sealed set it misses Rule A only on its worst cell (−2.168%) and meets Rule B, but it was chosen after seeing that set. | `docs/sealed_verdict.md` |
| Did 0.25 pass a second sealed test on new data? | **No.** On 15 traces no variant had touched (amendment 14, declared before download) it gains on 29 of 30 cells and loses at most 1.205%, but its median gain at 0.1% is +0.642%, below Rule A's +2.0% and Rule B's +1.0%. | `docs/improvement_report.md` §6 |
| Did 0.25 pass a third test, of consistency? | **Yes**, under Rule C, which was written after the two failures (gains on at least 80% of cells, none below −3%, median and its lower bound positive). On 24 traces from five new families it gains on 46 of 48 cells, the worst loses 2.15%, and the medians are +0.83% (0.1%) and +1.73% (10%). | `scripts/sealed3_verdict.py`, `docs/improvement_protocol.md` amendment 15 |
| Why did Wiki 2019u lose? | Not for the reason we predicted. Its re-admissions pay off about as often as on the Wiki trace that gains (0.59 vs 0.65 rescued per wasted); what differs is that each wasted one costs about one other hit (κ = 1.06 vs 0.30). | `docs/closing_studies_protocol.md`, paper §8 |
| Does it generalize? | On a pre-declared panel of 21 traces (8 FIU, 12 MSR, 1 metaStorage) at exact cache sizes it never loses. Median gains at 0.1%: FIU **+9.14%**, MSR **+1.33%**. Median over all 21 at 10%: **+1.14%**. | `docs/consistency_panel_protocol.md` |
| Where does it help most? | Where SIEVE's deficit comes from evicting returning objects too early. On the two Tencent days it closes 76-83% of SIEVE's gap to LHD at 0.1%; on Twitter 41 it closes 53%. | `docs/small_cache_analysis.md` |
| Is it a cheaper copy of the exact ghost? | No. 16 of 42 panel cells differ by more than half a point, and fingerprints win 13 of them. Like for like, the memory saving is about 2×. | `docs/consistency_panel_protocol.md` |
| Does it beat the field? | **No.** On test 3, S3-FIFO's adaptive variant (S3FIFOd) has fewer misses on 23 of 24 cells at 0.1%. Over the 100 earlier cells the ghost beats S3FIFOd on 7 of 50 at 0.1% and 11 of 50 at 10%, S3-FIFO on 14 and 22, and TwoQ on 21 and 35. | paper §10, `local_results/d3/` |
| What does it cost? | In one concurrent harness (1 and 8 threads) it runs 7-11% slower than SIEVE and 25-48% faster than our port of S3-FIFO. Per request it adds under 1 ns to SIEVE's hit and miss costs. | paper §9, `docs/throughput_protocol.md`, `local_results/throughput/` |
| Does it hold in bytes? | With the table sized in entries, it reduces byte misses on 7 of 8 Tencent and Wiki cells. | paper §9, `local_results/d2/` |
| How does it change with cache size? | Over nine traces from 0.1% to 10%, its median gain is +3.19% at 0.1% and +3.44% at 0.5%, then +0.75% to +1.58%. It loses on 6 of 54 cells, four of them `wiki_2019u`. | paper §10, `local_results/d4/` |
| Is the stuck hand real? | Half of it. SIEVE takes 63% (Twitter 50) and 31% (Twitter 41) of its victims from the newest 1% of the queue, and the ghost cuts that to about 1%. But `wiki_2019u`'s hand is pinned near the head too, and that trace still loses. | paper §8, `local_results/d5/` |

A review on 2026-12-06 found and corrected errors in an earlier version of these results. They include wrong
panel cache sizes, a share-of-gap table with mixed denominators, a rule script that pooled the two cache sizes, a
PDF build that dropped every minus sign, and inert probation-plus-ghost cells. Each error is listed with its
evidence and correction in [`docs/review_20261206_errata.md`](docs/review_20261206_errata.md).

## Layout

The folder keeps the study's relative layout, so the scripts run from here unchanged.

| path | contents |
|---|---|
| `paper/` | the write-up (`main.pdf`), its Markdown source, the IEEEtran converter and the figures |
| `presentation/` | the deck, the speaker script, and the deck builder; the builder reads its numbers from `local_results/` |
| `docs/` | protocol (frozen before any candidate ran, then dated amendments), sealed verdict, analyses, errata |
| `scripts/` | experiment runner, rule script, analyses, figure builders, number verifier |
| `patches/`, `scripts/improve_patch.py`, `scripts/build_sieve_improve.sh` | the candidate mechanisms as source changes to libCacheSim at the authors' commit `0861f82` |
| `tests/` | the per-request differential test against an independent model, and its mutants |
| `local_results/closing/`, `local_results/sealed3/` | the closing studies, sealed set 2 and sealed set 3: job lists, run records and runner logs |
| `local_results/d2/` to `d5/`, `local_results/throughput/` | the descriptive studies of amendment 15 (bytes, S3-FIFO and TwoQ on every earlier cell, cache-size sweep, hand position) and the throughput runs; their run records are in `local_results/closing/runs/` |
| `local_results/improvement/` | per-cell results (`cells.csv`), headroom, Belady prefix, S3-FIFO sweep, sealed hashes, the corrected panel (`review_20261206/`), figure data and figures |

The raw per-run records (`local_results/improvement/runs/*/complete.json`, `sim.log`) and the review re-run logs
are published with local paths replaced by placeholders: `<KINGSTON>/` and `<KINGSTON1>/` for the trace drives,
`<scratch>/` for a temporary trace copy, and repository-relative binary paths. Every count and spec field is
otherwise unchanged, and the verifier re-derives all 315 checks from these copies. The traces themselves are not
in the repository; see the main README for where to download them.

## Rebuilding

```bash
python3 -B scripts/verify_improvement_numbers.py      # re-derive every number in the paper and reports
python3 -B scripts/sealed_verdict.py                  # apply Rules A and B to the sealed cells
python3 -B scripts/improvement_figures_v2.py          # figures from saved results
python3 -B scripts/improvement_figures_extra.py       # candidate and cost-benefit figures
python3 -B scripts/replication_for_paper.py           # replication figures and summary
python3 -B paper/build_paper.py                       # paper/main.pdf (needs tectonic)
python3 presentation/build_deck.py                    # presentation/SIEVE-Improvements.pptx (needs python-pptx)
```
