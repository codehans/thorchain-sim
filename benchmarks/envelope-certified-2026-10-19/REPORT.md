# Final certified-cohort pair: 24 fills and 15 bounded refusals

The final FIN/actor pair passes the strict **13 scenarios × 3 repeats** corpus:
**24 actual FIN fills**, **15 expected refusals**, and no scheduler gas
exhaustion. The largest supported FIN job costs **1,553,855** gas, down from
1,688,090 for the earlier prepared pair. Every scenario preserves that pair's
bank balances, final native queue and actor status. All accepted owned hedges
settle, and all 39 discarded replays preserve the parent KV store.

The [earlier prepared report](../envelope-prepared-2026-10-19/REPORT.md) is
unchanged. This is a **synthetic imported-queue corpus**, distinct from the
[retained live-book application-state evidence](../../examples/live-book-28308739/README.md).
It imports raw queue/pool/Asgard observations into fabricated supporting state;
it is not an atomic full-live-state replay.

## Final artifacts and scope

Contracts source is commit `dacb42ce`, with actor certification in `ad0e6c5c`.
The immutable source snapshot is `/private/tmp/rujira-optimize-final-source`.
FIN uses the Rust 1.81 size build with Binaryen optimization; actor uses its
frozen Rust 1.81 size build. The exact bytes tested are:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| FIN | 927,282 | `0938a30425b358e889badc19f6c11a129b396e88931e248bece8bc69d383fc23` |
| arb | 1,229,867 | `566259d95dd6a9808d1f0f56f4ebdb23db302e1124028f301fe1a5493d5d81e2` |

The [existing fixture](../../mainnet/thornode/app/simulation_envelope_test.go)
uploads both artifacts through genuine native code storage, obtains FIN's
stored checksum for actor attestation, and invokes ordinary public FIN `Arb`
with `total_rujira_surplus`. There are no code overrides or manually injected
schedules. The public request does no native gRPC query, quote or swap. Four
provider fact jobs and FIN's independent job execute after two genuine,
consecutive mainnet EndBlocks, using the unchanged release v3.20.3 native
handlers at `b08d81f79275093b0fcb753e0d68ff1c16c51cb8`.

At final admission, the prepared path uses protected/modeled Pool facts
certified by the uninterrupted, source-attested same-height cohort. It retains
all code/config attestations, the exact fresh queue-minus-one-receipt binding,
fresh secured backing, parameters, bank/Asgard balances, native projection,
charges, depth limits, route claims and prior hedge checks. The source proof
requires query-only fact jobs, internal FIN matching, restricted fee transfers,
future-only recurrence and the canonical queue-only native deposit. The
[actual native fee-routing counterexample](../../examples/prepared-fee-routing-2026-10-19/README.md)
explains the unconditional rejection of THORCHAIN-module destinations for both
FIN and actor fees. Ordinary unprepared execution and standalone hedge
assertions continue to query pools freshly.

The same captured 47 advanced v2 messages and synthetic settings are retained.
The source [height-pinned capture](../../examples/native-28308739/PROVENANCE.json)
has queue protobuf SHA-256
`093dc2035c261b7c8303998119eb7934f630531b26f8fc6bda5eb9c89dc31387`.
Inventory, FIN orders, protected BTC pool, secured parity, trade accounts,
native genesis/vault/fee state and TTL indexes are explicitly fabricated.
MinSwaps is 50, MaxSwaps 100, RapidMax 3, PoolCycle 100000, native slip floors
zero, TradeAccountsEnabled 1, and provider/reserve charges 1% each. The native
WASM halt is absent. This report does not test migration of existing debt or
operation under the actual network halt.

## Per-repeat outcomes

All economic results and job gas repeat identically three times. Native events
cover both real EndBlocks, including the owned hedge for filled cases.

| Scenario | Largest fact job | Final FIN job | Earlier FIN job | FIN fills | Native swaps | Final queue |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| raw-unfunded | 678,179 | 1,551,831 | 1,686,062 | 1 | 1 | 47 |
| raw-funded | 673,518 | 1,537,656 | 1,672,057 | 1 | 3 | 46 |
| forced-trade-unfunded | 678,826 | 1,553,855 | 1,688,090 | 1 | 1 | 47 |
| expired-limits | 668,584 | 1,523,348 | 1,657,523 | 1 | 1 | 10 |
| streams-ready | 669,289 | 1,527,358 | 1,661,538 | 1 | 11 | 44 |
| streams-canonical | 671,582 | 1,525,575 | 1,659,762 | 1 | 39 | 46 |
| streams-ready-canonical | 667,586 | 1,514,402 | 1,648,564 | 1 | 47 | 42 |
| staged-opaque-refunds | 610,054 | 1,542,320 | 1,676,695 | 1 | 1 | 10 |
| forced-trade-funded | 248,198 | 146,761 | 236,074 | 0 | 14 | 45 |
| intersecting-stable | 679,674 | 584,617 | 867,229 | 0 | 0 | 47 |
| insufficient-escrow | 675,650 | 381,671 | 661,003 | 0 | 0 | 47 |
| insufficient-native-capacity | 678,179 | 583,742 | 866,196 | 0 | 0 | 47 |
| l1-limit-rejected | 252,449 | 146,761 | 236,074 | 0 | 0 | 47 |

The funded forced-trade control genuinely commits native withdrawals and
partial-output limit/child state in the first EndBlock. Its next first fact
job rejects `opaque limit has unsafe discovery settlement`; later jobs refuse
incomplete facts. The unsafe L1 limit uses the same explicit classification
failure. These are bounded unsupported-state refusals, not successful fills
or gas failures. The other controls reject an intersecting opaque route,
insufficient Asgard escrow, or insufficient first-iteration native capacity.
All refused actors keep their inventory and pay no fee. The canonical stream
and expired/staged-limit native side-controls continue to succeed independently.

## Representative trace and capacity

Raw-unfunded fact jobs cost **678,179 / 571,813 / 590,113 / 347,531**. The final
FIN job costs **1,551,831**. Its first quote costs 406,816, refinement 96,284,
FIN settlement callback 118,841, and actor final native reply 269,655 inclusive
SDK gas. Nested entries overlap and must not be summed.

The final-height trace contains ten Pool queries, all in the fact jobs, versus
eleven for the earlier prepared pair. It still records three SwapQueue, two
SecuredAsset and 43 Mimir queries, with zero Network queries. Current state is
established by the certified cohort and independently fresh resource guards;
no client-provided context authorizes admission.

The five scheduled jobs consume **3,739,467 gas in total**, with the unchanged
**2,000,000 limit applied separately to each**. The native maximum remains ten
messages per height, so two otherwise-empty five-job cohorts fit. Pool facts
remain bounded to twelve pools across four chunks of at most three reads.
The result establishes this supported corpus under those bounds, not arbitrary
queue coverage, throughput or global execution optimality.

## Evidence and reproduction

[summary.json](summary.json) records artifact hashes, all job/stage gas,
repeated economic fingerprints, exact balance/queue/status parity with the
previous prepared corpus, and compressed/uncompressed trace hashes.
[strict-run.log](strict-run.log) retains the passing strict command output;
[raw/](raw/) contains all final-height responses and [sequences/](sequences/)
contains both complete consecutive responses. For example, decompress
`sequences/raw-unfunded.json.gz` to inspect both heights and verify the ordinary
request's zero-native-query trace.

From `sim/mainnet/thornode`, with artifact files matching the hashes above:

```sh
env GOPROXY=off GOTOOLCHAIN=go1.26.9 \
  RUJIRA_PREPARED_FACTS=1 \
  RUJIRA_ARB_WASM=/path/to/rujira_thorchain_arb.wasm \
  RUJIRA_FIN_WASM=/path/to/rujira_fin.wasm \
  RUJIRA_SIM_RESULT=/private/tmp/envelope-certified \
  RUJIRA_SIM_REPEATS=3 RUJIRA_ENVELOPE_REQUIRE_FILL=1 \
  go test -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationEnvelopeLiveShapedNativeQueue$' -count=1 -v
```

The strict command exits zero for this final pair. Native consensus behavior,
gas limits and fill assertions are unchanged.
