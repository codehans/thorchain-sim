# THORChain Arb gas benchmarks

Run [arb.py](arb.py) locally to compare two sets of FIN and THORChain Arb Wasm files on one simulator build. The [Go fixture](arb_gas_test.go) uses the public FIN `arb` request, the native scheduler, and the native swap queue. All changes stay in disposable simulator state. No mainnet sync, signing key or broadcast is required.

## Workload

| Case | What runs | Expected outcome |
| --- | --- | --- |
| `flat` | One FIN ask at the pool price | No trade |
| `unfunded` | Discounted FIN ask with an empty Arb account | No trade |
| `small`, `reverse` | A discounted BTC ask or an above-market BTC bid | One lot settled in each direction |
| `ladder` | Eight consecutive FIN ask levels | One combined lot |
| `queue-1`, `queue-9`, `queue-49` | One market plus 1, 9 or 49 pending native swaps | One Arb lot and BTC delivered to the competing trader |
| `shared` | Two separate FIN books trading against the same BTC pool | One lot across the two markets |
| `independent` | Two FIN books with different pools | Two lots |
| `busy` | Two independent markets alongside 48 pending native swaps | Both lots settle and the trader receives BTC |
| `batch-5`, `batch-10`, `batch-20` | Five, ten or twenty independent markets, at most two per block | One settled lot per market over three, five or ten consecutive blocks |

The fixture creates synthetic eight-decimal pools with 1,000 asset units and 2,000 RUNE each. The single-level ask is one asset at 1.50 RUNE. The reverse order offers one RUNE at a bid of 2.50 RUNE per BTC. The queue contains 0.05 RUNE swaps into secured BTC. The simulated validators use the checked-out node version.

Each market schedules four preparation jobs and one FIN job. With ten scheduler slots per height, two markets fill a block's scheduler capacity. The multi-block cases keep state across blocks. The fixture verifies the parent state digest after each sequence.

## Run locally

Use a clean simulator checkout with Go, GNU Make, Python 3 and access to the private simulator profile. For a configured release, use the [shared configured command](README.md#configured-arb-and-swap-comparison). Supply a local manifest with paths relative to that file or absolute paths. Obtain each SHA-256 independently from the chain code record or the candidate build manifest.

```json
{
  "baseline": {
    "source": "chain and deployed code IDs",
    "fin": {"path": "deployed-fin.wasm", "sha256": "<64 hex digits>"},
    "arb": {"path": "deployed-arb.wasm", "sha256": "<64 hex digits>"}
  },
  "candidate": {
    "source": "full candidate revision",
    "fin": {"path": "candidate-fin.wasm", "sha256": "<64 hex digits>"},
    "arb": {"path": "candidate-arb.wasm", "sha256": "<64 hex digits>"}
  }
}
```

For the historical fixed `mainnet/thornode` profile only:

```bash
make prepare-mainnet
suite=benchmarks/rujira-contract-gas
python3 "$suite/test_arb.py"
python3 "$suite/arb.py" --version "$EXPECTED_THORNODE_VERSION" /path/to/inputs.json /path/to/new-results
```

Set `EXPECTED_THORNODE_VERSION` explicitly to the requested release, for example `3.22.2`. The command stops if the simulator pin or prepared node differs. Add `--diagnostic` to label an earlier-version rehearsal. Use a new results directory for every run. Keep inputs, Wasm, private sources and results outside the public Git tree.

The runner checks the simulator profile and all four hashes. A Go overlay loads the fixture into the prepared node's app test package without editing the private checkout. The runner compiles once, uses normal Wasm upload limits and executes each build twice in separate processes. A mismatch within a build stops the comparison.

## Read the results

- `metadata.json` records the time, simulator and node revisions, runtime versions, build flags, source labels, and Wasm and fixture hashes.
- Each build's two logs and `results.json` contain the per-block inputs, gas and outcomes. Arb balance changes are per block in the indicated token's smallest units. Fee balances are cumulative within each scenario.
- `comparison.md` shows totals and the peak scheduled job. `comparison.json` also shows the total scheduled gas, peak block, and incremental gas over the same sequence without Arb. A changed control or economic outcome produces exit code 2 and a list of changed fields. Inspect both sets of rows before interpreting gas changes.

Total SDK gas includes the public calls, internal reads, scheduled jobs and native EndBlock processing, including unrelated queued swaps. The matched control has the same starting state and background work with no public Arb call. Subtracting the control estimates the added work. Setup, Wasm upload and transaction ante handling are outside the measurement. Compare the highest individual job with its scheduler limit, and use the peak block to assess concentrated work. Synthetic gas does not establish live throughput or block latency.
