# Optional Rujira contract gas fixtures

These native Go fixtures measure contract execution SDK gas in the **mainnet THORChain v3.21.0** profile. They use synthetic funded state and explicit Wasm files. Nothing is broadcast to a chain. The fixtures and runner live here; dated deployed baselines, artifact hashes and review conclusions live in [security-reports/performance](https://gitlab.com/team-rujira/security-reports/-/tree/main/performance). Running this suite is optional and is not a CI or merge gate.

| Suite | Coverage | Metric |
| --- | --- | --- |
| [Mixed FIN and Swap](../../mainnet/thornode/app/simulation_mixed_liquidity_test.go) | Forward and reverse FIN swaps across fixed limits, oracle orders, two differently configured CCL ranges and the THORChain Swap maker; 0/32/128 extra levels; Swap settlement with 0/9/49 queued native swaps | FIN contract execution SDK gas. Separately, Swap execution plus native EndBlock gas. |
| [Ghost Credit and Vault](../../mainnet/thornode/app/simulation_ghost_gas_test.go) | Vault deposit, withdrawal, borrowing and repayment at low/high utilization; Credit create, borrow, repay, send, liquidation and repeated health checks; eight configured vaults; 0/1/32/64 FIN collateral positions and 4/8 registered FIN markets | Contract execution SDK gas, including all internal Vault, Account and FIN reads. Stress rows sum 32 separate executions. |

Setup, Wasm upload, instantiation and post-execution state queries are outside the measured interval. The direct FIN and Ghost numbers exclude ante handling and native EndBlock. The mixed fixture also reports maker quote gas. Compare only the same metric and scenario between builds. The logs include final balances, debt and collateral values, and FIN range state; a cheaper execution with a different economic outcome needs review. Native SDK gas is deterministic for this fixture; elapsed time depends on the machine.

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
```

The last FIN argument in the Ghost command is optional. Without it, the FIN collateral cases are skipped. To run a subset, set `RUJ_PERF_CASES=normal,stress32` for FIN or `RUJ_GHOST_CASES=credit-fin-check-64,credit-fin-borrow-64` for Ghost. The script prints gas rows; `metadata.txt` and per-case or `all.log` preserve the evidence. Use a new or empty output directory for each run; the scripts reject a nonempty directory so old logs cannot be attributed to new artifacts. Run once with deployed Wasm and again with candidate Wasm, using the same simulator revision.

Compare gas and the recorded outcomes with `python3 scripts/compare-rujira-gas.py fin /results/deployed/fin /results/candidate/fin` or substitute `ghost` and the Ghost directories. It marks changed balances, claims or range state as `REVIEW` and exits with code 2. A difference may be an intended rounding change; inspect the saved JSON lines before deciding. Candidate-only cases appear as unmatched. Unknown case names fail instead of silently running no tests.

## Historical Wasm upload

The simulator normally keeps the native VM's **100-locals-per-function** fresh-upload limit. Some already deployed historical binaries cannot be freshly uploaded under that limit. For a **local performance comparison only**, set `RUJ_PERF_LEGACY_LOCALS=1` on both runs to allow 200 locals per function. Only these optional test fixtures pass that setting to their app instance; the normal node path retains the native limit. This changes static upload validation in the benchmark, not execution gas metering or the Wasm bytes. The runners record the setting. Do not treat a gas run under this setting as proof that a new artifact can be stored on chain. Validate the selected release Wasm again with the setting unset.

The FIN collateral Ghost fixture measures a proposed later feature; the deployed Credit binary has no matching case. Compare its 0/1/32/64 positions and 4/8 markets against the **same candidate** with fewer positions or markets. This suite does not measure live account distribution, external API query load, EndBlock capacity for Ghost, or a full mainnet state snapshot. Keep the dated release judgment in security-reports.
