# FIN v3 range guard gas profile

This profile uses the local THORNode discarded-state simulator, the exported
BTC/USDC FIN storage at height 28,618,200, and a 100 USDC order at height
28,618,201. The release contract is commit `6dd2f748` with optimized WASM
SHA-256 `4071095e013f1867e07c2a8b0902e84e1fb93559a0535a8cbbf9c950f37e4fef`.
The control disables only the stale-range guard and is **unsafe**; it exists
solely to attribute gas. The two controls produce the same maker BTC output in
these orders. They do not establish that disabling the guard is safe.

| Order | Guarded gas | Diagnostic control | Increase |
| --- | ---: | ---: | ---: |
| Aged crossing, 80,123.7 | 7,524,979 | 1,942,399 | 5,582,580 |
| Fresh resting, 70,000.1 | 6,156,355 | 573,892 | 5,582,463 |

The SDK gas meter attributes exactly 5,504,404 gas (98.6%) of the crossing
increase to the WASM VM and 78,176 gas (1.4%) to 32 extra range index/primary
reads. The resting result differs by only 117 gas. No additional writes or
contract subqueries contribute to the increase.

Instrumented matched WASM runs show the guard rejects the second leg as stale
719 times. The arb loop rolls back the first leg, advances the base iterator,
and tries the unchanged quote iterator again. That produces 719 additional
range offers and repeats 719 speculative first-leg fills. The range offers
visit 12,989 additional contributors, of which 11,356 are cache misses for
curve slices. The guard predicate itself is cheap; the repeated work is the
regression.

Approximate crossing differential by execution path, with a 13-gas checkpoint
overhead subtracted per extra probe:

| Path | Extra gas | Share of total increase |
| --- | ---: | ---: |
| `RangeOfferIter::build_offer` / `RangeOffer::insert_ranges` | 4,386,940 | 78.6% |
| First-leg `RangeOffer::fill` range mutation and liquidity recalculation | 737,216 | 13.2% |
| Iterator advance after skipped pair | 134,535 | 2.4% |
| Arb pair cloning and checkpoints | 115,755 | 2.1% |
| Rollback after stale second leg | 63,540 | 1.1% |
| First-leg cost calculation and bounded plan | 109,729 | 2.0% |
| Other loop and guard work, including calibration residual | about 34,865 | 0.6% |

The deeper matched profile attributes about 3.97 million of the extra offer
construction gas to `Scl::slice` on cache misses. Its square-root and price
math is repeated for every newly built price slice. Amount multiplication is
about 329,000 more gas. These path figures include any host charge occurring
between checkpoints; the 78,176 host-gas difference above is a separate view
of the same increase and must not be added to this table. The calibrated
checkpoint differential is within 0.4% of the uninstrumented gas difference.

The root loop is `Arber::run` handling `SkipSelf`: the second leg returns zero
when the stale-range guard notices that the first leg moved a shared range in
the speculative context. Advancing only the base offer then repeats the same
failure over the remaining price slices. The guard protects per-range payment
from stale curve rates; the no-guard control is not a viable fix.

These measurements characterize this exported book and two order prices, not
all FIN markets or a current mainnet transaction. The temporary profile hooks
and unsafe diagnostic contract are not part of either repository.
