# Sealed evaluation on `twitter_cluster41_sample10`: independent agreement between the two rounds

This note records a cross-validation that neither round could have produced alone. It is a saved record, not a
claim in prose: every number here is read from a file named beside it.

## Identity of the trace

`twitter_cluster41_sample10` is a sealed trace. Its identity is fixed by
`local_results/twitter_gated_extension/cluster41_sample10_identity.json`, and three independent checks confirm
the file we ran is the file that record describes:

| check | frozen value | measured | agrees |
|---|---|---|---|
| stored SHA-256 | `61801089…fb03ee4fa` | `61801089c7d7bc7ba5319d2bff37ec9842d860ebbc12fa63e3e9c11fb03ee4fa` | yes |
| decompressed-stream SHA-256 | `fe9dd714…da23d7f60` | same (see amendment 9) | yes |
| request count | 320,359,608 | 320,359,608 in every sealed run | yes |
| unique objects | 25,181,895 | capacity 25,181 at 0.1%, 2,518,189 at 10% | yes |

The request count is the strongest check because it is produced by the simulator reading the trace, not by us
reading a header.

## The sealed numbers

`twitter_cluster41_sample10`, 0.1% cache (capacity 25,181), 320,359,608 requests. From
`local_results/improvement/runs/*/complete.json`, records written by `scripts/sealed_cell.py`:

| configuration | misses | miss ratio | reduction vs SIEVE |
|---|---|---|---|
| SIEVE (control) | 89,749,224 | 0.280151 | — |
| `ghost-fp=0.25` | 77,085,652 | 0.240622 | **+14.110%** |
| `ghost-fp=0.5` | 77,085,014 | 0.240620 | **+14.111%** |
| `ghost-fp=1.0` | 77,084,894 | 0.240620 | **+14.111%** |

## Why this is a real confirmation

Round one's pre-registered held-out test, on the same trace at the same capacity, recorded in
`external/sieve-g/results/heldout.csv`:

```
twitter-heldout,cluster41,small,FIFO,0.2615,0.0,,25183,320359608,...
twitter-heldout,cluster41,small,SIEVE,0.28,-0.066071,,25183,320359608,...
twitter-heldout,cluster41,small,SIEVE-G 0.25,0.2406,0.079924,0.140714,25183,320359608,...
```

So round one, with an **exact-ID ghost** at ratio 0.25, measured a reduction of **14.0714%**. Round two, with a
**32-bit fingerprint ghost** at ratio 0.25, measures **14.110%**. The two differ by **0.039 of a percentage
point**, on a trace neither run tuned on, using different data structures and a different code path.

That is the single strongest piece of evidence in the whole study, and it cuts two ways:

1. It confirms that the ghost mechanism is real and that its effect on this trace is about 14%, not an artifact
   of one implementation.
2. It destroys the flattering reading of the development traces. On CDN traces the ghost returns +0.3% to
   +2.4%; on this Twitter cluster it returns +14%. The effect is **workload-specific by an order of
   magnitude**, and a pooled median across all traces describes neither regime.

## What this does not establish

* It is **one trace**. Rule A's median condition needs five, and the other sealed traces
  (`twitter_cluster29_sample10`, `wiki_2019u`, two Tencent files) are not all available; see amendment 10.
* The trace is from the family the mechanism was designed for, so the large gain is not surprising in
  direction. What is new is that two independent implementations agree on its size.
* Round one's SIEVE control reads 0.28 at capacity 25,183 and ours reads 0.280151 at 25,181. The two-object
  capacity difference is the known sensitivity documented for this simulator, and the miss ratios agree to
  four decimals anyway.
