# Reserve capacity comparison

The FIN change in contracts commit `a94875e6` bounds candidate sizes by unfilled
order principal plus eligible raw range reserves. It avoids expanding every range
into price slices before asking for native quotes. The exact-lot Swapper still
checks the actual price curve and complete funding for each candidate. Filled
order claims, accrued range fees and donations are excluded. A current-bank cap
would be incorrect when earlier standard-provider messages will fund principal
already recorded in internal storage.

Run [run-capacity.sh](run-capacity.sh) with Rust 1.95 and the adjacent contracts
checkout described in [README.md](README.md). It records
[results/capacity.csv](results/capacity.csv) and
[results/capacity-method.json](results/capacity-method.json). The implementation is
the `--capacity` mode in [src/main.rs](src/main.rs), which compares the same ten
static book/range/native-queue fixtures under both ranking objectives. Each side
uses the same three coarse sizes and up to six refinements/smaller-scale probes,
with fresh speculative internal liquidity for every candidate. Native depth and
inventory caps are applied before sampling. A rejected exact amount is skipped;
this mode does not use the historical provider's automatic halving fallback.

Selected normalized surplus is identical in **19 of 20** comparisons. In the
range-only total-surplus case it changes from 768 to 767 RUNE atoms (**−0.13%**),
with selected input changing from 3,651 to 3,125 BTC atoms. Its FIN-only comparison
retains 625 RUNE atoms with input changing from 2,738 to 2,812. The other eighteen
comparisons retain both amount and surplus. The reserve bound changes sample
positions; this bounded search does not establish a global optimum or identical
selection for every state.

This is a host Rust economic microcorpus, using the frozen production FIN
Swapper and the production actor's native projection. Total scores add prospective
provider fees and reserve to FIN surplus; the common reference is two RUNE atoms
per BTC atom. It measures neither Wasm gas nor delivered native swaps or
bank-realized surplus. The separate actual Go/SDK replay evidence is in
[`../reserve-cap-2026-10-19`](../reserve-cap-2026-10-19).

The public range-list helper used by this harness collects the same rows that the
production capacity helper streams. No runtime-cost comparison is made here.
Frozen matcher sources remain unchanged at `19df5f64`; the build shim rejects the
new settlement callback variant when compiling that historical caller. Exact
source hashes, compiler flags and supporting checkout revision are recorded in
the method file, including dirty-state provenance.
