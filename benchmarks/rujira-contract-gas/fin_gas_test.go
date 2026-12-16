// Loaded into THORNode's app tests by fin.py. All state is synthetic.
package app

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"math/big"
	"os"
	"strings"
	"testing"
	"time"

	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

const finGasLimit = 100_000_000

type finWorkload struct {
	app                      *THORChainApp
	fin, maker, trader, fees sdk.AccAddress
}

func finJSON(v any) []byte {
	data, err := json.Marshal(v)
	if err != nil {
		panic(err)
	}
	return data
}

func finCoin(denom string, amount int64) sdk.Coins {
	return sdk.NewCoins(sdk.NewInt64Coin(denom, amount))
}

func (f finWorkload) fund(t *testing.T, ctx sdk.Context, who sdk.AccAddress, coins sdk.Coins) {
	t.Helper()
	require.NoError(t, f.app.BankKeeper.MintCoins(ctx, types.ModuleName, coins))
	require.NoError(t, f.app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, who, coins))
}

func (f finWorkload) place(t *testing.T, ctx sdk.Context, who sdk.AccAddress, msg []byte, coins sdk.Coins) {
	t.Helper()
	f.fund(t, ctx, who, coins)
	_, err := wasmkeeper.NewDefaultPermissionKeeper(&f.app.WasmKeeper).Execute(ctx, f.fin, who, msg, coins)
	require.NoError(t, err)
}

func newFINWorkload(t *testing.T) (finWorkload, sdk.Context) {
	app, ctx := simulationFixture(t)
	ctx = ctx.WithChainID("thorchain-1").WithBlockHeight(29096664)
	version, err := os.ReadFile("../version")
	require.NoError(t, err)
	nodes, err := app.ThorchainKeeper.ListActiveValidators(ctx)
	require.NoError(t, err)
	require.NotEmpty(t, nodes)
	for _, node := range nodes {
		node.Version = strings.TrimSpace(string(version))
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
	}
	app.ThorchainKeeper.SetMimir(ctx, "WasmArbSlipMinBps", 0)
	app.ThorchainKeeper.SetMimir(ctx, "EnableAdvSwapQueue", 1)
	for symbol, price := range map[string]string{"BTC": "2", "RUNE": "1"} {
		require.NoError(t, app.ThorchainKeeper.SetPrice(ctx, types.OraclePrice{Symbol: symbol, Price: price}))
	}
	pool := thorchain.NewPool()
	pool.Asset = common.BTCAsset
	pool.Status = types.PoolStatus_Available
	pool.Decimals = 8
	pool.BalanceAsset = cosmos.NewUint(100_000_000_000)
	pool.BalanceRune = cosmos.NewUint(200_000_000_000)
	pool.LPUnits = pool.BalanceAsset
	require.NoError(t, app.ThorchainKeeper.SetPool(ctx, pool))
	secured := types.NewSecuredAsset(common.BTCAsset.GetSecuredAsset())
	secured.Depth = pool.BalanceAsset
	app.ThorchainKeeper.SetSecuredAsset(ctx, secured)
	owner := rujiraSimulationAddress("fin-owner")
	f := finWorkload{app: app, trader: rujiraSimulationAddress("fin-trader"), fees: rujiraSimulationAddress("fin-fees")}
	perms := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	deploy := func(key, label string, msg any) sdk.AccAddress {
		code, err := os.ReadFile(os.Getenv(key))
		require.NoError(t, err)
		id, _, err := perms.Create(ctx, owner, code, nil)
		require.NoError(t, err)
		addr, _, err := perms.Instantiate(ctx, id, owner, owner, finJSON(msg), label, nil)
		require.NoError(t, err)
		return addr
	}
	f.maker = deploy("RUJ_PERF_SWAP_WASM", "swap", map[string]any{
		"max_stream_length": 1, "stream_step_ratio": "1", "spread_bps": 10, "max_borrow_ratio": "0.25",
		"reserve_fee": "0.007", "min_borrow_amount": "100", "fee": []string{"0.00025", f.fees.String()}, "arb_guard": nil,
	})
	f.fin = deploy("RUJ_PERF_FIN_WASM", "fin", map[string]any{
		"denoms": []string{"btc-btc", "rune"}, "oracles": []string{"BTC", "RUNE"}, "market_makers": []string{},
		"arb_market_makers": []any{}, "commits": []any{}, "arb_commits": []any{}, "tick": 8,
		"range_delta": "0.05", "range_min": "1", "fee_taker": "0.0015", "fee_maker": "0.00075",
		"fee_range": "0.00025", "fee_address": f.fees.String(),
	})
	_, err = app.WasmKeeper.Sudo(ctx, f.maker, finJSON(map[string]any{"set_market": map[string]any{"addr": f.fin.String(), "enabled": true}}))
	require.NoError(t, err)
	f.fund(t, ctx, f.maker, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 20_000_000_000), sdk.NewInt64Coin("rune", 20_000_000_000)))
	f.fund(t, ctx, f.trader, finCoin("rune", 20_000_000_000))
	mgr := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec, app.keys[types.StoreKey], app.BankKeeper, app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper, &thorchain.Tracer{})
	require.NoError(t, mgr.LoadManagerIfNecessary(ctx))
	return f, thorchain.WithSimulationManager(ctx, mgr)
}

type finObservation struct {
	Gas     uint64         `json:"gas"`
	TimeNS  int64          `json:"time_ns"`
	Outcome map[string]any `json:"outcome"`
}

type finProbe func(sdk.Context) finObservation

// Replay each operation from exactly the same state. Discard one warm-up and
// require stable metering and outcomes even though elapsed time varies.
func (f finWorkload) measure(t *testing.T, ctx sdk.Context, name string, probe finProbe) {
	t.Helper()
	const samples = 10
	var first finObservation
	var times []int64
	for i := 0; i <= samples; i++ {
		child, _ := ctx.CacheContext()
		got := probe(child.WithGasMeter(storetypes.NewGasMeter(finGasLimit)))
		require.Positive(t, got.Gas)
		if i == 0 {
			first = got
			continue
		}
		require.Equal(t, first.Gas, got.Gas, name)
		require.Equal(t, first.Outcome, got.Outcome, name)
		times = append(times, got.TimeNS)
	}
	t.Logf("FIN_GAS %s", finJSON(map[string]any{"case": name, "gas": first.Gas, "times_ns": times, "outcome": first.Outcome, "limit": finGasLimit}))
}

func (f finWorkload) book(t *testing.T, n int) finProbe {
	msg := finJSON(map[string]any{"book": map[string]int{"limit": n}})
	return func(ctx sdk.Context) finObservation {
		start := time.Now()
		data, err := f.app.WasmKeeper.QuerySmart(ctx, f.fin, msg)
		ns := time.Since(start).Nanoseconds()
		gas := ctx.GasMeter().GasConsumed()
		require.NoError(t, err)
		var book struct {
			Base, Quote []struct{ Price, Total string }
		}
		require.NoError(t, json.Unmarshal(data, &book))
		for _, side := range [][]struct{ Price, Total string }{book.Base, book.Quote} {
			require.Len(t, side, n)
			seen := map[string]bool{}
			for _, level := range side {
				require.NotEmpty(t, level.Price)
				require.False(t, seen[level.Price])
				seen[level.Price] = true
				require.NotEmpty(t, level.Total)
				require.NotEqual(t, "0", level.Total)
			}
		}
		return finObservation{gas, ns, map[string]any{"base": len(book.Base), "quote": len(book.Quote), "bytes": len(data), "sha256": fmt.Sprintf("%x", sha256.Sum256(data))}}
	}
}

// For each LP, check its real reserves and fees outside the trade meter.
func (f finWorkload) rangeState(t *testing.T, ctx sdk.Context, n int) [][3]string {
	out := make([][3]string, n)
	for i := range out {
		b, err := f.app.WasmKeeper.QuerySmart(ctx, f.fin, finJSON(map[string]string{"range": fmt.Sprint(i + 1)}))
		require.NoError(t, err)
		var r struct {
			Base, Quote string
			Fees        []string
		}
		require.NoError(t, json.Unmarshal(b, &r))
		require.Len(t, r.Fees, 2)
		out[i] = [3]string{r.Base, r.Quote, r.Fees[1]}
	}
	return out
}

func (f finWorkload) transaction(t *testing.T, msg []byte, amount int64, source string, withMaker bool, ranges [][3]string) finProbe {
	coins := finCoin("rune", amount)
	perms := wasmkeeper.NewDefaultPermissionKeeper(&f.app.WasmKeeper)
	return func(ctx sdk.Context) finObservation {
		before := len(f.app.WasmKeeper.SimulationTrace(ctx))
		measured := wasmtypes.WithTXCounter(ctx, 1)
		start := time.Now()
		_, err := perms.Execute(measured, f.fin, f.trader, msg, coins)
		ns := time.Since(start).Nanoseconds()
		gas := ctx.GasMeter().GasConsumed()
		require.NoError(t, err)
		queries := 0
		for _, call := range f.app.WasmKeeper.SimulationTrace(ctx)[before:] {
			if call.Contract == f.maker.String() {
				require.Equal(t, "query", call.Kind)
				require.Empty(t, call.Error)
				var msg map[string]json.RawMessage
				require.NoError(t, json.Unmarshal(call.Msg, &msg))
				require.Contains(t, msg, "quote")
				queries++
			}
		}
		require.Equal(t, withMaker, queries > 0, "unexpected Swap query count %d", queries)
		trades, arbs := 0, 0
		for _, event := range ctx.EventManager().Events() {
			switch event.Type {
			case "wasm-rujira-fin/arb":
				arbs++
			case "wasm-rujira-fin/trade":
				trades++
				if source == "fixed" || source == "ccl" {
					price := ""
					for _, a := range event.Attributes {
						if a.Key == "price" {
							price = a.Value
						}
					}
					require.True(t, strings.HasPrefix(price, source+":"), "unexpected trade %s", price)
				}
			}
		}
		post := ctx.WithGasMeter(storetypes.NewInfiniteGasMeter())
		balances := f.app.BankKeeper.GetAllBalances(post, f.trader)
		spent := 20_000_000_000 - balances.AmountOf("rune").Int64()
		received := balances.AmountOf("btc-btc").Int64()
		if source == "ccl" {
			// FIN 196 can leave one atom unspent at a range boundary.
			// Keep the observed spend in the recorded economic outcome.
			require.True(t, spent == amount || spent == amount-1, "range spend %d of %d", spent, amount)
		} else {
			require.Equal(t, amount, spent)
		}
		fees := f.app.BankKeeper.GetAllBalances(post, f.fees)
		if source == "cross" {
			require.Positive(t, arbs)
			require.Positive(t, trades)
			require.False(t, fees.IsZero())
		} else {
			require.Zero(t, arbs)
			if source == "idle" {
				require.Zero(t, trades)
				require.True(t, fees.IsZero())
			}
		}
		if source == "fixed" || source == "ccl" {
			require.Positive(t, trades)
			require.Positive(t, received)
			if source == "fixed" {
				require.Equal(t, 1, trades)
			}
		} else {
			require.Zero(t, received)
		}
		outcome := map[string]any{"spent": spent, "received": received, "fee_balance": fees.String(), "trades": trades, "arbs": arbs, "maker_queries": queries}
		if len(ranges) > 0 {
			after := f.rangeState(t, post, len(ranges))
			for i, r := range after {
				for j, v := range r {
					a, ok := new(big.Rat).SetString(v)
					require.True(t, ok)
					b, ok := new(big.Rat).SetString(ranges[i][j])
					require.True(t, ok)
					require.Equal(t, []int{-1, 1, 1}[j], a.Cmp(b), "range %d field %d", i+1, j)
				}
			}
			outcome["positions"] = len(ranges)
			outcome["lp_sha256"] = fmt.Sprintf("%x", sha256.Sum256(finJSON(after)))
		}
		return finObservation{gas, ns, outcome}
	}
}

func finOrder(side string, price any, amount int64) []byte {
	return finJSON(map[string]any{"order": []any{[][]any{{side, price, fmt.Sprint(amount)}}, nil}})
}

func TestRujiraFINPerformance(t *testing.T) {
	if os.Getenv("RUJ_PERF_FIN_WASM") == "" && os.Getenv("RUJ_PERF_SWAP_WASM") == "" {
		t.Skip("optional FIN performance suite")
	}
	f, root := newFINWorkload(t)
	ctx, _, cleanup, err := f.app.WasmKeeper.NewSimulationContext(root, nil, "")
	require.NoError(t, err)
	defer cleanup()
	before := simulationStateDigest(f.app, root)
	defer func() { require.Equal(t, before, simulationStateDigest(f.app, root)) }()
	buy := []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`)
	fixed := func(price string) any { return map[string]string{"fixed": price} }
	// Fund the entire book at setup, then measure just the read or trade.
	t.Run("depth", func(t *testing.T) {
		book, _ := ctx.CacheContext()
		lp := rujiraSimulationAddress("fin-depth")
		for n := 1; n <= 255; n++ {
			size := int64(100_000_000)
			if n == 1 {
				size = 10_000_000_000
			}
			f.place(t, book, lp, finOrder("base", fixed(fmt.Sprintf("2.%04d", n-1)), size), finCoin("btc-btc", size))
			f.place(t, book, lp, finOrder("quote", fixed(fmt.Sprintf("1.%04d", 9901-n)), size), finCoin("rune", size))
			switch n {
			case 1, 32, 128, 255:
				f.measure(t, book, fmt.Sprintf("small-%d", n), f.transaction(t, buy, 10_000_000_000, "fixed", false, nil))
			}
		}
		for _, n := range []int{20, 100, 255} {
			f.measure(t, book, fmt.Sprintf("book-%d", n), f.book(t, n))
		}
	})
	t.Run("maker", func(t *testing.T) {
		// The keeper retains only the first 256 calls. Isolate this trace
		// from order-book setup so the nested quote stays observable.
		isolated, _, release, err := f.app.WasmKeeper.NewSimulationContext(root, nil, "")
		require.NoError(t, err)
		defer release()
		book, _ := isolated.CacheContext()
		f.place(t, book, rujiraSimulationAddress("fin-order"), finOrder("base", fixed("2"), 10_000_000_000), finCoin("btc-btc", 10_000_000_000))
		for _, on := range []bool{false, true} {
			market, _ := book.CacheContext()
			makers := []string{}
			if on {
				makers = append(makers, f.maker.String())
				// Verify that the funded maker offers real liquidity outside
				// the measurement. The measured call must still choose FIN.
				q, err := f.app.WasmKeeper.QuerySmart(market, f.maker, []byte(`{"quote":{"offer_denom":"rune","ask_denom":"btc-btc","min_price":null,"data":null}}`))
				require.NoError(t, err)
				var quote struct{ Price, Size string }
				require.NoError(t, json.Unmarshal(q, &quote))
				require.NotEmpty(t, quote.Price)
				require.NotEmpty(t, quote.Size)
				require.NotEqual(t, "0", quote.Size)
			}
			_, err := f.app.WasmKeeper.Sudo(market, f.fin, finJSON(map[string]any{"update_config": map[string]any{"market_makers": makers}}))
			require.NoError(t, err)
			f.measure(t, market, fmt.Sprintf("maker-%t", on), f.transaction(t, buy, 10_000_000_000, "fixed", on, nil))
		}
	})
	t.Run("arbitrage", func(t *testing.T) {
		book, _ := ctx.CacheContext()
		f.place(t, book, rujiraSimulationAddress("fin-ask"), finOrder("base", fixed("2.02"), 100_000_000), finCoin("btc-btc", 100_000_000))
		f.place(t, book, rujiraSimulationAddress("fin-bid"), finOrder("quote", map[string]int{"oracle": 0}, 206_000_000), finCoin("rune", 206_000_000))
		for _, c := range []struct{ name, price string }{{"idle", "2"}, {"cross", "2.06"}} {
			market, _ := book.CacheContext()
			market = market.WithBlockHeight(book.BlockHeight() + 1)
			require.NoError(t, f.app.ThorchainKeeper.SetPrice(market, types.OraclePrice{Symbol: "BTC", Price: c.price}))
			f.measure(t, market, "arb-"+c.name, f.transaction(t, finOrder("quote", fixed("1.90"), 100_000_000), 100_000_000, c.name, false, nil))
		}
	})
	for _, n := range []int{2, 10, 50, 100, 200} {
		name := fmt.Sprintf("ccl-%d", n)
		t.Run(name, func(t *testing.T) {
			market, _ := ctx.CacheContext()
			msg := []byte(`{"range":{"create":{"config":{"low":"1.7","high":"2.3","skew":"0","spread":"0.005","fee":"0.001"},"slippage":null}}}`)
			// Hold total deposited liquidity and order size constant.
			coins := sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 20_000_000_000/int64(n)), sdk.NewInt64Coin("rune", 40_000_000_000/int64(n)))
			for i := 0; i < n; i++ {
				f.place(t, market, rujiraSimulationAddress(fmt.Sprintf("fin-lp-%d", i)), msg, coins)
			}
			f.measure(t, market, name, f.transaction(t, buy, 100_000_000, "ccl", false, f.rangeState(t, market, n)))
		})
	}
}
