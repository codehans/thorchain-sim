# Optional Rujira contract gas fixtures

These native Go fixtures measure contract execution SDK gas in a pinned THORNode simulator profile. They use synthetic funded state and explicit Wasm files. Nothing is broadcast to a chain. The fixtures and runner live here; dated deployed baselines, artifact hashes and review conclusions live in [security-reports/performance](https://gitlab.com/team-rujira/security-reports/-/tree/main/performance). Running this suite is optional and is not a CI or merge gate.

## Configured comparisons

The [configured build](../../scripts/configured.py) composes the selected private THORNode source and shim in a temporary checkout. The [runner](run_configured.py) compares Arb and Swap before that checkout is removed. Include `--fin` for [FIN scaling](fin.md), `--fin-operations` for [FIN order and range operations](fin.md#order-and-range-operations), or `--fin-sustained` for [continuing market activity](fin.md#sustained-market-activity) with the same Swap manifest. Include `--brune-manifest` to measure bRUNE.

Use absolute Wasm manifest and result paths outside the Git tree. Both builds in each manifest run on the same configured THORNode version and source. The result metadata records its exact source, shim and Wasmd pins.

```bash
export CARGO_TARGET_DIR=/absolute/large-disk/cargo-target
python3 scripts/configured.py build --source /absolute/thornode-private-checkout --test \
  --post-build python3 benchmarks/rujira-contract-gas/run_configured.py \
  --arb-manifest /absolute/arb-inputs.json \
  --swap-manifest /absolute/swap-inputs.json \
  --fin \
  --fin-operations \
  --brune-manifest /absolute/brune-inputs.json \
  --out /absolute/new-results-directory
```

The configured source clone must contain the release and shim refs selected by `SIM_CONFIG.json`. The output directory must not exist yet. If a build changes an economic outcome, the comparison is written and the command exits with code 2 for review. The separate historical runners below remain for fixed 3.21 profiles.

On WSL mounted drives, keep Go's linker scratch directory on a Linux filesystem, for example `GOTMPDIR=/tmp`; the linker cannot set timestamps on some mounted-drive files. The Go toolchain also needs read access to THORNode's pinned private modules. Keep private source, credentials and Wasm outside this repository.

| Suite | Coverage | Metric |
| --- | --- | --- |
| [FIN performance](fin.md) | Overlapping CCL positions, internal arbitrage after an oracle move, fully populated books, small swaps and unused Swap quotes | SDK gas, local median and p95 time, fills, fees, LP balances, book depth and maker query count |
| [FIN order and range operations](fin.md#order-and-range-operations) | Limit orders, oracle tracking orders, CCL lifecycle, and batches of up to 50 order targets | SDK gas, local median and p95 time, prices, balances and claim outcomes |
| [Sustained FIN activity](fin.md#sustained-market-activity) | Normal and busy markets across 12 successive heights, with distinct traders, funded orders, CCL ranges and Swap maker quotes | Total execution gas, per-block transaction sum, peak transaction, final balances and range digest |
| [THORChain Arb](arb.md) | Public FIN Arb calls, both trade directions, queued swaps, shared and independent pools, and batches of up to 20 markets | Per-job gas, all scheduled work, peak block, total window and extra gas over the same blocks without Arb |
| [THORChain Swap comparison](swap.md) | Replays the mixed cases below, adds reverse queue loads, deep quotes and book reads, maker-only trades, a two-pool route, a burst of buys and Ghost Vault borrowing | FIN execution, native settlement, maker quote and execution, and next-block repayment gas |
| [bRUNE comparison](brune.md) | Deployed and candidate bRUNE Wasm with the same FIN Wasm: maker fills and non-selected quotes, 1/69 nodes, 32 trades in one or successive blocks, real native LEAVE refund and post-return sale, and revenue recognition then payment after a quiet period | Whole FIN trade gas, native LEAVE gas, peak trade, total burst, pending rewards and staking payment |
| [Mixed FIN and Swap](../../mainnet/thornode/app/simulation_mixed_liquidity_test.go) | Forward and reverse FIN swaps across fixed limits, oracle orders, two differently configured CCL ranges and the THORChain Swap maker; 0/32/128 extra levels; Swap settlement with 0/9/49 queued native swaps | FIN contract execution SDK gas. Separately, Swap execution plus native EndBlock gas. |
| [Ghost Credit and Vault](../../mainnet/thornode/app/simulation_ghost_gas_test.go) | Vault deposit, withdrawal, borrowing and repayment at low/high utilization; Credit create, borrow, repay, send, liquidation and repeated health checks; eight configured vaults; 0/1/32/64 FIN collateral positions and 4/8 registered FIN markets | Contract execution SDK gas, including all internal Vault, Account and FIN reads. Stress rows sum 32 separate executions. |
| [bRUNE](../../mainnet/thornode/app/simulation_brune_gas_test.go) | FIN public buys and sells through the bRUNE maker, one or 69 registered nodes, one or many bid tiers, 32 repeated buys, a better competing order, cold and warm node refresh, a rejected active-node leave, and sales during and after a modeled bond return | Whole transaction SDK gas, including FIN and bRUNE contract work, native bond or unbond attempts and internal node reads. The churn cases model a leaving-node state change and returned bond; they do not execute a full network churn cycle. |

Setup, Wasm upload, instantiation and post-execution state queries are outside the measured interval. The direct FIN and Ghost numbers exclude ante handling and native EndBlock. The mixed fixture also reports maker quote gas. Compare only the same metric and scenario between builds. The logs include final balances, debt and collateral values, and FIN range state; a cheaper execution with a different economic outcome needs review. The bRUNE fixture uses deterministic validator identities. Rerun each fixture to check gas repeatability; elapsed time depends on the machine.

## Run

Build or obtain each Wasm separately and supply absolute paths. The scripts record the simulator commit, Go version, Wasm SHA-256 hashes and whether the legacy upload setting was used. They save full Go test logs in a chosen output directory. With no Wasm paths, ordinary `go test ./app` skips these optional benchmarks.

```bash
go_bin=/absolute/path/to/go
artifacts=/absolute/path/to/wasm
scripts/run-rujira-fin-gas.sh \
  "$artifacts/fin.wasm" "$artifacts/thorchain-swap.wasm" \
  /absolute/results/fin "$go_bin"
scripts/run-rujira-ghost-gas.sh \
  "$artifacts/account.wasm" "$artifacts/vault.wasm" \
  "$artifacts/credit.wasm" /absolute/results/ghost "$go_bin" \
  "$artifacts/fin.wasm"
scripts/run-rujira-brune-gas.sh \
  "$artifacts/brune.wasm" "$artifacts/fin.wasm" \
  /absolute/results/brune "$go_bin"
```

The last FIN argument in the Ghost command is optional. Without it, the FIN collateral cases are skipped. To run a subset, set `RUJ_PERF_CASES=normal,stress32` for FIN, `RUJ_GHOST_CASES=credit-fin-check-64,credit-fin-borrow-64` for Ghost, or `RUJ_BRUNE_CASES=buy-69-nodes,sell-many-tiers` for bRUNE. The script prints gas rows; `metadata.txt` and per-case or `all.log` preserve the evidence. Use a new or empty output directory for each run; the scripts reject a nonempty directory so old logs cannot be attributed to new artifacts. Run once with deployed Wasm and again with candidate Wasm, using the same simulator revision.

Compare gas and the recorded outcomes with `python3 scripts/compare-rujira-gas.py fin /results/deployed/fin /results/candidate/fin` or substitute `ghost` or `brune` and the corresponding directories. The comparator exits with code 2 for changed outcomes, missing cases, missing gas or outcome rows, or different simulator, Go, upload setting or case selection. Gas changes are reported for review; they do not themselves fail the command. For Ghost's new FIN collateral cases only, pass `--allow-candidate-only-fin-collateral` to mark `credit-fin-*` rows without a deployed counterpart as candidate only. Unknown case names fail instead of silently running no tests. Check comparator behavior with `python3 -m unittest scripts/test_compare_rujira_gas.py`.

## Historical Wasm upload

The simulator normally keeps the native VM's **100-locals-per-function** fresh-upload limit. Some already deployed historical binaries cannot be freshly uploaded under that limit. For a **local performance comparison only**, set `RUJ_PERF_LEGACY_LOCALS=1` on both runs to allow 200 locals per function. Only these optional test fixtures pass that setting to their app instance; the normal node path retains the native limit. This changes static upload validation in the benchmark, not execution gas metering or the Wasm bytes. The runners record the setting. Do not treat a gas run under this setting as proof that a new artifact can be stored on chain. Validate the selected release Wasm again with the setting unset.

For configured FIN and Swap comparisons with historical Wasm, the same setting adds a [validation-only Go overlay](legacy_upload.py) to the disposable test binary. It accepts a prior deployed Swap code 207 whose 134-local function fails fresh upload at the default limit. The override applies to both compared builds, leaves the native simulator executable and original THORNode source unchanged, and records the original and effective app source hashes. The overlay refuses an unrecognized keeper initialization.

The FIN collateral Ghost fixture measures a proposed later feature; the deployed Credit binary has no matching case. Compare its 0/1/32/64 positions and 4/8 markets against the **same candidate** with fewer positions or markets. This suite does not measure live account distribution, external API query load, EndBlock capacity for Ghost, or a full mainnet state snapshot. Keep the dated release judgment in security-reports.

The bRUNE fixture uses exact supplied Wasm but synthetic nodes, balances and FIN state. Its 69-node case matches the observed number of registered live nodes at the baseline date, not their bond amounts or status distribution. Synthetic validator keys and addresses are fixed for repeatable gas. Validators are funded before measurement so the native first-bond account creation payment does not distort the run. `buy` cases assert bRUNE minting and native bonding. `sell` cases use a bonded Standby node, assert a real FIN fill and record the unbond attempt; deployed code leaves that bond unchanged because the native zero-coin unbond is rejected (RUJ-0012). `sell-active-node-only` measures a rejected native leave and transaction rollback. The 32-buy stress row sums gas from separate transactions and also logs the largest single transaction. The new non-selected workloads use a better fixed order and compare bRUNE enabled and disabled. Cold and warm refresh cases isolate the cost of bRUNE's internal node reads. `churn-state-refresh` sets one node's leaving flag; `sell-while-churning` measures a sale before bond return; `sell-after-bond-return` models a native bond return and measures the next sale. `sell-after-native-leave-refund` invokes THORNode's LEAVE and UNBOND handlers and checks the actual bond refund before the sale; it does not simulate a full validator churn cycle. The revenue case checks recognition, one quiet smear period, and payment to the configured staking recipient. Do not compare these synthetic cases with on-chain transaction gas without accounting for the different state.
