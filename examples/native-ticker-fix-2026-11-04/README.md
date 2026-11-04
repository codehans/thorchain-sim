# Native trade ticker compatibility fix

The arb now accepts a trade asset's ordinary short ticker or its full symbol,
including the captured ETH.THOR row from block 28529466. Original fields remain
in the authenticated queue; there is no ticker normalization. Other asset
validation, owned receipt validation, work limits and fresh EndBlock queries
remain unchanged.

The deployed native source also compares ticker in stable-anchor membership
and limit-order discovery. The model preserves those distinctions: alternate
tickers use the native trade fee floor and are excluded from native limit
discovery when they do not match the registered pool asset. Market discovery
and trade-account keys use the chain/symbol string key. The native parity test
covers both ticker forms on both legs, account/pool identity, fees and limit
eligibility. Its stable-pair fee vectors are 39,994 for two short tickers and
198 for each alternate-ticker combination under the specified fixture policy.

The previously rejected full native state at 28529466 now completes all five
jobs, reaches both six-probe quote rounds, and selects no certified profitable
lot for either objective. Peak scheduled gas is 1,869,700. This is a discarded
H+1/H+2 counterfactual with actual historical timestamps, complete native queue
and real funding/policy/backing. It is not a reconstruction of later signed
transactions or proof of economic completeness.

`results.json` records the final artifact, gates and historical comparison.
`replays.jsonl.xz` retains the 264 requests/results, and `parents.json.xz` retains
post-run parent observations. Repeated runs are deterministic, balances and
queue progress reconcile, and the earlier 256 financial outcomes remain
unchanged. `SHA256SUMS` covers the saved evidence.

Native parity runs against deployed source 31bc1ae3. Unrelated upstream test
imports of private TSS phase constants were redirected through a temporary Go
overlay to `common/tssmeta`, whose public constants match the pinned source as
checked by `scripts/public-tss-metadata.py --profile mainnet --check`. Production
THORNode code is unchanged. Contract changes and the optimized artifact are
committed separately; no migration or broadcast was performed.
