# THORChain Swap gas benchmarks

Run [swap.py](swap.py) from a prepared simulator checkout to compare deployed and candidate FIN and Swap contracts. Use the same Ghost Vault Wasm on each side. All balances, pools, users and validator state are synthetic. The test only runs locally.

## What is measured

The runner produces 31 primary rows. The three borrowing rows also show the gas of repaying in the following block.

| Workload | Rows | Gas measurement |
| --- | ---: | --- |
| Mixed FIN trades | 6 | Direct public FIN execution in both directions with 0, 32 or 128 additional fixed orders. Each trade must reach fixed orders, an oracle order, two different CCL positions and the Swap maker. |
| Mixed trades with a native queue | 6 | Public FIN swap plus EndBlock with 0, 9 or 49 pre-existing swaps in each direction. The maker's hedge must settle. Other traders can remain queued. |
| Maker quote ladder | 8 | Cumulative cost of the first 1, 32 and 63 quotes in each direction, plus the separate cost and outcome of asking for the next quote. Compare a digest of every price and size, excluding the opaque cursor. |
| FIN book | 2 | Read both sides with limits of 20 and 255 on a funded maker-only book. The specific historical tier-bound rejection is recorded separately from successful measurements. Other errors stop the run. |
| Maker-only trades | 6 | Buy BTC with RUNE, sell BTC for RUNE, trade BTC into ETH via RUNE, consume 32 or 63 price levels, and process eight buys before one EndBlock. |
| Borrow and repay | 3 | Buy or sell with one vault, then repeat the buy with 30 registered vaults. Observe positive debt after the fill and zero debt after a public repayment in the following block. The lending vault must recover its full principal. |

## Fixed inputs

The mixed cases reuse the simulator's `TestMixedFINLiquidityGas`. They preserve earlier order sizes, CCL settings, 0.5 step ratio and 0.005 reserve fee for historical reproducibility. The direct FIN check and any native lifecycle check start from the same fixture and are measured separately. Never add their gas together. The mixed fixture may leave part of the trader's input unspent. The runner compares the actual amount spent and returned.

The [maker-only fixture](swap_gas_test.go) uses eight-decimal pools with 1,000 asset units and 2,000 RUNE per pool. Swap uses a 1.0 step ratio, 10 bps steps, a 0.007 reserve fee, a 0.00025 fee, and one native swap per trade. A buy spends 1 RUNE, a sale spends 0.5 BTC, and the longer buys spend 63 or 125 RUNE. The deeper tests count actual FIN trade events. The two-pool trade checks both native swap events.

For the vault cases the maker starts without the output asset. One vault holds 200 units. The other 29 in the larger case have separate synthetic denominations and no inventory. This measures the extra registered-vault checks with one active loan. It does not measure 30 simultaneous loans. Each case checks the trader's payment and receipt, maker events, native settlement, queue and balances. The control runs the same number of blocks without the user's calls. Setup and after-block debt queries are outside the gas measurement.

## Run locally

For a configured release, use the [shared configured command](README.md#configured-comparisons). Build or obtain all Wasm files separately. The JSON manifest contains `baseline` and `candidate`, each with a source label and a path and independently verified SHA-256 per contract. Paths can be absolute or relative to the manifest.

```json
{
  "baseline": {
    "source": "chain and deployed code IDs",
    "fin": {"path": "deployed-fin.wasm", "sha256": "<64 hex digits>"},
    "swap": {"path": "deployed-swap.wasm", "sha256": "<64 hex digits>"},
    "vault": {"path": "vault.wasm", "sha256": "<64 hex digits>"}
  },
  "candidate": {
    "source": "full candidate revision",
    "fin": {"path": "candidate-fin.wasm", "sha256": "<64 hex digits>"},
    "swap": {"path": "candidate-swap.wasm", "sha256": "<64 hex digits>"},
    "vault": {"path": "vault.wasm", "sha256": "<64 hex digits>"}
  }
}
```

For the historical fixed `mainnet/thornode` profile, run from the simulator root with Go, GNU Make and Python 3 available:

```bash
make prepare-mainnet
suite=benchmarks/rujira-contract-gas
python3 -B -m unittest discover -s "$suite" -p 'test_*.py'
python3 -B "$suite/swap.py" --version "$EXPECTED_THORNODE_VERSION" /path/to/inputs.json /path/to/new-results
```

Set `EXPECTED_THORNODE_VERSION` explicitly. Add `--diagnostic` for a rehearsal. Use a fresh output directory. The profile, native commit, build flags and supplied hashes are checked before compilation. A temporary Go overlay adds the test. If the earlier mixed test pins a synthetic validator to an old release, the overlay sets that assignment to the verified runtime. The runner records both hashes and whether it made that adjustment. The simulator checkout stays unchanged.

For a comparison with an older Swap maker whose quote ladder and events differ from the current maker-only fixture, pass `--suite mixed`. This runs only the twelve mixed FIN swaps, including the six FIN-only rows. It retains identical inputs on both builds and records the selected suite in metadata. The output uses neutral baseline and comparison headings with the manifest's source labels; the runner does not infer deployment status. Do not treat it as coverage of maker-only quote or borrow cases.

## Read the comparison

- `metadata.json` pins the inputs and runtime. Each build has two log directories and one `results.json`. Both runs must agree on every measured row.
- `comparison.md` lists SDK gas per workload. `comparison.json` includes the internal maker execution, standalone initial quote, matched control and repayment measurements where applicable. These are separate metrics. The internal execution is already included in the lifecycle.
- Exit 2 after both builds finish means at least one measured outcome differs. Review the changed fields before interpreting gas. For a build that ends its quotes after tier 63, the next response and the 255-level book can change. A failed book has no successful gas value. Other failures, missing cases and unequal repetitions stop the comparison.
- A quote or book query uses a local query gas meter. It does not consume gas in a live block unless invoked from a transaction. The synthetic lifecycle measures SDK execution gas without ante processing. It cannot establish mainnet throughput.

Keep the Wasm files and native sources outside the public Git tree. Only include verified release comparisons in the performance history.
