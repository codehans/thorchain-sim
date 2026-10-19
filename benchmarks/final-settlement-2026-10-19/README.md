# Paired settlement callback native core corpus

The paired FIN/actor settlement callbacks pass all 15 core synthetic native scenarios in both pinned THORNode profiles. Each snapshot scenario repeats twice; the lifecycle runs three consecutive heights in one discarded branch. All accepted bank balances, actor status and native input/output queues match the reserve-cap FIN with 6b9 actor exactly. Every admitted hedge fills through actual native handlers; every parent KV digest remains unchanged.

| Mainnet scenario | Before callbacks SDK gas | Paired callbacks SDK gas | Per-job headroom |
| --- | ---: | ---: | ---: |
| Empty |1,034,628 |979,203 |1,020,797 |
| Nine queued |1,137,110 |1,064,907 |935,093 |
|49 queued |1,580,023 |1,431,937 |568,063 |
|50 queued |1,591,017 |1,441,246 |558,754 |

Development 49/50 cases use 1,434,577 and1,443,891 gas. Both profiles accept the artifacts with their unchanged upstream VM validation rules, including the development 100-locals limit. Native per-job caps remain two million; scenarios with two FINs contain separately metered jobs.

The artifact pair was built from immutable staged source `/private/tmp/rujira-final-settlement-index`, with a fresh Rust target directory. Exact SHA-256: FIN 36e4b124b9a09dff8b557d67657aca07bc0c340316997b8cd8f60cdefd5f5bad; actor 74b07f60633a6678f5723a582ad8e9f572f4d1094c918bf9f5fa7da699cd2516. MATRIX.json and matched profile reports record prior artifact hashes, each job's error/headroom, native queue lengths, actual fill count and balances. Complete raw responses and SHA-256 hashes remain under raw/; baseline raw responses are referenced from reserve-cap-2026-10-19.

These core synthetic successes do not establish production feasibility or arbitrary opaque-queue coverage. The genuine live-state deployment still rejects native StoreCode under HaltWasmGlobal=1. An explicitly hypothetical unhalt/funded setup with the real BTC/RUNE book reaches the actor but exhausts its job at 2,011,548 gas inside Network, admitting no hedge or claim. Both repetitions match. Its unrestricted six-probe quote still costs 5,107,333 SDK gas, including 4,505,694 for native Network alone. See examples/live-book-28308739 for the complete state, permissions, funding and failure evidence; broader live-shaped envelope measurements are separate.

Reproduce with artifacts matching these hashes, RUJIRA_QUEUE_PREFIX=1 and RUJIRA_SIM_REPEATS=2. Run TestSimulationRujiraRealFINAndArbNativeSettlement in each pinned profile with that profile's Makefile linker flags. scripts/compare-corpus.py compares these runs against reserve-cap and requires identical accepted outcomes. Timings are machine-dependent; SDK gas is deterministic.
