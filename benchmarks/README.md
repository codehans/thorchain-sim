# Actual WASM replay measurements

The [optional Rujira contract gas fixtures](rujira-contract-gas/README.md) compare FIN, THORChain Swap, Ghost Credit and Ghost Vault Wasm on synthetic funded state. Their dated assessments and deployed baselines are maintained in [Rujira security-reports/performance](https://gitlab.com/team-rujira/security-reports/-/tree/main/performance).

The latest [protocol-fee scoring report](endblock-fee-score-2026-10-19/README.md) records six completed real-book replays with FIN `eb6294aa`, counting actual rounded protocol range fees in both objectives without another payment. FIN costs 1,874,613 gas for total surplus and 1,874,544 for FIN surplus; all five independent jobs total 5,772,387 and 5,772,318. Every job fits the unchanged two-million cap. Both-profile core/public checks and the actual nonzero fee decomposition are included. The preceding [certified EndBlock report](endblock-certified-2026-10-19/README.md) remains unchanged with the same state, selected lot and financial outcomes.

The preceding paired-callback 15-scenario core report is [final-settlement-2026-10-19](final-settlement-2026-10-19/README.md), compared strictly against [reserve-cap](reserve-cap-2026-10-19/README.md). The preceding [owned-admission report](owned-admission-2026-10-19/README.md) remains recorded, with both pinned native profiles, exact artifact hashes and complete compressed responses. The preceding [continuation](continuation-2026-10-19/README.md) and [receipt](receipt-2026-10-19/README.md) reports preserve their own comparisons.

The [final fee-score imported-queue report](envelope-fee-score-2026-10-19/REPORT.md) passes 39 strict runs: 24 fills and 15 bounded refusals, with unchanged balances, queues, statuses and lot/score fields compared with the [preceding certified pair](envelope-certified-2026-10-19/REPORT.md). Its largest supported FIN job costs 1,553,954 gas and largest fact job 679,674. This synthetic fixture has zero protocol range fee; the separate complete retained-state run and host selection-flip tests cover nonzero fees.

The [prepared-facts imported-queue report](envelope-prepared-2026-10-19/REPORT.md) records 24 actual FIN fills and 15 bounded refusals across 13 scenarios × 3 repeats, entered through an ordinary public FIN Arb and two genuine consecutive native EndBlocks. Four fact jobs and one FIN job each fit the native two-million gas limit; the largest supported FIN job costs 1,688,090. These synthetic live-shaped results do not establish full-state production feasibility. The [actual live-book report](../examples/live-book-28308739/README.md) separately records the genuine WASM halt, explicitly hypothetical setup, real-book scheduler exhaustion and expensive native queries. The older [single-job imported-queue report](envelope-2026-10-19/REPORT.md) and [settlement callback report](envelope-settlement-2026-10-19/REPORT.md) preserve their own zero-fill gas failures.

[cache-2026-10-19.json](cache-2026-10-19.json) compares the original actor with an optimization that removes repeated native snapshots and query work. The report records exact artifact SHA-256 values. The FIN artifact is unchanged.

The cache A/B cases below are synthetic, funded mainnet-release native fixtures using the actual FIN and actor WASM, real scheduler gas ceilings and real regular/advanced queue managers. They are not simulations of a live atomic mainnet snapshot. Public, separately fetched mainnet samples are preserved under [examples/live-2026-10-19](../examples/live-2026-10-19/PROVENANCE.json).

Each variant ran nine scenarios three times from unchanged parent KV stores. Eight scenarios retained identical bank balances, actor status, input/output queues and scheduled outcomes. At 49 supported advanced queued swaps with observed mainnet `MinSwapsPerBlock=50` and `AdvSwapQueueRapidSwapMax=3`, the baseline hit the native two-million SDK gas ceiling and rolled back. The optimized actor completed at 1,823,546 SDK gas, and the actual queue filled its native hedge. The reserve gained 19,605,921 RUNE base units. This scenario is explicitly marked as newly completed, rather than outcome parity.

| Scenario | Original scheduled SDK gas | Optimized scheduled SDK gas |
| --- | ---: | ---: |
| Empty queue | 1,119,174 | 1,007,812 |
| One advanced queued swap | 1,143,577 | 1,029,517 |
| Nine advanced queued swaps | 1,302,542 | 1,162,028 |
| Two FINs sharing a pool | 1,461,682 total | 1,342,394 total |
| Legacy regular swap present | 265,473; no quote | 265,472; no quote |
| 49 supported swaps, observed native budget | 2,000,000; exhausted | 1,823,546; completed |

The synthetic legacy entry explicitly sets native version `0` with no advanced state. Both actors reject it while the regular queue executes it. The separately fetched REST sample omits native version/state through its JSON formatter, so it cannot classify those 68 entries. A later [height-pinned raw protobuf capture](../examples/native-28308739/PROVENANCE.json) contains 47 entries, all native version `1` with advanced state. Most use streaming or trade routes outside the initial supported actor model. The synthetic legacy test establishes one fail-closed case; it does not establish arbitrary live queue coverage.

Run the corpus with explicit contract files:

```sh
RUJIRA_ARB_WASM=/absolute/path/rujira_thorchain_arb.wasm \
RUJIRA_FIN_WASM=/absolute/path/rujira_fin.wasm \
RUJIRA_SIM_RESULT=/absolute/path/to/results/before \
RUJIRA_SIM_REPEATS=3 \
GOTOOLCHAIN=go1.26.9 make test-mainnet
```

Repeat with the other actor artifact and a different result prefix. Compare the generated files:

```sh
scripts/compare-corpus.py results/before results/after \
  --before-wasm /absolute/path/before.wasm \
  --after-wasm /absolute/path/after.wasm \
  --fin-wasm /absolute/path/rujira_fin.wasm \
  --allow-newly-completed --output results/comparison.json
```

The comparison fails on changed input queues, changed successful outcomes, regressions or inconsistent repeated-snapshot outcomes. `--allow-newly-completed` only admits a baseline WASM gas exhaustion followed by a successful optimized execution. The Go replay tests separately require backed native settlement and surplus whenever an arb executes, one shared route claim, unchanged provider funds for unexecuted arbs, and unchanged parent KV digests.

Wall-clock figures include the actual native EndBlock and vary by machine/cache state. Preparation and override compilation are separate; scheduled SDK gas is the useful deterministic comparison. These measurements do not prove global optimality or a production execution guarantee.

[search-profile-2026-10-19/REPORT.json](search-profile-2026-10-19/REPORT.json) preserves accepted and gas-exhausted raw responses for the subsequent multi-size search. The traced 49-entry case spends 299,752 SDK gas on coarse quotes, 309,419 on refinement and 1,107,030 on hedge admission including its 309,589-gas reply. Final completion then reaches the scheduler ceiling and the job rolls back. These observations expose a performance regression to resolve; the full new-search corpus is not marked successful.
