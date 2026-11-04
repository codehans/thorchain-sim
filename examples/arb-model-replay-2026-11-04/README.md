# Bounded native queue model: historical replay

The replacement actor settles profitable arbitrage in **8 of 64 sampled
post-crank states**, through the deployed public FIN Arb path. Both caller
objectives were run twice at every state: **256 scenarios, 32 successful
settlements, 224 cases with no certified profitable lot, zero scheduled job
errors**. Repeated native results match after excluding elapsed timings and
diagnostics.

The highest scheduled job used **1,937,218 / 2,000,000 gas**, leaving 62,782 gas
(3.14%). Every accepted hedge settled through two actual native swap legs;
the actor lost neither asset, and its hedge ledger was clear after reconciliation
in the following block. Seven parent observations at each of the 64 heights
were unchanged after the discarded simulations. The node database was not
advanced by these requests.

## What changed

The old actor refused every audited crank before pricing: 27 exceeded its raw
queue bound and 37 contained an opaque market that could finish. The new actor
distinguishes raw discovery rows from eligible native executions. It matches
the deployed streaming progress, limit eligibility, fee priority and transaction
ID/index ordering, then certifies a first-iteration slot for its own hedge.
Foreign withdrawals and failures widen pool bounds rather than inventing
account balances. Unknown settlement effects reject affected predecessor
routes; unsafe discovery settlement still refuses the cohort.

Queries and scoring are shared within authenticated same-height facts. Four
fact jobs spread up to 17 pool reads as 2/5/5/5; a five-read final job defers
scoring to the first quote query. Receipt validation still checks the complete
fresh queue, real backing and bank funds. Route claims, FIN's bounded book
reads and its bounded probe work remain enforced. Quote sizing remains in
the actor during EndBlock.

The 56 states without a fill are not proof of zero available profit. Read-only
diagnostics reuse each first quote's exact continuation: 48 states returned
priced probes but FIN selected no profitable lot; 8 returned no priced probe.
Conservative bounds and the bounded search can still miss opportunities.

## Bytecode and checks

The optimized actor is a build of contract commit
`e7d28b99`'s source; the exact full commit is
recorded in `results.json`. Its SHA-256 is
`0d3c924c79da3c7a9ca45998f084295e4685aa2c3c3896cadb2f73f608460e3b`.
Two builds with Rust 1.81.0 and Binaryen 123 `-Oz` produced identical bytes.
`CONTRACT_SOURCES.sha256` binds the current workspace's Rust/manifests/lockfile;
the verifier can compare them with a local checkout. FIN and swap retain their
deployed bytecode. Only the actor address is overridden in the historical runs.

Workspace tests: 432 passed, zero failed, three existing network tests ignored.
Formatting and workspace Clippy with warnings denied passed. The native
`TestSimulation` run passed all 59 test names (53 leaf cases), without skips,
using mainnet tags, release 3.21.0 and the final actor bytes. These native
fixtures are separate synthetic controls, including real deployment-policy
refusal; their fixture policy is not applied to historical states.

Kani 0.68.0 / CBMC 6.11.0 verified ten kernel harnesses, covering route claims,
funded inventory, fact progress/spans, and the correlated optional-predecessor
capacity certificate within 128 entries. This does **not** formally verify the
whole native financial model or prove economic completeness. Logs and the
kernel source record are included or referenced in `quality-gates.json`.

## Replay scope

Each request starts from the complete retained committed **post-crank state H**.
It calls public FIN Arb at H+1 and executes consecutive native EndBlocks at H+1
and H+2, using those actual historical block timestamps. The second step calls
public AssertHedges to reconcile maturity. It preserves the complete real queue,
pools, backing, balances, Mimir/halts, native permissions and scheduler limits.
No balances are created, no queues or debt are cleared, no policy is changed,
and nothing is broadcast or committed.

This is a counterfactual opportunity test. It does not run BeginBlock or the
later signed block transactions, and it does not reconstruct the original
pre-EndBlock state at H. It demonstrates profitable executable opportunities
from those historical committed states, under the new actor. The native source
is the deployed 3.21.0 commit `31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5`.

## Reproduce

From the sim repository, with retained historical state on the local node:

```sh
scripts/build-arb-candidate.sh ../rujira /tmp/arb-replay.wasm
scripts/replay-live-arb-history.py --wasm /tmp/arb-replay.wasm \
  --output .data/reproduced-arb --repeat 2
scripts/inspect-arb-replay-quotes.py --replays .data/reproduced-arb \
  --wasm /tmp/arb-replay.wasm --output .data/reproduced-quotes.json
python3 examples/arb-model-replay-2026-11-04/verify.py --contracts ../rujira
```

Use an offline Cargo cache containing the locked dependencies via `CARGO_HOME`.
The build helper normalizes local paths and uses the pinned optimizer. It requires
a new output filename. The evidence verifier needs only Python's standard library
and can run without a node; omit `--contracts` to verify the bundled evidence.

`summary.json` contains every outcome; `replays.jsonl.xz` holds all native results,
requests and parent-before observations; `parent-after.json.gz` holds their
unchanged counterparts. `quote-diagnostics.json.gz` records priced no-fill
probes. `SHA256SUMS` and `verify.py` check the evidence, encoded/compressed path
privacy, bytecode, fills, gas bounds, repeat determinism and source manifest.
