# Prepared fee transfers must exclude the THORCHAIN module

The actual native message router confirms a bank fee can mutate a pool when
its recipient is the THORCHAIN module. In both pinned native profiles, a RUNE
`MsgSend` of **1,000,000,023** base units with **no outer transaction memo**
resolves pre-existing memoless reference `23` into `+:ETH.ETH`. The real deposit
and AddLiquidity handlers raise the ETH pool's RUNE depth from **10,000,000,000**
to **11,000,000,023**, without adding a swap. A fee sent to an ordinary account
leaves the pool unchanged; a send to the Asgard module is rejected. All three
controls pass in [mainnet.log](mainnet.log) and [develop.log](develop.log).

This is a synthetic native routing counterexample, not historical mainnet
activity. The fixture fabricates the pool, funded sender and earlier valid
reference. Each case runs inside a discarded parent cache and verifies every
parent application KV store is unchanged. It invokes the actual app
`MsgServiceRouter` for `cosmos.bank.v1beta1.MsgSend`; it does not directly write
the post-transfer pool or substitute a deposit implementation.

The test is [mainnet/thornode/app/simulation_prepared_fee_test.go](../../mainnet/thornode/app/simulation_prepared_fee_test.go),
mirrored in [thornode/app/simulation_prepared_fee_test.go](../../thornode/app/simulation_prepared_fee_test.go).
The native route is:

1. CosmWasm `handler_plugin_encoders.go::EncodeBankMsg` produces SDK `MsgSend`;
   `handler_plugin.go::SDKMessageHandler.handleSdkMessage` uses the app router.
2. `app/app.go` installs `NewBankSendHandler(NewSendHandler(mgrs))` as the
   custom bank message service. `handler_send.go::MsgSendValidate` permits the
   THORCHAIN module specifically and rejects other network modules.
3. `MsgSendHandle` sends that module destination to `DepositHandler.handle`.
   `getDeposit` reads `ContextKeyTxMemo`; without a memo, the deposit handler
   derives a reference from the native amount.
4. `handler_observed_tx_helpers.go::lookupMemoFromReference` resolves the
   previously registered reference. `processOneTxIn` produces `MsgAddLiquidity`,
   so the deposit takes the internal handler path and changes the pool.

Prepared cohorts therefore reject this exact native module destination for
**both** actor provider fees and the attested FIN `fee_address`, even when the
configured fee is zero. The identity is derived from SDK
`authtypes.NewModuleAddress(thortypes.ModuleName)`, matching
`SHA256("thorchain")[:20]`; no Bech32 address is guessed. Ordinary account,
actor and FIN fee recipients have no bank receive callback. Explicit contract
execution is a distinct message and remains restricted to attested FIN code.

For the actual canonical swap deposit, successful admission instead takes
`DepositHandler.handle` → `addSwap` → `SwapQueueAdv.AddSwapQueueItem` →
`SetAdvSwapQueueItem` and returns before the internal handler. It reads pools
for exact-asset matching, stream sizing and validation; it does not execute
swap math or write pools. The actor additionally requires an exact newly
admitted receipt and a byte-bound unchanged prior queue. This routing test
establishes the fee exception that must be closed before that pool-stability
argument applies to a complete prepared settlement subtree.

Native profiles are mainnet v3.20.3
`b08d81f79275093b0fcb753e0d68ff1c16c51cb8` and development
`0cfb286dda9ebe202cae378a51347806cfe2e088` with its configured v3.20.0 label.
Native consensus handlers and scheduler budgets are unchanged. From either
THORNode directory, run the test with the matching native version/commit flags
from the repository Makefile:

```sh
GOPROXY=off GOTOOLCHAIN=go1.26.9 go test \
  -ldflags '-X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.3 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=b08d81f79275093b0fcb753e0d68ff1c16c51cb8' \
  ./app -run '^TestSimulationPreparedFeeModuleCanMutatePoolsThroughMemolessDeposit$' -count=1 -v
```

Use version `3.20.0` and the development commit above for that profile. No
candidate WASM files are needed for this native routing counterexample;
separate prepared-public tests validate actual contract guard enforcement.
