// Loaded with fin_gas_test.go by fin.py. Every account and balance is synthetic.
package app

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"testing"
	"time"

	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
)

// Measure a continuing market rather than resetting it between transactions.
// Setup and final state queries are outside the gas meter. Each transaction
// receives a fresh meter, and every block carries the preceding block's state.
func finSustained(t *testing.T, f finWorkload, initial sdk.Context, busy bool) finProbe {
	market, _ := initial.CacheContext()
	perms := wasmkeeper.NewDefaultPermissionKeeper(&f.app.WasmKeeper)
	lp := rujiraSimulationAddress("sustained-lp")
	asker := rujiraSimulationAddress("sustained-asker")
	bidder := rujiraSimulationAddress("sustained-bidder")
	seller := rujiraSimulationAddress("sustained-seller")
	f.fund(t, market, seller, finCoin("btc-btc", 100*100_000_000))
	f.fund(t, market, asker, finCoin("btc-btc", 24*100_000_000))
	f.fund(t, market, lp, sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 100*100_000_000), sdk.NewInt64Coin("rune", 200*100_000_000)))
	levels, ranges, blocks := 20, 2, 12
	if busy {
		levels, ranges = 50, 20
	}
	for i := 0; i < levels; i++ {
		f.place(t, market, asker, finOrder("base", map[string]string{"fixed": fmt.Sprintf("2.%04d", i)}, 100_000_000), finCoin("btc-btc", 100_000_000))
		f.place(t, market, bidder, finOrder("quote", map[string]string{"fixed": fmt.Sprintf("1.%04d", 9900-i)}, 200_000_000), finCoin("rune", 200_000_000))
	}
	for i := 0; i < ranges; i++ {
		msg := []byte(`{"range":{"create":{"config":{"low":"1.7","high":"2.3","skew":"0","spread":"0.005","fee":"0.001"},"slippage":null}}}`)
		owner := rujiraSimulationAddress(fmt.Sprintf("sustained-range-%d", i))
		if i == 0 {
			owner = lp
		}
		f.place(t, market, owner, msg,
			sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 100_000_000), sdk.NewInt64Coin("rune", 200_000_000)))
	}
	_, err := f.app.WasmKeeper.Sudo(market, f.fin, finJSON(map[string]any{"update_config": map[string]any{"market_makers": []string{f.maker.String()}}}))
	require.NoError(t, err)
	quote, err := f.app.WasmKeeper.QuerySmart(market, f.maker, []byte(`{"quote":{"offer_denom":"rune","ask_denom":"btc-btc","min_price":null,"data":null}}`))
	require.NoError(t, err)
	var makerQuote struct{ Price, Size string }
	require.NoError(t, json.Unmarshal(quote, &makerQuote))
	require.NotEmpty(t, makerQuote.Price)
	require.NotEmpty(t, makerQuote.Size)
	require.NotEqual(t, "0", makerQuote.Size)
	return func(ctx sdk.Context) finObservation {
		state, _ := market.CacheContext()
		state = state.WithBlockHeight(ctx.BlockHeight())
		var total, peakBlock, peakTx uint64
		var blockGas []uint64
		var counts = map[string]int{"buy": 0, "sell": 0, "order": 0, "range": 0}
		start := time.Now()
		execute := func(sender sdk.AccAddress, msg []byte, funds sdk.Coins, kind string) uint64 {
			t.Helper()
			child, commit := state.CacheContext()
			child = child.WithGasMeter(storetypes.NewGasMeter(finGasLimit))
			_, err := perms.Execute(wasmtypes.WithTXCounter(child, 1), f.fin, sender, msg, funds)
			require.NoError(t, err, "%s at height %d", kind, state.BlockHeight())
			gas := child.GasMeter().GasConsumed()
			require.Positive(t, gas)
			commit()
			counts[kind]++
			if gas > peakTx {
				peakTx = gas
			}
			return gas
		}
		for i := 0; i < blocks; i++ {
			state = state.WithBlockHeight(ctx.BlockHeight() + int64(i))
			var block uint64
			block += execute(f.trader, []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`), finCoin("rune", 100_000_000), "buy")
			block += execute(seller, []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`), finCoin("btc-btc", 40_000_000), "sell")
			if busy {
				block += execute(f.trader, []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`), finCoin("rune", 100_000_000), "buy")
				block += execute(seller, []byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`), finCoin("btc-btc", 40_000_000), "sell")
			}
			price := map[string]string{"fixed": fmt.Sprintf("2.%04d", 500+i)}
			block += execute(asker, finOrder("base", price, 100_000_000), finCoin("btc-btc", 100_000_000), "order")
			if i%4 == 0 {
				block += execute(lp, []byte(`{"range":{"deposit":{"idx":"1"}}}`), sdk.NewCoins(sdk.NewInt64Coin("btc-btc", 10_000_000), sdk.NewInt64Coin("rune", 20_000_000)), "range")
			} else if i%4 == 3 {
				block += execute(lp, []byte(`{"range":{"claim":{"idx":"1"}}}`), nil, "range")
			}
			blockGas = append(blockGas, block)
			total += block
			if block > peakBlock {
				peakBlock = block
			}
		}
		post := state.WithGasMeter(storetypes.NewInfiniteGasMeter())
		balances := map[string]string{}
		for name, who := range map[string]sdk.AccAddress{"buyer": f.trader, "seller": seller, "asker": asker, "bidder": bidder, "lp": lp, "fin": f.fin, "fees": f.fees, "swap_maker": f.maker} {
			balances[name] = f.app.BankKeeper.GetAllBalances(post, who).String()
		}
		rangeData := f.rangeState(t, post, ranges)
		outcome := map[string]any{"blocks": blocks, "counts": counts, "balances": balances,
			"maker_quote_available": true,
			"ranges":                rangeData,
			"ranges_sha256":         fmt.Sprintf("%x", sha256.Sum256(finJSON(rangeData))),
			"block_gas":             blockGas, "peak_block_gas": peakBlock, "peak_tx_gas": peakTx}
		return finObservation{Gas: total, TimeNS: time.Since(start).Nanoseconds(), Outcome: outcome}
	}
}

func TestRujiraFINSustained(t *testing.T) {
	if os.Getenv("RUJ_PERF_FIN_WASM") == "" && os.Getenv("RUJ_PERF_SWAP_WASM") == "" {
		t.Skip("optional sustained FIN suite")
	}
	f, root := newFINWorkload(t)
	ctx, _, release, err := f.app.WasmKeeper.NewSimulationContext(root, nil, "")
	require.NoError(t, err)
	defer release()
	digest := simulationStateDigest(f.app, root)
	defer func() { require.Equal(t, digest, simulationStateDigest(f.app, root)) }()
	for _, variant := range []struct {
		name string
		busy bool
	}{{"normal", false}, {"busy", true}} {
		t.Run(variant.name, func(t *testing.T) {
			f.measure(t, ctx, "sustained-"+variant.name, finSustained(t, f, ctx, variant.busy))
		})
	}
}
