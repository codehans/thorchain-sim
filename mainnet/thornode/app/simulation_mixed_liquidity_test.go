package app

import (
	"encoding/json"
	"fmt"
	"math/big"
	"os"
	"strconv"
	"strings"
	"testing"

	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"
	"github.com/cosmos/cosmos-sdk/runtime"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	thortypes "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

// TestMixedFINLiquidityGas runs actual FIN and thorchain-swap Wasm against a
// funded, isolated THORChain v3.21.0 fixture. Neither call reaches mainnet.
func TestMixedFINLiquidityGas(t *testing.T) {
	finPath, swapPath := os.Getenv("RUJ_PERF_FIN_WASM"), os.Getenv("RUJ_PERF_SWAP_WASM")
	if finPath == "" && swapPath == "" {
		t.Skip("set RUJ_PERF_FIN_WASM and RUJ_PERF_SWAP_WASM to run the optional benchmark")
	}
	require.NotEmpty(t, finPath)
	require.NotEmpty(t, swapPath)
	direction := os.Getenv("RUJ_PERF_DIRECTION")
	if direction == "" {
		direction = "forward"
	}
	require.Contains(t, []string{"forward", "reverse"}, direction)
	reverse := direction == "reverse"
	input := int64(40_000_000_000)
	if reverse {
		input = 8_000_000_000
	}
	if raw := os.Getenv("RUJ_PERF_INPUT"); raw != "" {
		value, err := strconv.ParseInt(raw, 10, 64)
		require.NoError(t, err)
		input = value
	}
	extraOrders := 0
	if raw := os.Getenv("RUJ_PERF_EXTRA_ORDERS"); raw != "" {
		value, err := strconv.Atoi(raw)
		require.NoError(t, err)
		require.LessOrEqual(t, value, 256)
		extraOrders = value
	}
	queueCount := 0
	if raw := os.Getenv("RUJ_PERF_QUEUE_ENTRIES"); raw != "" {
		value, err := strconv.Atoi(raw)
		require.NoError(t, err)
		require.GreaterOrEqual(t, value, 0)
		require.LessOrEqual(t, value, 49)
		queueCount = value
	}
	finCode, err := os.ReadFile(finPath)
	require.NoError(t, err)
	swapCode, err := os.ReadFile(swapPath)
	require.NoError(t, err)

	app, ctx := simulationPerformanceFixture(t)
	ctx = ctx.WithChainID("thorchain-1").WithBlockHeight(28618201)
	app.ThorchainKeeper.SetMimir(ctx, "WasmArbSlipMinBps", 0)
	require.NoError(t, app.ThorchainKeeper.SetPrice(ctx, thortypes.OraclePrice{Symbol: "BTC", Price: "2"}))
	require.NoError(t, app.ThorchainKeeper.SetPrice(ctx, thortypes.OraclePrice{Symbol: "RUNE", Price: "1"}))
	pool := thorchain.NewPool()
	pool.Asset = common.BTCAsset
	pool.Status = thortypes.PoolStatus_Available
	pool.Decimals = 8
	pool.BalanceAsset = cosmos.NewUint(100_000_000_000)
	pool.BalanceRune = cosmos.NewUint(200_000_000_000)
	pool.LPUnits = cosmos.NewUint(100_000_000_000)
	require.NoError(t, app.ThorchainKeeper.SetPool(ctx, pool))
	secured := thortypes.NewSecuredAsset(common.BTCAsset.GetSecuredAsset())
	secured.Depth = cosmos.NewUint(100_000_000_000)
	app.ThorchainKeeper.SetSecuredAsset(ctx, secured)

	permission := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	owner := rujiraSimulationAddress("mixed-owner")
	trader := rujiraSimulationAddress("mixed-trader")
	fixedOwner := rujiraSimulationAddress("mixed-fixed")
	oracleOwner := rujiraSimulationAddress("mixed-oracle")
	firstLP := rujiraSimulationAddress("mixed-first-lp")
	secondLP := rujiraSimulationAddress("mixed-second-lp")
	feeOwner := rujiraSimulationAddress("mixed-fees")
	fund := func(to sdk.AccAddress, coins sdk.Coins) {
		require.NoError(t, app.BankKeeper.MintCoins(ctx, thortypes.ModuleName, coins))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, thortypes.ModuleName, to, coins))
	}
	fund(owner, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000_000), sdk.NewInt64Coin("rune", 40_000_000_000)))
	fund(trader, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000_000), sdk.NewInt64Coin("rune", 40_000_000_000)))
	for _, who := range []sdk.AccAddress{fixedOwner, oracleOwner, firstLP, secondLP} {
		fund(who, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000_000), sdk.NewInt64Coin("rune", 40_000_000_000)))
	}
	require.NoError(t, app.BankKeeper.MintCoins(ctx, thortypes.ModuleName, sdk.NewCoins(sdk.NewInt64Coin("rune", 1_000_000_000_000))))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToModule(ctx, thortypes.ModuleName, thorchain.AsgardName, sdk.NewCoins(sdk.NewInt64Coin("rune", 1_000_000_000_000))))

	swapID, _, err := permission.Create(ctx, owner, swapCode, nil)
	require.NoError(t, err)
	swapInit, err := json.Marshal(map[string]any{
		"max_stream_length": 1, "stream_step_ratio": "0.5", "spread_bps": 10,
		"max_borrow_ratio": "0.25", "reserve_fee": "0.005", "min_borrow_amount": "100",
		"fee": []string{"0.00025", feeOwner.String()}, "arb_guard": nil,
	})
	require.NoError(t, err)
	maker, _, err := permission.Instantiate(ctx, swapID, owner, owner, swapInit, "mixed-maker", nil)
	require.NoError(t, err)
	require.NoError(t, app.BankKeeper.SendCoins(ctx, owner, maker, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000_000), sdk.NewInt64Coin("rune", 10_000_000_000))))
	finID, _, err := permission.Create(ctx, owner, finCode, nil)
	require.NoError(t, err)
	finInit, err := json.Marshal(map[string]any{
		"denoms": []string{"btc-btc", "rune"}, "oracles": []string{"BTC", "RUNE"},
		"market_makers": []string{maker.String()}, "arb_market_makers": []any{},
		"commits": []any{}, "arb_commits": []any{}, "tick": 8,
		"range_delta": "0.05", "range_min": "1", "fee_taker": "0.0015",
		"fee_maker": "0.00075", "fee_range": "0.00025", "fee_address": feeOwner.String(),
	})
	require.NoError(t, err)
	fin, _, err := permission.Instantiate(ctx, finID, owner, owner, finInit, "mixed-fin", nil)
	require.NoError(t, err)
	marketMsg, err := json.Marshal(map[string]any{"set_market": map[string]any{"addr": fin.String(), "enabled": true}})
	require.NoError(t, err)
	_, err = app.WasmKeeper.Sudo(ctx, maker, marketMsg)
	require.NoError(t, err)

	nodes, err := app.ThorchainKeeper.ListActiveValidators(ctx)
	require.NoError(t, err)
	require.NotEmpty(t, nodes)
	for _, node := range nodes {
		node.Version = "3.21.0"
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
	}
	managers := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec,
		runtime.NewKVStoreService(app.keys[thortypes.StoreKey]), app.BankKeeper,
		app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper)
	require.NoError(t, managers.LoadManagerIfNecessary(ctx))
	ctx = thorchain.WithSimulationManager(ctx, managers)

	place := func(who sdk.AccAddress, side, price string, amount int64, denom string) {
		msg := []byte(`{"order":[[["` + side + `",` + price + `,"` + sdk.NewInt64Coin(denom, amount).Amount.String() + `"]],null]}`)
		_, err := permission.Execute(ctx, fin, who, msg, sdk.NewCoins(sdk.NewInt64Coin(denom, amount)))
		require.NoError(t, err)
	}
	orderSide, orderDenom, offerDenom, askDenom := "base", "btc-btc", "rune", "btc-btc"
	if reverse {
		orderSide, orderDenom, offerDenom, askDenom = "quote", "rune", "btc-btc", "rune"
	}
	place(fixedOwner, orderSide, `{"fixed":"2"}`, 1_000_000_000, orderDenom)
	place(oracleOwner, orderSide, `{"oracle":0}`, 1_000_000_000, orderDenom)
	additionalOrders := make([]struct {
		owner sdk.AccAddress
		price string
	}, 0, extraOrders)
	for i := 0; i < extraOrders; i++ {
		additional := rujiraSimulationAddress(fmt.Sprintf("mixed-extra-%d", i))
		price := fmt.Sprintf("2.%04d", i+1)
		if reverse {
			price = fmt.Sprintf("1.%04d", 9999-i)
		}
		fund(additional, sdk.NewCoins(sdk.NewInt64Coin(orderDenom, 10_000_000)))
		place(additional, orderSide, `{"fixed":"`+price+`"}`, 10_000_000, orderDenom)
		additionalOrders = append(additionalOrders, struct {
			owner sdk.AccAddress
			price string
		}{additional, price})
	}
	makeRange := func(who sdk.AccAddress, low, high, spread, fee string) {
		msg, err := json.Marshal(map[string]any{"range": map[string]any{"create": map[string]any{
			"config":   map[string]string{"low": low, "high": high, "skew": "0", "spread": spread, "fee": fee},
			"slippage": nil,
		}}})
		require.NoError(t, err)
		_, err = permission.Execute(ctx, fin, who, msg, sdk.NewCoins(
			sdk.NewInt64Coin("btc-btc", 2_000_000_000), sdk.NewInt64Coin("rune", 4_000_000_000)))
		require.NoError(t, err)
	}
	makeRange(firstLP, "1.7", "2.3", "0.005", "0.001")
	makeRange(secondLP, "1.6", "2.4", "0.01", "0.002")
	if reverse {
		// Native secured-asset swaps require one bank unit per underlying unit.
		secured.Depth = cosmos.NewUint(uint64(app.BankKeeper.GetSupply(ctx, "btc-btc").Amount.Int64()))
		app.ThorchainKeeper.SetSecuredAsset(ctx, secured)
	}
	if queueCount > 0 {
		queuedOwner := rujiraSimulationAddress("mixed-queued-owner")
		const queueAmount int64 = 5_000_000
		fund(queuedOwner, sdk.NewCoins(sdk.NewInt64Coin("rune", queueAmount*int64(queueCount))))
		for i := 0; i < queueCount; i++ {
			deposit := thortypes.NewMsgDeposit(
				common.Coins{common.NewCoin(common.RuneAsset(), cosmos.NewUint(uint64(queueAmount)))},
				"=:BTC-BTC:"+queuedOwner.String()+":0/1/1", queuedOwner)
			deposit.Salt = []byte(fmt.Sprintf("mixed-queue-%d", i))
			_, err := thorchain.NewDepositHandler(managers).Run(ctx, deposit)
			require.NoError(t, err)
		}
	}
	range1Before, err := app.WasmKeeper.QuerySmart(ctx, fin, []byte(`{"range":"1"}`))
	require.NoError(t, err)
	range2Before, err := app.WasmKeeper.QuerySmart(ctx, fin, []byte(`{"range":"2"}`))
	require.NoError(t, err)
	quoteCtx := ctx.WithGasMeter(storetypes.NewGasMeter(100_000_000))
	quoteMsg, err := json.Marshal(map[string]any{"quote": map[string]any{
		"offer_denom": offerDenom, "ask_denom": askDenom, "min_price": nil, "data": nil,
	}})
	require.NoError(t, err)
	_, err = app.WasmKeeper.QuerySmart(quoteCtx, maker, quoteMsg)
	require.NoError(t, err)
	t.Logf("MIXED_FIN quote_gas=%d", quoteCtx.GasMeter().GasConsumed())
	if os.Getenv("RUJ_PERF_LIFECYCLE") == "1" {
		result, err := app.SimulateOnContext(ctx, true, SimulationRequest{
			Executions: []SimulationCall{{
				Contract: fin.String(), Sender: trader.String(),
				Msg:   json.RawMessage(`{"swap":{"yolo":{"to":null,"callback":null}}}`),
				Funds: sdk.NewCoins(sdk.NewInt64Coin(offerDenom, input)),
			}},
			Balances: []string{maker.String(), fin.String(), trader.String()},
		})
		require.NoError(t, err)
		makerCalls := 0
		var makerExecuteGas uint64
		makerExecuteDepth := ^uint32(0)
		for _, call := range result.WasmCalls {
			if call.Contract == maker.String() {
				makerCalls++
				if call.Kind == "execute" && call.Depth < makerExecuteDepth {
					makerExecuteDepth = call.Depth
					makerExecuteGas = call.GasUsed
				}
			}
		}
		eventTypes := make(map[string]int)
		nativeMakerSwaps := 0
		for _, event := range result.Events {
			eventTypes[event.Type]++
			if event.Type == "swap" {
				for _, attribute := range event.Attributes {
					if attribute.Key == "from" && attribute.Value == maker.String() {
						nativeMakerSwaps++
					}
				}
			}
		}
		makerRemaining := 0
		for _, queued := range result.QueueAfter {
			if queued.Tx.FromAddress.String() == maker.String() {
				makerRemaining++
			}
		}
		t.Logf("MIXED_SWAP queue_entries=%d lifecycle_gas=%d maker_execute_gas=%d maker_execute_depth=%d native_swap_events=%d native_maker_swaps=%d maker_swap_events=%d queue_before=%d queue_after=%d maker_remaining=%d", queueCount, result.GasUsed, makerExecuteGas, makerExecuteDepth, eventTypes["swap"], nativeMakerSwaps, eventTypes["wasm-rujira-thorchain-swap/swap"], len(result.QueueBefore), len(result.QueueAfter), makerRemaining)
		lifecycleOutcome, err := json.Marshal(map[string]any{
			"balances": map[string]string{
				"maker":  result.Balances[maker.String()].String(),
				"fin":    result.Balances[fin.String()].String(),
				"trader": result.Balances[trader.String()].String(),
			},
			"queue_after":        len(result.QueueAfter),
			"maker_remaining":    makerRemaining,
			"native_maker_swaps": nativeMakerSwaps,
		})
		require.NoError(t, err)
		t.Logf("MIXED_SWAP_OUTCOME json=%s", lifecycleOutcome)
		require.Positive(t, makerCalls)
		require.Positive(t, makerExecuteGas)
		require.Len(t, result.QueueBefore, queueCount)
		require.Positive(t, eventTypes["swap"])
		require.Positive(t, nativeMakerSwaps, "maker hedge must have a native swap event")
		require.Positive(t, eventTypes["wasm-rujira-thorchain-swap/swap"])
		require.Zero(t, makerRemaining, "maker hedge must settle by EndBlock")
	}
	traderOfferBefore := app.BankKeeper.GetBalance(ctx, trader, offerDenom).Amount
	traderAskBefore := app.BankKeeper.GetBalance(ctx, trader, askDenom).Amount
	measured := ctx.WithGasMeter(storetypes.NewGasMeter(100_000_000))
	_, err = permission.Execute(wasmtypes.WithTXCounter(measured, 1), fin, trader,
		[]byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`),
		sdk.NewCoins(sdk.NewInt64Coin(offerDenom, input)))
	require.NoError(t, err)
	traderOfferAfter := app.BankKeeper.GetBalance(ctx, trader, offerDenom).Amount
	traderAskAfter := app.BankKeeper.GetBalance(ctx, trader, askDenom).Amount
	range1After, err := app.WasmKeeper.QuerySmart(ctx, fin, []byte(`{"range":"1"}`))
	require.NoError(t, err)
	range2After, err := app.WasmKeeper.QuerySmart(ctx, fin, []byte(`{"range":"2"}`))
	require.NoError(t, err)
	prices := func() []string {
		var result []string
		for _, event := range measured.EventManager().Events() {
			if event.Type != "wasm-rujira-fin/trade" {
				continue
			}
			for _, attr := range event.Attributes {
				if string(attr.Key) == "price" {
					result = append(result, string(attr.Value))
				}
			}
		}
		return result
	}()
	t.Logf("MIXED_FIN direction=%s input=%d extra_orders=%d queue_entries=%d gas=%d trades=%d spent=%s received=%s", direction, input, extraOrders, queueCount, measured.GasMeter().GasConsumed(), len(prices), traderOfferBefore.Sub(traderOfferAfter), traderAskAfter.Sub(traderAskBefore))
	require.NotEmpty(t, prices)
	for _, source := range []string{"fixed:", "oracle:", "ccl:", maker.String()} {
		found := false
		for _, price := range prices {
			if strings.HasPrefix(price, source) {
				found = true
				break
			}
		}
		require.Truef(t, found, "missing %s from %v", source, prices)
	}
	var before1, before2, after1, after2 struct {
		Base, Quote string
		Fees        []string
	}
	require.NoError(t, json.Unmarshal(range1Before, &before1))
	require.NoError(t, json.Unmarshal(range2Before, &before2))
	require.NoError(t, json.Unmarshal(range1After, &after1))
	require.NoError(t, json.Unmarshal(range2After, &after2))
	less := func(a, b string) bool {
		x, ok := new(big.Rat).SetString(a)
		require.True(t, ok)
		y, ok := new(big.Rat).SetString(b)
		require.True(t, ok)
		return x.Cmp(y) < 0
	}
	if reverse {
		require.True(t, less(after1.Quote, before1.Quote))
		require.True(t, less(after2.Quote, before2.Quote))
		require.True(t, less(before1.Fees[0], after1.Fees[0]))
		require.True(t, less(before2.Fees[0], after2.Fees[0]))
	} else {
		require.True(t, less(after1.Base, before1.Base))
		require.True(t, less(after2.Base, before2.Base))
		require.True(t, less(before1.Fees[1], after1.Fees[1]))
		require.True(t, less(before2.Fees[1], after2.Fees[1]))
	}
	filledOrders := make([]string, 0, len(additionalOrders))
	for _, order := range additionalOrders {
		query := []byte(`{"order":["` + order.owner.String() + `","` + orderSide + `",{"fixed":"` + order.price + `"}]}`)
		data, err := app.WasmKeeper.QuerySmart(ctx, fin, query)
		require.NoError(t, err)
		var state struct{ Filled string }
		require.NoError(t, json.Unmarshal(data, &state))
		filled, ok := new(big.Rat).SetString(state.Filled)
		require.Truef(t, ok, "stress order at %s has no readable fill: %s", order.price, data)
		require.Positive(t, filled.Sign(), "stress order at %s did not fill", order.price)
		filledOrders = append(filledOrders, state.Filled)
	}
	tradeSources := make([]string, 0, len(prices))
	for _, price := range prices {
		switch {
		case strings.HasPrefix(price, "fixed:"):
			tradeSources = append(tradeSources, "fixed")
		case strings.HasPrefix(price, "oracle:"):
			tradeSources = append(tradeSources, "oracle")
		case strings.HasPrefix(price, "ccl:"):
			tradeSources = append(tradeSources, "ccl")
		case strings.HasPrefix(price, maker.String()):
			tradeSources = append(tradeSources, "maker")
		default:
			require.FailNowf(t, "unknown trade source", "price=%s", price)
		}
	}
	orderOutcome := func(who sdk.AccAddress, price any) map[string]string {
		query, err := json.Marshal(map[string]any{"order": []any{who.String(), orderSide, price}})
		require.NoError(t, err)
		response, err := app.WasmKeeper.QuerySmart(ctx, fin, query)
		require.NoError(t, err)
		var state struct {
			Offer, Remaining, Filled string
		}
		require.NoError(t, json.Unmarshal(response, &state))
		return map[string]string{"offer": state.Offer, "remaining": state.Remaining, "filled": state.Filled}
	}
	finOutcome, err := json.Marshal(map[string]any{
		"trader_spent":       traderOfferBefore.Sub(traderOfferAfter).String(),
		"trader_received":    traderAskAfter.Sub(traderAskBefore).String(),
		"trade_sources":      tradeSources,
		"extra_order_filled": filledOrders,
		"fixed_order":        orderOutcome(fixedOwner, map[string]string{"fixed": "2"}),
		"oracle_order":       orderOutcome(oracleOwner, map[string]int{"oracle": 0}),
		"range_1":            after1,
		"range_2":            after2,
		"balances": map[string]string{
			"trader":       app.BankKeeper.GetAllBalances(ctx, trader).String(),
			"fixed_owner":  app.BankKeeper.GetAllBalances(ctx, fixedOwner).String(),
			"oracle_owner": app.BankKeeper.GetAllBalances(ctx, oracleOwner).String(),
			"first_lp":     app.BankKeeper.GetAllBalances(ctx, firstLP).String(),
			"second_lp":    app.BankKeeper.GetAllBalances(ctx, secondLP).String(),
			"fee_owner":    app.BankKeeper.GetAllBalances(ctx, feeOwner).String(),
			"maker":        app.BankKeeper.GetAllBalances(ctx, maker).String(),
			"fin":          app.BankKeeper.GetAllBalances(ctx, fin).String(),
		},
	})
	require.NoError(t, err)
	t.Logf("MIXED_FIN_OUTCOME json=%s", finOutcome)
}
