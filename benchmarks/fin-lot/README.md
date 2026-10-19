# FIN exact-lot search microcorpus

This corpus measures which native lot can be funded by FIN's internal book/range
curve, and the local work needed to compare alternative sizes and directions.
It preserves the original largest-lot/first-direction FIN matcher from contracts
commit `19df5f64` and compares it with bounded candidate searches and a denser
reference grid.

The harness calls Rust implementations directly. Native outputs, integer CLP
fees, pool updates, queue priority, memo/TxID construction, and both output-limit
passes use the production actor's Rust `Snapshot` projection. Deposit messages
are constructed and hashed, **not delivered to a native module**. Matching uses
the frozen production FIN matcher, pools, ranges, and speculative contexts in
memory. This is a local projection/counterleg benchmark, not a Wasm VM benchmark
or an independent check of the native execution model. The Go/SDK replay corpus
elsewhere in this repository measures actual native handlers, gas, settlement,
and bank-realized surplus.

For the later reserve-capacity bound comparison, see [CAPACITY.md](CAPACITY.md).

## Run

Expected adjacent checkout layout:

```text
workspace/
  rujira/                    # contracts repository
  sim/benchmarks/fin-lot/     # this directory
```

Use Rust 1.95 with the locked dependencies already fetched, then run from any
directory:

```sh
./run.sh
```

The script defaults to offline operation. For the initial dependency download,
use `CARGO_NET_OFFLINE=false ./run.sh`. An optional first argument selects the
output directory. `CARGO_TARGET_DIR` can reuse an existing native build cache.
The script forces the native release profile to optimization level 3, debug=false;
every reported timing is the median of seven warm repeats. Storage/fixture setup
and compilation are excluded. Read/write and iterator-row counts are deterministic
instrumentation; microseconds depend on the machine and concurrent load.

Outputs:

- [results/selection.csv](results/selection.csv):12 economic/control cases,
  selected sizes/directions, FIN-only surplus, work counts, and native timings.
- [results/normal-makers.csv](results/normal-makers.csv): measured 0/2-user-maker
  scheduler controls through the frozen full FIN entrypoint.
- [results/method.json](results/method.json): compiler, platform, flags, exact
  baseline source hashes, supporting contracts revision, and Rust source hashes.

The `sources/*.19df5f64.rs` files are verbatim copies from that commit. A private
reply-ID constant is exposed only through a harness shim with its original value 1.
The build script adapts the frozen contract's optional `Arb` constructor/pattern
syntax to the current shared interface by supplying `objective: None` and rejecting
the new `SettleArb` and `ScheduleArb` callbacks, which the historical caller cannot
initiate. Optional prepared-fact fields are omitted (`None`) in historical calls
and projected plans; the frozen
source files remain unchanged and the original matching policy is preserved.
The remaining supporting crates are relative path dependencies on the adjacent
contracts checkout. The metadata records their source hashes so changes can be
identified; this directory does not vendor the entire contracts repository.

## Economic objective and fixtures

All surplus in these CSVs is **FIN-distributable surplus**, expressed in RUNE atoms
using a fixed common reference of 2 RUNE atoms per BTC atom. Provider fees and the
retained reserve are excluded from these scores. Subsequent production FIN code
supports a per-call `Arb` objective; its default counts total prospective Rujira
surplus, including those components, so its choice can differ. This historical
comparison always ranks the FIN-only component in the harness. A projected native
reserve is not bank-realized income.

Fixtures start with 100,000 BTC atoms / 200,000 RUNE atoms, native asset precision 8,
a 10% input-depth cap, 1% provider fee, 1% retained reserve, sufficient bank inventory,
and funded module RUNE. The complete book/range/queue inputs are in the `fixture`
calls in [src/main.rs](src/main.rs). Every counterfactual starts from the same
stored FIN state and fresh range handles. None of the probes mutates another
candidate's storage. At most one selected context is committed.

`baseline_*` columns use the original largest-feasible native lot in the first
feasible direction. `grid6_*` samples six halving levels per direction.
`refined_*` adds ten local probes around that grid's winner. `grid3_*` samples
full/half/quarter in each direction; `grid3_refined_*` adds six local probes around
its winner. Duplicate/clamped amounts are removed. `bulk_grid3_*` is a temporary
shared-capacity/retained-context prototype with the same results, not a Wasm host
query measurement. The dense reference tries 100 evenly spaced caps per direction
(200 probes); it is not exhaustive integer optimization.

## Measured findings

| Fixture | Original FIN surplus | 3-size grid + refinement | Dense reference |
|---|---:|---:|---:|
| Flat ask 1.8 |0|186|186|
| Flat ask 1.94 |0|0|2|
| Flat ask 1.3 |4918|4918|4918|
| Flat ask 1.6 |246|1110|1112|
| Tiered asks 1.5/1.8/2.2 |0|852|852|
| Reverse bid 2.2 |0|141|142|
| Uncrossed ask 2.1/bid 1.9 |0|0|0|
| Five ranges + queued buy |0|625|626|
| Orders/ranges + queued buy |0|702|704|
| Counterflow queue |0|110|112|
| Profitable opposite directions |0|3222|3222|

The narrow-edge case intentionally disproves global optimality for this bounded
grid. Production search spends its second round on smaller scales when no coarse
lot fills; these historical grid columns do not include that additional fallback.

The opposite-direction fixture has an uncrossed FIN ask 2.05/bid 1.95, five queued
10,000 RUNE->BTC swaps, and five 5,000 BTC->RUNE swaps. The best tested Base lot
earns 14 versus 3222 in Quote. Halving until the first feasible Base lot would
still select a much weaker opportunity.

Sharing the capacity scan and retaining the winning context reduces coarse
range-only iteration from 80 rows to 40, and mixed orders/ranges from 101 to 50.
The prototype's six coarse probes plus refinement use 70/89 rows, respectively.
Native GRPC/bank host costs and complete native settlement are outside these
local counts and timings.

The normal-maker CSV checks identical quote counts, storage read/write counts,
iterator rows, and FIN surplus with zero or two user-only providers in all 12
fixtures. Scheduled FIN arbitrage already excludes user-only makers after the
role split. These controls do not assert identical Wasm gas: larger configuration
values can still cost extra bytes to read and deserialize. Explicit `Standard`
arb providers are a separate economic/execution choice.
