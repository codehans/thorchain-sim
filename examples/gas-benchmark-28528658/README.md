# EndBlock gas benchmark: committed height 28528658

The optimized arb reaches both quote rounds within the native **2,000,000 gas
per scheduled job** cap. The pinned benchmark's peak is **1,845,546**, leaving
154,454 gas (7.72%). Its five jobs consume 6,572,044 gas in total for the
`total_rujira_surplus` objective. This is a per-job improvement; the entire
five-job cohort does not cost less than two million gas.

| Scheduled job | Previous artifact | Optimized artifact |
| --- | ---: | ---: |
| Facts 0 | 2,000,000; out of gas | 1,845,546 |
| Facts 1 | 38,059; missing facts | 1,797,945 |
| Facts 2 | 38,059; missing facts | 1,832,838 |
| Facts 3 | 38,059; missing facts | 708,905 |
| FIN arb | 52,148; no prepared quote | 386,810 |

Both caller-selected objectives were repeated twice at this same committed
height. All optimized jobs succeed deterministically; each quote round has six
probes. There is no certified profitable lot in this particular counterfactual.
The previous failure never reached quotes and therefore provided no evidence
that the opportunity set was empty.

Across 69 committed states and 276 scenarios (both objectives, each repeated
twice), the highest job costs **1,902,065**, leaving 97,935 gas (4.90%). There
are 36 settled scenarios across nine distinct states, 240 without a certified
lot, and no scheduled-job errors or remaining hedges. All 256 cases in the
earlier 64-state sample retain identical financial outcomes, including its
eight profitable states. An additional recent state, 28528628, settles with
the actor retaining ten satoshis. These are independent counterfactual cases,
not cumulative trades.

## Changes and execution properties

Two private cache changes reduce storage and decoding work:

1. Encode a foreign swap's failure history as a count. The existing model had
   already replaced the individual failure indices with zeros; restoring that
   identical model view from a count avoids storing thousands of redundant
   zeros. Owned swap histories remain intact. The full original queue is still
   freshly queried and hash-bound. A regression test round-trips all 220 native
   golden rows to the exact previous compact representation.
2. Encode the temporary same-block facts with a versioned binary format instead
   of JSON. Every field round-trips, including maximum integer values; legacy
   JSON reads remain supported. Truncated, trailing and unknown-version data
   are rejected. Durable configuration, hedge obligations and nonce encodings
   are unchanged, and migrations still clear both transient caches.

The pinned native queue has 117 rows and 10,500 failed swap indices. The
optimized execution loads 13 pools across the existing four fact jobs. No
quote, candidate, route, capacity, fee, halt, receipt or settlement rule was
removed. There are still four fact jobs (pool limits 2/5/5/5) and one FIN job;
FIN's book/probe limits, scheduler capacity and the route claim rules remain
unchanged. Production THORNode is unchanged.

## What can cross the scheduling boundary

| Data | Required source and reason |
| --- | --- |
| Pool depths, status, decimals and trading halt | Fresh EndBlock pool observations. A user transaction, LP deposit/withdrawal or policy update can change them after scheduling. Advancing an old pool snapshot with queued swaps alone cannot account for those changes. |
| Full native queue, progress, native IDs and ordering inputs | Fresh EndBlock queue observation and the existing hash checks. New swaps, cancellations, failures and streamed progress can invalidate a user-transaction projection. |
| Mimir, minimum slip, queue capacity, maturity and route policy | Fresh EndBlock reads with configured defaults only where native policy uses defaults. Scheduling-time values cannot authorize a later execution. |
| Secured supply/depth, module inventory and actor funds | Fresh backing/inventory observations and the existing admission/receipt checks. A pool response does not contain the secured supply/depth needed to replace the backing query. |
| FIN book and executable offer sizes | EndBlock FIN book/probe computation. Transporting an earlier executable quote would violate the intended execution model. |
| Pair, caller objective, cohort nonce, requested delay, creation height and configuration/FIN bindings | Safe scheduled-message inputs, subject to the existing authorization, height, configuration and code-attestation checks. These are already transported. |
| Canonical asset/denom parsing, route labels, indices and non-authoritative work hints | May be transported or rebuilt cheaply, provided fresh observations validate their completeness and meaning. They cannot substitute for the current queue or pool values. |
| Failure-history counts and compact facts | Derived from fresh EndBlock observations, then reused inside the existing authenticated same-height cohort. These optimizations change representation, not the point at which facts become authoritative. |

There is no extra user-transaction snapshot or quote payload. Moving large
historical observations into the scheduled message would still require fresh
reads to validate them. The native allowlist offers individual `Pool` and
`MimirWithKey` queries, not `Pools` or `MimirValues`; no new native bulk query or
allowlist exception was introduced. The 13 pool queries alone cost 4,140,956
gas here, so preserving this 13-pool model cannot fit the whole
cohort inside a two-million aggregate budget merely by changing serialization.

## Evidence and reproduction

`results.json` records the final build, quality gates, full historical comparison
and additional recent states. `replays.jsonl.xz` contains all final requests,
native results and pre-run observations; `parent-after.json.gz` contains the
seven unchanged post-run parent observations at every height. The benchmark
baseline and its bytecode are retained separately. Earlier deployed bytecode
also failed at this height, as recorded in
[`post-migration-2026-11-04`](../post-migration-2026-11-04/findings.json).

From the simulator repository:

```sh
python3 examples/gas-benchmark-28528658/verify.py --contracts ../rujira
scripts/build-arb-candidate.sh ../rujira /tmp/arb-gas-candidate.wasm
python3 scripts/replay-live-arb-history.py --heights 28528658 \
  --wasm /tmp/arb-gas-candidate.wasm --repeat 2 --output /tmp/arb-gas-replay
```

These are discarded-state counterfactuals: public FIN Arb at H+1, followed by
real native EndBlocks H+1/H+2, using actual historical timestamps. They preserve
real funding, the complete queue, backing, Mimir/halts and native scheduler
limits. Only arb bytecode is replaced; FIN and swap bytecode are unchanged.
They do not reconstruct intervening signed transactions or the exact original
pre-EndBlock state. No transactions were broadcast and no policy or balances
were fabricated. Tested headroom is not a universal gas bound for unseen
queues; the existing limits and refusal behavior remain necessary.
