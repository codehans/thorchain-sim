# First live observations of arb code 210

Through block **28529567**, at **2026-11-04 11:31:24 UTC**, there are 58 public
FIN Arb calls after the migration at 28529330. Of these, 55 complete all four
fact jobs and the FIN job. There are no actor native swaps, FIN arb lots,
remaining ledger hedges or actor balance changes. Successful native jobs
complete under the enforced 2,000,000 gas cap; their exact gas is not published
in mainnet scheduler events.

Three cohorts refuse preparation:

| Height | Primary refusal |
| --- | --- |
| 28529393 | `prepared pool bound` |
| 28529440 | `prepared pool bound` |
| 28529466 | `noncanonical envelope asset` |

The other three fact jobs in each failed cohort then report a cohort mismatch.
Those are consequences of the first refusal, rather than nine independent
causes. No post-migration out-of-gas error was observed in this window. The
monitor filters earlier errors from the previous deployed code.

## Confirmed native-asset compatibility gap

At height 28529466 an unrelated ETH.THOR trade has this source asset:

```json
{
  "chain": "ETH",
  "symbol": "THOR-0XA5F2211B9B8170F694421F2046281775E8468044",
  "ticker": "THOR-0XA5F2211B9B8170F694421F2046281775E8468044",
  "trade": true
}
```

The contract's `queue_envelope::canonical` requires the ticker to equal the
symbol prefix before the first hyphen, which would be `THOR`. This row instead
carries the full symbol in its ticker. The predicate rejects the native queue
and the whole BTC/USDT arb attempt before quotes are calculated.

THORNode executes this same trade at heights 28529466 and 28529467, then pays
91,520,324,054 RUNE atoms on completion. Its native ID is
`BB90ADC87C5392573C7421A9C6065C7AD2894FD991D2FE95FA02EE3F674C8116`.
This is an actual native queue representation that the contract cannot model;
it is not evidence of a THORNode execution failure. The FIN crank which is
blocked at 28529466 is transaction
`0441CAF854850624EBEDF0AB4592C0FF9C419CA0838E40A1858082C064B4AED1`.

Both objectives reproduce the same primary refusal deterministically, twice
each, from committed state 28529466 with the deployed code and no runtime code
override. The first fact job uses 453,910 gas in these discarded replays, so
this reproduced failure is unrelated to the gas cap. Seven parent observations
remain unchanged. These counterfactuals execute at H+1/H+2 without replaying
later signed transactions; their gas numbers are not exact measurements of the
original mainnet execution.

The next compatibility change should align asset validation with the deployed
native identity and ticker behavior, including checking any ticker-dependent
fee, routing and settlement paths, and add this native row to the regression
corpus. Contract logic has not been modified or redeployed by this monitor.

## Scope of the conclusion

The gas optimization is working for the 55 completed live cohorts. There are
also two pool-count refusals and one concrete asset-format refusal. The latter
demonstrates an opportunity-assessment gap: an unrelated native trade can make
the contract skip this pair. It does **not** establish that the skipped block
contained profitable BTC/USDT arbitrage. The observation window is approximately
24 minutes; a complete economic explanation for the zero-fill period is still
unestablished. There are no observed actor losses or stuck hedges.

The deployed arb SHA256 exactly matches the tested optimized artifact
`ee08be2a05b817bfdd1685180fd1664d7ce4f4fc9ad43dbb86011e7e5395706e`.
The simulator remains on native deployed source
`31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5`. All evidence is read-only or
discarded-state simulation, with complete real queues, funding, backing and
policy retained. No transactions were broadcast.

`observations.json.gz` contains the incremental live observations and filtered
runtime errors. `blocks.jsonl.xz` retains raw block/results for the migration,
control execution, refusals and native trade completion. Queue protobufs and
native events retain the exact asset representation. `replays.jsonl.xz` and
`replay-observations.json.gz` retain the four discarded reproductions and their
parent observations. `SHA256SUMS` covers the evidence files.
