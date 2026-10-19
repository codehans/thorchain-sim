# Prepared facts: strict imported-queue fills under the per-job limit

**24 actual FIN fills and 15 bounded refusals across 13 cases × 3 repeats.**
Eight supported shapes complete their four fact jobs and independent FIN job
under the native 2,000,000 gas limit for each job. The highest supported FIN
job costs **1,688,090**; the largest fact job costs **679,656**. All accepted
owned native hedges settle, provider surplus and fees are received, and the
parent KV store remains unchanged after each discarded replay.

This is a **synthetic live-shaped corpus**, not an atomic full-live-state
replay. It imports the [height-pinned raw47 observations](../../examples/native-28308739/PROVENANCE.json)
into fabricated supporting state. The separate [retained live-book evidence](../../examples/live-book-28308739/README.md)
measures the actual application state and its more expensive native queries;
this smaller synthetic success does not establish that its live FIN job fits.
The earlier [single-job settlement report](../envelope-settlement-2026-10-19/REPORT.md)
remains unchanged and still records its own zero-fill gas failures.

## Actual public request and native execution

The [fixture](../../mainnet/thornode/app/simulation_envelope_test.go) now has an
opt-in prepared mode. It genuinely uploads and instantiates both candidate
contracts in the synthetic parent, reads FIN's actual stored code checksum,
and configures the actor to attest that checksum. Both real native EndBlocks
run through the unchanged mainnet v3.20.3 managers,
`b08d81f79275093b0fcb753e0d68ff1c16c51cb8`; neither address uses a WASM override.

At H−1 an ordinary owner executes FIN
`Arb { objective: total_rujira_surplus }`. FIN invokes `PrepareFacts`; the
provider appends four fact jobs and FIN's reply appends its own final job.
The request performs only code/config attestation: it performs **zero native
gRPC queries, zero quotes and zero swaps**. Mainnet's real H+After+1 scheduler
rule leaves all five jobs pending through that first native EndBlock. Its
native queue effects are carried into the second execution, with no skipped
height or simulated manual scheduling.

At H the four bounded fact jobs and FIN job run consecutively. Quotes, lot
selection, current FIN matching, settlement callback and native deposit occur
only in that final FIN EndBlock job. The final admission still freshly reads
protected pool/backing/parameters, actual native queue and bank balances. It
uses same-height attested opaque pool facts in place of the unaffordable
Network aggregate query. Every recorded sequence has **zero Network queries**.
The unchanged default fixture path still measures the earlier direct-schedule
artifacts when `RUJIRA_PREPARED_FACTS` is absent.

These are **five independent scheduler jobs per request**, not one operation
with a larger gas allowance. Their aggregate gas exceeds two million. The
native ten-message height limit permits at most two otherwise-empty cohorts
of this size; this report does not establish throughput beyond that cap.

## Results

Values below are per repeat and identical across the three repeated economic
outcomes. Native event counts cover both real EndBlocks and include the owned
hedge on filled cases. Independent native queued-order successes are not
counted as FIN fills.

| Scenario | Largest fact job | FIN job | FIN fills | Native swaps | Trade withdrawals | Final queue |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| raw-unfunded | 678,160 | 1,686,062 | 1 | 1 | 0 | 47 |
| raw-funded | 673,499 | 1,672,057 | 1 | 3 | 1 | 46 |
| forced-trade-unfunded | 678,807 | 1,688,090 | 1 | 1 | 0 | 47 |
| expired-limits | 668,566 | 1,657,523 | 1 | 1 | 0 | 10 |
| streams-ready | 669,270 | 1,661,538 | 1 | 11 | 0 | 44 |
| streams-canonical | 671,563 | 1,659,762 | 1 | 39 | 1 | 46 |
| streams-ready-canonical | 667,568 | 1,648,564 | 1 | 47 | 0 | 42 |
| staged-opaque-refunds | 610,035 | 1,676,695 | 1 | 1 | 0 | 10 |
| forced-trade-funded | 248,180 | 236,074 | 0 | 14 | 7 | 45 |
| intersecting-stable | 679,656 | 867,229 | 0 | 0 | 0 | 47 |
| insufficient-escrow | 675,631 | 661,003 | 0 | 0 | 0 | 47 |
| insufficient-native-capacity | 678,160 | 866,196 | 0 | 0 | 0 | 47 |
| l1-limit-rejected | 252,431 | 236,074 | 0 | 0 | 0 | 47 |

The funded forced-trade case has a different supported-state classification
from the former single-height fixture. Its first genuine native EndBlock
already commits trade-account withdrawals and partial swap output, and native
settlement creates further advanced limit rows. The following first fact job
correctly rejects `opaque limit has unsafe discovery settlement`. Later fact
jobs and FIN refuse the missing completed facts. This is an explicit
**unsupported-state control**, with no FIN fill, payout, fee or gas exhaustion.
The unfunded counterpart remains zero-output, passes classification and fills.
No queue progress was suppressed to preserve the earlier classification.

The other refusals retain the protected-route collision, insufficient Asgard
escrow, native first-iteration capacity and unsafe L1 limit controls. Every
refused actor retains its original bank inventory and pays no fees; every job
stops below two million gas. Canonical stream controls still commit real pool
and progress changes. Expiration controls still remove all 37 expired limits,
including staged-pool refund behavior.

## Representative gas and authority checks

Raw-unfunded uses fact jobs **678,160 / 571,795 / 590,094 / 347,512**, followed
by its **1,686,062** FIN job. The first quote costs 406,797, refinement 96,283,
and `SettleArb` 117,704 inclusive SDK gas. The actor's final native reply
completes at 390,927. Nested trace entries overlap and must not be added.
The five-job scheduled total is 3,873,623.

The final-height trace has 11 Pool queries: ten bounded fact reads and a fresh
protected BTC read during native admission. It also records three SwapQueue
queries, two SecuredAsset queries and 43 parameter queries. The ordinary
request step performs no native query. Quote contexts remain tentative;
prepared facts supply no authority to bypass admission or standalone fresh
hedge checks. Successful fill assertions require a real `arb_swap` event,
positive provider surplus, positive fees, unchanged secured principal, and no
owned hedge left in the actual post-EndBlock native queue.

## Scope and artifacts

The original raw protobuf queue SHA-256 is
`093dc2035c261b7c8303998119eb7934f630531b26f8fc6bda5eb9c89dc31387`.
All 47 entries are advanced v2 with state; the lossy historical REST sample
cannot be used to infer regular legacy entries. Raw queue messages, queried
pool fields and Asgard RUNE balance are imported. Contract deployment,
inventory, the FIN book, protected BTC pool, secured parity, trade accounts,
native genesis/vault/fee state and TTL indexes are deliberately fabricated.

Synthetic policy remains MinSwaps 50, MaxSwaps 100, RapidMax 3, PoolCycle
100000, zero native slip floors, TradeAccountsEnabled 1, and 1% provider and
reserve charges. The WASM halt is absent. Neither migration of existing debt
nor operation under the real halt is established by this corpus. The target
height is 28,308,740, or 28,308,800 for stream-ready controls; its synthetic
parent is explicitly H−2 and both intervening EndBlocks are executed.

The paired Rust 1.81 artifacts were built from the isolated contracts snapshot
`/private/tmp/rujira-prepared-final-source`:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| arb | 1,228,237 | `83c941e589148c02bbb5db84490937e04a2655dd7fff02e6f8a56aba70e4a5be` |
| FIN | 1,472,455 | `a8ea5688722bfd9dcb7f9f53a76080fb2aa0734e9293ceb2833a8f52f421fb90` |

[summary.json](summary.json) records all scenario gas, stage traces, repeated
outcome fingerprints, artifact hashes and compressed/uncompressed evidence
hashes. [strict-run.log](strict-run.log) records the passing strict run;
[raw/](raw/) contains final-height responses and [sequences/](sequences/)
contains both complete consecutive responses. Gzip files use deterministic
mtime zero. For example, `gzip -dc sequences/raw-unfunded.json.gz` exposes both
heights and the ordinary request's zero-native-query trace.

## Reproduce

From `sim/mainnet/thornode`, using the exact artifacts above:

```sh
env GOPROXY=off GOTOOLCHAIN=go1.26.9 \
  RUJIRA_PREPARED_FACTS=1 \
  RUJIRA_ARB_WASM=/path/to/rujira_thorchain_arb.wasm \
  RUJIRA_FIN_WASM=/path/to/rujira_fin.wasm \
  RUJIRA_SIM_RESULT=/private/tmp/envelope-prepared \
  RUJIRA_SIM_REPEATS=3 RUJIRA_ENVELOPE_REQUIRE_FILL=1 \
  go test -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationEnvelopeLiveShapedNativeQueue$' -count=1 -v
```

This strict command exits zero for the recorded pair. No native consensus
handler, scheduler budget, protected final pool check or fill assertion was
relaxed to obtain these results.
