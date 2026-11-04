# Final halt-aware Cosmos KV arbitrage benchmark

The final candidate retains halt validation and uses direct native storage for
pools, Mimir, both swap queues, secured backing, bank balances/supply and the
available-pool RUNE aggregate. Quote calculation stays in EndBlock. Queue order,
fee/hash priority, shared execution capacity, route claims, backing checks and
fresh final admission checks remain enforced.

**This artifact requires a native Cosmos CustomQuery binding.** The local binding
is deliberately restricted to discarded simulation contexts; ordinary committed
execution still rejects these queries. This is not a drop-in mainnet migration.
Native codecs are pinned to the deployed THORNode 3.21.0 / SDK 0.53 profile.
The default contract build remains compatible with stock THORNode. `native-kv`
selects the final candidate; `kv-profile` adds measurement entry points only.
There is no longer an assume-no-halt candidate in source.

## Deployed bytecode versus final artifact

The baseline is actual code 210, downloaded at committed height 28530761:
`ee08be2a05b817bfdd1685180fd1664d7ce4f4fc9ad43dbb86011e7e5395706e`.
The final optimized artifact is:
`4407225125bbdf9cdb3b2444c6146bd2639de8ad37ec38082e866a41d2d9ff02`.
Exact compressed artifacts, source hashes and all requests/results are included.

Seventeen retained states, two caller objectives, two repeats and two artifacts
produce **136 discarded-state sequences**. Each sequence invokes public FIN Arb,
runs consecutive real native EndBlocks and reconciles the hedge. Requests retain
the entire native queue, native backing, real funding, current policies and native
scheduler. Each sequence starts at committed H and runs H+1/H+2 without
replaying later signed user transactions. Only the arb bytecode is overridden.
No state is committed or broadcast.

| Retained state | Deployed scheduled total | Final scheduled total | Deployed peak job | Final peak job |
| --- | ---: | ---: | ---: | ---: |
| 28528628: known profitable fill | 7,796,186 | 3,779,256 | 1,845,530 | 1,644,496 |
| 28529669: 17-pool no-fill benchmark | 7,892,244 | 2,639,415 | 1,886,221 | 1,251,983 |
| 28529964: formerly pool-bound | 918,359 (refused) | 4,647,313 (settled) | 652,453 | 1,832,976 |

These rows use `total_rujira_surplus`; all objectives/repeats are in comparison.csv.
Totals sum five scheduled jobs. The native **2m limit applies to each job**.
The largest final job in the corpus is **1,832,976**, leaving 167,024 gas (8.35%).
Across the 52 baseline-complete runs, scheduled gas falls **64.58%** in aggregate.
This is measured replay gas, not exact gas observed in mainnet events.

The final candidate completes every case. All baseline-complete cases preserve
lots, receipt IDs, actor deltas, balances, hedge status and native queue progress.
The known fill retains 10 satoshis. Three pool-bound states and one ETH.THOR
refusal complete with the new code; two of the pool-bound states settle profitable
lots, retaining 5 and 6 satoshis respectively (28529895 and 28529964).
Those gains are counterfactual results, not claims of actual mainnet settlements.
A no-certified-lot outcome is not proof that no possible profit exists.

The old 17-pool gas bound is replaced in the KV build with an explicit 128-pool
bound. Four fact jobs remain, with two pools in the discovery job and the rest
balanced over the remaining three. The final fact job also writes the score cache.
The foreign-pool mask now covers all 128 positions and reads old mask encodings.
Existing queue (512 rows), FIN book, range and probe work limits remain. The sample
corpus does not establish a gas bound for every possible 128-pool/512-row state.

## Storage parity and costs

Forty matched probes at four retained heights compare canonical results through
the same profiling WASM. Queue protobuf bytes/order, policy values, backing,
all-balance and single-balance codecs, and pool aggregates match native queries.
The bank probe performs both all-balances and per-coin balance reads on each side.

| Probe at 28529669 | Existing native query path | Direct KV path |
| --- | ---: | ---: |
| Complete swap queue | 667,750 | 690,756 |
| Four Mimir values | 14,407 | 11,487 |
| Three secured backing records | 20,565 | 18,286 |
| Four accounts, all balances plus individual checks | 18,902 | 19,198 |
| Available-pool RUNE aggregate | 4,453,627 | 49,474 |

These are full profiling-query WASM costs including common entry/response overhead,
not just native Get charges. Queue and bank reads are slightly more expensive via
the generic binding. They retain complete raw views with explicit pagination/work
bounds; the dominant savings are pool loading and avoiding unrelated derived query
work. Detailed native KV and native query traces are retained.

`rujira-cosmos-kv` supplies typed protobuf reads and fallible ordered paged
iterators. It can first materialize a complete bounded namespace, then expose a
read-only `Storage` snapshot to cw-storage-plus maps/iterators. Native THORNode
stores retain their protobuf/key codecs. The arb uses fallible reads, not the
snapshot adapter. A read error, invalid page, corrupt record or exceeded bound
aborts; none silently becomes an empty queue. Globals and chain halt results are
reused within a height/cohort, and reset for the next one.

## Validation and reproduction

449 Rust workspace tests pass; three existing network-dependent tests remain
ignored. Five KV-specific tests pass. Both Clippy configurations and formatting
pass. The native suite has 96 passing named cases and zero skips, including
normal-context rejection, forward/reverse pagination, zero/missing Mimir, native
halt parity, pool Ragnarok backing, malformed codecs, parent invariance and real
native settlement with shared-pool contention. Fixture funding/policy setup in
native unit tests is synthetic; the historical sequences above preserve real state.
Native source parity checks pass, and the dedicated node remains synced.

From the sim repository, use a simulator built with mainnet tags and the included
binding. Extract the WASMs into a private output directory, then run:

```
python3 scripts/replay-live-arb-history.py --wasm OUTPUT/deployed.wasm --heights HEIGHTS --repeat 2 --output OUTPUT/baseline
python3 scripts/replay-live-arb-history.py --wasm OUTPUT/final.wasm --heights HEIGHTS --repeat 2 --output OUTPUT/final
python3 scripts/benchmark-cosmos-kv-storage.py --wasm OUTPUT/profile.wasm --heights 28528628,28528658,28529669,28529964 --output OUTPUT/storage
python3 examples/cosmos-kv-final-2026-11-04/verify.py
```

HEIGHTS is the fixed list in results.json. The existing candidate build script
builds the contract with `native-kv` or `kv-profile`, Rust 1.81, the wasm size profile,
path remapping and Binaryen 123 optimization. Results pin exact source content and
commits. All tracked/shared evidence, encoded payloads and WASMs are checked for
local user paths; Git authorship is retained. No contract is deployed or pushed.
