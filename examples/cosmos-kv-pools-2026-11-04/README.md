# Direct Cosmos KV pool loading experiment

The simulator-only CustomQuery binding reads one metered persistent Cosmos KV
key and returns its raw bytes. It is enabled only in discarded simulation
contexts. Normal committed execution uses the original unsupported-custom-query
response. The local mainnet nonvalidator was restarted with this binding and
remains caught up; no database, configuration or keys were replaced.

Both artifacts are full arb contracts with experimental compile features. The
`sim-kv-assume-no-halt` loader reads the raw Pool and assumes its derived halt
flag is false. The `sim-kv-pools` loader computes the full native Pool halt flag.
Other queue, policy, inventory, admission and settlement gates remain intact.
No mainnet artifact was published or transaction broadcast. The existing
17-pool preparation bound and four fact-job allocation are retained to isolate
the loading comparison; removing that bound is not part of this experiment.

## Measured gas at retained height 28529669

| Pool loading mode | Cold single pool, complete WASM query | All 17, complete WASM query | Per pool above shared entry cost |
| --- | ---: | ---: | ---: |
| Assume no derived halt | 8,447–8,918 | 39,065 | 1,894.2 average |
| Full halt validation | 17,314–19,064 | 88,644 | 4,810.6 average |

An empty profile query costs 6,864 gas. BTC.BTC costs 8,588
cold without the derived halt checks and 17,456 with them. ETH.USDT costs 8,874
and 19,005 respectively. Per-pool cold totals and ordered batch marginal costs
are in `per-pool-gas.csv`; marginals include each added pool's contract work and
output serialization. Native KV trace costs are nested within these WASM totals
and must not be added again. The previous native Pool handlers alone consume
5,406,710 gas for these 17 pools, excluding surrounding WASM decoding.

For a cold ETH.USDT load, the exact native KV reads are:

| Key | SDK gas | Reuse scope |
| --- | ---: | --- |
| `mimir//HALTTRADING` | 1,054 | cohort global |
| `mimir//HALTCHAINGLOBAL` | 1,066 | cohort global |
| `mimir//NODEPAUSECHAINGLOBAL` | 1,096 | cohort global |
| `ragnarokHeight//` | 1,048 | cohort global |
| `mimir//HALTETHTRADING` | 1,063 | chain |
| `mimir//SOLVENCYHALTETHCHAIN` | 1,081 | chain |
| `mimir//HALTETHCHAIN` | 1,057 | chain |
| `mimir//RAGNAROK-ETH-ETH` | 1,069 | chain |
| `pool//ETH.USDT-0XDAC17F958D2EE523A2206206994597C13D831EC7` | 1,546 | pool |
| `mimir//RAGNAROK-ETH-USDT-0XDAC17F958D2EE523A2206206994597C13D831EC7` | 1,201 | pool |

All 17 full-check loads issue 60 unique native reads: 17 Pool records, four
shared global values, 21 chain halt flags, seven chain gas-asset Ragnarok flags
and 11 additional asset Ragnarok flags. No key is read twice in the batch.
Global and chain true/false decisions are reused inside the same cohort; a
cached global halt rejects all future pool evaluations without another read.
Caches are scoped to both height and cohort nonce and are refreshed for a new
cohort. They must not be shared across arbitrary pool/policy-writing messages.

## Halt parity and check ordering

The full candidate matches the existing native Pool endpoint on all 56 inspected
L1/native pool records: 28 halted and 28 clear. Twenty are Staged. Among the 36
Available pools, another eight are blocked by `HaltBSCTrading` (six pools),
`HaltGAIATrading` (one) or `HaltSOLTrading` (one). No global or Ragnarok flag
causes an additional refusal in this snapshot. This measures one retained
state, not the probability distribution of future governance/emergency actions.

Recommended ordering considers both likelihood and sharing:

1. Apply already cached positive global/chain decisions first, with no IO.
2. Resolve global flags once per cohort, then reuse the result for every pool.
   The measured candidate checks HaltTrading, HaltChainGlobal,
   NodePauseChainGlobal, then the global Ragnarok height. There is no measured
   frequency evidence to rank those four rare flags against one another.
3. For a pool known to have been Available when queued, check HaltCHAINTrading
   first among uncached chain flags: it was the only active chain halt cause
   in this sample. Then check solvency halt, chain halt and gas-asset Ragnarok,
   caching the chain result. This permits rejecting a halted chain before
   reading any of its Pool records.
4. Read the Pool and reject non-Available status immediately, then check asset
   Ragnarok if it was not already checked as that chain's gas asset.
   For broad scans containing arbitrary staged pools, status is the most common
   observed rejection (20/56), so reading status before uncached chain flags
   is a reasonable cold-load alternative. Batch sharing can favor the measured
   chain-first order because it avoids all Pool reads for a halted chain.

Use the validated candidate. Removing its checks saves only 49,579 gas across
17 pools, while the direct binding already removes the expensive native Pool
endpoint. The native KV Pool read is about 1.3–1.6k gas here; the complete
halt-aware operation is about 4.8k per pool after amortizing the shared entry
cost, or 5.2k including that cost.

## Execution and validation

The 146 profile scenarios are deterministic repeats. The 36 two-EndBlock
counterfactuals cover three retained committed states, both objectives, twice,
for the default, no-halt and validated artifacts. Both candidates preserve all
12 default financial outcomes, including the positive control at 28528628
(retaining ten BTC atoms); none leaves a native/ledger hedge or actor loss.
The maximum scheduled job is 1,622,347 gas for the validated candidate and
1,622,341 for the no-halt candidate. At 28529669 the five-job totals are
7,892,549 default, 2,537,008 no-halt and 2,649,391 validated. These are
counterfactual replay gas numbers, not published gas from original mainnet jobs.

The Rust workspace passes 445 tests with three existing network-dependent
ignores; three experimental cache tests pass. Workspace and experimental-feature
Clippy pass. The correctly versioned/tagged native suite reports 87 named PASS
cases with zero skips, including global/chain/asset/gas-asset halt parity,
height boundaries and simulation isolation. Native source hashes and public
TSS metadata checks pass. Native fixtures permitting deployment are synthetic;
replays retain real deployment policy, funding, queue, backing and halts.

Parent verification pins individual raw KV reads to height 28529669. The node's
store-prefix `subspace` RPC returned live values despite the historical height,
so it is used only to discover key names. The 56 records are the discovered
names that exist at the retained height; no claim of historical key-set
completeness is made. Every benchmark value, native reference and contract load
uses the retained context. Before/after pinned values are identical. Replay
parent checks separately retain the seven original native observations.

## Reproduction and evidence

Build candidate WASMs with the optional third feature argument of
`scripts/build-arb-candidate.sh`: `sim-kv-assume-no-halt` and `sim-kv-pools`.
Run `scripts/benchmark-cosmos-kv-pools.py --no-halt PATH --validated PATH
--output DIRECTORY`. The script requires the running simulator with this
binding and defaults to retained height 28529669. The default artifact is a
fresh normal build, and the two candidate artifacts are experimental only.

`profiles.jsonl.xz` retains requests, native references, custom KV traces and
full WASM gas. `endblock-replays.jsonl.xz` retains all 36 executions;
`parents.json.gz` and `replay-parents.json.gz` retain invariant observations.
The CSV files expose cold/marginal pool costs and every individual cold-check
KV read. Candidate artifacts, sanitized quality logs, source hashes and
`SHA256SUMS` are included. Run this directory's `verify.py` to check the evidence.
