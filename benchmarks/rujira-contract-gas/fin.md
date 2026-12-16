# FIN performance

Run 16 cases against deployed and candidate FIN and THORChain Swap Wasm. Each build uses the same synthetic market and THORNode runtime. The [Swap suite](swap.md) covers trades that actually consume Swap liquidity.

| Workload | What changes | What the fixture checks |
| --- | --- | --- |
| Overlapping CCL positions | 2, 10, 50, 100 or 200 LPs share the same 200 BTC and 400 RUNE. The trader spends 1 RUNE. | Every position gives up BTC, receives RUNE and earns a fee. The runner compares a digest of those balances across builds. |
| Internal arbitrage | The oracle moves from 2 to 2.06, crossing a fixed ask at 2.02. Both runs place the same resting bid at 1.90. | Only the crossed book produces an arbitrage event, trades and proceeds. The incoming order stays unfilled. |
| Book depth | Request 20, 100 or 255 levels per side from the same 255-level fixed book. | Both sides must return exactly the requested number of distinct, funded levels. The runner compares response sizes and hashes. |
| Small swap | Spend 100 RUNE at the same best ask with 1, 32, 128 or 255 fixed levels per side. | Exactly one fixed trade fills. Payment, receipt and fees match the one-level case. |
| Unused Swap maker | Repeat that trade with the maker disabled and enabled. | The funded maker has a quote. Only the enabled run queries it. The fixed order wins and the trader receives the same amount. |

## Run locally

Add `--fin` to the [configured comparison](README.md#configured-comparisons) or use the standalone command below. Supply the [Swap manifest](swap.md#run-locally) with the two source labels and independently verified FIN and Swap hashes. This suite ignores any Vault entry.

```bash
export CARGO_TARGET_DIR=/absolute/large-disk/cargo-target
python3 scripts/configured.py build --source /absolute/thornode-private-checkout \
  --post-build python3 benchmarks/rujira-contract-gas/fin.py \
  --version 3.22.0 /absolute/swap-inputs.json /absolute/new-results-directory
```

Set `--version` to the version selected in `SIM_CONFIG.json`. Use a new results directory outside this repository. Open `comparison.md` for the table or `comparison.json` for individual outcomes. The run writes build pins to `metadata.json` and raw timings to each build's logs. Review any changed outcome before comparing gas. The runner exits with code 2 for those rows.

## Reading the numbers

- The market uses artificial prices of 1 for RUNE and 2 for BTC before the oracle move. The 100 RUNE trade represents $100 at the fixture price. All balances are synthetic.
- Each observation starts from a fresh copy of the same state. SDK gas includes internal reads during FIN execution or the direct book query. Funding, order setup, post-trade checks, transaction signing and EndBlock work are excluded. The 100 million gas ceiling is a local measurement limit.
- Each independent run discards one warm-up per case and takes ten samples. Gas and outcomes must repeat across both runs. The median and nearest-rank p95 use all 20 timed samples per build. Local timings depend on machine load and exclude API, network and client processing.

## Order and range operations

| Workload | Cases | Checks |
| --- | --- | --- |
| Limit order lifecycle | Place, increase size, partially fill, claim, cancel | Resting size, taker receipt, claim payout and return of unsold BTC |
| Oracle tracking orders | Book query and swap after the oracle moves from 2 to 1.94 RUNE per BTC, with 1, 10, 50 and 100 distinct oracle offsets | Every quote follows the new oracle and the swap fills every order. The total starting offer is 1 BTC in each case. |
| CCL lifecycle | Create, deposit, claim after a trade, withdraw 25%, close | Reserves, earned fees, withdrawal and deletion of the closed range |
| Batch order management | Place and increase 1, 10, 25 and 50 distinct orders in one message | Every target exists with the requested size and the maker's balance reflects the deposits |

Use the same manifest and command above with `--suite operations`, or pass `--fin-operations` to the [configured comparison](README.md#configured-comparisons). This produces 26 rows. The market has no connected external makers in these cases. Each measured step includes the keeper execution or smart query and its internal reads. Funding, oracle changes and trades that accrue LP fees are fixture setup and sit outside the meter. Each row has a 100 million gas fixture limit. The recorded gas repeats across both runs, so it is also the maximum observed for that operation.

When comparing previously deployed FIN and Swap Wasm that exceeds today's fresh-upload limit, set `RUJ_PERF_LEGACY_LOCALS=1` for the configured runner. This changes only static upload validation in the optional test binary and records the allowance in metadata. The same 200-local limit applies to both builds.

Both CCL fixtures send neutral `skew: 0`. FIN code 196 requires that field; newer FIN versions ignore it. This keeps the submitted range message identical across historical and current Wasm.
The CCL scaling check records actual input spent; FIN 196 may leave one atom unspent on a range boundary. The historical comparison permits that one-atom remainder and marks any resulting economic outcome difference.

## Sustained market activity

Use the same manifest and command with `--suite sustained`. Two synthetic profiles each carry FIN state across 12 successive heights. The normal profile starts with 20 funded bid and ask levels and two CCL ranges. The busy profile starts with 50 funded levels per side and 20 CCL ranges. Both connect the Swap maker and verify that it offers a quote at setup; the suite does not attribute maker fills separately. Each height has a buy, a sell, a freshly funded ask, and periodic LP deposits or fee claims. The busy profile has a second buy and sell per height. Buyers, sellers, order owners and range owners are distinct accounts.

The runner records cumulative execution gas, gas per block, peak block gas, peak transaction gas, elapsed local time and final bank balances. It compares all outcomes across Wasm builds. Setup, final queries, native EndBlock settlement, ante handling and live contention are outside the meter. The per-block value is the sum of the fixture's sequential FIN transactions, not a measured chain-wide block total. A changed payout or range digest must be reviewed before a gas percentage is treated as an optimization measure.
