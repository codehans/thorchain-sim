# bRUNE native gas comparison

This optional suite runs the same synthetic bRUNE/RUNE FIN market with deployed and candidate bRUNE Wasm on one configured THORNode runtime. It does not broadcast transactions. The current benchmark covers 19 cases.

The manifest has `baseline` and `candidate` objects. Each needs a descriptive `source` and `brune` and `fin` objects with absolute `path` and expected `sha256`. Use the same FIN Wasm on both sides when measuring a bRUNE change; the runner rejects different FIN hashes. Store the manifest and Wasm outside the Git tree.

```bash
python3 scripts/configured.py build --source /absolute/thornode-private-checkout \
  --post-build python3 benchmarks/rujira-contract-gas/brune.py \
  --version 3.22.0 /absolute/brune-inputs.json /absolute/new-results-directory
```

Set `--version` to the version selected by `SIM_CONFIG.json`. The runner rejects a mismatch. It compiles the fixture into the temporary simulator checkout through a Go overlay, repeats each build twice, records exact source and Wasm hashes, and compares gas and economic outcomes. A changed outcome exits with code 2 for review.

| Workload | What the fixture checks |
| --- | --- |
| FIN maker buys and sells | 1 and 69 registered nodes, one and many bid tiers, 32 buys, active-node sale, and sales around a modeled bond return. |
| bRUNE queried but not selected | A better fixed order fills 1 or 32 trades. The burst runs with the maker enabled or disabled, and across one or 32 block heights. It checks that bRUNE does not mint or bond. Sum and peak per-trade gas show both block concentration and marginal quote cost. |
| Native bond return | After a real native BOND through a FIN buy, a Standby node's operator sends LEAVE and then UNBOND for the bRUNE provider through THORNode's handlers. The fixture checks that bRUNE receives RUNE, that the node bond falls to zero, and that a later FIN sale executes. It records native handler gas separately. |
| Revenue backlog | A funded bRUNE maker receives surplus RUNE, recognizes it on a normal FIN trade, waits the configured smear period without trades, then distributes matured rewards on the next trade. It records recognition and payment gas, pending balances and the staking recipient's RUNE gain. |

The LEAVE and UNBOND case measures the native return path for a Standby node without a retiring vault. It does not run the full validator churn or outbound signing process. All nodes, orders, balances and block times are synthetic. Record dated results, runtime limitations and review decisions in security-reports/performance.
