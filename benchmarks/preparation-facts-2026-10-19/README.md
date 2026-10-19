# Prepared mutable facts: native counterexample

An authenticated preparation transaction cannot safely reuse a cached
`Network.available_pools_rune` value using only fresh Asgard RUNE bank balance,
swap-queue, Mimir and RUNE-supply checks. Completing a previously funded two-sided
LP deposit changes that aggregate while all four proposed guards remain unchanged.
This is a specific freshness counterexample, not a claim that all preparation or
precomputation is unsafe. Executable quotes remain an EndBlock responsibility.

The regression uses the real native `AddLiquidityHandler.Run` and keeper in an
initialized synthetic application. It creates an Available ETH pool backed by
100 RUNE and funds a further 10 RUNE into Asgard. The first native add stages that
RUNE pending its paired asset leg. The test records the proposed cheap guards,
then completes the asset leg through the same native handler:

| Fact | Preparation | After asset leg |
|---|---:|---:|
| ETH pool status | Available | Available |
| ETH pool RUNE | 100 | 110 |
| Pending inbound RUNE | 10 | 0 |
| Asgard bank RUNE | 110 | 110 |
| Available-pool RUNE aggregate | 100 | 110 |
| Both raw swap-queue stores | Unchanged | Unchanged |
| Mimir value store | Unchanged | Unchanged |
| RUNE supply | Unchanged | Unchanged |

The exact aggregate assertion uses the same predicate as native
`getAvailablePoolsRune`: Available, non-Native pools, summing `BalanceRune`.
It does not incur the unrelated work in the full Network query. Both profile
runs passed: [mainnet.log](mainnet.log), [development.log](development.log).
The test uses synthetic LPs and direct native handler dispatch after the funded
inbound transfer; it is not a replay of historical observations or a transaction
signature/voting test.

## Reproduce

From `mainnet/thornode`:

```sh
GOPROXY=off GOTOOLCHAIN=go1.26.9 go test \
  -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationPreparedPoolSumCanChangeWithoutCheapGuardChanges$' -count=1 -v
```

From the development `thornode` directory, use the same command with only
`-ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3'`.

Sources:

- [Mainnet regression](../../mainnet/thornode/app/simulation_preparation_facts_test.go)
  and [development regression](../../thornode/app/simulation_preparation_facts_test.go).
- [`queryNetwork`](../../mainnet/thornode/x/thorchain/querier.go) calls
  `getAvailablePoolsRune` and also reads vaults, validators, anchors, fees and
  prices. Its request has no field-selection switch.
- [`getAvailablePoolsRune`](../../mainnet/thornode/x/thorchain/helpers.go) sums
  pool depths. It does not read Asgard's bank balance.
- [`AddLiquidity`](../../mainnet/thornode/x/thorchain/handler_add_liquidity.go)
  combines `PendingRune` with the incoming leg, removes it from
  `PendingInboundRune`, then increases `BalanceRune`.
- [`AsgardInvariant`](../../mainnet/thornode/x/thorchain/keeper/v1/invariants.go)
  deliberately includes both pool `BalanceRune` and `PendingInboundRune`, plus
  native queued liabilities. The bank balance therefore cannot distinguish
  their redistribution.

The production actor already reads fresh Asgard RUNE cheaply using the standard
bank query at the deterministic `asgard` module address. `QueryBalanceModule`
would provide the same bank information and is absent from the contract gRPC
allowlist. A cached Available-pool sum is a different, mutable fact. Mainnet's
H+1 scheduler timing also permits native queue execution and other block changes
between preparation and use; this test demonstrates failure even within one
height, without those extra changes.

A safe design must freshly validate mutable facts, enforce a narrower envelope
that cannot change them, or establish a different conservative bound with its
own explicit proof and checked assumptions. Authentication alone establishes
who prepared a value, not that it remains current.
