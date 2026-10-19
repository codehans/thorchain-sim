# Local mainnet proof

A dedicated nonvalidator v3.20.3 node restored the checksum-verified public snapshot and replayed subsequent actual consensus blocks. Its committed H28,305,659 application hash matched the public following-block header. At that same height, the original FIN and replacement FIN bytecode both queried the existing ETH/USDC contract storage. The replacement decoded the old configuration and defaulted the new arb fields to empty.

The real native EndBlock ran twice against committed H28,305,875: 64 queued swaps before, 55 after and 54,593,766 SDK gas. Both repetitions returned identical queues, bank balances, FIN configuration, native events, scheduled results and gas. Only timing varied.

A separate hypothetical sudo at H28,306,209 removed the old provider from ordinary market makers and configured it as an EndBlock provider in discarded FIN state, using 31,001 SDK gas. A same-height parent requery retained the original market maker and empty arb roster. This is a local governance rehearsal; it does not establish that the old swap implements the new arb API. No scheduled arb was injected in this example.

A hypothetical migration of the privileged old swap provider at H28,306,743 reached the real candidate debt guard and rejected with `repay legacy debt before arb migration`. Its code ID was 198 and the real stored admin was used. This snapshot cannot migrate directly; the simulator preserves that prerequisite and injects no loan or configuration storage. The request, stored metadata and actual error are preserved.

The node was still catching up at capture time. The checked application hash proves the recorded committed height; these files do not claim a current tip or arbitrary candidate/live-route coverage. Exact inputs, local override checksum, response hashes and the public header URL are in [PROVENANCE.json](PROVENANCE.json).
