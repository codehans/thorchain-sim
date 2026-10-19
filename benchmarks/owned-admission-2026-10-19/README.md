# Owned-admission native corpus

The fresh 6b9a9660 actor passes all 15 actual-WASM/native scenarios in both pinned profiles. Snapshot scenarios repeat twice; lifecycle uses three consecutive heights. Every accepted balance, actor status and native queue matches the6717 continuation pair. All parent KV digests remain unchanged. The exact same FIN bytecode is used on both sides.

| Mainnet scenario | Continuation SDK gas | Owned-admission SDK gas | Headroom to 2m |
| --- | ---: | ---: | ---: |
| Empty | 1,042,874 | 1,034,656 | 965,344 |
|49 queued swaps | 1,854,367 | 1,580,050 | 419,950 |
|50 queued swaps | 1,870,768 | 1,591,044 | 408,956 |

Development busy cases use1,583,836 and1,594,839 gas. Two-FIN totals contain independently metered jobs; the native two-million ceiling is unchanged. Shared-route, prior-hedge preservation, disjoint routes, failed-tail isolation, outside-budget rejection and multiheight maturity assertions all pass.

Artifacts were built in a fresh target directory, avoiding shared Cargo target reuse: actor SHA-256 95ddfbbb856e878d79bf282d918d5a727ff9121d78e7b9412596dcb71237ba29; FIN 2c8fd0c85299817431f50e15522fd79f0e83f4a2a9db9c3cda6d9ee90a98f870. Exact sizes and previous artifact hashes are in the matched profile reports. MATRIX.json records every job, error, fill, balance and queue length; raw/ preserves losslessly compressed complete responses and hashes.

These funded synthetic results do not establish real-book feasibility. The retained real BTC/RUNE book exhausts its scheduler budget before querying this actor. The standalone full-state quote costs 5,107,333 SDK gas, including a 4,505,694 native Network query. See examples/live-book-28308739 for genuine halted deployment, explicit hypothetical unhalt/funding and production-allowlist query measurements.

Reproduce using the artifacts matching these hashes, RUJIRA_QUEUE_PREFIX=1 and RUJIRA_SIM_REPEATS=2 with TestSimulationRujiraRealFINAndArbNativeSettlement in each pinned app, then scripts/compare-corpus.py with --before-fin-wasm and --profile. Strict comparison requires identical accepted outcomes; timings remain machine-dependent.
