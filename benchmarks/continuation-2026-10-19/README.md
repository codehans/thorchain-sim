# Query continuation native corpus

All 15 funded synthetic native scenarios pass in both pinned profiles, retaining identical balances, status and native queues versus the receipt actor. Snapshot cases ran twice; the lifecycle ran three consecutive heights. Exact actor/FIN checksums, every job, fill, error, balance and queue length are recorded in MATRIX.json, with losslessly compressed raw responses and hashes.

| Mainnet scenario | Receipt pair SDK gas | Continuation pair SDK gas | Native job headroom |
| --- | ---: | ---: | ---: |
| Empty | 1,134,774 | 1,042,874 | 957,126 |
| 49 queued swaps | 1,960,530 | 1,854,367 | 145,633 |
| 50 queued swaps | 1,977,711 | 1,870,768 | 129,232 |

Development uses 1,858,160 and 1,874,569 gas for the busy cases. The real per-job ceiling remains two million; two-FIN totals combine independently metered jobs. Every owned hedge is checked against actual native payout, and all parent KV-store digests remain unchanged.

These synthetic improvements do not establish production feasibility. The actual retained BTC/RUNE FIN book exhausts its scheduler budget before reaching the provider, and a direct actor quote over the real 47-entry state uses 5,107,315 SDK gas. Genuine mainnet WASM halt policy also blocks deployment. Counterfactual live-state tests keep those failures explicit; no queues, liquidity or debt are fabricated to hide them.

The strict matched reports are mainnet.json and develop.json. Reproduce with the recorded artifact pairs and the optional Go corpus using RUJIRA_QUEUE_PREFIX=1 and RUJIRA_SIM_REPEATS=2, then scripts/compare-corpus.py with --before-fin-wasm and --profile. All comparisons here require identical accepted outcomes.
