// Loaded into THORNode's app test package using go test -overlay.
// Nothing in the upstream checkout needs to be edited.
package app

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"
	"testing"

	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	"github.com/cosmos/cosmos-sdk/runtime"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	schedule "gitlab.com/thorchain/thornode/v3/x/scheduler/types"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

type arbGasCase struct {
	name                   string
	markets, queue, levels int
}

var arbGasCases = []arbGasCase{
	{"flat", 1, 0, 1}, {"small", 1, 0, 1}, {"reverse", 1, 0, 1}, {"ladder", 1, 0, 8},
	{"queue-1", 1, 1, 1}, {"queue-9", 1, 9, 1}, {"queue-49", 1, 49, 1},
	{"unfunded", 1, 0, 1}, {"shared", 2, 0, 1}, {"independent", 2, 0, 1},
	{"busy", 2, 48, 1},
	{"batch-5", 5, 0, 1}, {"batch-10", 10, 0, 1}, {"batch-20", 20, 0, 1},
}

// Each independent market uses a different native pool. Depth and prices
// are deliberately synthetic, so identical work can be replayed across releases.
var arbGasAssets = []string{
	"BTC.BTC", "ETH.ETH", "LTC.LTC", "BCH.BCH", "DOGE.DOGE",
	"GAIA.ATOM", "AVAX.AVAX", "BSC.BNB", "BASE.ETH", "ZEC.ZEC",
	"XRP.XRP", "TRON.TRX", "SOL.SOL",
	"ETH.USDC-0XA0B86991C6218B36C1D19D4A2E9EB0CE3606EB48",
	"ETH.USDT-0XDAC17F958D2EE523A2206206994597C13D831EC7",
	"ETH.DAI-0X6B175474E89094C44DA98B954EEDEAC495271D0F",
	"ETH.WBTC-0X2260FAC5E5542A773AA44FBCFEDF7C193BC2C599",
	"ETH.LINK-0X514910771AF9CA656AF840DFF83E8264ECF986CA",
	"AVAX.USDC-0XB97EF9EF8734C71904D8002F8B6BC66DD9C48A6E",
	"BASE.USDC-0X833589FCD6EDB6E08F4C7C32D4F71B54BDA02913",
}

func arbJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	require.NoError(t, err)
	return data
}

func TestRujiraArbGas(t *testing.T) {
	finWasm, err := os.ReadFile(os.Getenv("RUJIRA_FIN_WASM"))
	require.NoError(t, err)
	arbWasm, err := os.ReadFile(os.Getenv("RUJIRA_ARB_WASM"))
	require.NoError(t, err)
	for _, c := range arbGasCases {
		t.Run(c.name, func(t *testing.T) { measureArbGas(t, c, finWasm, arbWasm) })
	}
}

func measureArbGas(t *testing.T, c arbGasCase, finWasm, arbWasm []byte) {
	app, ctx := simulationFixture(t)
	ctx = ctx.WithChainID("thorchain-1").WithBlockHeight(29096664)
	// Match the native build. The default mock validator version can reject
	// otherwise valid native deposits before the swap queue sees them.
	release, err := os.ReadFile("../version")
	require.NoError(t, err)
	validators, err := app.ThorchainKeeper.ListActiveValidators(ctx)
	require.NoError(t, err)
	require.NotEmpty(t, validators)
	for _, v := range validators {
		v.Version = strings.TrimSpace(string(release))
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, v))
	}
	owner := rujiraSimulationAddress("arb-bench-owner")
	fees := rujiraSimulationAddress("arb-bench-fees")
	perms := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	fund := func(a sdk.AccAddress, coin sdk.Coin) {
		coins := sdk.NewCoins(coin)
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, coins))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, a, coins))
	}
	for _, mod := range []string{thorchain.AsgardName, thorchain.ReserveName} {
		coins := sdk.NewCoins(sdk.NewInt64Coin("rune", 10_000_000_000_000))
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, coins))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToModule(ctx, types.ModuleName, mod, coins))
	}
	defaults := map[string]int64{
		"AdvSwapQueueRapidSwapMax": 3, "EnableAdvSwapQueue": 1, "L1SlipMinBps": 10,
		"MaxSwapsPerBlock": 100, "MinSwapsPerBlock": 50, "PoolCycle": 43200,
		"SecuredAssetSlipMinBps": 10, "StableSlipMinBps": 2,
		"StreamingSwapPause": 0, "WasmArbSlipMinBps": 0,
	}
	for key, v := range defaults {
		app.ThorchainKeeper.SetMimir(ctx, key, v)
	}
	finID, _, err := perms.Create(ctx, owner, finWasm, nil)
	require.NoError(t, err)
	arbID, _, err := perms.Create(ctx, owner, arbWasm, nil)
	require.NoError(t, err)
	var markets []string
	denoms := []string{"rune"}
	for i := 0; i < c.markets; i++ {
		index := i
		if c.name == "shared" {
			index = 0
		}
		asset, err := common.NewAsset(arbGasAssets[index])
		require.NoError(t, err)
		denom := strings.ToLower(strings.Replace(arbGasAssets[index], ".", "-", 1))
		if index == i {
			denoms = append(denoms, denom)
			p := thorchain.NewPool()
			p.Asset = asset
			p.Status = types.PoolStatus_Available
			p.Decimals = 8
			p.BalanceAsset = cosmos.NewUint(100_000_000_000)
			p.BalanceRune = cosmos.NewUint(200_000_000_000)
			p.LPUnits = p.BalanceAsset
			require.NoError(t, app.ThorchainKeeper.SetPool(ctx, p))
		}
		init := map[string]any{
			"denoms": []string{denom, "rune"}, "oracles": nil, "market_makers": []string{}, "arb_market_makers": []string{},
			"commits": []any{}, "arb_commits": []any{}, "tick": 4, "range_delta": "0.01", "range_min": "0.0001",
			"fee_taker": "0.0015", "fee_maker": "0.00075", "fee_range": "0.00025", "fee_address": fees.String(),
		}
		fin, _, err := perms.Instantiate(ctx, finID, owner, owner, arbJSON(t, init), fmt.Sprintf("bench-fin-%d", i), nil)
		require.NoError(t, err)
		markets = append(markets, fin.String())
		var targets []any
		side, input := "base", denom
		const amount = int64(100_000_000)
		for n := 0; n < c.levels; n++ {
			price := fmt.Sprintf("1.%02d", 50+i%5+n)
			if c.name == "flat" {
				price = "2"
			} else if c.name == "reverse" {
				side, input, price = "quote", "rune", "2.5"
			}
			targets = append(targets, []any{side, map[string]string{"fixed": price}, fmt.Sprint(amount)})
		}
		deposit := sdk.NewInt64Coin(input, amount*int64(c.levels))
		fund(owner, deposit)
		if c.name == "reverse" {
			// Pre-fund the provider in secured BTC after instantiation.
			fund(owner, sdk.NewInt64Coin(denom, 10_000_000_000))
		}
		secured := types.NewSecuredAsset(asset.GetSecuredAsset())
		secured.Depth = cosmos.NewUint(app.BankKeeper.GetSupply(ctx, denom).Amount.Uint64())
		app.ThorchainKeeper.SetSecuredAsset(ctx, secured)
		_, err = perms.Execute(ctx, fin, owner, arbJSON(t, map[string]any{"order": []any{targets, nil}}), sdk.NewCoins(deposit))
		require.NoError(t, err)
	}
	init := map[string]any{"markets": markets, "denoms": denoms, "max_queue": 128, "max_offer_bps": 250,
		"reserve_fee": "0.0001", "fee": []string{"0", fees.String()}, "chain_defaults": defaults, "prepared_facts": true}
	arb, _, err := perms.Instantiate(ctx, arbID, owner, owner, arbJSON(t, init), "bench-arb", nil)
	require.NoError(t, err)
	_, err = app.WasmKeeper.Sudo(ctx, arb, []byte(`{"set_paused":{"paused":false}}`))
	require.NoError(t, err)
	if c.name == "reverse" {
		require.NoError(t, app.BankKeeper.SendCoins(ctx, owner, arb, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000_000))))
	} else if c.name != "unfunded" {
		fund(arb, sdk.NewInt64Coin("rune", 100_000_000_000))
	}
	for _, addr := range markets {
		fin, err := sdk.AccAddressFromBech32(addr)
		require.NoError(t, err)
		msg := map[string]any{"update_config": map[string]any{"arb_market_makers": []any{map[string]string{"endblock": arb.String()}}}}
		_, err = app.WasmKeeper.Sudo(ctx, fin, arbJSON(t, msg))
		require.NoError(t, err)
	}
	trader := rujiraSimulationAddress("arb-bench-queue")
	if c.queue > 0 {
		fund(trader, sdk.NewInt64Coin("rune", int64(c.queue)*5_000_000))
		mgr := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec, runtime.NewKVStoreService(app.keys[types.StoreKey]), app.BankKeeper, app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper)
		require.NoError(t, mgr.LoadManagerIfNecessary(ctx))
		for i := 0; i < c.queue; i++ {
			deposit := types.NewMsgDeposit(common.Coins{common.NewCoin(common.RuneAsset(), cosmos.NewUint(5_000_000))}, "=:BTC-BTC:"+trader.String()+":0/1/1", trader)
			deposit.Salt = []byte(fmt.Sprintf("bench-%d", i))
			_, err = thorchain.NewDepositHandler(mgr).Run(ctx, deposit)
			require.NoError(t, err)
		}
	}
	runArbWindows(t, c, app, ctx, owner, arb, fees, trader, markets)
}

func runArbWindows(t *testing.T, c arbGasCase, app *THORChainApp, ctx sdk.Context, owner, arb, fees, trader sdk.AccAddress, markets []string) {
	const jobsPerMarket = 5
	const perBlock = schedule.MaxMsgsPerHeight / jobsPerMarket
	require.Positive(t, perBlock)
	before := simulationStateDigest(app, ctx)
	defer func() { require.Equal(t, before, simulationStateDigest(app, ctx)) }()
	var steps, control []SimulationRequest
	for start := 0; start < len(markets); start += perBlock {
		window := markets[start:min(start+perBlock, len(markets))]
		req := SimulationRequest{Balances: append([]string{arb.String(), fees.String(), trader.String()}, window...)}
		control = append(control, req)
		for _, market := range window {
			req.Executions = append(req.Executions, SimulationCall{Contract: market, Sender: owner.String(), Msg: json.RawMessage(`{"arb":{}}`)})
		}
		steps = append(steps, req)
	}
	idle, err := app.SimulateSequenceOnContext(ctx, control)
	require.NoError(t, err)
	require.Equal(t, before, simulationStateDigest(app, ctx))
	results, err := app.SimulateSequenceOnContext(ctx, steps)
	require.NoError(t, err)
	require.Len(t, results, len(steps))
	require.Len(t, idle, len(steps))
	require.Len(t, results[0].QueueBefore, c.queue)
	require.Len(t, idle[0].QueueBefore, c.queue)
	capital := "rune"
	if c.name == "reverse" {
		capital = "btc-btc"
	}
	initial := app.BankKeeper.GetBalance(ctx, arb, capital).Amount
	for i, r := range results {
		var gas []uint64
		n := len(steps[i].Executions)
		require.Equal(t, ctx.BlockHeight()+int64(i)+1, r.ExecutionHeight)
		require.Equal(t, r.ExecutionHeight, idle[i].ExecutionHeight)
		require.Empty(t, idle[i].Scheduled)
		require.Empty(t, idle[i].QueueAfter)
		if c.queue > 0 {
			// A drained queue could also be a refund. Check the trader received BTC.
			for _, settled := range []sdk.Coins{idle[i].Balances[trader.String()], r.Balances[trader.String()]} {
				require.Len(t, settled, 1)
				require.True(t, settled.AmountOf("btc-btc").IsPositive())
			}
		}
		require.Equal(t, r.NativeGasUsed+r.ScheduledGasUsed, r.GasUsed)
		require.Len(t, r.Scheduled, n*jobsPerMarket)
		for j, job := range r.Scheduled {
			require.Empty(t, job.Error, "job %d at height %d", j, r.ExecutionHeight)
			require.LessOrEqual(t, job.GasUsed, uint64(schedule.MaxScheduleExecGas))
			gas = append(gas, job.GasUsed)
			if j%jobsPerMarket == 4 {
				require.Equal(t, steps[i].Executions[j/jobsPerMarket].Contract, job.Sender)
			} else {
				require.Equal(t, arb.String(), job.Sender)
			}
		}
		lots := []map[string]string{}
		unfilled := map[string]bool{}
		for _, call := range steps[i].Executions {
			unfilled[call.Contract] = true
		}
		for _, ev := range r.Events {
			if ev.Type == "wasm-rujira-fin/arb_lot" {
				lot := map[string]string{}
				for _, attr := range ev.Attributes {
					lot[attr.Key] = attr.Value
				}
				require.Equal(t, arb.String(), lot["provider"])
				market := lot["_contract_address"]
				require.True(t, unfilled[market], "unexpected or repeated Arb lot for %s", market)
				delete(unfilled, market)
				require.NotEmpty(t, lot["offer"])
				require.NotEmpty(t, lot["ask"])
				lots = append(lots, lot)
			}
		}
		expected := n
		if c.name == "shared" {
			expected = 1
		}
		if c.name == "flat" || c.name == "unfunded" {
			expected = 0
		}
		funds := r.Balances[arb.String()]
		gain := funds.AmountOf(capital).Sub(initial)
		bookBalances := []string{}
		for _, call := range steps[i].Executions {
			bookBalances = append(bookBalances, r.Balances[call.Contract].String())
		}
		row := map[string]any{
			"case": c.name, "step": i + 1, "height": r.ExecutionHeight, "markets": n,
			"queue_before": len(r.QueueBefore), "queue_after": len(r.QueueAfter),
			"control_gas": idle[i].GasUsed, "total_gas": r.GasUsed, "native_gas": r.NativeGasUsed,
			"scheduled_gas": r.ScheduledGasUsed, "job_limit": schedule.MaxScheduleExecGas, "jobs": gas,
			"lots": lots, "delta_denom": capital, "arb_delta": gain.String(), "arb_balance": funds.String(),
			"fees": r.Balances[fees.String()].String(), "market_balances": bookBalances,
			"trader": r.Balances[trader.String()].String(),
		}
		t.Logf("ARB_GAS %s", arbJSON(t, row))
		require.Len(t, lots, expected)
		require.Empty(t, r.QueueAfter, "all swaps must settle within this fixture")
		if expected > 0 {
			require.True(t, gain.IsPositive())
		} else {
			require.True(t, gain.IsZero())
		}
		for _, coin := range funds {
			require.Equal(t, capital, coin.Denom, "unexpected unconverted balance")
		}
		initial = funds.AmountOf(capital)
	}
}
