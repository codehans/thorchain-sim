# Deployed mainnet source, 2026-11-03

The restored mainnet node now advances under normal native validation using
the public node's deployed source commit `31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5`.
Its version is 3.21.0 and its build tag is `mainnet`. The selected deployment
metadata, snapshot provenance, artifact checksums and results are in
[results.json](results.json).

The published `v3.21.0` tag points to `909528f1`, which differs from that deployed
binary. In particular, deployed `SwapState.intermediate_rune` occupies wire field
12. The initial simulator omitted it, rewriting queue rows with three fewer bytes
even when the RUNE amount was zero. That produced a native state-hash mismatch at
the first block after restoration; transaction and EndBlock events still matched.
No compatibility bytes were fabricated: the simulator was ported to the exact
deployed source, including its generated queue codec and native execution logic.

The existing downloaded snapshot at height 28,499,119 was reused. On the corrected
build, all results for block 28,499,120 match the public node exactly: 11 transaction
results, 116 EndBlock events, and the application hash. Sync subsequently advanced
to at least 28,499,503. This targeted check diagnoses and verifies the build fix;
it does not claim that the node has caught up or that current-state arbitrage has
already been replayed.

Validation with the final optimized FIN, arb and market-swap artifacts passed 68
selected native cases without skips. Another 13 imported-queue cases passed with
prepared facts and the strict fill gate: nine supported cases settle, and four
reject as expected. Their largest scheduled job consumes 1,544,514 gas against the
2,000,000 native per-job cap. These are synthetic fixtures with declared funding
and FIN opportunities. The direct single-job alternative still reaches that cap
on supported cases and is measured only for atomic rollback.

The deployment fixtures explicitly enable the native `WasmDeployEnabled` gate
for their synthetic setup. A rejection control verifies that disabling it rejects
the preparation request and preserves parent state. This fixture setting is not
applied to a restored chain or to the planned full-state replay.

Critical native files are compared against the deployed source before updating
`mainnet/NATIVE_SOURCES.sha256`; `make check-upstream` checks those bytes and the
unchanged public TSS helpers. The simulator's routed-message adjustment selects
private managers only when the disposable simulation context is present, retaining
the deployed behavior for ordinary consensus and SDK simulation execution.

Full-state replay remains pending completed catch-up and a recent committed block.
Both caller-selected objectives will use the real queue and native policy, with
repeated discarded-state sequences and no transaction broadcasts.
