# Settlement callback: imported queue still exceeds the scheduler budget

**Zero FIN fills.** The new actor-enforced FIN settlement callback preserves the
native safety checks, but the supported imported-queue scenarios still exhaust
the production 2,000,000 gas scheduler limit. The strict fill test fails all
nine supported scenarios. A separate three-repeat safety run records **27 gas
failures and 12 clean rejections**, with prepaid provider/FIN fees, route claims,
and owned native orders rolled back on failure. The discarded parent KV store
remains unchanged in all 39 safety runs.

The earlier [pre-callback report](../envelope-2026-10-19/REPORT.md) remains
unchanged. Neither report establishes successful FIN arbitrage for this raw47
queue. Passing the safety/control run does not mean a supported fill succeeded.

## Evidence and scope

The [summary](summary.json) includes exact artifact hashes, all stage gas,
repeat counts, economic fingerprints, and SHA-256 hashes of each compressed and
uncompressed trace. The [strict log](strict-run.log) preserves the failing fill
gate with whitespace normalized; [its gzip copy](strict-run.log.gz) retains the
exact original bytes. The [safety log](safety-run.log) preserves the full 39-run accounting and
native-control checks. Traces are deterministic gzip under [raw/](raw/) and
[strict-raw/](strict-raw/); read one with `gzip -dc raw/raw-unfunded.json.gz`.

This uses the unchanged [synthetic live-shaped fixture](../../mainnet/thornode/app/simulation_envelope_test.go)
from the previous report. It imports the [height 28,308,739 queue/pool/Asgard observations](../../examples/native-28308739/PROVENANCE.json),
including all 47 raw v2 messages, into a fabricated native application. Contract
inventory, FIN order book, secured backing, trade accounts, native genesis,
vault/fee state and TTL controls are synthetic. The protected BTC pool is
explicitly replaced with a controlled profitable pool. This is **not an atomic
full-live-state replay**. The source capture and earlier artifacts are preserved.

Native consensus handlers remain mainnet v3.20.3,
`b08d81f79275093b0fcb753e0d68ff1c16c51cb8`. Scheduler execution is H28,308,740,
or H28,308,800 for stream-ready controls. Synthetic parameters remain MinSwaps
50, MaxSwaps 100, RapidMax 3, PoolCycle 100000, zero native slip floors,
TradeAccountsEnabled 1, and 1% provider/reserve charges. The native WASM halt is
absent in the fixture; this does not establish deployability under the actual
network halt or migration from existing debt.

The paired Rust 1.81 WASMs were built from the isolated source snapshot
`/private/tmp/rujira-final-settlement-index`:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| arb | 1,114,716 | `74b07f60633a6678f5723a582ad8e9f572f4d1094c918bf9f5fa7da699cd2516` |
| FIN | 1,433,782 | `36e4b124b9a09dff8b557d67657aca07bc0c340316997b8cd8f60cdefd5f5bad` |

## Outcomes

The strict run exits 1: nine supported subcases fail, while all four negative
controls pass. Each supported subcase stops after its first failed repeat;
the negative controls finish all three. The strict traces therefore contain
21 runs. The subsequent safety run exits 0 and records all 13 cases × 3 repeats.
Its values below are per repeat; every scenario has identical economic results
and gas in its three repetitions.

| Scenario | Scheduler gas | FIN fills | Result | Native swap events | Trade withdrawals | Queue remaining |
| --- | ---: | ---: | --- | ---: | ---: | ---: |
| raw-unfunded | 2,000,962 | 0 | OOG, rolled back | 0 | 0 | 47 |
| raw-funded | 2,000,962 | 0 | OOG, rolled back | 2 | 1 | 46 |
| forced-trade-funded | 2,000,871 | 0 | OOG, rolled back | 8 | 4 | 46 |
| forced-trade-unfunded | 2,000,871 | 0 | OOG, rolled back | 0 | 0 | 47 |
| expired-limits | 2,000,962 | 0 | OOG, rolled back | 0 | 0 | 10 |
| streams-ready | 2,000,644 | 0 | OOG, rolled back | 10 | 0 | 44 |
| streams-canonical | 2,000,138 | 0 | OOG, rolled back | 20 | 1 | 46 |
| streams-ready-canonical | 2,000,732 | 0 | OOG, rolled back | 28 | 0 | 44 |
| staged-opaque-refunds | 2,000,942 | 0 | OOG, rolled back | 0 | 0 | 10 |
| intersecting-stable | 948,423 | 0 | Clean rejection | 0 | 0 | 47 |
| insufficient-escrow | 751,650 | 0 | Clean rejection | 0 | 0 | 47 |
| insufficient-native-capacity | 944,448 | 0 | Clean rejection | 0 | 0 | 47 |
| l1-limit-rejected | 365,522 | 0 | Clean rejection | 0 | 0 | 47 |

Successful native side-controls are independent queued orders, **not FIN fills**.
They retain the prior corpus's funded/unfunded trade-account distinction,
expiration/removal of 37 zero-output limits, canonical stream progress, and
safe staged-pool refunds. Provider/FIN/fee balances, native queue after execution,
and actor status match the earlier pre-callback outcomes in all 13 scenarios.

## Where the callback stops

For raw-unfunded, the real WASM trace records:

| Entry | Inclusive SDK gas | Outcome |
| --- | ---: | --- |
| First six-probe quote | 681,435 | Returns candidates/context |
| Continuation refinement quote | 95,621 | Returns candidates |
| FIN `SettleArb` callback | 117,704 | Succeeds locally |
| Actor final native admission reply | 526,695 before OOG | Fails inside fresh Network query |
| Actor settlement reply, including nested deposit/reply | 777,863 before OOG | Bubbles failure |
| `ArbSwap`, including callback/deposit/replies | 1,062,092 before OOG | Whole subtree rolls back |
| Entire scheduled FIN call | 2,000,962 | Gas limit exhausted |

Inclusive child entries overlap parent entries and must **not** be added.
No `CompleteMarket` call follows the successful-lot path. The actor enforces the
ordering: funded FIN settlement and its deferred messages finish first; only
then does its reply submit the native deposit and perform the final fresh
receipt, economics, causal-route and prior-hedge checks. A failed final check
rolls back the earlier callback and fee transfers too.

The private trace contains 50 native queries in this failing scheduled path.
The last is `/types.Query/Network`, consuming 246,424 native-handler gas before
an out-of-gas panic (`Has`), with no returned bytes. The same synthetic handler
normally needs 251,424 gas, after which decoding, projection and maturity work
would still remain. Earlier successful fresh reads include the protected BTC
Pool at 121,185 gas and SecuredAsset at 4,186. This demonstrates a remaining
budget deficit; the saturated failed-run totals cannot quantify an uncapped
end-to-end saving.

The actual retained live-book state's separate [native query cost evidence](../../examples/live-book-28308739/NATIVE_QUERY_COSTS.json)
measures Network at **4,505,694 gas** before contract logic. That different,
full-state result cannot be inferred from this small synthetic application;
it is a separate obstacle to deployment under the current scheduler budget.

## Reproduce

From `sim/mainnet/thornode`, using the artifact files with the hashes above:

```sh
env GOPROXY=off GOTOOLCHAIN=go1.26.9 \
  RUJIRA_ARB_WASM=/path/to/rujira_thorchain_arb.wasm \
  RUJIRA_FIN_WASM=/path/to/rujira_fin.wasm \
  RUJIRA_SIM_RESULT=/private/tmp/envelope-settlement \
  RUJIRA_SIM_REPEATS=3 RUJIRA_ENVELOPE_REQUIRE_FILL=1 \
  go test -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationEnvelopeLiveShapedNativeQueue$' -count=1 -v
```

The strict command is expected to fail for the artifacts reported here. Remove
`RUJIRA_ENVELOPE_REQUIRE_FILL=1` to collect all three repetitions and assert
bounded refusal, rollback and native side-control behavior. No source edits,
model relaxations or native consensus changes were used for this measurement.
