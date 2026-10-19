# Full-state live-book simulation

The later [certified EndBlock report](../../benchmarks/endblock-certified-2026-10-19/README.md) completes this retained real-book scenario with the final attested four-fact-job plus FIN execution model, while preserving the genuine halt and discarded-setup assumptions. The historical unprepared failures and native query measurements below remain valid for their recorded artifacts.

The dedicated release node replayed actual `thorchain-1` consensus and serves retained committed height 28,308,739. These experiments use that complete application state, its real 47-entry native queue and existing BTC/RUNE FIN book. They are separate from the funded synthetic native corpus. Nothing is broadcast.

The genuine policy case fails at native code upload with `wasm halted: unauthorized`: `HaltWasmGlobal=1`. The simulator applies the actual native WASM manager, deployer policy and permissions. The old provider also retains its real debt; no migration or storage edit clears it.

The explicitly counterfactual cases assume `HaltWasmGlobal=0` only inside discarded state, instantiate a fresh actor using a real authorized deployer, configure the existing FIN provider roster through native sudo and transfer existing funds from two public accounts. The sources lose exactly 50,000,000,000 RUNE base units and 300,000 secured BTC units in the child; no balances are minted. Selected caller identities and sudo are hypothetical, without signed ante or any claim of control over those accounts. The fresh actor uses its ordinary address and ordinary native fee floor. Queues, liquidity, orders and old-provider debt remain real.

The fresh `6b9a9660` actor and FIN build yields zero FIN fills. The real book exhausts the two-million-gas scheduler budget before its first provider query. The actor funds remain intact and no hedge is admitted. A direct six-probe actor quote, outside the scheduler's smaller meter, consumes **5,107,333 SDK gas**. Its real native Network query consumes **4,505,694**; BTC Pool consumes **338,980** and SwapQueue **93,881**. A returned quote under the larger diagnostic meter does not establish executable native-job coverage.

| Native query, unchanged production allowlist | Native SDK gas | Response bytes |
| --- | ---: | ---: |
| Network | 4,505,694 | 193 |
| Individual relevant Pool | 336,234–340,681 | 240–296 |
| SwapQueue in direct actor quote | 93,881 | 26,169 |
| Pools bulk query | rejected | 0 |

`NATIVE_QUERY_COSTS.json` contains all 12 pool measurements, request/response sizes and the exact bulk-query denial. These pure native probes run under the genuine halted policy, through the same WASMD query handler and allowlist available to contracts. Probe totals include 1,000 gas for checking the existing contract; the nested native trace excludes it. Network and BTC native traces exactly match the actor query. Both probe runs return identical outcomes and gas. Even nine individual pool reads exceed three million gas before other work; the rejected bulk query is no optimization path.

The later production reserve-sum FIN build `a94875e6` removes the pre-provider book traversal bottleneck without disabling internal matching. Paired with the same actor, it reaches `ArbQuotes` after about 169,000 gas, then exhausts the job inside the real Network query. Both repetitions consume 2,010,406 metered gas and roll back with no hedge or claim. The provider query uses the remaining 1,841,478 gas; its Network read panics after consuming 1,338,361. The full unrestricted diagnostic query still requires 4,505,694 gas for Network alone. These repeated failures are retained under `raw/reserve-cap-a94875e6/`.

Diagnostic FIN variants isolate the earlier book cost. Skipping internal matching alone still exhausts gas before the provider. Replacing exhaustive capacity traversal with bank caps reaches the actor; both variants then exhaust gas inside its expensive query. These variants change semantics for diagnosis and are not production optimizations or successful arbs. Their exact requests, failures and gas remain in `raw/`.

The source accounts, FIN configuration and old-provider balances were requeried at the same retained height after all experiments and remain identical. The newly instantiated actor is absent from the parent. Original raw queue, pool and Asgard responses also match their captured SHA-256 bytes. `PROVENANCE.json` records these checks, artifact hashes and every saved response; large responses are losslessly gzip compressed. All-store unchanged-state assertions are additionally enforced by the synthetic application tests.

Reproduce the pure probes with the running private simulator:

```sh
python3 scripts/request.py examples/live-book-28308739/raw/pool-probe-request.json \
  --height 28308739 --output /tmp/pool-costs.json
```

For the full counterfactual, copy `raw/fresh-6b9a9660/request.json`, replace the absolute artifact paths with local files matching the recorded hashes, and add `--endblock`. Use `quote-request.json` without `--endblock` for the direct quote. The retained height must still exist locally. The original requests, halt failure and diagnostic variants remain explicit; none removes queues or fabricates liquidity to force a fill. These are selected EndBlock scenarios, not complete historical BeginBlock/signed-transaction reconstructions.

The final paired settlement-callback build retains the genuine halt rejection. With the same explicit hypothetical policy and existing-bank funding, both real-book repetitions still exhaust the native job inside Network at **2,011,548 gas**. The provider query consumes 1,841,478 gas, and the unrestricted diagnostic quote remains 5,107,333 gas. No hedge or route claim commits. The callback changes improve the separate synthetic core corpus; they do not resolve this native query cost. Source-bank balances, FIN configuration, old-provider balances and original raw queue/pools/Asgard responses were all requeried at the same height after the callback experiments and remain unchanged; the new actor is absent from the parent. Exact requests and repeated failures are under `raw/final-settlement/`.
