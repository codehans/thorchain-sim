# Native receipt optimization

Both native profiles pass all 15 scenarios. Each independent snapshot scenario ran twice; the lifecycle scenario instead ran three consecutive heights in one discarded branch. The files record exact actor and FIN hashes. The prior search FIN and new per-call-objective FIN both use the same default total-surplus objective here.

| Mainnet scenario | Prior search scheduled gas | Receipt actor scheduled gas | Native job headroom |
| --- | ---: | ---: | ---: |
| Empty queue | 1,235,639 | 1,134,774 | 865,226 |
| 49 queued swaps | 2,000,042; rollback | 1,960,530; filled | 39,470 |
| 50 queued swaps | 2,000,880; rollback | 1,977,711; filled | 22,289 |

Development uses 1,964,418 and 1,981,609 gas for the two busy scenarios, leaving 35,582 and 18,391 respectively. Native job caps remain two million; totals above that in two-FIN scenarios are separate jobs, each below its own ceiling. The busy-case headroom is narrow and does not establish arbitrary queue/account/denomination coverage.

Thirteen before/after scenarios retain identical accepted bank balances, status and native queues. The two prior gas-exhausted cases are explicitly newly completed, with actual hedge payout and fees verified by the Go assertions. Shared routes execute once; disjoint routes preserve both earlier/new hedges; outside-budget and explicit legacy inputs reject; later failed tail swaps do not undo prior fills. The multiheight test reconciles maturity and executes a fresh arb at the next eligible height. Every parent KV-store digest remains unchanged.

[MATRIX.json](MATRIX.json) contains every job's error, gas/headroom, actual arb-fill count, balances and queue lengths for both runs of all cases. [mainnet.json](mainnet.json) and [develop.json](develop.json) are strict matched comparison reports. The losslessly compressed raw responses are under raw/, with both raw and gzip SHA-256 in MATRIX.json. They include all failed baseline repetitions as failures, rather than silently dropping them.

To reproduce, run the optional real-WASM Go corpus with the exact files corresponding to the recorded hashes, RUJIRA_QUEUE_PREFIX=1 and RUJIRA_SIM_REPEATS=2, first with the before pair and then with the after pair. The before 49/50 tests intentionally fail while retaining both raw responses. scripts/compare-corpus.py accepts --before-fin-wasm and --profile, and admits those two cases only with --allow-newly-completed. These are funded synthetic fixtures, separate from the live-node evidence in examples/.
