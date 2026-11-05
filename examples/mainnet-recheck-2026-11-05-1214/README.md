# Live mainnet recheck — 2026-11-05 12:14 UTC

No additional FIN lot, arb receipt, or actor native swap leg was observed between height 28531666 (2026-11-04 15:05 UTC) and **28544072 (2026-11-05 12:14:05 UTC)**. The caught-up node still observes arb code 210 with the tested bytecode checksum.

There were **2288 additional public FIN Arb calls** and **2283 scheduled five-job cohorts**. Of these cohorts, 135 completed all five jobs without a committed fill; 1250 hit the 17-pool bound; 850 exhausted gas in fact preparation; 30 completed fact preparation but exhausted gas in the FIN job; and 18 hit other queue validation refusals (9 noncanonical envelope asset and 9 unbounded native discovery settlement). The failed fact cohorts produced 6354 consequential cohort-mismatch errors, which are not additional independent attempts. Five public calls added no cohort. Exact per-job gas is not exposed by committed events; exhaustion descriptors come from the synced native node diagnostics. Some panic heights use log context.

The single settlement recorded yesterday remains the only live fill. The actor retains its 3-satoshi gain, has no actor-owned swap queued, and covers all maturity floors. One bookkeeping entry still names the already-settled receipt. The 260000000000 TCY atoms are the external funding transfer previously observed at height 28531931, not arbitrage proceeds.

The no-fill result includes execution failures and does not establish that no profitable opportunity existed. No state-changing transaction, policy override, contract change, or counterfactual replay was used. The remaining gas failures must be assessed against the actual live bytecode and native settlement path; the experimental local KV implementation is not deployed.

Evidence includes all new block observations, normalized native diagnostics, pinned-height queue/balance/ledger state, and representative committed block/results. Run `python3 verify.py` in this directory to verify counts, integrity and compressed/encoded privacy.
