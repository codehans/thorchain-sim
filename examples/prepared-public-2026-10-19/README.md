# Genuine prepared-public native execution and pool stability

The final candidate FIN and actor pass all twelve prepared-public controls in
**both pinned native profiles**. Code is genuinely stored and instantiated,
and the actor checks FIN's real CodeInfo checksum. There are no address WASM
overrides, fabricated metadata or changes to native consensus handlers.
Native gas remains 2,000,000 per scheduled job and ten jobs per height.

The actual public FIN Arb appends four bounded fact jobs followed by FIN's own
arb, through contract calls and scheduler replies. A pair of real consecutive
EndBlocks respects each native profile's After=0 rule: next height on mainnet,
same height on development. One shared-pool FIN fills; the second request's
five jobs remain real but its route collision cannot create a second hedge.

The twelve controls per profile cover:

- One public request and its exact four chunk indexes followed by FIN.
- Two public requests sharing a protected route, with only one fill.
- Wrong true FIN checksum and impure FIN configuration. The final FIN rejects
  obsolete external arb providers/arb commits during configuration, with an
  unchanged-state assertion on that failed sudo; the actor also independently
  checks the roster and checksum.
- Missing chunk, failed chunk and atomic registration overflow. The first two
  cannot pay an arb or lose actor funds; an attempted third five-job request
  rolls back its complete transaction while the earlier ten slots remain.
- Every Pool KV byte unchanged through the actual native scheduler, followed
  by actual native queue settlement that changes the pool and restores the
  actor's secured BTC principal with positive retained RUNE.
- Both provider fee recipient and FIN fee_address equal the **real SDK
  THORCHAIN module address**, with nonzero and zero fees. All four requests
  reject before scheduling a job.

The Pool digest is length-delimited SHA-256 of every native Pool key/value,
not selected query fields. It is captured immediately before the genuine
SchedulerKeeper.ExecuteSchedule and immediately after all five jobs, before
either native swap manager. The digest is identical, while fee balances and
the native queue change. Running the genuine regular and advanced queue
managers then changes that digest, clears the admitted hedge and credits the
expected secured principal. Every parent application KV digest remains
unchanged because these executions use an uncommitted outer cache.

This is a fabricated funded test state. It is source-regression evidence for
the restricted attested cohort, not a proof about arbitrary contracts or a
historical full block. The separate [native memoless counterexample](../prepared-fee-routing-2026-10-19/README.md)
explains why the module recipient must be excluded. The
[full retained-state benchmark](../../benchmarks/endblock-certified-2026-10-19/README.md)
records real-book gas and economic outcomes under explicit counterfactual
funding/governance assumptions.

The [mainnet log](mainnet.log), [development log](develop.log) and deterministic
compressed [raw responses](raw/) preserve job order, actual native queues,
bank balances, failed-request messages and matching Pool hashes. Artifact and
evidence checksums are in [PROVENANCE.json](PROVENANCE.json). The mirrored
fixtures are [mainnet](../../mainnet/thornode/app/simulation_prepared_native_test.go)
and [development](../../thornode/app/simulation_prepared_native_test.go).

Reproduce from either native THORNode directory with the matching version and
commit linker flags from Makefile, the exact recorded artifacts and:

```sh
GOPROXY=off GOTOOLCHAIN=go1.26.9 \
RUJIRA_FIN_WASM=/absolute/final-optimized-fin.wasm \
RUJIRA_ARB_WASM=/absolute/final-actor.wasm \
RUJIRA_PREPARED_FEE_GUARDS=1 \
RUJIRA_PREPARED_RESULT=/private/tmp/prepared-public \
go test -ldflags 'MATCHING_VERSION_AND_COMMIT_FLAGS' \
  ./app -run '^TestSimulationPrepared' -count=1 -v
```

The final FIN uses Binaryen123 -Oz after Rust1.81's wasm profile; both VM
limits remain enforced. The included native fee-routing test has three
additional controls and needs no candidate WASM.
