use cosmwasm_std::{
    coin, ensure, to_json_binary, Decimal, DepsMut, Env, Event, Response, Storage, Uint128, WasmMsg,
};
use cw_utils::NativeBalance;
use itertools::{EitherOrBoth, Itertools};
use rujira_rs::{
    exchange::{SwapContext, SwapItem, Swapper},
    fin::{Side, SwapRequest},
    thorchain_arb::{ArbQuoteRequest, ExecuteMsg, QueryMsg},
    Premiumable,
};

use crate::{
    config::Config,
    contract::CONTRACT_NAME,
    order_pool::Pool,
    ranges::{RangeContext, RangeOffer, RangeOfferIter},
    ContractError,
};

// Exact lots never enter the generic maker iterator or its address/denom
// aggregation. Only internal liquidity may fund a lot's complete input.
type InternalItem = EitherOrBoth<EitherOrBoth<Pool>, RangeOffer>;

fn liquidity<'a>(
    storage: &'a dyn Storage,
    config: &'a Config,
    side: &'a Side,
    oracle: &'a Option<impl Premiumable>,
) -> impl Iterator<Item = InternalItem> + 'a {
    Pool::iter(storage, side, oracle)
        .merge_join_by(
            RangeOfferIter::new(storage, side, &config.range_delta, &config.range_min),
            move |a, b| match side {
                Side::Base => a.rate().cmp(&b.rate()),
                Side::Quote => b.rate().cmp(&a.rate()),
            },
        )
        .filter(|item| !item.total().is_zero())
}

pub(crate) struct LotResult {
    pub response: Response,
    pub profit: NativeBalance,
}

pub(crate) fn execute(
    deps: DepsMut,
    env: &Env,
    config: &Config,
    oracle: &Option<impl Premiumable>,
) -> Result<Option<LotResult>, ContractError> {
    let Some(provider) = config.endblock_maker() else {
        return Ok(None);
    };

    // A fresh iterator for every candidate isolates speculative range handles.
    // Neither a rejected lot nor the opposite direction can reuse its mutation.
    for side in [Side::Base, Side::Quote] {
        let max_offer = liquidity(deps.storage, config, &side, oracle)
            .try_fold(Uint128::zero(), |total, item| {
                total.checked_add(item.total())
            })?;
        if max_offer.is_zero() {
            continue;
        }

        let lot: Option<rujira_rs::thorchain_arb::ArbLot> = deps.querier.query_wasm_smart(
            provider,
            &QueryMsg::ArbQuote(ArbQuoteRequest {
                fin: env.contract.address.to_string(),
                offer_denom: config.denoms.bid(&side).to_string(),
                ask_denom: config.denoms.ask(&side).to_string(),
                max_offer: Some(max_offer),
            }),
        )?;
        let Some(lot) = lot else {
            continue;
        };
        ensure!(
            lot.offer.denom == config.denoms.bid(&side)
                && lot.ask.denom == config.denoms.ask(&side)
                && !lot.offer.amount.is_zero()
                && !lot.ask.amount.is_zero()
                && lot.offer.amount <= max_offer,
            ContractError::Invalid("invalid exact arb lot".into())
        );

        let mut swapper: Swapper<InternalItem> = Swapper::new(
            CONTRACT_NAME,
            (
                (Default::default(), Default::default()),
                RangeContext::new(
                    config.fee_address.clone(),
                    config.fee_range,
                    config.denoms.clone(),
                    config.tick.clone(),
                ),
            ),
            lot.ask.amount,
            SwapRequest::Limit {
                price: Decimal::checked_from_ratio(lot.ask.amount, lot.offer.amount)?,
                to: None,
                callback: None,
            },
            Decimal::zero(),
        );
        // Range tiers must be generated lazily as preceding fills update their
        // shared curve liquidity. The capacity scan above owns separate handles.
        let result = swapper.swap(&mut liquidity(deps.storage, config, &side, oracle))?;
        if result.return_amount < lot.offer.amount {
            continue;
        }
        ensure!(
            result.consumed_offer <= lot.ask.amount,
            ContractError::Invalid("exact arb lot exceeded its input budget".into())
        );

        let profit = NativeBalance(vec![
            coin(
                result.return_amount.checked_sub(lot.offer.amount)?.u128(),
                &lot.offer.denom,
            ),
            coin(result.remaining_offer.u128(), &lot.ask.denom),
        ]);
        // Receive the exact native lot before paying range fees in its output
        // denomination. Every message remains inside the enclosing FIN call.
        let response = Response::default()
            .add_message(WasmMsg::Execute {
                contract_addr: provider.to_string(),
                msg: to_json_binary(&ExecuteMsg::ArbSwap { plan: lot.plan })?,
                funds: vec![lot.offer.clone()],
            })
            .add_events(result.events)
            .add_event(
                Event::new(format!("{CONTRACT_NAME}/arb_lot"))
                    .add_attribute("provider", provider)
                    .add_attribute("offer", lot.offer.to_string())
                    .add_attribute("ask", lot.ask.to_string()),
            );
        let response = swapper.context.commit(deps.storage, response)?;
        return Ok(Some(LotResult { response, profit }));
    }
    Ok(None)
}
