// Loaded into the simulator's app test package with go test -overlay.
package app

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"

	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

type swapScenario struct {
	name, offer, ask string
	amount           int64
	trades, vaults   int
}

func TestRujiraSwapGas(t *testing.T) {
	// 8 decimals throughout. One stream, with a 10 bps step and a 70 bps reserve.
	for _, c := range []swapScenario{
		{"quotes", "rune", "btc-btc", 0, 0, 0},
		{"buy", "rune", "btc-btc", 100_000_000, 1, 0},
		{"sell", "btc-btc", "rune", 50_000_000, 1, 0},
		{"two-pool", "btc-btc", "eth-eth", 50_000_000, 1, 0},
		{"depth-32", "rune", "btc-btc", 6_300_000_000, 1, 0},
		{"depth-63", "rune", "btc-btc", 12_500_000_000, 1, 0},
		{"burst-8", "rune", "btc-btc", 100_000_000, 8, 0},
		{"vault-buy", "rune", "btc-btc", 100_000_000, 1, 1},
		{"vault-sell", "btc-btc", "rune", 50_000_000, 1, 1},
		{"vault-30", "rune", "btc-btc", 100_000_000, 1, 30},
	} {
		t.Run(c.name, func(t *testing.T) { measureSwap(t, c) })
	}
}

func swapJSON(t *testing.T, value any) []byte {
	t.Helper()
	buf, err := json.Marshal(value)
	require.NoError(t, err)
	return buf
}

func measureSwap(t *testing.T, c swapScenario) {
	app, ctx := simulationFixture(t)
	ctx = ctx.WithChainID("thorchain-1").WithBlockHeight(29096664)
	version, err := os.ReadFile("../version")
	require.NoError(t, err)
	validators, err := app.ThorchainKeeper.ListActiveValidators(ctx)
	require.NoError(t, err)
	require.NotEmpty(t, validators)
	for _, node := range validators {
		node.Version = strings.TrimSpace(string(version))
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
	}
	app.ThorchainKeeper.SetMimir(ctx, "WasmArbSlipMinBps", 0)
	app.ThorchainKeeper.SetMimir(ctx, "EnableAdvSwapQueue", 1)
	owner := rujiraSimulationAddress("swap-perf-owner")
	trader := rujiraSimulationAddress("swap-perf-trader")
	fees := rujiraSimulationAddress("swap-perf-fees")
	perms := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	coins := func(denom string, amount int64) sdk.Coins { return sdk.NewCoins(sdk.NewInt64Coin(denom, amount)) }
	mint := func(addr sdk.AccAddress, denom string, amount int64) {
		funds := coins(denom, amount)
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, funds))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, addr, funds))
	}
	for _, mod := range []string{thorchain.AsgardName, thorchain.ReserveName} {
		funds := coins("rune", 1_000_000_000_000)
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, funds))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToModule(ctx, types.ModuleName, mod, funds))
	}
	load := func(key string) uint64 {
		code, err := os.ReadFile(os.Getenv(key))
		require.NoError(t, err)
		id, _, err := perms.Create(ctx, owner, code, nil)
		require.NoError(t, err)
		return id
	}
	deploy := func(id uint64, label string, msg any) sdk.AccAddress {
		addr, _, err := perms.Instantiate(ctx, id, owner, owner, swapJSON(t, msg), label, nil)
		require.NoError(t, err)
		return addr
	}
	sudo := func(addr sdk.AccAddress, msg any) {
		_, err := app.WasmKeeper.Sudo(ctx, addr, swapJSON(t, msg))
		require.NoError(t, err)
	}
	maker := deploy(load("RUJ_PERF_SWAP_WASM"), "swap", map[string]any{
		"max_stream_length": 1, "stream_step_ratio": "1", "spread_bps": 10, "max_borrow_ratio": "0.25",
		"reserve_fee": "0.007", "min_borrow_amount": "100", "fee": []string{"0.00025", fees.String()}, "arb_guard": nil,
	})
	quote := "rune"
	if c.ask == "eth-eth" {
		quote = c.ask
	}
	fin := deploy(load("RUJ_PERF_FIN_WASM"), "fin", map[string]any{
		"denoms": []string{"btc-btc", quote}, "oracles": nil, "market_makers": []string{maker.String()},
		"arb_market_makers": []string{}, "commits": []any{}, "arb_commits": []any{}, "tick": 8,
		"range_delta": "0.05", "range_min": "1", "fee_taker": "0.0015", "fee_maker": "0.00075",
		"fee_range": "0.00025", "fee_address": fees.String(),
	})
	sudo(maker, map[string]any{"set_market": map[string]any{"addr": fin.String(), "enabled": true}})
	if c.trades > 0 {
		mint(trader, c.offer, c.amount*int64(c.trades))
	}
	var vault sdk.AccAddress
	const inventory = int64(20_000_000_000)
	if c.vaults == 0 {
		mint(maker, c.ask, inventory)
		if c.name == "quotes" {
			mint(maker, c.offer, inventory)
		}
	} else {
		id := load("RUJ_PERF_VAULT_WASM")
		for i := 0; i < c.vaults; i++ {
			denom := c.ask
			if i > 0 {
				denom = fmt.Sprintf("bench-vault-%02d", i)
			}
			v := deploy(id, fmt.Sprintf("vault-%d", i), map[string]any{
				"denom": denom, "interest": map[string]string{"target_utilization": "0.85", "base_rate": "0", "step1": "0.05", "step2": "0.95"},
				"receipt": map[string]any{"description": "Benchmark shares", "display": "gTEST", "name": "Benchmark shares", "symbol": "gTEST"},
				"fee":     "0.1", "fee_address": fees.String(),
			})
			sudo(v, map[string]any{"set_borrower": map[string]string{"contract": maker.String(), "limit": fmt.Sprint(inventory)}})
			sudo(maker, map[string]any{"set_vault": map[string]string{"denom": denom, "vault": v.String()}})
			if i == 0 {
				vault = v
				mint(owner, denom, inventory)
				_, err := perms.Execute(ctx, v, owner, []byte(`{"deposit":{"callback":null}}`), coins(denom, inventory))
				require.NoError(t, err)
			}
		}
	}
	for _, denom := range []string{c.offer, c.ask} {
		if denom == "rune" {
			continue
		}
		asset, err := common.NewAsset(strings.ToUpper(strings.Replace(denom, "-", ".", 1)))
		require.NoError(t, err)
		p := thorchain.NewPool()
		p.Asset = asset
		p.Status = types.PoolStatus_Available
		p.Decimals = 8
		p.BalanceAsset = cosmos.NewUint(100_000_000_000)
		p.BalanceRune = cosmos.NewUint(200_000_000_000)
		p.LPUnits = p.BalanceAsset
		require.NoError(t, app.ThorchainKeeper.SetPool(ctx, p))
		secured := types.NewSecuredAsset(asset.GetSecuredAsset())
		secured.Depth = cosmos.NewUint(app.BankKeeper.GetSupply(ctx, denom).Amount.Uint64())
		app.ThorchainKeeper.SetSecuredAsset(ctx, secured)
	}
	before := simulationStateDigest(app, ctx)
	defer func() { require.Equal(t, before, simulationStateDigest(app, ctx)) }()
	if c.name == "quotes" {
		// Manager initialization writes native setup state. Isolate that work
		// and verify both that queries are read-only and the parent is unchanged.
		queries, _ := ctx.CacheContext()
		manager := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec, app.keys[types.StoreKey], app.BankKeeper, app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper, &thorchain.Tracer{})
		require.NoError(t, manager.LoadManagerIfNecessary(queries))
		queries = thorchain.WithSimulationManager(queries, manager)
		ready := simulationStateDigest(app, queries)
		measureSwapQuotes(t, app, queries, fin, maker)
		require.Equal(t, ready, simulationStateDigest(app, queries))
		return
	}
	wallets := []string{maker.String(), fin.String(), fees.String(), trader.String()}
	req := SimulationRequest{Balances: wallets}
	for i := 0; i < c.trades; i++ {
		req.Executions = append(req.Executions, SimulationCall{Contract: fin.String(), Sender: trader.String(),
			Msg: json.RawMessage(`{"swap":{"yolo":{"to":null,"callback":null}}}`), Funds: coins(c.offer, c.amount)})
	}
	if c.vaults > 0 {
		req.Balances = append(req.Balances, vault.String())
		req.AfterQueries = []SimulationCall{{Contract: vault.String(), Msg: swapJSON(t, map[string]any{"borrower": map[string]string{"addr": maker.String()}})}}
	}
	steps := []SimulationRequest{req}
	if c.vaults > 0 {
		steps = append(steps, SimulationRequest{Balances: req.Balances, AfterQueries: req.AfterQueries,
			Executions: []SimulationCall{{Contract: maker.String(), Sender: owner.String(), Msg: json.RawMessage(`{"repay":{}}`)}}})
	}
	controls := make([]SimulationRequest, len(steps))
	for i, r := range steps {
		controls[i].Balances = r.Balances
	}
	idle, err := app.SimulateSequenceOnContext(ctx, controls)
	require.NoError(t, err)
	require.Equal(t, before, simulationStateDigest(app, ctx))
	results, err := app.SimulateSequenceOnContext(ctx, steps)
	require.NoError(t, err)
	require.Len(t, results, len(steps))
	require.Len(t, idle, len(steps))
	r := results[0]
	var hedges, fills, borrows, slices int
	var lots []map[string]string
	for _, event := range r.Events {
		switch event.Type {
		case "swap":
			for _, attr := range event.Attributes {
				if attr.Key == "from" && attr.Value == maker.String() {
					hedges++
				}
			}
		case "wasm-rujira-fin/trade":
			slices++
		case "wasm-rujira-ghost-vault/borrow":
			borrows++
		case "wasm-rujira-thorchain-swap/swap":
			fills++
			trade := map[string]string{}
			for _, attr := range event.Attributes {
				trade[attr.Key] = attr.Value
			}
			require.Equal(t, fin.String(), trade["pair"])
			lots = append(lots, trade)
		}
	}
	var makerGas uint64
	var calls int
	for _, call := range r.WasmCalls {
		if call.Contract == maker.String() && call.Kind == "execute" && call.Depth == 1 {
			makerGas += call.GasUsed
			calls++
		}
	}
	expectedSlices := c.trades
	if c.name == "depth-32" {
		expectedSlices = 32
	}
	if c.name == "depth-63" {
		expectedSlices = 63
	}
	require.Equal(t, expectedSlices, slices)
	require.Equal(t, c.trades, calls)
	require.Positive(t, makerGas)
	require.Equal(t, c.trades, fills)
	expectedHops := c.trades
	if c.name == "two-pool" {
		expectedHops = 2
	}
	require.Equal(t, expectedHops, hedges)
	require.Empty(t, r.QueueBefore)
	require.Empty(t, r.QueueAfter)
	require.True(t, r.Balances[trader.String()].AmountOf(c.offer).IsZero(), "unexpected input refund")
	require.True(t, r.Balances[trader.String()].AmountOf(c.ask).IsPositive())
	require.True(t, r.Balances[maker.String()].AmountOf(c.ask).IsPositive())
	require.True(t, r.Balances[maker.String()].AmountOf(c.offer).IsZero())
	row := map[string]any{
		"case": c.name, "gas": r.GasUsed, "control": idle[0].GasUsed, "maker_gas": makerGas,
		"trades": fills, "slices": slices, "hedges": hedges, "lots": lots, "fees": r.Balances[fees.String()].String(),
		"maker": r.Balances[maker.String()].String(), "trader": r.Balances[trader.String()].String(),
		"fin": r.Balances[fin.String()].String(), "borrows": borrows,
	}
	if c.vaults > 0 {
		require.Equal(t, 1, borrows)
		debt := func(s *SimulationResult) string {
			require.Len(t, s.QueryResults, 1)
			var b struct{ Current string }
			require.NoError(t, json.Unmarshal(s.QueryResults[0], &b))
			return b.Current
		}
		paid := results[1]
		require.Equal(t, r.ExecutionHeight+1, paid.ExecutionHeight)
		require.Empty(t, paid.QueueAfter)
		d, err := strconv.ParseUint(debt(r), 10, 64)
		require.NoError(t, err)
		require.Positive(t, d)
		require.Equal(t, "0", debt(paid))
		require.Equal(t, inventory, paid.Balances[vault.String()].AmountOf(c.ask).Int64())
		row["debt_before"] = d
		row["debt_after"] = debt(paid)
		row["repay_gas"] = paid.GasUsed
		row["repay_control"] = idle[1].GasUsed
		row["after_repay"] = paid.Balances[maker.String()].String()
		row["vault"] = paid.Balances[vault.String()].String()
	} else {
		require.Zero(t, borrows)
	}
	t.Logf("SWAP_GAS %s", swapJSON(t, row))
}

// Record the identical first 63 quotes separately from the next response.
// The next response can end the ladder on one build only.
func measureSwapQuotes(t *testing.T, app *THORChainApp, ctx sdk.Context, fin, maker sdk.AccAddress) {
	for _, side := range []string{"buy", "sell"} {
		offer, ask := "rune", "btc-btc"
		if side == "sell" {
			offer, ask = ask, offer
		}
		metered := ctx.WithGasMeter(storetypes.NewGasMeter(200_000_000))
		var cursor, price any
		hash := sha256.New()
		var depth uint64
		for i := 1; i <= 64; i++ {
			msg := swapJSON(t, map[string]any{"quote": map[string]any{
				"offer_denom": offer, "ask_denom": ask, "min_price": price, "data": cursor,
			}})
			start := metered.GasMeter().GasConsumed()
			buf, err := app.WasmKeeper.QuerySmart(metered, maker, msg)
			require.NoError(t, err)
			gas := metered.GasMeter().GasConsumed()
			var q *struct{ Price, Size, Data string }
			require.NoError(t, json.Unmarshal(buf, &q))
			if i == 64 {
				t.Logf("SWAP_GAS %s", swapJSON(t, map[string]any{"case": side + "-next", "gas": gas - start, "quoted": q != nil}))
				break
			}
			require.NotNil(t, q)
			require.NotEmpty(t, q.Data)
			size, err := strconv.ParseUint(q.Size, 10, 64)
			require.NoError(t, err)
			require.Positive(t, size)
			depth += size
			fmt.Fprintf(hash, "%s/%s\n", q.Price, q.Size)
			cursor, price = q.Data, q.Price
			if i == 1 || i == 32 || i == 63 {
				t.Logf("SWAP_GAS %s", swapJSON(t, map[string]any{"case": fmt.Sprintf("%s-quote-%d", side, i), "gas": gas,
					"output": ask, "depth": depth, "ladder": fmt.Sprintf("%x", hash.Sum(nil))}))
			}
		}
	}
	for _, n := range []int{20, 255} {
		metered := ctx.WithGasMeter(storetypes.NewGasMeter(200_000_000))
		buf, err := app.WasmKeeper.QuerySmart(metered, fin, swapJSON(t, map[string]any{"book": map[string]int{"limit": n}}))
		if err != nil {
			require.Equal(t, 255, n)
			require.Contains(t, err.Error(), "market maker quote tier bound reached")
			t.Logf("SWAP_GAS %s", swapJSON(t, map[string]any{"case": "book-255", "status": "tier-bound"}))
			continue
		}
		var book struct{ Base, Quote []json.RawMessage }
		require.NoError(t, json.Unmarshal(buf, &book))
		require.Len(t, book.Base, min(n, 63))
		require.Len(t, book.Quote, min(n, 63))
		t.Logf("SWAP_GAS %s", swapJSON(t, map[string]any{"case": fmt.Sprintf("book-%d", n),
			"status": "ok", "gas": metered.GasMeter().GasConsumed(), "base": len(book.Base), "quote": len(book.Quote),
			"levels": fmt.Sprintf("%x", sha256.Sum256(buf))}))
	}
	measureBookLatency(t, app, ctx, fin)
}

// Measure warm FIN book reads and the same tier-bound fallback sequence as the
// API. This wall time is local simulator time; it does not include API or network
// latency. Separate log rows keep nondeterministic time out of gas comparisons.
func measureBookLatency(t *testing.T, app *THORChainApp, ctx sdk.Context, fin sdk.AccAddress) {
	for _, requested := range []int{20, 255} {
		var expected [32]byte
		for repetition := 1; repetition <= 7; repetition++ {
			limit := requested
			var elapsed int64
			var gas uint64
			var attempts []int
			for {
				metered := ctx.WithGasMeter(storetypes.NewGasMeter(200_000_000))
				msg := swapJSON(t, map[string]any{"book": map[string]int{"limit": limit}})
				started := time.Now()
				buf, err := app.WasmKeeper.QuerySmart(metered, fin, msg)
				elapsed += time.Since(started).Nanoseconds()
				gas += metered.GasMeter().GasConsumed()
				attempts = append(attempts, limit)
				if err != nil {
					require.Contains(t, err.Error(), "market maker quote tier bound reached")
					require.Greater(t, limit, 1)
					limit /= 2
					continue
				}
				var book struct{ Base, Quote []json.RawMessage }
				require.NoError(t, json.Unmarshal(buf, &book))
				digest := sha256.Sum256(buf)
				if repetition > 1 {
					require.Equal(t, expected, digest)
				}
				expected = digest
				t.Logf("BOOK_LATENCY %s", swapJSON(t, map[string]any{
					"requested": requested, "repetition": repetition, "attempts": attempts,
					"elapsed_ns": elapsed, "gas": gas, "base": len(book.Base),
					"quote": len(book.Quote), "book_sha256": fmt.Sprintf("%x", digest),
				}))
				break
			}
		}
	}
}
