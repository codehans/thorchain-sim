# Certified EndBlock facts: completed retained real-book replay

**All six final real-book runs complete below the unchanged per-job gas limit.**
Three repeats use the omitted/default total-Rujira objective; three use
`fin_surplus`. They select the same lot in this snapshot and produce identical
balances, native receipts and queue outcomes within each objective.

| Public Arb objective | Largest fact job | FIN job | FIN headroom | Sum of five independent jobs |
| --- | ---: | ---: | ---: | ---: |
| Omitted: total Rujira surplus | 1,206,585 | 1,874,234 | 125,766 | 5,772,008 |
| FIN surplus | 1,206,585 | 1,874,170 | 125,830 | 5,771,944 |

These are **five separately metered scheduler jobs**, each capped at 2,000,000
SDK gas. The four fact jobs cost **1,206,585 / 1,110,559 / 1,127,567 / 453,063**.
A prepared request consumes five of ten native schedule slots, allowing at
most two such cohorts in an otherwise empty target height. The aggregate
cost is not a larger allowance for one transaction. FIN headroom is about 6.3%
in this selected state; arbitrary future books or queues are not covered.

## Actual state and explicit hypothetical setup

The release-compatible local node synchronized actual `thorchain-1` and
serves retained committed height **28,308,739**. These runs use its complete
application state, real 47-entry advanced queue, real pools/secured backing,
Asgard balances and existing BTC/RUNE FIN book. They are not the smaller
synthetic imported-queue fixture.

The genuine snapshot has **HaltWasmGlobal=1**. Its separately recorded
[genuine policy request](real-state/genuine-halt-request.json) rejects actual
native StoreCode with `wasm halted: unauthorized`. A
[wrong-admin migration](real-state/wrong-admin-response.json) also rejects
through the actual native permission path. No successful live deployment is
claimed.

Only the explicitly discarded governance scenario assumes HaltWasmGlobal=0.
It performs real native uploads of FIN and actor, genuinely migrates FIN
code 196 to uploaded code 199 using the stored admin, and instantiates a fresh
ordinary actor from code 200. The FIN order book and balances survive the real
contract migration. Configuring only that actor as the EndBlock provider uses
native sudo; the new checksum is its real stored FIN CodeInfo checksum.
There are no address WASM overrides or direct metadata writes.

Two public accounts hypothetically transfer **50,000,000,000 RUNE base units**
and **300,000 secured BTC units** to the new actor, through real native bank
transfers that subtract their existing balances. No tokens, orders or pool
liquidity are invented. Selected callers, migration, sudo and funding are
counterfactual privileges without signed ante or any claim to control those
accounts. The old provider, its outstanding debt and all native queues remain
present. The new actor uses its ordinary address and ordinary native fee floor.

An ordinary public FIN Arb runs at execution height **28,308,740**, appending
four fact jobs followed by FIN. The actual native EndBlock at that height
runs before the next step; its stream/queue state carries forward. The actual
next EndBlock at **28,308,741** executes the five contiguous jobs, followed by
the native regular and advanced queue managers. Both steps preserve real
queues; their lengths are 47 →47 and 47 →18. No intervening height or queue phase
is skipped, and no jobs are manually injected into this public-path request.

This is a selected retained-state EndBlock scenario. It does not reconstruct
historical BeginBlock, original signed transactions or a complete future block,
and its profit is not a forecast. All state changes are discarded.

## Settled lot, fees and inventory

Both objectives select **361,774 secured BTC atoms**, paying FIN
**44,897,770,146 RUNE atoms**. The actual native BTC→RUNE hedge emits
**45,814,051,169 RUNE atoms**, above its exact memo minimum 45,355,910,657.
The native event and receipt identify the same actor and input; no owned hedge
remains in the post-EndBlock native queue.

| Actual component, same for both objectives | Bank amount |
| --- | ---: |
| FIN arb surplus paid to its fee account | 29,823 BTC atoms +44,522 RUNE atoms |
| FIN range fees paid to its fee account | 11,224,398 RUNE atoms |
| Actor provider fee paid to its fee account | 458,140,511 RUNE atoms |
| Actor retained RUNE increase | 458,140,512 atoms   =4.58140512 RUNE |
| Actor secured BTC inventory | 300,000 before and after |

The actor's RUNE bank balance increases from 50,000,000,000 to 50,458,140,512.
Its configured reserve premium remains in that inventory; it is not a transfer
to the native Reserve module. The fee account receives a combined
469,409,431 RUNE atoms plus 29,823 BTC atoms from the three listed transfers.
FIN's ordinary book balances move by −391,597 BTC atoms and +44,886,501,226 RUNE
atoms, including settlement, range fees and its distributed surplus.

The FIN event's bounded-search scores are **29,823.351577031880075934** for
FIN and **37,058.951110619310787115** for total Rujira surplus, expressed in
BTC-atom equivalents at reference 0.000007896703469747. These normalized scores
compare the configured objectives; they do not value historical gas or prove
a globally optimal lot. Both objectives happen to choose the same candidate
here. [summary.json](summary.json) records each score, exact fee transfer,
matching native swap event, bank delta and repeated economic fingerprint.

Actor status still reports one same-height pending liability after the fill:
its contract ledger releases that maturity at the next height. Actual native
settlement has already credited the bank and removed the queued hedge; the
status counter alone is not the fill assertion.

## Bounded facts and preserved safety checks

Fresh fact jobs read ten required Pool records, at most three per job, under
the unchanged production query allowlist. The final FIN job executes only the
dedicated exact lot. Certified same-EndBlock Pool facts replace its redundant
expensive final Pool query. Native bank balances, secured backing, parameters,
queue/receipt equality, native admission and all owned hedge obligations remain
checked against current state. There are **zero Network queries**.

The restriction depends on genuine FIN code-checksum and full pure-config
attestation, consecutive scheduler jobs and an exact canonical swap deposit.
Ordinary generic maker arbitrage runs in the authenticated pre-user path,
outside the certified scheduled settlement. Both FIN and actor fee recipients
must exclude the native THORCHAIN module, even for zero fees; a bank send to
that address can resolve a memoless AddLiquidity operation. Arbitrary callbacks
are not certified as pool-neutral.

The [prepared-public native proof](../../examples/prepared-public-2026-10-19/README.md)
checks the actual five-job path in both node profiles. Every Pool KV byte is
identical before/after the genuine scheduler despite real payouts and hedge
enqueue; actual native swap managers then change the Pool and settle the hedge.
The [module-fee routing counterexample](../../examples/prepared-fee-routing-2026-10-19/README.md)
independently establishes the exception. Wrong checksum/config, missing/failed
chunks, shared-route collision, registration overflow and all four module-fee
recipient controls pass with parent KV unchanged.

The final [captured-queue synthetic corpus](../envelope-certified-2026-10-19/REPORT.md)
separately passes13 scenarios ×3 repeats:24 FIN fills and 15 bounded refusals,
including funded/unfunded trade, stream, expiration and unsafe-shape controls.
These are fabricated supporting state around a captured queue; their lower
query costs are not substituted for this actual-state result.

## Core comparison and previous failures

All 15 core synthetic scenarios pass on both pinned native profiles. Each of
the 14 independent snapshot cases repeats twice; the lifecycle instead runs
three real consecutive heights with a fresh later public request. Accepted
balances, status and native input/output queues exactly match the earlier
prepared pair. There are no newly accepted or regressed economic outcomes.
This core comparison uses the unprepared fallback with fresh final Pool reads.

| Mainnet fallback case | Earlier prepared pair SDK gas | Final pair SDK gas |
| --- | ---: | ---: |
| Empty | 979,196 | 966,749 |
| Nine queued | 1,064,884 | 1,052,378 |
|49 queued | 1,431,843 | 1,419,037 |
|50 queued | 1,441,151 | 1,428,337 |

Development 49/50 jobs cost 1,421,593 /1,430,898. The complete matched
[mainnet](core/mainnet-comparison.json) and [development](core/develop-comparison.json)
reports, test logs and both baseline/final compressed responses remain under
[core/](core/).

Earlier genuine failures remain under [history/](history/). The original
prepared pair reaches a fresh final Pool read but exhausts its FIN job at
2,000,924 gas; lazy range filtering and immutable internal-book caching alone
still exhaust it. The explicitly diagnostic no-generic variants also fail and
are not claimed as successful production optimizations. Their failed gas
meters are truncated, so comparing them to a completed final job is not a
percentage speedup claim. The prior unprepared Network-only native query cost
of 4,505,694 remains documented in the [original live-book report](../../examples/live-book-28308739/README.md).

## Reproducibility and unchanged parent

The exact final FIN checksum is
`0938a30425b358e889badc19f6c11a129b396e88931e248bece8bc69d383fc23`
(source dacb42ce; Rust 1.81 wasm profile then Binaryen 123 -Oz). The actor is
`566259d95dd6a9808d1f0f56f4ebdb23db302e1124028f301fe1a5493d5d81e2`
(source ad0e6c5c; raw Rust 1.81 wasm profile). Both pass actual native upload,
scheduling and settlement in both VMs without changing validation limits.
The [build instructions](../../README.md) and [locals record](../../examples/wasm-validation-2026-10-19.json)
explain why the raw final FIN requires optimization on development.

Copy [default-request.json](real-state/default-request.json) or
[fin_surplus-request.json](real-state/fin_surplus-request.json), replace only
the two absolute artifact paths with files matching these checksums, then:

```sh
python3 scripts/request.py /absolute/request.json --height 28308739 \
  --sequence --output /private/tmp/certified-result.json
```

The retained height must still exist in the dedicated local mainnet home. Exact artifact
checksums also determine FIN's checksum configuration; never attest the raw
FIN checksum while uploading its optimized bytes.

After all six runs, height-pinned parent re-queries retain FIN code 196 and its
original configuration, original funder/FIN/provider balances, and byte-equal
raw native queue/pool/Asgard protobufs. Uploaded code 199 and the fresh actor are
absent. Selected old-provider vaults still report positive debt: BTC 2,891,389,
USDC 533,179,577,685 and RUNE 3,348,292,514,140 atoms. No debt has been cleared.
The caught-up local node's H 28,310,354 application hash also matches the public
H+1 header, with catching_up=false. These proofs are saved under
[real-state/](real-state/); full public FIN storage is included compressed for
independent book-cost analysis. Native consensus sources and allowlists are
unchanged.

Large responses are losslessly gzip-compressed with deterministic mtime 0.
[summary.json](summary.json) records uncompressed/compressed SHA-256 values,
complete stage traces, both-objective economics and parent rechecks. Nested
WASM/native-query gas is inclusive and must not be added to its parent call.
