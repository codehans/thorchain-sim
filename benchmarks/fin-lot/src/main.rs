//! Isolated counterfactual benchmark. Includes the unmodified production FIN
//! exact-lot matcher; never writes to the checkout. Native outputs and queue
//! ordering are the production actor Snapshot projection, not a float model.
use cosmwasm_std::{
    coin, from_json,
    testing::{mock_dependencies, mock_env, MockApi, MockQuerier},
    to_json_binary, Addr, Binary, Coin, ContractResult, Decimal, Deps, Env, MemoryStorage, Order,
    OwnedDeps, QuerierResult, Record, SignedDecimal, StdResult, Storage, SystemResult, Timestamp,
    Uint128, WasmQuery,
};
use rujira_rs::{
    fin::{ArbMarketMaker, Denoms, Price, RangeConfig, Side, Tick},
    proto::{
        common::{Asset as NativeAsset, Coin as NativeCoin, Tx},
        types::{MsgSwap, SwapState},
    },
    thorchain_arb::{ArbLot, ArbQuoteRequest, QueryMsg},
    Asset,
};
use rujira_thorchain_arb::planner::{self, PlannedLot, PoolState, Snapshot};
use std::{cell::Cell, collections::BTreeMap, rc::Rc, str::FromStr, time::Instant};

pub use rujira_fin::{config, market_makers, order_pool, ranges, swap_iter, ContractError};
mod market_maker {
    pub use rujira_fin::market_maker::*;
    pub(crate) const COMMIT_REPLY_ID: u64 = 1;
}
mod error {
    pub use rujira_fin::ContractError;
}
mod contract {
    include!(concat!(env!("OUT_DIR"), "/contract_compat.rs"));
}
mod arb_lot {
    include!(concat!(
        env!("CARGO_MANIFEST_DIR"),
        "/sources/arb_lot.19df5f64.rs"
    ));
    pub(crate) struct Probe {
        pub profit: NativeBalance,
        pub context: <InternalItem as SwapItem>::Context,
    }
    pub(crate) fn capacities(storage: &dyn Storage, config: &Config) -> [Uint128; 2] {
        [Side::Base, Side::Quote].map(|side| {
            liquidity(storage, config, &side, &None::<Decimal>)
                .map(|v| v.total())
                .sum()
        })
    }
    pub(crate) fn reserve_capacities(storage: &dyn Storage, config: &Config) -> [Uint128; 2] {
        let mut capacities = [Side::Base, Side::Quote].map(|side| {
            Pool::iter(storage, &side, &None::<Decimal>)
                .map(|item| item.total())
                .sum::<Uint128>()
        });
        let mut reserves = [cosmwasm_std::Uint256::zero(); 2];
        for range in crate::ranges::Range::list(storage, None, usize::MAX, None).unwrap() {
            if range.base >= config.range_min && range.ask < range.high {
                reserves[0] += cosmwasm_std::Uint256::from(range.base.atomics());
            }
            if range.quote >= config.range_min && range.bid > range.low {
                reserves[1] += cosmwasm_std::Uint256::from(range.quote.atomics());
            }
        }
        for index in 0..2 {
            capacities[index] += Uint128::try_from(
                reserves[index] / cosmwasm_std::Uint256::from(Decimal::one().atomics()),
            )
            .unwrap();
        }
        capacities
    }
    pub(crate) fn probe(
        storage: &dyn Storage,
        config: &Config,
        side: &Side,
        lot: &rujira_rs::thorchain_arb::ArbLot,
    ) -> Option<Probe> {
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
                price: Decimal::checked_from_ratio(lot.ask.amount, lot.offer.amount).unwrap(),
                to: None,
                callback: None,
            },
            Decimal::zero(),
        );
        let result = swapper
            .swap(&mut liquidity(storage, config, side, &None::<Decimal>))
            .unwrap();
        if result.return_amount < lot.offer.amount {
            return None;
        }
        Some(Probe {
            profit: NativeBalance(vec![
                coin(
                    (result.return_amount - lot.offer.amount).u128(),
                    &lot.offer.denom,
                ),
                coin(result.remaining_offer.u128(), &lot.ask.denom),
            ]),
            context: swapper.context,
        })
    }
}

#[derive(Default)]
struct Counts {
    gets: Cell<u64>,
    rows: Cell<u64>,
    writes: Cell<u64>,
    queries: Cell<u64>,
    projections: Cell<u64>,
}
struct CountStorage {
    inner: MemoryStorage,
    counts: Rc<Counts>,
}
impl Storage for CountStorage {
    fn get(&self, key: &[u8]) -> Option<Vec<u8>> {
        self.counts.gets.set(self.counts.gets.get() + 1);
        self.inner.get(key)
    }
    fn set(&mut self, key: &[u8], value: &[u8]) {
        self.counts.writes.set(self.counts.writes.get() + 1);
        self.inner.set(key, value)
    }
    fn remove(&mut self, key: &[u8]) {
        self.counts.writes.set(self.counts.writes.get() + 1);
        self.inner.remove(key)
    }
    fn range<'a>(
        &'a self,
        start: Option<&[u8]>,
        end: Option<&[u8]>,
        order: Order,
    ) -> Box<dyn Iterator<Item = Record> + 'a> {
        Box::new(
            self.inner
                .range(start, end, order)
                .inspect(|_| self.counts.rows.set(self.counts.rows.get() + 1)),
        )
    }
}
type Dependencies = OwnedDeps<CountStorage, MockApi, MockQuerier>;
#[derive(Clone)]
struct Dataset {
    name: String,
    records: Vec<Record>,
    cfg: config::Config,
    snapshot: Snapshot,
    env: Env,
    cap_base: u128,
    cap_quote: u128,
}
#[derive(Default, Clone, Debug)]
struct ResultRow {
    value: u128,
    base: u128,
    quote: u128,
    amount: u128,
    direction: &'static str,
    gets: u64,
    rows: u64,
    writes: u64,
    queries: u64,
    projections: u64,
    micros: u128,
}

fn native(denom: &str) -> NativeAsset {
    let asset = Asset::from_denom(&denom.to_owned()).unwrap();
    let layer = asset.to_layer_1().to_string();
    let (chain, symbol) = layer.split_once('.').unwrap();
    NativeAsset {
        chain: chain.into(),
        symbol: symbol.into(),
        ticker: asset.to_layer_1().ticker(),
        secured: denom != "rune",
        ..Default::default()
    }
}
fn swap(id: &str, owner: &str, source: &str, target: &str, amount: u128) -> MsgSwap {
    MsgSwap {
        tx: Some(Tx {
            id: id.into(),
            from_address: owner.into(),
            coins: vec![NativeCoin {
                asset: Some(native(source)),
                amount: amount.to_string(),
                decimals: 8,
            }],
            memo: format!(
                "=:{}:{}:0/1/1",
                Asset::from_denom(&target.into()).unwrap(),
                owner
            ),
            ..Default::default()
        }),
        target_asset: Some(native(target)),
        destination: owner.into(),
        trade_target: "0".into(),
        version: 1,
        state: Some(SwapState {
            quantity: 1,
            interval: 1,
            deposit: amount.to_string(),
            r#in: "0".into(),
            out: "0".into(),
            withdrawn: "0".into(),
            ..Default::default()
        }),
        ..Default::default()
    }
}
fn project_candidate(
    snapshot: &Snapshot,
    deps: Deps,
    env: &Env,
    lot: &PlannedLot,
) -> StdResult<(Vec<MsgSwap>, planner::Projection)> {
    // Exactly the production private project_candidate pre-admission path.
    let mut state = snapshot.clone();
    if lot.offer.denom == "rune" {
        state.asgard_rune = state.asgard_rune.checked_add(lot.offer.amount)?;
    }
    let balance = state
        .balances
        .entry((state.own_address.clone(), lot.offer.denom.clone()))
        .or_default();
    *balance = balance.checked_add(lot.offer.amount)?;
    let mut expanded = state.queue.clone();
    expanded.push(planner::candidate(deps, env, lot)?);
    let p = state.project(&expanded)?;
    Ok((expanded, p))
}
fn exact_quote(
    snapshot: &Snapshot,
    actor_env: &Env,
    req: &ArbQuoteRequest,
    cap: Option<u128>,
    counts: &Counts,
) -> Option<ArbLot> {
    quote_with_retry(snapshot, actor_env, req, cap, counts, true)
}
fn quote_with_retry(
    snapshot: &Snapshot,
    actor_env: &Env,
    req: &ArbQuoteRequest,
    cap: Option<u128>,
    counts: &Counts,
    halve_on_failure: bool,
) -> Option<ArbLot> {
    let max_depth = if req.offer_denom == "rune" {
        20_000
    } else {
        10_000
    };
    let mut amount = req
        .max_offer
        .unwrap_or(Uint128::new(max_depth))
        .u128()
        .min(max_depth);
    if let Some(cap) = cap {
        amount = amount.min(cap);
    }
    let deps = mock_dependencies();
    for _ in 0..32 {
        if amount == 0 {
            return None;
        }
        let mut lot = PlannedLot {
            height: actor_env.block.height,
            fin: req.fin.clone(),
            offer: coin(amount, &req.offer_denom),
            ask: coin(1, &req.ask_denom),
            fee: coin(0, &req.ask_denom),
            native_min_return: coin(1, &req.ask_denom),
            pools: planner::pools(&req.offer_denom, &req.ask_denom).unwrap(),
            snapshot_hash: Binary::default(),
            prepared: None,
        };
        counts.projections.set(counts.projections.get() + 1);
        if let Ok((expanded, p)) = project_candidate(snapshot, deps.as_ref(), actor_env, &lot) {
            let key = planner::key(expanded.last().unwrap()).unwrap();
            let gross = p
                .credits
                .iter()
                .find(|c| (&c.tx_id, c.index) == (&key.0, key.1))
                .unwrap()
                .amount;
            let fee = gross.mul_floor(Decimal::percent(1));
            let reserve = gross.mul_ceil(Decimal::percent(1));
            if let Ok(ask) = gross.checked_sub(fee).and_then(|v| v.checked_sub(reserve)) {
                if !ask.is_zero() && ask + fee <= snapshot.available(&req.ask_denom).unwrap() {
                    lot.ask.amount = ask;
                    lot.fee.amount = fee;
                    lot.native_min_return.amount = ask + fee;
                    counts.projections.set(counts.projections.get() + 1);
                    if let Ok((expanded, p)) =
                        project_candidate(snapshot, deps.as_ref(), actor_env, &lot)
                    {
                        let key = planner::key(expanded.last().unwrap()).unwrap();
                        let output = p
                            .credits
                            .iter()
                            .find(|c| (&c.tx_id, c.index) == (&key.0, key.1))
                            .unwrap()
                            .amount;
                        if output >= lot.native_min_return.amount
                            && output.mul_floor(Decimal::percent(1)) == fee
                            && output
                                .checked_sub(fee)
                                .unwrap()
                                .saturating_sub(output.mul_ceil(Decimal::percent(1)))
                                == ask
                        {
                            return Some(ArbLot {
                                plan: to_json_binary(&lot).unwrap(),
                                offer: lot.offer,
                                ask: lot.ask,
                            });
                        }
                    }
                }
            }
        }
        if !halve_on_failure {
            return None;
        }
        amount /= 2;
    }
    None
}
fn fixture(
    name: &str,
    asks: &[(&str, u128)],
    bids: &[(&str, u128)],
    range_count: usize,
    queue: &[(&str, &str, u128)],
) -> Dataset {
    let mut deps = mock_dependencies();
    let env = mock_env();
    let api = deps.api;
    let provider = api.addr_make("provider");
    let owner = api.addr_make("owner");
    let cfg = config::Config {
        denoms: Denoms::new("btc-btc", "rune"),
        oracles: None,
        market_makers: rujira_fin::market_makers::MarketMakers {
            contracts: Default::default(),
            commits: vec![],
        },
        arb_market_makers: vec![ArbMarketMaker::Endblock(provider.to_string())],
        arb_commits: vec![],
        tick: Tick::new(8),
        fee_maker: Decimal::zero(),
        fee_taker: Decimal::zero(),
        fee_range: Decimal::zero(),
        fee_address: api.addr_make("fees"),
        range_delta: Decimal::percent(5),
        range_min: Decimal::one(),
    };
    for (side, orders) in [(Side::Base, asks), (Side::Quote, bids)] {
        for &(p, amount) in orders {
            let price = Price::Fixed(Decimal::from_str(p).unwrap());
            let mut pool =
                order_pool::Pool::load(&deps.storage, &price, &side, &None::<Decimal>).unwrap();
            pool.create_order(
                deps.as_mut().storage,
                &Timestamp::from_seconds(1),
                &owner,
                Uint128::new(amount),
            )
            .unwrap();
        }
    }
    for i in 0..range_count {
        let range = ranges::Range::new(
            deps.as_mut().storage,
            &cfg.tick,
            &cfg.fee_range,
            api.addr_make(&format!("range{i}")),
            RangeConfig {
                high: Decimal::from_str("2.4").unwrap(),
                low: Decimal::from_str("1.6").unwrap(),
                skew: SignedDecimal::zero(),
                spread: Decimal::percent(1),
                fee: Decimal::zero(),
            },
            (
                Decimal::from_ratio(2_000u128, 1u128),
                Decimal::from_ratio(4_000u128, 1u128),
            ),
        )
        .unwrap();
        range.save(deps.as_mut().storage).unwrap();
    }
    let mut actor_env = env.clone();
    actor_env.contract.address = provider.clone();
    let mut snapshot = Snapshot {
        envelope: None,
        opaque_depths: BTreeMap::new(),
        raw_asgard_rune: Uint128::new(10_000_000),
        queue: vec![],
        pools: BTreeMap::from([(
            "BTC.BTC".into(),
            PoolState {
                asset: 100_000u128.into(),
                rune: 200_000u128.into(),
                decimals: 8,
                anchor: false,
            },
        )]),
        balances: BTreeMap::new(),
        mimirs: BTreeMap::from([
            ("MinSwapsPerBlock".into(), 128),
            ("MaxSwapsPerBlock".into(), 128),
            ("SecuredAssetSlipMinBps".into(), 0),
            ("StableSlipMinBps".into(), 0),
            ("WasmArbSlipMinBps".into(), 0),
        ]),
        own_address: provider.to_string(),
        height: env.block.height,
        max_queue: 128,
        asgard_rune: Uint128::new(10_000_000),
    };
    for denom in ["btc-btc", "rune"] {
        snapshot.balances.insert(
            (provider.to_string(), denom.into()),
            Uint128::new(1_000_000),
        );
        snapshot
            .balances
            .insert((owner.to_string(), denom.into()), Uint128::new(1_000_000));
    }
    for (i, &(source, target, amount)) in queue.iter().enumerate() {
        snapshot.queue.push(swap(
            &format!("Q{i}"),
            owner.as_str(),
            source,
            target,
            amount,
        ));
    }
    snapshot.project(&snapshot.queue).unwrap();
    Dataset {
        name: name.into(),
        records: deps.storage.range(None, None, Order::Ascending).collect(),
        cfg,
        snapshot,
        env,
        cap_base: 10_000,
        cap_quote: 20_000,
    }
}
fn run(data: &Dataset, direction: Option<bool>, cap: Option<u128>) -> ResultRow {
    let counts = Rc::new(Counts::default());
    let mut storage = MemoryStorage::default();
    for (k, v) in &data.records {
        storage.set(k, v);
    }
    let mut deps = Dependencies {
        storage: CountStorage {
            inner: storage,
            counts: counts.clone(),
        },
        api: MockApi::default(),
        querier: MockQuerier::new(&[]),
        custom_query_type: std::marker::PhantomData,
    };
    let snapshot = data.snapshot.clone();
    let c = counts.clone();
    let mut actor_env = data.env.clone();
    actor_env.contract.address = Addr::unchecked(&snapshot.own_address);
    deps.querier.update_wasm(move |q| -> QuerierResult {
        match q {
            WasmQuery::Smart { msg, .. } => {
                let QueryMsg::ArbQuote(req) = from_json(msg).unwrap() else {
                    panic!("wrong query")
                };
                c.queries.set(c.queries.get() + 1);
                let base = req.offer_denom == "btc-btc";
                let quote = if direction.is_some_and(|d| d != base) {
                    None
                } else {
                    exact_quote(&snapshot, &actor_env, &req, cap, &c)
                };
                SystemResult::Ok(ContractResult::Ok(to_json_binary(&quote).unwrap()))
            }
            _ => panic!("wrong query"),
        }
    });
    let start = Instant::now();
    let result = arb_lot::execute(deps.as_mut(), &data.env, &data.cfg, &None::<Decimal>).unwrap();
    let elapsed = start.elapsed().as_micros();
    let mut row = ResultRow {
        micros: elapsed,
        gets: counts.gets.get(),
        rows: counts.rows.get(),
        writes: counts.writes.get(),
        queries: counts.queries.get(),
        projections: counts.projections.get(),
        ..Default::default()
    };
    if let Some(result) = result {
        for Coin { denom, amount } in result.profit.0 {
            if denom == "btc-btc" {
                row.base += amount.u128();
            } else {
                row.quote += amount.u128();
            }
        }
        row.value = row.base * 2 + row.quote; // Explicit pre-state native midpoint: 2 RUNE / BTC atom.
        let event = result
            .response
            .events
            .iter()
            .find(|e| e.ty.ends_with("/arb_lot"))
            .unwrap();
        let offer = &event
            .attributes
            .iter()
            .find(|a| a.key == "offer")
            .unwrap()
            .value;
        row.direction = if offer.ends_with("btc-btc") {
            "base"
        } else {
            "quote"
        };
        row.amount = offer
            .trim_end_matches(if row.direction == "base" {
                "btc-btc"
            } else {
                "rune"
            })
            .parse()
            .unwrap();
    }
    row
}
fn full_run(data: &Dataset, normal_count: usize) -> ResultRow {
    let counts = Rc::new(Counts::default());
    let mut storage = MemoryStorage::default();
    for (k, v) in &data.records {
        storage.set(k, v);
    }
    let mut cfg = data.cfg.clone();
    let api = MockApi::default();
    for i in 0..normal_count {
        cfg.market_makers
            .contracts
            .insert(api.addr_make(&format!("normal{i}")));
    }
    cfg.save(&mut storage).unwrap();
    let mut deps = Dependencies {
        storage: CountStorage {
            inner: storage,
            counts: counts.clone(),
        },
        api,
        querier: MockQuerier::new(&[]),
        custom_query_type: std::marker::PhantomData,
    };
    let snapshot = data.snapshot.clone();
    let c = counts.clone();
    let mut actor_env = data.env.clone();
    actor_env.contract.address = Addr::unchecked(&snapshot.own_address);
    deps.querier.update_wasm(move |q| -> QuerierResult {
        match q {
            WasmQuery::Smart { contract_addr, msg } => {
                assert_eq!(
                    contract_addr, &snapshot.own_address,
                    "normal maker queried during scheduler arb"
                );
                let QueryMsg::ArbQuote(req) = from_json(msg).unwrap() else {
                    panic!("wrong query")
                };
                c.queries.set(c.queries.get() + 1);
                SystemResult::Ok(ContractResult::Ok(
                    to_json_binary(&exact_quote(&snapshot, &actor_env, &req, None, &c)).unwrap(),
                ))
            }
            _ => panic!("wrong query"),
        }
    });
    use cosmwasm_std::{Api, BankMsg, CosmosMsg, MessageInfo};
    let scheduler = deps
        .api
        .addr_humanize(&rujira_rs::utils::module_address("scheduler"))
        .unwrap();
    let start = Instant::now();
    let response = contract::execute(
        deps.as_mut(),
        data.env.clone(),
        MessageInfo {
            sender: scheduler,
            funds: vec![],
        },
        from_json::<rujira_rs::fin::ExecuteMsg>(br#"{"arb":{}}"#).unwrap(),
    )
    .unwrap();
    let mut row = ResultRow {
        micros: start.elapsed().as_micros(),
        gets: counts.gets.get(),
        rows: counts.rows.get(),
        writes: counts.writes.get(),
        queries: counts.queries.get(),
        projections: counts.projections.get(),
        ..Default::default()
    };
    for msg in response.messages {
        if let CosmosMsg::Bank(BankMsg::Send { to_address, amount }) = msg.msg {
            if to_address == cfg.fee_address.as_str() {
                for coin in amount {
                    if coin.denom == "btc-btc" {
                        row.base += coin.amount.u128();
                    } else {
                        row.quote += coin.amount.u128();
                    }
                }
            }
        }
    }
    row.value = row.base * 2 + row.quote;
    row
}
fn bulk(data: &Dataset, amounts: &[(bool, u128)]) -> ResultRow {
    bulk_capacity(data, amounts, false, false, false)
}
fn bulk_capacity(
    data: &Dataset,
    amounts: &[(bool, u128)],
    reserve_capacity: bool,
    total: bool,
    strict: bool,
) -> ResultRow {
    use rujira_rs::exchange::SwapContext;
    let counts = Rc::new(Counts::default());
    let mut inner = MemoryStorage::default();
    for (k, v) in &data.records {
        inner.set(k, v);
    }
    let mut storage = CountStorage {
        inner,
        counts: counts.clone(),
    };
    let start = Instant::now();
    let capacities = if reserve_capacity {
        arb_lot::reserve_capacities(&storage, &data.cfg)
    } else {
        arb_lot::capacities(&storage, &data.cfg)
    };
    let mut actor_env = data.env.clone();
    actor_env.contract.address = Addr::unchecked(&data.snapshot.own_address);
    let mut best: Option<arb_lot::Probe> = None;
    let mut result = ResultRow::default();
    for &(base, amount) in amounts {
        let side = if base { Side::Base } else { Side::Quote };
        let cap = capacities[if base { 0 } else { 1 }];
        if cap.is_zero() {
            continue;
        }
        let req = ArbQuoteRequest {
            fin: data.env.contract.address.to_string(),
            offer_denom: data.cfg.denoms.bid(&side).to_string(),
            ask_denom: data.cfg.denoms.ask(&side).to_string(),
            max_offer: Some(cap),
        };
        let Some(lot) = quote_with_retry(
            &data.snapshot,
            &actor_env,
            &req,
            Some(amount),
            &counts,
            !strict,
        ) else {
            continue;
        };
        let Some(probe) = arb_lot::probe(&storage, &data.cfg, &side, &lot) else {
            continue;
        };
        let (mut b, mut q) = (0, 0);
        for coin in &probe.profit.0 {
            if coin.denom == "btc-btc" {
                b += coin.amount.u128();
            } else {
                q += coin.amount.u128();
            }
        }
        let mut value = b * 2 + q;
        if total {
            let plan: PlannedLot = from_json(&lot.plan).unwrap();
            let deps = mock_dependencies();
            let (expanded, projection) =
                project_candidate(&data.snapshot, deps.as_ref(), &actor_env, &plan).unwrap();
            let key = planner::key(expanded.last().unwrap()).unwrap();
            let gross = projection
                .credits
                .iter()
                .find(|credit| (&credit.tx_id, credit.index) == (&key.0, key.1))
                .unwrap()
                .amount
                .u128();
            value +=
                (gross - lot.ask.amount.u128()) * if lot.ask.denom == "btc-btc" { 2 } else { 1 };
        }
        if value > result.value {
            result.value = value;
            result.base = b;
            result.quote = q;
            result.amount = lot.offer.amount.u128();
            result.direction = if base { "base" } else { "quote" };
            best = Some(probe);
        }
    }
    if let Some(mut best) = best {
        best.context
            .commit(&mut storage, cosmwasm_std::Response::default())
            .unwrap();
    }
    result.micros = start.elapsed().as_micros();
    result.gets = counts.gets.get();
    result.rows = counts.rows.get();
    result.writes = counts.writes.get();
    result.queries = 1;
    result.projections = counts.projections.get();
    result
}
fn best(data: &Dataset, amounts: &[(bool, u128)]) -> (ResultRow, u64, u64, u64, u128) {
    let mut best = ResultRow::default();
    let (mut rows, mut queries, mut projections, mut micros) = (0, 0, 0, 0);
    for &(direction, amount) in amounts {
        let row = run(data, Some(direction), Some(amount));
        rows += row.rows;
        queries += row.queries;
        projections += row.projections;
        micros += row.micros;
        if row.value > best.value {
            best = row;
        }
    }
    (best, rows, queries, projections, micros)
}
fn geometric(data: &Dataset, levels: usize) -> Vec<(bool, u128)> {
    let mut amounts = vec![];
    for (dir, cap) in [(true, data.cap_base), (false, data.cap_quote)] {
        for k in 0..levels {
            let amount = cap >> k;
            if amount > 0 {
                amounts.push((dir, amount));
            }
        }
    }
    amounts
}
fn capacity_search(data: &Dataset, raw: bool, total: bool) -> ResultRow {
    let mut st = MemoryStorage::default();
    for (k, v) in &data.records {
        st.set(k, v)
    }
    let internal = if raw {
        arb_lot::reserve_capacities(&st, &data.cfg)
    } else {
        arb_lot::capacities(&st, &data.cfg)
    }
    .map(|x| x.u128());
    let caps = [internal[0].min(10_000), internal[1].min(20_000)];
    let initial = [true, false]
        .into_iter()
        .flat_map(|dir| {
            [10_000u128, 5000, 2500].map(|bps| (dir, caps[usize::from(!dir)] * bps / 10_000))
        })
        .collect::<Vec<_>>();
    let first = bulk_capacity(data, &initial, raw, total, true);
    let refinement = if first.value == 0 {
        [true, false]
            .into_iter()
            .flat_map(|dir| {
                [1250u128, 312, 78].map(|bps| (dir, caps[usize::from(!dir)] * bps / 10_000))
            })
            .collect::<Vec<_>>()
    } else {
        let dir = first.direction == "base";
        [5u128, 6, 7, 9, 10, 12]
            .map(|n| (dir, (first.amount * n / 8).min(caps[usize::from(!dir)])))
            .to_vec()
    };
    let second = bulk_capacity(data, &refinement, raw, total, true);
    if second.value > first.value {
        second
    } else {
        first
    }
}
fn capacity_comparison() {
    let corpus = vec![
        fixture("flat-small-edge", &[("1.8", 20_000)], &[], 0, &[]),
        fixture("flat-very-small-edge", &[("1.94", 20_000)], &[], 0, &[]),
        fixture("flat-dust-edge", &[("1.95", 20_000)], &[], 0, &[]),
        fixture("flat-large-edge", &[("1.3", 20_000)], &[], 0, &[]),
        fixture(
            "tiered",
            &[("1.5", 2000), ("1.8", 8000), ("2.2", 10_000)],
            &[],
            0,
            &[],
        ),
        fixture("reverse-small-edge", &[], &[("2.2", 40_000)], 0, &[]),
        fixture(
            "no-arb-spread",
            &[("2.1", 20_000)],
            &[("1.9", 40_000)],
            0,
            &[],
        ),
        fixture("range-only", &[], &[], 5, &[("rune", "btc-btc", 25_000)]),
        fixture(
            "orders-ranges",
            &[("2.05", 2000), ("2.4", 8000)],
            &[("1.7", 20_000)],
            5,
            &[("rune", "btc-btc", 25_000)],
        ),
        fixture(
            "queue-counterflow",
            &[("2.1", 20_000)],
            &[("1.9", 40_000)],
            0,
            &[("rune", "btc-btc", 60_000), ("btc-btc", "rune", 25_000)],
        ),
    ];
    println!("case,objective,sliced_value,reserve_value,sliced_amount,reserve_amount,sliced_direction,reserve_direction");
    for data in corpus {
        for total in [false, true] {
            let old = capacity_search(&data, false, total);
            let raw = capacity_search(&data, true, total);
            println!(
                "{},{},{},{},{},{},{},{}",
                data.name,
                if total { "total" } else { "fin" },
                old.value,
                raw.value,
                old.amount,
                raw.amount,
                old.direction,
                raw.direction
            );
        }
    }
}

fn main() {
    if std::env::args().any(|arg| arg == "--capacity") {
        capacity_comparison();
        return;
    }
    let mut corpus = vec![
        fixture("flat-small-edge", &[("1.8", 20_000)], &[], 0, &[]),
        fixture("flat-very-small-edge", &[("1.94", 20_000)], &[], 0, &[]),
        fixture("flat-dust-edge", &[("1.95", 20_000)], &[], 0, &[]),
        fixture("flat-large-edge", &[("1.3", 20_000)], &[], 0, &[]),
        fixture("flat-interior-optimum", &[("1.6", 20_000)], &[], 0, &[]),
        fixture(
            "tiered",
            &[("1.5", 2000), ("1.8", 8000), ("2.2", 10_000)],
            &[],
            0,
            &[],
        ),
        fixture("reverse-small-edge", &[], &[("2.2", 40_000)], 0, &[]),
        fixture(
            "no-arb-spread",
            &[("2.1", 20_000)],
            &[("1.9", 40_000)],
            0,
            &[],
        ),
        fixture("range-only", &[], &[], 5, &[("rune", "btc-btc", 25_000)]),
        fixture(
            "orders-ranges",
            &[("2.05", 2000), ("2.4", 8000)],
            &[("1.7", 20_000)],
            5,
            &[("rune", "btc-btc", 25_000)],
        ),
        fixture(
            "queue-counterflow",
            &[("2.1", 20_000)],
            &[("1.9", 40_000)],
            0,
            &[("rune", "btc-btc", 60_000), ("btc-btc", "rune", 25_000)],
        ),
    ];
    // Search only non-crossed FIN books for both executable native directions.
    'outer: for buy in [10_000, 25_000, 50_000, 100_000, 200_000] {
        for sell in [5_000, 12_500, 25_000, 50_000, 100_000] {
            let data = fixture(
                "queue-both-directions",
                &[("2.05", 20_000)],
                &[("1.95", 40_000)],
                0,
                &[("rune", "btc-btc", buy), ("btc-btc", "rune", sell)],
            );
            let b = best(
                &data,
                &geometric(&data, 6)
                    .into_iter()
                    .filter(|a| a.0)
                    .collect::<Vec<_>>(),
            )
            .0;
            let q = best(
                &data,
                &geometric(&data, 6)
                    .into_iter()
                    .filter(|a| !a.0)
                    .collect::<Vec<_>>(),
            )
            .0;
            if b.value > 0 && q.value > 0 {
                eprintln!(
                    "both-direction queue buy={buy} sell={sell}; base={} quote={}",
                    b.value, q.value
                );
                corpus.push(data);
                break 'outer;
            }
        }
    }
    // Many similarly sized queue swaps can make opposite directions profitable
    // at different candidate insertion positions without a crossed FIN book.
    'multi: for n in [3usize, 5, 10, 20] {
        for buy in [2_000u128, 5_000, 10_000, 15_000] {
            for ratio in [44u128, 46, 48, 50] {
                let mut queue = vec![("rune", "btc-btc", buy); n];
                queue.extend(vec![("btc-btc", "rune", buy * ratio / 100); n]);
                let data = fixture(
                    "queue-both-directions",
                    &[("2.05", 20_000)],
                    &[("1.95", 40_000)],
                    0,
                    &queue,
                );
                let b = best(
                    &data,
                    &geometric(&data, 6)
                        .into_iter()
                        .filter(|a| a.0)
                        .collect::<Vec<_>>(),
                )
                .0;
                let q = best(
                    &data,
                    &geometric(&data, 6)
                        .into_iter()
                        .filter(|a| !a.0)
                        .collect::<Vec<_>>(),
                )
                .0;
                if b.value > 0 && q.value > 0 {
                    eprintln!(
                        "both-direction repeated queue n={n} buy={buy} sell={}; base={} quote={}",
                        buy * ratio / 100,
                        b.value,
                        q.value
                    );
                    corpus.push(data);
                    break 'multi;
                }
            }
        }
    }
    eprintln!("control,case,normal_makers,fin_surplus,gets,iterator_rows,writes,provider_queries,projection_passes,median_us");
    println!("case,baseline_value,baseline_direction,baseline_amount,grid6_value,grid6_direction,grid6_amount,refined_value,refined_amount,dense_value,dense_amount,grid3_value,grid3_refined_value,grid3_us,grid3_refined_us,baseline_us,grid6_us,refined_us,baseline_rows,grid6_rows,refined_rows,baseline_projections,grid6_projections,refined_projections,bulk_grid3_us,bulk_grid3_refined_us,bulk_grid3_rows,bulk_grid3_refined_rows");
    for data in &corpus {
        let baseline = run(data, None, None);
        let grid_amounts = geometric(data, 6);
        let (grid, grid_rows, _, grid_proj, grid_us) = best(data, &grid_amounts);
        let mut refined = grid_amounts.clone();
        if grid.amount > 0 {
            let direction = grid.direction == "base";
            let cap = if direction {
                data.cap_base
            } else {
                data.cap_quote
            };
            for n in [5, 6, 7, 9, 10, 11, 12, 13, 14, 15] {
                refined.push((direction, (grid.amount * n / 8).min(cap)));
            }
        }
        refined.sort();
        refined.dedup();
        let (refine, refine_rows, _, refine_proj, refine_us) = best(data, &refined);
        let dense = (1..=100)
            .flat_map(|i| {
                [
                    (true, data.cap_base * i / 100),
                    (false, data.cap_quote * i / 100),
                ]
            })
            .collect::<Vec<_>>();
        let (dense, _, _, _, _) = best(data, &dense);
        let g3 = geometric(data, 3);
        let g3best = best(data, &g3);
        let mut g3refine = g3.clone();
        if g3best.0.amount > 0 {
            let direction = g3best.0.direction == "base";
            let cap = if direction {
                data.cap_base
            } else {
                data.cap_quote
            };
            for n in [5, 6, 7, 9, 10, 12] {
                g3refine.push((direction, (g3best.0.amount * n / 8).min(cap)));
            }
        }
        g3refine.sort();
        g3refine.dedup();
        let g3r = best(data, &g3refine);
        let bg3 = bulk(data, &g3);
        let bg3r = bulk(data, &g3refine);
        assert_eq!(bg3.value, g3best.0.value);
        assert_eq!(bg3r.value, g3r.0.value);
        // Median of 7 warm repeats for production baseline and bounded probes.
        let mut base_times = vec![];
        let mut grid_times = vec![];
        let mut refine_times = vec![];
        let mut g3_times = vec![];
        let mut g3r_times = vec![];
        let mut bg3_times = vec![];
        let mut bg3r_times = vec![];
        for _ in 0..7 {
            base_times.push(run(data, None, None).micros);
            grid_times.push(best(data, &grid_amounts).4);
            refine_times.push(best(data, &refined).4);
            g3_times.push(best(data, &g3).4);
            g3r_times.push(best(data, &g3refine).4);
            bg3_times.push(bulk(data, &g3).micros);
            bg3r_times.push(bulk(data, &g3refine).micros);
        }
        base_times.sort();
        grid_times.sort();
        refine_times.sort();
        g3_times.sort();
        g3r_times.sort();
        bg3_times.sort();
        bg3r_times.sort();
        assert!(
            grid.value >= baseline.value,
            "bounded candidates must include production maxima"
        );
        assert!(refine.value >= grid.value);
        println!(
            "{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{},{}",
            data.name,
            baseline.value,
            baseline.direction,
            baseline.amount,
            grid.value,
            grid.direction,
            grid.amount,
            refine.value,
            refine.amount,
            dense.value,
            dense.amount,
            g3best.0.value,
            g3r.0.value,
            g3_times[3],
            g3r_times[3],
            base_times[3],
            grid_times[3],
            refine_times[3],
            baseline.rows,
            grid_rows,
            refine_rows,
            baseline.projections,
            grid_proj,
            refine_proj,
            bg3_times[3],
            bg3r_times[3],
            bg3.rows,
            bg3r.rows
        );
        let zero = full_run(data, 0);
        let mixed = full_run(data, 2);
        assert_eq!(
            (
                zero.value,
                zero.gets,
                zero.rows,
                zero.writes,
                zero.queries,
                zero.projections
            ),
            (
                mixed.value,
                mixed.gets,
                mixed.rows,
                mixed.writes,
                mixed.queries,
                mixed.projections
            )
        );
        let mut ztimes = vec![];
        let mut mtimes = vec![];
        for _ in 0..7 {
            ztimes.push(full_run(data, 0).micros);
            mtimes.push(full_run(data, 2).micros);
        }
        ztimes.sort();
        mtimes.sort();
        eprintln!(
            "control,{},{},{},{},{},{},{},{},{}",
            data.name,
            0,
            zero.value,
            zero.gets,
            zero.rows,
            zero.writes,
            zero.queries,
            zero.projections,
            ztimes[3]
        );
        eprintln!(
            "control,{},{},{},{},{},{},{},{},{}",
            data.name,
            2,
            mixed.value,
            mixed.gets,
            mixed.rows,
            mixed.writes,
            mixed.queries,
            mixed.projections,
            mtimes[3]
        );
        std::hint::black_box((grid_us, refine_us));
    }
}
