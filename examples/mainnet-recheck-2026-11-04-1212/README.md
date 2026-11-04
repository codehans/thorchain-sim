# Mainnet arb recheck through 12:12 UTC

This continues the previous observation through height 28529567. The new window
is heights **28529568–28529966**, ending **2026-11-04 12:12:04 UTC**. The local
mainnet node was caught up. Arb still uses **code 210**, SHA256
`ee08be2a05b817bfdd1685180fd1664d7ce4f4fc9ad43dbb86011e7e5395706e`.
The subsequent local native trade ticker validation fix is not deployed.

Of **50 new public FIN Arb calls**, **26 complete all five scheduled jobs** and
**24 refuse preparation with `prepared pool bound`**. Each refusal causes three
later `prepared cohort mismatch` messages: 96 error lines represent 24 primary
failures. All 22 cranks from height 28529881 at 12:03:28 through height 28529964
at 12:11:51 hit this bound. There are no new out-of-gas errors, ETH.THOR format
errors, FIN arb lots, actor native swap legs or native receipts. Actor balances
remain 1,000,000 BTC atoms and 50,000,000,000 TRON USDT atoms; pending hedges are
zero. Since code 210 migration, 108 calls comprise 81 complete cohorts and 27
preparation refusals, without a settled arb.

The 17-pool bound covers the union of the FIN route and relevant native queue
routes. It protects four preparation jobs with pool spans 2/5/5/5, followed by
one FIN job, under the native 2,000,000 gas per-job cap. Needing an eighteenth
pool rejects the entire attempt before quoting, including when the extra pool
belongs to unrelated queue traffic. A successful public crank or FIN scheduled
job alone does not establish that preparation or opportunity assessment ran.
The refusal is an execution-availability limitation, not a finding of no profit.

## Discarded-state checks

All 50 new crank states were tested with both objectives, twice each: **200
deterministic counterfactuals**. The runtime replacement is byte-identical to the
downloaded deployed code. Full native queue, funding, backing, policy, FIN and
swap code, and scheduler limits are retained. No transactions were broadcast.

At 28 committed states both objectives complete without selecting a lot. In all
28, read-only diagnostics using the same sealed quote continuation return five
coarse and six refinement candidates. These cases reach pricing; they are not
merely missing quotes. At 22 states both objectives refuse on the pool bound.
Maximum scheduled job gas is **1,894,746**, and first-job pool-bound refusals use
642,210–665,368 gas. These are simulation measurements, not exact gas measured
from committed mainnet scheduler events.

The scenarios start from committed state H and run native EndBlocks H+1/H+2,
without reconstructing later signed transactions or BeginBlock. In particular,
live refusals at 28529676 and 28529680 complete without a lot in their later-state
counterfactuals. Seven parent observations per state remain unchanged. Both
objectives and repeats agree on the absence of fills and actor balance changes.
Bounded probes do not establish that no profitable size exists outside the
search or that a rejected original EndBlock contained no opportunity.

The actionable finding is now a recurring pool-budget refusal. The next
algorithm work should validate either a larger preparation budget within native
limits or a smaller sufficient set of fresh facts. Simply ignoring unrelated
queue routes needs a settlement argument because global priority, capacity and
shared backing can depend on them. Contract logic was not changed or deployed
for this recheck.

`observations.json.gz` retains the complete incremental scan and runtime errors.
`blocks.jsonl.xz` contains raw block/results for all 50 new crank blocks and the
window boundaries. `replays.jsonl.xz`, `parents.json.gz` and
`quote-diagnostics.json.gz` retain discarded execution and read-only diagnostics.
Run `python3 examples/mainnet-recheck-2026-11-04-1212/verify.py` to check the
recorded counts, determinism, parent invariance, gas, checksums and path privacy.
