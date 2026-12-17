# THORChain Swap repeated-hedge incident

`capture.py` records the public transaction, native EndBlock receipts, pool depths at the preceding height, Mimir slip settings and swap-vault debt. `replay.py` checks the captured accounting and recomputes the contract's conservative integer quote bound. Run `python3 replay.py` to reproduce `results.json` without a live node.

At height 29,134,876 one transaction funded 25 GUSD-to-USDC hedges from the same pre-EndBlock pool price. The prepaid output plus maker fees exceeded native settlement by 3,796,194,853 USDC atomic units. Even the first hedge's old payout plus fee exceeded its actual receipt by 798,042 units. The pre-block certified bound was below the first hedge's required payout, fee and reserve. A contract that enforces that bound and admits only one same-pool hedge before EndBlock would reject the repeated-price pattern.

This is a height-pinned historical event and quote-arithmetic replay. The proposed contract changes would alter FIN routing and subsequent transaction state, so `results.json` does not claim exact future fills, realized profit or a full-state simulation. Native queue ordering and intervening third-party swaps remain settlement risks.

Sources: [transaction](https://thorchain.ibs.team/api/cosmos/tx/v1beta1/txs/DD8E0CE53EBE16E4EFD8D761FF77E66831BBD81CABE6E4A0813667CC1C279DB0), [block results](https://thorchain.ibs.team/rpc/block_results?height=29134876), and height-pinned THORChain API queries listed in `facts.json`.
