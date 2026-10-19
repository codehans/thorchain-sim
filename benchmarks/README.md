# Actual WASM replay measurements

[cache-2026-10-19.json](cache-2026-10-19.json) compares the original actor with an optimization that removes repeated native snapshots and query work. The report records exact artifact SHA-256 values. The FIN artifact is unchanged.

These are synthetic, funded mainnet-release native fixtures using the actual FIN and actor WASM, real scheduler gas ceilings and real regular/advanced queue managers. They are not simulations of a live atomic mainnet snapshot. Public, separately fetched mainnet samples are preserved under [examples/live-2026-10-19](../examples/live-2026-10-19/PROVENANCE.json).

Each variant ran nine scenarios three times from unchanged parent KV stores. Eight scenarios retained identical bank balances, actor status, input/output queues and scheduled outcomes. At 49 supported advanced queued swaps with observed mainnet `MinSwapsPerBlock=50` and `AdvSwapQueueRapidSwapMax=3`, the baseline hit the native two-million SDK gas ceiling and rolled back. The optimized actor completed at 1,823,546 SDK gas, and the actual queue filled its native hedge. The reserve gained 19,605,921 RUNE base units. This scenario is explicitly marked as newly completed, rather than outcome parity.

| Scenario | Original scheduled SDK gas | Optimized scheduled SDK gas |
| --- | ---: | ---: |
| Empty queue | 1,119,174 | 1,007,812 |
| One advanced queued swap | 1,143,577 | 1,029,517 |
| Nine advanced queued swaps | 1,302,542 | 1,162,028 |
| Two FINs sharing a pool | 1,461,682 total | 1,342,394 total |
| Legacy regular swap present | 265,473; no quote | 265,472; no quote |
| 49 supported swaps, observed native budget | 2,000,000; exhausted | 1,823,546; completed |

The synthetic legacy entry deliberately has the format observed in all 68 entries of the public queue sample. Both actors reject the unsupported snapshot, while the native regular queue still executes that entry. This establishes fail-closed behavior and documents the current coverage limit; it does not establish that arbitrary live queues are supported.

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
