# Native envelope safety and performance: blocked at the scheduler gas limit

**Zero FIN fills.** The final contracts from build `6b9a9660` safely model the
imported queue shapes, but all nine supported scenarios exhaust the existing
2,000,000 gas scheduler limit. Across three repeats per scenario, this is
**27 gas failures and 12 clean rejections**, with no committed provider payout,
fee payment or owned native order from any failed attempt. The parent KV store
remains unchanged in every discarded replay.

The Go test reports PASS for the safety/control assertions. That does **not**
mean a supported arbitrage executed successfully. Set
`RUJIRA_ENVELOPE_REQUIRE_FILL=1` to make the missing fills fail the test.

The machine-readable [summary](summary.json), [full test log](run.log) and
compressed raw traces under [raw/](raw/) retain every run. JSON trace SHA-256
values and compressed-file SHA-256 values are in the summary. Compressed traces
use deterministic gzip; `gzip -dc raw/raw-unfunded.json.gz` reads a trace.

## Scope and provenance

This is a **synthetic live-shaped native replay**, not a replay of an atomic
live application snapshot. The [fixture](../../mainnet/thornode/app/simulation_envelope_test.go)
imports the pinned [raw queue/pool/Asgard observations](../../examples/native-28308739/PROVENANCE.json)
from height **28,308,739**, then creates a discarded native application with:

- Real FIN and arb WASM, the actual mainnet-release scheduler and both swap
  queue handlers, and real native trade-account, swap, refund and settlement
  code. Native consensus handlers remain unchanged.
- All 47 captured v2 queue messages and captured pool balances, LP units,
  decimal precision and Available/Staged status. The protected BTC pool is
  explicitly replaced with a controlled profitable pool; the intersecting
  stable rejection keeps its captured pool instead.
- The captured Asgard RUNE bank balance, fabricated funded contract/FIN book
  inventory and parity secured supply, synthetic native genesis/vault/fee state,
  and either missing or explicitly fabricated funded trade accounts. Other
  captured Asgard denominations and private THORName records are not imported.
- Explicit synthetic parameters: MinSwaps 50, MaxSwaps 100, RapidMax 3,
  PoolCycle 100000, swap fee floors zero, and TradeAccountsEnabled 1. The arb
  retains 1% and charges 1%; the FIN book/fees are synthetic. The native WASM
  halt is absent in this fixture. This does not establish deployability under
  the real network's WASM halt or existing contract debt.

The base raw queue protobuf SHA-256 is
`093dc2035c261b7c8303998119eb7934f630531b26f8fc6bda5eb9c89dc31387`.
The four forced/expiry/canonical/staged control families deliberately modify
specified imported state; the original capture is preserved separately.

Native profile: mainnet **v3.20.3**,
`b08d81f79275093b0fcb753e0d68ff1c16c51cb8`. Contract artifacts use Rust 1.81's
WASM profile; the Go command pins the release version/commit. Local simulator
instrumentation records inclusive WASM call gas and private native gRPC-query
gas without changing normal native handlers. Native EndBlock gas is outside
an individual scheduler entry's 2m limit; do not conflate the two.

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| arb | 1,106,390 | `95ddfbbb856e878d79bf282d918d5a727ff9121d78e7b9412596dcb71237ba29` |
| FIN | 1,356,395 | `2c8fd0c85299817431f50e15522fd79f0e83f4a2a9db9c3cda6d9ee90a98f870` |

## Outcomes

Every row has three repeats with identical gas, queue and economic balances.
The values below are per repeat. Native swap/trade events belong to the
independent queued orders and are **not FIN fills**.

| Scenario | Scheduler gas | Result | Native swap events | Trade withdrawals | Queue remaining |
| --- | ---: | --- | ---: | ---: | ---: |
| raw-unfunded | 2,001,436 | OOG, rolled back | 0 | 0 | 47 |
| raw-funded | 2,001,436 | OOG, rolled back | 2 | 1 | 46 |
| forced-trade-funded | 2,001,316 | OOG, rolled back | 8 | 4 | 46 |
| forced-trade-unfunded | 2,001,316 | OOG, rolled back | 0 | 0 | 47 |
| expired-limits | 2,001,436 | OOG, rolled back | 0 | 0 | 10 |
| streams-ready | 2,000,874 | OOG, rolled back | 10 | 0 | 44 |
| streams-canonical | 2,000,526 | OOG, rolled back | 20 | 1 | 46 |
| streams-ready-canonical | 2,000,056 | OOG, rolled back | 28 | 0 | 44 |
| staged-opaque-refunds | 2,001,415 | OOG, rolled back | 0 | 0 | 10 |
| intersecting-stable | 947,336 | Clean rejection | 0 | 0 | 47 |
| insufficient-escrow | 750,564 | Clean rejection | 0 | 0 | 47 |
| insufficient-native-capacity | 943,362 | Clean rejection | 0 | 0 | 47 |
| l1-limit-rejected | 364,436 | Clean rejection | 0 | 0 | 47 |

The funded trade control forces one original limit to cross by lowering its
trade target; the unfunded control then reaches an actual insufficient-balance
failure, rather than a disabled-trade-account branch. Expiry controls register
all 37 zero-output trade limits for expiration and verify removal/refund.
Canonical stream controls remove private THORName-dependent memo aliases and
require actual native `State.In` progress; they verify successful pool mutation
in addition to the original raw cohort's possible memo failures. At height
28,308,800 the previously inactive ETH/BCH streams become interval-ready.
The staged control also marks opaque pools Staged, retaining only the protected
BTC pool Available; trade-source zero-output refunds remain safe while the
Network aggregate excludes those staged pools. An L1-source limit is rejected.

## Where the final supported path stops

For raw-unfunded, the real WASM trace records:

| Entry | Inclusive SDK gas | Outcome |
| --- | ---: | --- |
| First six-probe quote | 681,435 | Returned candidates/context |
| Continuation refinement quote | 95,621 | Returned candidates |
| Native admission reply | 543,960 | Succeeded |
| ArbSwap including native deposit and reply | 943,722 | Succeeded locally |
| CompleteMarket | 93,502 before OOG | Whole scheduled call rolled back |
| Entire scheduled FIN call | 2,001,436 | Gas limit exhausted |

Inclusive child entries overlap parent entries and must **not** be summed.
The final guard starts, then exhausts its remaining allowance while reading
its fresh native queue. Removing or trusting a cached final projection would
change the safety model: the protected-pool poison regression requires this
last check. This report does not claim the native hedge would complete if that
check were removed.

The private native-query trace captures 51 queries in that failed scheduled
path. Earlier complete snapshots include Pool calls at 121,185 native-handler
gas and Network calls at 251,424; the initial raw queue costs 93,881 for 26,169
protobuf bytes. These data distinguish native query costs from WASM decoding.

## Reproduce

From `sim/mainnet/thornode`, using the exact WASM files identified above:

```sh
env GOPROXY=off GOTOOLCHAIN=go1.26.9 \
  RUJIRA_ARB_WASM=/path/to/rujira_thorchain_arb.wasm \
  RUJIRA_FIN_WASM=/path/to/rujira_fin.wasm \
  RUJIRA_SIM_RESULT=/private/tmp/envelope-replay \
  RUJIRA_SIM_REPEATS=3 \
  go test -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationEnvelopeLiveShapedNativeQueue$' -count=1 -v
```

Add `RUJIRA_ENVELOPE_REQUIRE_FILL=1` for the strict performance gate. The test
skips without both WASM paths. Opt-in `RUJIRA_ENVELOPE_QUERY_GAS=1` measures
native query handlers directly; adding `RUJIRA_ENVELOPE_QUERY_ONLY=1` returns
after those diagnostics and does not run the execution assertions.

This corpus establishes bounded refusal and the tested accounting/control
behavior. It establishes neither successful raw47 FIN execution nor a
whole-protocol formal proof, and it does not relax the production native model.
