// Loaded with fin_gas_test.go by fin.py. All balances are synthetic.
package app

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"math/big"
	"os"
	"testing"
	"time"

	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

const finUnit int64 = 100_000_000

var finMarketSwap = []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`)

type finOrderState struct {
	Rate, Remaining, Filled string
}

type finRangeState struct {
	Base, Quote string
	Fees        [2]string
}

type finOps struct {
	finWorkload
	t  *testing.T
	lp sdk.AccAddress
}

type finAction struct {
	sender sdk.AccAddress
	msg    []byte
	funds  sdk.Coins
}

func (f finOps) observe(ctx sdk.Context, a finAction, check func(sdk.Context) map[string]any) finObservation {
	f.t.Helper()
	perms := wasmkeeper.NewDefaultPermissionKeeper(&f.app.WasmKeeper)
	balance := func(ctx sdk.Context, address sdk.AccAddress) sdk.Coins {
		return f.app.BankKeeper.GetAllBalances(ctx.WithGasMeter(storetypes.NewInfiniteGasMeter()), address)
	}
	start := time.Now()
	_, err := perms.Execute(wasmtypes.WithTXCounter(ctx, 1), f.fin, a.sender, a.msg, a.funds)
	elapsed := time.Since(start)
	gas := ctx.GasMeter().GasConsumed()
	require.NoError(f.t, err)
	outcome := check(ctx.WithGasMeter(storetypes.NewInfiniteGasMeter()))
	outcome["lp_balance"] = balance(ctx, f.lp).String()
	outcome["trader_balance"] = balance(ctx, f.trader).String()
	outcome["fin_balance"] = balance(ctx, f.fin).String()
	outcome["fee_balance"] = balance(ctx, f.fees).String()
	return finObservation{gas, elapsed.Nanoseconds(), outcome}
}

// Measure identical initial state, then apply one successful transition to
// advance the lifecycle fixture. Setup and assertions are outside the meter.
func (f finOps) step(ctx sdk.Context, name string, a finAction, check func(sdk.Context) map[string]any) {
	f.t.Helper()
	probe := func(ctx sdk.Context) finObservation { return f.observe(ctx, a, check) }
	f.measure(f.t, ctx, name, probe)
	child, commit := ctx.CacheContext()
	probe(child.WithGasMeter(storetypes.NewGasMeter(finGasLimit)))
	commit()
}

func (f finOps) orders(ctx sdk.Context) []finOrderState {
	f.t.Helper()
	msg := finJSON(map[string]any{"orders": map[string]any{"owner": f.lp.String(), "limit": 100}})
	data, err := f.app.WasmKeeper.QuerySmart(ctx, f.fin, msg)
	require.NoError(f.t, err)
	var result struct{ Orders []finOrderState }
	require.NoError(f.t, json.Unmarshal(data, &result))
	return result.Orders
}

func (f finOps) amount(ctx sdk.Context, who sdk.AccAddress, denom string) int64 {
	return f.app.BankKeeper.GetBalance(ctx, who, denom).Amount.Int64()
}

func (f finOps) orderCheck(remaining, filled string) func(sdk.Context) map[string]any {
	return func(ctx sdk.Context) map[string]any {
		orders := f.orders(ctx)
		require.Len(f.t, orders, 1)
		require.Equal(f.t, remaining, orders[0].Remaining)
		if filled == "" {
			require.NotEmpty(f.t, orders[0].Filled)
			require.NotEqual(f.t, "0", orders[0].Filled)
		} else {
			require.Equal(f.t, filled, orders[0].Filled)
		}
		return map[string]any{"order": orders[0]}
	}
}

func (f finOps) limitLifecycle(ctx sdk.Context) {
	price := map[string]string{"fixed": "2"}
	target := func(n int64, extra sdk.Coins) finAction {
		return finAction{f.lp, finOrder("base", price, n), extra}
	}
	f.step(ctx, "limit-create", target(10*finUnit, finCoin("btc-btc", 10*finUnit)), f.orderCheck("1000000000", "0"))
	f.step(ctx, "limit-amend", target(12*finUnit, finCoin("btc-btc", 2*finUnit)), f.orderCheck("1200000000", "0"))

	f.step(ctx, "limit-partial-fill", finAction{f.trader, finMarketSwap, finCoin("rune", 6*finUnit)}, func(post sdk.Context) map[string]any {
		outcome := f.orderCheck("900000000", "")(post)
		require.Equal(f.t, int64(299_550_000), f.amount(post, f.trader, "btc-btc"))
		return outcome
	})
	claim := finJSON(map[string]any{"order": []any{[][]any{{"base", price, nil}}, nil}})
	claimantRune := f.amount(ctx, f.lp, "rune")
	f.step(ctx, "limit-claim", finAction{f.lp, claim, nil}, func(post sdk.Context) map[string]any {
		require.Positive(f.t, f.amount(post, f.lp, "rune")-claimantRune)
		return f.orderCheck("900000000", "0")(post)
	})
	f.step(ctx, "limit-cancel", target(0, nil), func(post sdk.Context) map[string]any {
		require.Empty(f.t, f.orders(post))
		require.Equal(f.t, 97*finUnit, f.amount(post, f.lp, "btc-btc"))
		return map[string]any{"remaining_orders": 0}
	})
}

func finOrderTargets(n int, size int64, price func(int) any) []byte {
	targets := make([][]any, n)
	for i := range targets {
		targets[i] = []any{"base", price(i), fmt.Sprint(size)}
	}
	return finJSON(map[string]any{"order": []any{targets, nil}})
}

func (f finOps) tracking(ctx sdk.Context, n int) {
	price := func(i int) any { return map[string]int{"oracle": i} }
	f.observe(ctx, finAction{f.lp, finOrderTargets(n, finUnit/int64(n), price), finCoin("btc-btc", finUnit)}, func(post sdk.Context) map[string]any {
		require.Len(f.t, f.orders(post), n)
		return map[string]any{}
	})
	ctx = ctx.WithBlockHeight(ctx.BlockHeight() + 1)
	require.NoError(f.t, f.app.ThorchainKeeper.SetPrice(ctx, types.OraclePrice{Symbol: "BTC", Price: "1.94"}))
	// Compare every effective price with the new oracle and its offset.
	f.measure(f.t, ctx, fmt.Sprintf("tracking-book-%d", n), func(sample sdk.Context) finObservation {
		msg := finJSON(map[string]any{"book": map[string]int{"limit": n}})
		start := time.Now()
		data, err := f.app.WasmKeeper.QuerySmart(sample, f.fin, msg)
		elapsed := time.Since(start)
		gas := sample.GasMeter().GasConsumed()
		require.NoError(f.t, err)
		var book struct {
			Base, Quote []struct{ Price, Total string }
		}
		require.NoError(f.t, json.Unmarshal(data, &book))
		require.Empty(f.t, book.Quote)
		require.Len(f.t, book.Base, n)
		for i, level := range book.Base {
			want := big.NewRat(194*int64(10_000+i), 1_000_000)
			got, ok := new(big.Rat).SetString(level.Price)
			require.True(f.t, ok)
			require.Zero(f.t, got.Cmp(want))
			require.Equal(f.t, fmt.Sprint(finUnit/int64(n)), level.Total)
		}
		return finObservation{gas, elapsed.Nanoseconds(), map[string]any{"tracking_levels": n, "book_sha256": fmt.Sprintf("%x", sha256.Sum256(data))}}
	})
	f.measure(f.t, ctx, fmt.Sprintf("tracking-fill-%d", n), func(sample sdk.Context) finObservation {
		return f.observe(sample, finAction{f.trader, finMarketSwap, finCoin("rune", 220_000_000)}, func(post sdk.Context) map[string]any {
			orders := f.orders(post)
			require.Len(f.t, orders, n)
			for _, o := range orders {
				require.Equal(f.t, "0", o.Remaining)
				require.NotEqual(f.t, "0", o.Filled)
			}
			received := f.amount(post, f.trader, "btc-btc")
			require.Equal(f.t, int64(99_850_000), received)
			return map[string]any{"filled_orders": n, "order_sha256": fmt.Sprintf("%x", sha256.Sum256(finJSON(orders)))}
		})
	})
}

func (f finOps) batch(ctx sdk.Context, n int) {
	price := func(i int) any { return map[string]string{"fixed": fmt.Sprintf("2.%04d", i)} }
	for i, op := range []string{"place", "update"} {
		target := int64(i+1) * finUnit
		a := finAction{f.lp, finOrderTargets(n, target, price), finCoin("btc-btc", int64(n)*finUnit)}
		f.step(ctx, fmt.Sprintf("batch-%s-%d", op, n), a, func(post sdk.Context) map[string]any {
			orders := f.orders(post)
			require.Len(f.t, orders, n)
			for _, o := range orders {
				require.Equal(f.t, fmt.Sprint(target), o.Remaining)
				require.Equal(f.t, "0", o.Filled)
			}
			require.Equal(f.t, 100*finUnit-int64(n)*target, f.amount(post, f.lp, "btc-btc"))
			return map[string]any{"orders": n, "target_atoms": target, "order_sha256": fmt.Sprintf("%x", sha256.Sum256(finJSON(orders)))}
		})
	}
}

func (f finOps) position(ctx sdk.Context) finRangeState {
	f.t.Helper()
	data, err := f.app.WasmKeeper.QuerySmart(ctx, f.fin, []byte(`{"range":"1"}`))
	require.NoError(f.t, err)
	var row finRangeState
	require.NoError(f.t, json.Unmarshal(data, &row))
	return row
}

func finReserve(t *testing.T, value string) *big.Rat {
	t.Helper()
	number, ok := new(big.Rat).SetString(value)
	require.True(t, ok)
	return number
}

func (f finOps) rangeLifecycle(ctx sdk.Context) {
	action := func(op string, args map[string]string, funds sdk.Coins) finAction {
		return finAction{f.lp, finJSON(map[string]any{"range": map[string]any{op: args}}), funds}
	}
	funded := func(n int64) sdk.Coins {
		return sdk.NewCoins(sdk.NewInt64Coin("btc-btc", n*finUnit), sdk.NewInt64Coin("rune", 2*n*finUnit))
	}
	f.step(ctx, "range-create", finAction{f.lp, []byte(`{"range":{"create":{"config":{"low":"1.7","high":"2.3","skew":"0","spread":"0.005","fee":"0.001"},"slippage":null}}}`), funded(20)}, func(post sdk.Context) map[string]any {
		r := f.position(post)
		require.Positive(f.t, finReserve(f.t, r.Base).Sign())
		require.Positive(f.t, finReserve(f.t, r.Quote).Sign())
		return map[string]any{"range": r}
	})
	prior := f.position(ctx)
	id := map[string]string{"idx": "1"}
	f.step(ctx, "range-deposit", action("deposit", id, funded(10)), func(post sdk.Context) map[string]any {
		r := f.position(post)
		require.True(f.t, finReserve(f.t, r.Base).Cmp(finReserve(f.t, prior.Base)) > 0)
		require.True(f.t, finReserve(f.t, r.Quote).Cmp(finReserve(f.t, prior.Quote)) > 0)
		return map[string]any{"range": r}
	})
	f.observe(ctx, finAction{f.trader, finMarketSwap, finCoin("rune", 5*finUnit)}, func(post sdk.Context) map[string]any {
		require.Greater(f.t, finReserve(f.t, f.position(post).Fees[1]).Cmp(big.NewRat(1, 1)), 0)
		return map[string]any{}
	})
	prior = f.position(ctx)
	lpRune := f.amount(ctx, f.lp, "rune")
	f.step(ctx, "range-claim", action("claim", id, nil), func(post sdk.Context) map[string]any {
		r := f.position(post)
		require.Equal(f.t, prior.Base, r.Base)
		require.Equal(f.t, prior.Quote, r.Quote)
		require.Positive(f.t, f.amount(post, f.lp, "rune")-lpRune)
		require.True(f.t, finReserve(f.t, r.Fees[1]).Cmp(big.NewRat(1, 1)) < 0)
		return map[string]any{"range": r}
	})
	prior = f.position(ctx)
	lpBTC := f.amount(ctx, f.lp, "btc-btc")
	f.step(ctx, "range-withdraw", action("withdraw", map[string]string{"idx": "1", "amount": "0.25"}, nil), func(post sdk.Context) map[string]any {
		r := f.position(post)
		require.True(f.t, finReserve(f.t, r.Base).Cmp(finReserve(f.t, prior.Base)) < 0)
		require.True(f.t, finReserve(f.t, r.Quote).Cmp(finReserve(f.t, prior.Quote)) < 0)
		require.Positive(f.t, f.amount(post, f.lp, "btc-btc")-lpBTC)
		return map[string]any{"range": r}
	})
	lpBTC = f.amount(ctx, f.lp, "btc-btc")
	f.step(ctx, "range-close", action("close", id, nil), func(post sdk.Context) map[string]any {
		data, err := f.app.WasmKeeper.QuerySmart(post, f.fin, []byte(`{"ranges":{"limit":1}}`))
		require.NoError(f.t, err)
		var result struct{ Ranges []json.RawMessage }
		require.NoError(f.t, json.Unmarshal(data, &result))
		require.Empty(f.t, result.Ranges)
		require.Positive(f.t, f.amount(post, f.lp, "btc-btc")-lpBTC)
		return map[string]any{"remaining_ranges": 0}
	})
}

func TestRujiraFINOperations(t *testing.T) {
	if os.Getenv("RUJ_PERF_FIN_WASM") == "" && os.Getenv("RUJ_PERF_SWAP_WASM") == "" {
		t.Skip("optional FIN operations suite")
	}
	f, root := newFINWorkload(t)
	ctx, _, release, err := f.app.WasmKeeper.NewSimulationContext(root, nil, "")
	require.NoError(t, err)
	defer release()
	digest := simulationStateDigest(f.app, root)
	defer func() { require.Equal(t, digest, simulationStateDigest(f.app, root)) }()
	run := func(name string, scenario func(finOps, sdk.Context)) {
		t.Run(name, func(t *testing.T) {
			state, _ := ctx.CacheContext()
			probe := finOps{f, t, rujiraSimulationAddress("fin-ops-owner")}
			f.fund(t, state, probe.lp, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 100*finUnit), sdk.NewInt64Coin("rune", 200*finUnit)))
			scenario(probe, state)
		})
	}
	run("limit", finOps.limitLifecycle)
	for _, n := range []int{1, 10, 50, 100} {
		run(fmt.Sprintf("tracking-%d", n), func(probe finOps, state sdk.Context) { probe.tracking(state, n) })
	}
	run("range", finOps.rangeLifecycle)
	for _, n := range []int{1, 10, 25, 50} {
		run(fmt.Sprintf("batch-%d", n), func(probe finOps, state sdk.Context) { probe.batch(state, n) })
	}
}
