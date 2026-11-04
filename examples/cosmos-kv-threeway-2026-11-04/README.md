# Three-way benchmark after restoring native queue queries

Raw swap-queue reads are reverted. The custom range binding, paged iterators,
remote Storage snapshots and obsolete iterator probes are removed. All-balances
and the standalone pool aggregate use native queries again. The remaining KV
package provides point reads and protobuf decoding. Halt-aware point reads remain
for pools, Mimir, secured backing/supply and individual bank balances.

The uncapped KV build removes both the explicit 128-pool bound and the implicit
128-bit foreign-pool mask limit. Membership now uses a dynamic bitset. Cache
encoding 2 reads legacy encoding 1 and legacy JSON. Existing native queue (512
rows), FIN book/range/probe work limits and the native 2m per-job gas cap remain.
`native-kv` selects this build. `kv-pool-limit-17` is a cap-only benchmark control.
Both use the same four balanced fact jobs followed by one FIN job.

## Matched samples

All three artifacts run the same 17 retained mainnet heights, both caller-selectable
objectives and two deterministic repeats: **68 cohorts / 340 jobs per artifact,
204 two-height sequences overall**. The sample list is unchanged from the previous
comparison. The current baseline was downloaded at height 28531123 and remains
code 210, SHA256 `ee08be2a05b817bfdd1685180fd1664d7ce4f4fc9ad43dbb86011e7e5395706e`.

| Version | Average job gas | Maximum job gas | Completed cohorts |
| --- | ---: | ---: | ---: |
| Current deployed, 17-pool cap | 1,196,237 | 1,886,221 | 52 / 68 |
| Final direct reads, 17-pool cap | 467,606 | 1,621,005 | 56 / 68 |
| Final direct reads, no pool cap | 582,000 | 1,804,459 | 68 / 68 |

| Version | Average total cohort gas | Maximum total cohort gas |
| --- | ---: | ---: |
| Current deployed, 17-pool cap | 5,981,183 | 7,892,719 |
| Final direct reads, 17-pool cap | 2,338,028 | 3,732,370 |
| Final direct reads, no pool cap | 2,910,001 | 4,583,168 |

The first table averages all scheduled jobs, including refused cohorts. Totals in
the second table sum five jobs. The 2m native cap applies to each job, not this sum.
All values are measured SDK gas in discarded-state replay, not exact gas reported
by mainnet events. A completed cohort means no scheduled-job error; it need not fill.

Early refusals make all-sample averages artificially cheap. On the **52 cohorts
all three versions complete**, the equal-work comparison is:

| Version | Average job gas | Maximum job gas | Average cohort gas |
| --- | ---: | ---: | ---: |
| Current deployed | 1,510,831 | 1,886,221 | 7,554,153 |
| Direct reads, cap 17 | 530,181 | 1,621,005 | 2,650,903 |
| Direct reads, uncapped | 530,181 | 1,621,005 | 2,650,903 |

That is about **64.9% lower average gas** for equivalent completed work. Removing
the cap adds the previously refused work, explaining its higher overall average.
The uncapped peak is 195,541 gas below 2m (9.78% headroom in this corpus).
The corpus is not a gas bound for every possible queue/book state.

The deployed version has four refused states: three pool-bound and one predating
the existing ETH.THOR fix. The new capped version clears the ETH.THOR refusal but
still refuses three pool-bound states. The uncapped version clears all four,
preserves every completed capped/deployed financial result, and settles profitable
lots in two additional states (28529895 and 28529964), retaining 5 and 6 satoshis.
All actor hedge ledgers and owned native queues reconcile. No-certified-lot results
are not proofs of economic completeness.

Each sequence starts at committed H, invokes public FIN Arb in H+1 and executes
real native EndBlocks through H+2, without later signed user transactions. These
are counterfactual gas/settlement results. Only the arb bytecode is overridden;
full native queues, pools, backing, funding, policies and scheduler behavior remain.
Seven parent observations per scenario remain unchanged. Requests perform no
privileged policy changes, invented funding, queue clearing or broadcasts.

## Validation and artifacts

449 workspace tests pass (three existing network tests remain ignored), five
KV tests pass for each candidate mode, and 95 native named test cases pass with
zero skips. Formatting and both Clippy configurations pass. The final rebuild is
byte-identical to the measured uncapped WASM. Native source parity checks pass.
The dedicated node remains synced with native validation unchanged.

Compressed WASMs, full replay requests/results, per-case gas, raw statistics,
source fingerprints and sanitized quality logs are included. Git authorship is
retained; tracked/shared contents and encoded/compressed payloads contain no local
user paths. Historical evidence remains intact.

The KV builds require a THORNode CustomQuery point-read binding before deployment.
The local binding stays confined to discarded simulation contexts. Stock THORNode
continues to use the default contract build. Native codecs remain pinned to the
deployed THORNode 3.21.0 / SDK 0.53 profile. No contract is deployed or pushed.

Reproduce from the sim repository using the retained heights in results.json:

```
python3 scripts/replay-live-arb-history.py --wasm OUTPUT/deployed.wasm --heights HEIGHTS --repeat 2 --output OUTPUT/deployed
python3 scripts/replay-live-arb-history.py --wasm OUTPUT/direct-17.wasm --heights HEIGHTS --repeat 2 --output OUTPUT/direct-17
python3 scripts/replay-live-arb-history.py --wasm OUTPUT/direct-unlimited.wasm --heights HEIGHTS --repeat 2 --output OUTPUT/direct-unlimited
python3 examples/cosmos-kv-threeway-2026-11-04/verify.py
```
