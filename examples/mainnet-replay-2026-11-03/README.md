# Synced mainnet arbitrage replay, 2026-11-03

The complete-state replay finished with **safe queue-bound rejection**, not a
successful arbitrage fill. Both caller-selected objectives behaved deterministically
at committed height **28,516,840**. The real queue contained **172 entries**, above
the actor's configured and compiled maximum of **128**. No entries were removed
or altered to obtain a fill. BTC chain/trading halts also remained enabled.

This is separate from the earlier synthetic fixtures that successfully settled.
It does not establish readiness for profitable mainnet trading under the observed
state. The first refusal prevents this replay from measuring successful quote
selection, native settlement, or its worst-case gas.

## State and preparation

The dedicated nonvalidator reported release 3.21.0, `catching_up=false`, and a
current block timestamp before the height was selected. Its native source is the
deployed commit `31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5`. Artifact hashes and
the readiness observation are recorded in [results.json](results.json).

Height-pinned native queries refreshed the actual FIN metadata, stored CW2 version,
configuration, uploader/admin, funding balances, all pools, Asgard RUNE backing,
full swap queue and Mimir policy. FIN still used code 196 / version 2.2.2 with its
observed admin; those values were queried rather than assumed from old requests.
`WasmDeployEnabled=1` and `HaltWasmGlobal=0` permitted genuine native uploads.
`WasmArbSlipMinBps=0` was an actual Mimir override, preserved alongside the deployed
build's fallback value of 10. No policy override was supplied.

The discarded setup uploaded the optimized FIN and arb WASM, instantiated a new
paused actor, transferred 50,000,000,000 RUNE atoms and 300,000 secured BTC atoms
from existing sufficiently funded accounts through native send handling, migrated
FIN with its actual admin, and used hypothetical sudo calls to unpause the actor
and select it as FIN's sole EndBlock provider. Existing FIN orders, ranges,
balances and oracle configuration were preserved. The pre-user market-maker list
was emptied as an explicit scenario choice. No balances were minted and no native
queues, pool state, backing, debt or halts were reset.

These selected unsigned funders and privileged calls are counterfactual setup,
not evidence of real account authorization. All writes were discarded. The market
swap artifact's final checksum was confirmed, but it was not uploaded or exercised
in this scenario; its native upload gate was checked in the preceding validation.

## Observed execution

Each objective ran twice from the same committed state through public FIN `Arb`
followed by the actual native EndBlocks at 28,516,841 and 28,516,842. Mainnet 3.21
executes `After=0` jobs in the first of those heights. A separate baseline ran the
same preparation and EndBlocks without the public Arb call.

| First EndBlock job | Gas | Result |
| --- | ---: | --- |
| Fact chunk 0 | 465,800 | `prepared queue bound` |
| Fact chunks 1, 2 and 3 | 31,346 each | Prepared facts absent after chunk 0 rolled back |
| FIN, total Rujira surplus | 136,678 | Safe no-op; provider returned no admissible quote |
| FIN, FIN surplus | 136,673 | Same safe no-op |

All jobs remained below the native 2,000,000 gas ceiling. Combined scheduler gas
was 696,516 for total surplus and 696,511 for FIN surplus. This is the rejection
path's cost, not successful-trade performance. Full native EndBlock costs and
preparation costs are recorded separately in the machine-readable evidence.

Both native EndBlocks retained the identical 172-entry queue, emitted no native
swap receipt, and left the actor with its original funded balances, no claimed
pools and zero pending hedges. Observed FIN, fee-recipient, funder and old provider
balances matched the baseline exactly. No FIN or arb fee gain resulted. The
second height had no new scheduled arb jobs; no artificial retry was injected.

Repeated responses matched exactly after excluding diagnostic wall-clock text
and preparation/execution timings; all gas, messages, events, queues, traces and
balances matched. Before/after queries at the same committed height produced the
same 15 protobuf-response hashes, covering metadata, raw config/version, all
Mimirs, full queue, all pools, Asgard backing and selected account balances. This
is observed parent-state invariance, not a full raw KV export.

The dominant observed refusal is the contract's queue-work bound. It is neither a
deployment-policy rejection, an out-of-gas failure, nor proof of insufficient
liquidity. The preserved BTC halts are an additional policy constraint; they were
not bypassed to investigate a hypothetical fill beyond the first refusal.

## Evidence and reproduction

The request JSON files use `/artifacts` as a portable placeholder for the three
final artifacts' directory. Replace that prefix in an untracked local copy before
using `scripts/request.py --height 28516840 --sequence`. The state must retain
that committed height and use the pinned native source. A different height can
produce a different outcome. The `.json.gz` files contain complete responses,
including traces, genuine job errors and native diagnostics; only local artifact
paths were replaced. Git authors are retained and local user paths are absent.

`parent-before.json.gz` and `parent-after.json.gz` are the read-only captures from
`scripts/capture-replay-state.go`. From `mainnet/thornode`, run that helper with
`go run -tags mainnet ../../scripts/capture-replay-state.go -height HEIGHT -out DIR`
to capture equivalent inputs at a retained local height.

Run `python3 examples/mainnet-replay-2026-11-03/verify.py` to check the saved evidence,
determinism, baseline equality, queue refusal, gas, zero hedges and observed parent
invariance. It also checks compressed and base64-encoded content for local user
paths. Checksums of the evidence files are in `SHA256SUMS`.

The simulation executes native EndBlocks without intervening BeginBlocks or future
signed transactions. It does not predict future mempool activity or validator
decisions. Production trading support needs a bounded way to accommodate the live
queue and fresh successful settlement coverage under permissible native policy.
