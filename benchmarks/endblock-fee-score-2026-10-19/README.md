# Fee-inclusive objectives: matched retained-state and native verification

The corrected FIN includes the **actual rounded protocol range fee** in both
selection objectives. All six retained real-book replays complete, with the
same selected lot, actual payments, bank balances and native settlement as the
[pre-correction baseline](../endblock-certified-2026-10-19/README.md), SIM
commit 685c50b. That baseline archive remains unchanged.

| Objective | FIN SDK gas | Headroom below 2,000,000 | Added gas | Sum of five independent jobs |
| --- | ---: | ---: | ---: | ---: |
| Omitted/default total Rujira surplus | 1,874,613 | 125,387 | 379 | 5,772,387 |
| FIN surplus | 1,874,544 | 125,456 | 374 | 5,772,318 |

Each objective repeats three times with identical economic outcomes and gas.
The four separately metered fact jobs remain 1,206,585 /1,110,559 /1,127,567 /
453,063 SDK gas. Every job retains the native two-million limit; the five jobs
consume five of ten schedule slots. Their aggregate gas is not one job's gas
allowance.

## Exact score correction without extra payment

In this actual BTC/RUNE book, the selected lot pays **11,224,398 RUNE atoms**
in protocol range fees. The actual bank transfer occurs exactly once. At the
recorded reference 0.000007896703469747, its normalized value is precisely
**88.635742632421287306 BTC-atom equivalents**.

| Normalized objective component | Baseline | Corrected |
| --- | ---: | ---: |
| FIN score | 29,823.351577031880075934 | 29,911.987319664301363240 |
| Total Rujira score | 37,058.951110619310787115 | 37,147.586853251732074421 |
| Newly recorded protocol_range_fee_value | omitted | 88.635742632421287306 |

Both objective increases equal that actual rounded protocol fee value exactly.
The new event field exposes the component independently. It is read from the
candidate's protocol-fee ledger, already deducted from the matching input;
it is added only to the selection score. The remaining arbitrage surplus,
settlement amount and actual protocol fee transfer are unchanged. LP fees and
sub-atom fee dust are not added as protocol income.

Both objectives happen to select the same **361,774 BTC-atom** lot in this
snapshot, paying FIN **44,897,770,146 RUNE atoms**. The real native hedge returns
45,814,051,169 RUNE atoms and leaves no owned queued swap. Actor BTC inventory
returns to 300,000, and its RUNE increases by 458,140,512 atoms, or 4.58140512 RUNE.
The actual fee transfers remain:

- Protocol range fee:11,224,398 RUNE atoms.
- FIN remaining arb surplus:29,823 BTC atoms +44,522 RUNE atoms.
- Actor provider fee:458,140,511 RUNE atoms.

No fee is double-paid. The selected lot and financial/native outcome parity
are explicitly checked against each corresponding baseline repeat in
[summary.json](summary.json). The bounded candidate search is not a claim of
global optimality; nonzero protocol fees can legitimately change selection in
other states. Contract source regression tests cover that winner change,
rounding and excluded dust.

## Unchanged real state, actor and safety scope

The scenario retains complete committed mainnet state at height 28,308,739,
including the actual 47-entry native queue, pools, secured backing and FIN book.
Only the genuinely uploaded FIN bytecode and its checksum attestation change
from the baseline. The actor bytecode, real bank funding sources and amounts,
configuration, governance assumption and public Arb requests remain identical.
The ordinary public request and both actual consecutive native EndBlocks run
at heights 28,308,740 and 28,308,741, with queue lengths 47→47 then47→18.
No native queue is cleared or manually replaced.

The real parent is still WASM-halted. Its
[genuine-halt response](real-state/genuine-halt-response.json) rejects actual
native StoreCode, and the [wrong-admin response](real-state/wrong-admin-response.json)
rejects the real migration path. Successful runs explicitly assume
HaltWasmGlobal=0 only in discarded state, actual-admin FIN migration/sudo, and
hypothetical transfers of existing public-account funds. They contain no
address WASM overrides, invented balances, debt clearing or metadata writes.
They do not broadcast, claim control over those accounts, replay signed ante,
or reconstruct a complete historical/future block. The baseline report
retains the complete setup, fee decomposition and native cohort proof.

All 15 core synthetic scenarios pass in both pinned native profiles, with the
14 snapshot scenarios repeated twice and a three-height lifecycle. Their
accepted bank/status/native queue outcomes match the prior pair exactly;
[mainnet](core/mainnet-comparison.json) and [development](core/develop-comparison.json)
reports preserve those comparisons. These core fixtures have zero range fees,
so this actual retained-book measurement supplies the nonzero native fee
accounting evidence.

The twelve prepared-public controls also pass in both VMs: genuine stored
checksum attestation, consecutive chunks, shared-route exclusion, bad checksum
and impure config, missing/failed chunk, atomic full-schedule rollback, every
Pool KV unchanged through the real scheduler, subsequent real native hedge
settlement and both module-fee recipients with zero/nonzero fees. Native
memoless routing counterexamples also pass. Full logs and compressed outputs
are included; native consensus code, query allowlists and caps are unchanged.

After all corrected runs, height-pinned parent checks again find byte-identical
raw native queues/pools/Asgard backing, all four original source/FIN/provider
bank balances, FIN code 196/config, and no uploaded code 199 or fresh actor.
The saved [parent checks](real-state/parent-after/native-parent-checks.json)
and responses establish that all hypothetical changes remain discarded.

## Artifacts and reproduction

FIN source commit **eb6294aa**, optimized SHA-256:
`35ff42e1e3f381fb413283bbc44023eb315d718afd2d7355b0615fde77dff758`.
The unchanged actor remains
`566259d95dd6a9808d1f0f56f4ebdb23db302e1124028f301fe1a5493d5d81e2`.
Rust 1.81's wasm profile plus pinned Binaryen 123 -Oz gives the corrected FIN
6,963 declared locals total and 95 maximum per function; both actual VMs accept
it under unchanged validation. The raw FIN has 10,380 total and 80 maximum, so
it still needs optimization for development. The new
[validation record](../../examples/wasm-validation-fee-score-2026-10-19.json)
and [build instructions](../../README.md) preserve exact hashes and counts.
The prior validation record is retained as history.

Copy [default-request.json](real-state/default-request.json) or
[fin_surplus-request.json](real-state/fin_surplus-request.json), substitute
only local artifact paths matching the recorded hashes, and run:

```sh
python3 scripts/request.py /absolute/request.json --height 28308739 \
  --sequence --output /private/tmp/fee-score-result.json
```

The FIN checksum in the actor's instantiate message must match the optimized
uploaded FIN. The retained height must exist locally. Test logs, both-profile
core/prepared outputs, six full real-state sequences, failure controls and
parent rechecks are losslessly saved. [summary.json](summary.json) records
checksums, exact fee/score assertions and matched economic fingerprints;
gzip output uses deterministic mtime 0.
