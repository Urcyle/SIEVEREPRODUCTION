# Remaining reproduction work and separate research ideas

The validated baseline is the pinned author artifact and the completed configurations documented in [PROGRESS.md](../PROGRESS.md). Counter/state patches only observe that baseline. No policy improvement has been implemented or mixed into its plots.

## Tested local correctness fix

The separate [TTL null guard](../patches/ttl-expiry-null-guard.patch) resolves
five reproduced crashes in expired updating lookups in the pinned native
TTL-on implementation. The [29-fixture, three-build report](ttl_delete_behavior_report.md)
retains the original failures and validates the patched behavior without
changing the author checkout or paper baseline binaries. This is ready for
further review as a bounded correctness fix; it is not a measured eviction
policy or throughput improvement. A future upstream submission needs its own
authorization and should include the original failure histories, consistent
TTL compile settings and the explicit small-positive-clock scope.

Applications requiring DELETE must dispatch to `cache->remove`; setting
`OP_DELETE` on `cache->get` does not supply that contract. Adding application
operation handling would be a separately specified behavior change. Original
24-byte baseline streams contain no operation or TTL fields, so those fields
cannot be recovered from the retained trace bytes.

**New exploratory evidence (2026-10-19):** the deterministic 1/1,024 object-key frequency sample now covers all 16 Twitter traces with complete six-policy 0.1% counters. Sampled singleton-object share has Pearson `r = 0.077` / Spearman `rho = −0.176` against SIEVE's FIFO-normalized reduction; singleton-access share has `r = 0.030` / `rho = −0.088`. This does not support a singleton-rate-only reset trigger. It does not test or reject phase-adaptive aging. See the [full 16-trace diagnostic](trace_frequency_all16_report.md), [sample recipe and per-seed results](../local_results/trace_frequency_all16.json), and [saved-counter join](../local_results/trace_frequency_all16_summary.csv).

**New reader-order evidence (2026-10-19):** the [verified 16-trace temporal study](temporal_locality_report.md) distinguishes short repeated bursts from cross-window object persistence and exposes wide key-seed sensitivity on some traces. It supplies no phase detector or causal feature/outcome explanation. Before using these features in an adaptive trigger, freeze and test a separate rate/window-count sensitivity study; do not tune on the same inspected traces and call them untouched validation. The fixed-period candidate below remains a separate prospective policy experiment, not a tested improvement.

**Update 2026-10-20 (variant study complete):** the fixed-period visited-bit aging candidate below was implemented and tested under [variant_protocol.md](variant_protocol.md) and is **not supported**: all four periods lose on synthetic development and held-out data and on the real traces. The counter, admission and ghost-list ideas were tested too; ghost-informed insertion is the only one that helped on real traces and passed its confirmation test. See [sieve_variants_report.md](sieve_variants_report.md). Items below are kept as originally written.

## Next reproduction work, in order

**Update 2026-10-20:** the Figure 8/9 synthetic-fidelity item below is resolved for 8a, 9a and (with a transplanted setup) 9c; the workload size was 10,000 objects. See [independent_replication_comparison.md](independent_replication_comparison.md), whose "Still missing" list supersedes the order below: Figures 10 and 11 at the 10,000-object support, Twitter clusters 25-54 (sampled), full-size Tencent Photo, Wiki 2016u/2019u, per-trace Meta KV, the Figure 8b/9b averaging protocol, and the CDN1/CDN2 request ([draft](author_request_draft.md)).

| Action | Evidence needed before execution | Resource or fidelity gate |
|---|---|---|
| Resolve original-configuration fidelity after the completed named-policy grid | [Controlled results](seeded_baselines_report.md) now cover all eleven online names on both selected files/capacities, with three stochastic streams. Recover original RNG/construction order and TinyLFU revision independently before any alternative protocol. | Prior results stay frozen. Separately label new configurations; do not select a revision only because it improves paper-graph agreement. |
| Map and expand remaining public families | Resolve Meta KV merged-file/version differences and exact Wiki per-trace lineage; before any new download, freeze an author-linked identity, exact size, and scratch estimate. | The authorized internal-storage aggregate cap is now 128 GiB, as recorded in the cluster38 continuation in [current progress](../PROGRESS.md). Older 72/96 GiB screens and `resources_current.json` are historical and do not establish present input eligibility. Before any new complete input, refresh aggregate usage, source identity/size, scratch bound, physical free space and RAM. Preserve the 4 GiB disk reserve and the prohibition on Passport use; partial samples cannot replace complete paper traces. |
| Resolve remaining original synthetic fidelity | Figure 8a now has a three-seed M=1M/N=100M/α=1 sweep supported by the artifact generator example. Recover Figure 8's exact seed/grid/rounding; recover original Figure 8b retention, Figure 9 scale, hand clock/initial state, and Figure 10 overlap/sampling. | Keep the original-scale Figure 8a extension separate from three-seed scaled curves. Use new run/config IDs for alternative hot-set and sampling protocols. |
| Resolve Figure 7 production inputs | Identify both original trace files and capacities before cumulative replay. Existing tiny state fixtures support algorithm correctness, but are not these production curves. | No arbitrary trace substitution. |
| Figure 11 original-setting fidelity | The matched local study is complete for all three α values, 100M requests, nominal 1M support, FIFO/LRU/SIEVE and matched no-op; see [exact report](instructions_report.md), [protocol](instructions_protocol.md), and [saved audit](../local_results/instructions/verification/paper_final_audit.json). Recover the authors’ exact seed, capacity convention, and timed event region before claiming exact bar reproduction. | Local results retain declared PCG64, observed-ID floor capacities, user-thread event region, and host/compiler departures. No further trace expansion until within the remaining aggregate scratch budget. |
| CacheLib Figure 6 | Feasibility audit is complete. Resolve exact Meta/Twitter trace members and the paper-era CacheLib revision; inspect its build footprint before any install. | Paper top point needs 16 workers/64 GiB cache; current host has 8 logical CPUs, 23 GiB RAM, and no CacheLib/Folly/fbthrift install. Any laptop test is a separate local extension. See `figure6_cachelib_feasibility.md`. |
| Advanced/oracle and byte studies | Establish exact variants, next-access lineage, byte footprint/update/oversize semantics, and the specific LRB Wiki inputs/baseline. | Separate protocols and source identities. Do not reuse object-only or generic Wiki curves as these results. |

The full 1,559-trace corpus includes 1,492 unavailable proprietary traces. Its aggregate winner percentages cannot be reconstructed from the available subset. See every panel's status in [coverage_matrix.csv](coverage_matrix.csv).

## Potential improvements — hypotheses only

1. **Periodic visited-bit aging candidate:** the current next research step is a preregistered, separate variant experiment. Freeze epoch boundary/overflow semantics before implementation. This fixed-period candidate does not itself detect phases or prove adaptive behavior. First add an opt-in generation-clock variant whose visited bit is valid only in the current epoch; incrementing the epoch every `T` requests makes prior visit marks stale without walking the queue. Freeze baseline source/build/configuration hashes and compare identical inputs/capacities, cold starts, and counters. Use only synthetic phase-change seeds 42–44 for development; choose `T` from `{C, 2C, 4C, 8C}` using the already declared miss-recovery metric, then freeze it. Before implementation, verify and record that synthetic phase-change seeds 45–47 have no existing generated inputs or results; reserve those seeds for a single evaluation after tuning is frozen. Also evaluate the 16 complete Twitter traces at 0.1% as retrospective robustness checks: their baseline outcomes and features were already inspected and informed the hypothesis, so they are not untouched held-out traces. Publish every per-trace counter and resource cost. Report full-stream misses, first post-switch miss ratio, recovery time, and added epoch-check cost. Reject the variant if it fails to improve the declared mean recovery metric without increasing mean misses, or if overflow/reset semantics differ from the declared epoch rule. Keep all variant results in a separate namespace and never replace baseline figures. This is an experiment design, not a validated improvement; a changed singleton association is not itself a policy trigger.
2. **Low-overhead state observation:** reduce queue-walk cost or add examination-event counters for a separate exact sifting-round study. Demonstrate unchanged policy decisions and quantify observer overhead separately from policy throughput.
3. **Popularity-definition sensitivity:** compare generating-rank H, full-stream empirical H, and declared steady-state summaries on new configurations. This tests measurement sensitivity rather than changing the online policy.

These ideas are not implemented or validated results. Implement only after freezing the appropriate baseline and defining an independent evaluation and resource budget.
