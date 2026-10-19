# Protocol-fee scoring pair: final captured-queue regression

All **13 scenarios × 3 strict repeats pass**: **24 FIN fills and 15 bounded
refusals**. Bank balances, final native queues, actor statuses, selected lots
and both normalized surplus scores match the
[preceding certified pair](../envelope-certified-2026-10-19/REPORT.md).
The new `protocol_range_fee_value` event is zero in every filled case.

This synthetic imported-queue fixture has `fee_range=0`. It verifies unchanged
execution and native limits after the scoring correction; it does not prove
nonzero range-fee ranking behavior. FIN's host tests demonstrate the selection
flip and single payment, and the separate
[complete retained-state report](../endblock-fee-score-2026-10-19/README.md)
checks nonzero protocol fees against actual native bank transfers.

The final FIN is source `eb6294aa`, Rust1.81 wasm profile plus Binaryen123 -Oz,
929,572 bytes, SHA-256
`35ff42e1e3f381fb413283bbc44023eb315d718afd2d7355b0615fde77dff758`.
Actor `ad0e6c5c` remains 1,229,867 bytes, SHA-256
`566259d95dd6a9808d1f0f56f4ebdb23db302e1124028f301fe1a5493d5d81e2`.
Native release 3.20.3, the fixture, captured queue, explicit synthetic funding
and native configuration remain the same as the preceding report.

| Scenario | Largest fact job | FIN job | Fills / repeats |
| --- | ---: | ---: | ---: |
| expired-limits | 668,584 | 1,523,447 | 3 / 3 |
| forced-trade-funded | 248,198 | 146,761 | 0 / 3 |
| forced-trade-unfunded | 678,826 | 1,553,954 | 3 / 3 |
| insufficient-escrow | 675,650 | 381,671 | 0 / 3 |
| insufficient-native-capacity | 678,179 | 583,741 | 0 / 3 |
| intersecting-stable | 679,674 | 584,617 | 0 / 3 |
| l1-limit-rejected | 252,449 | 146,761 | 0 / 3 |
| raw-funded | 673,518 | 1,537,755 | 3 / 3 |
| raw-unfunded | 678,179 | 1,551,930 | 3 / 3 |
| staged-opaque-refunds | 610,054 | 1,542,419 | 3 / 3 |
| streams-canonical | 671,582 | 1,525,674 | 3 / 3 |
| streams-ready-canonical | 667,586 | 1,514,501 | 3 / 3 |
| streams-ready | 669,288 | 1,527,457 | 3 / 3 |

The largest supported FIN job uses **1,553,954 gas**; the largest fact
job uses **679,674**. The native per-job limit remains 2,000,000,
with five jobs per prepared request and ten slots per height. Each public
request performs zero native gRPC quote work and no FIN fill. Actual native
hedges settle in the supported cases; the original native test asserts that
every discarded replay leaves parent KV state unchanged. Rejection controls
remain unsupported-shape, route, escrow or capacity refusals rather than gas
failures. Exact acceptance reasons and scope are inherited from the preceding
report, with complete new traces saved here.

[summary.json](summary.json) records all three independent job meters per case,
exact balance/queue/status/lot/score parity, artifact hashes and deterministic
compressed trace hashes. [strict-run.log](strict-run.log) preserves the passing
command output; [raw/](raw/) and [sequences/](sequences/) contain all responses
and both consecutive native heights. Gzip timestamps are zero.

Reproduce with the command in the preceding report, replacing FIN with the
checksum above and `RUJIRA_SIM_RESULT` with a fresh output prefix. Keep
`RUJIRA_PREPARED_FACTS=1`, `RUJIRA_SIM_REPEATS=3` and
`RUJIRA_ENVELOPE_REQUIRE_FILL=1`; native code and assertions are unchanged.
