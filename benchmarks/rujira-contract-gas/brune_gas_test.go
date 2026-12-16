package app

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
	"testing"
	"time"

	"cosmossdk.io/log"
	sdkmath "cosmossdk.io/math"
	storetypes "cosmossdk.io/store/types"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"
	abci "github.com/cometbft/cometbft/abci/types"
	tmproto "github.com/cometbft/cometbft/proto/tendermint/types"
	dbm "github.com/cosmos/cosmos-db"
	"github.com/cosmos/cosmos-sdk/crypto/keys/ed25519"
	"github.com/cosmos/cosmos-sdk/crypto/keys/secp256k1"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	"gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

func bruneSimulationFixtureWithNode(t *testing.T, initialNode types.NodeAccount) (*THORChainApp, sdk.Context) {
	t.Helper()
	sdk.GetConfig().SetBech32PrefixForAccount("thor", "thorpub")
	sdk.GetConfig().SetBech32PrefixForValidator("thorv", "thorvpub")
	sdk.GetConfig().SetBech32PrefixForConsensusNode("thorc", "thorcpub")
	app := NewChainApp(log.NewNopLogger(), dbm.NewMemDB(), nil, true, NewTestAppOptionsWithFlagHome(t.TempDir()), nil)
	ctx := app.NewUncachedContext(false, tmproto.Header{
		Height: 100, Time: time.Date(2026, 10, 19, 12, 0, 0, 0, time.UTC), ChainID: "sim-test",
	})
	genesis := app.BasicModuleManager.DefaultGenesis(app.appCodec)
	nativeGenesis := thorchain.DefaultGenesisState()
	nativeGenesis.NodeAccounts = types.NodeAccounts{initialNode}
	nativeGenesis.Vaults = []types.Vault{types.GetRandomVault()}
	genesis[types.ModuleName] = app.legacyAmino.MustMarshalJSON(nativeGenesis)
	data, err := json.Marshal(genesis)
	require.NoError(t, err)
	_, err = app.InitChainer(ctx, &abci.RequestInitChain{AppStateBytes: data})
	require.NoError(t, err)
	for key, value := range map[string]int64{
		"EnableAdvSwapQueue": 1, "PoolCycle": 100000, "BankSendEnabled": 1,
		"EnableUSDFees": 0, "WasmPermissionless": 1, "WasmDeployEnabled": 1,
	} {
		app.ThorchainKeeper.SetMimir(ctx, key, value)
	}
	return app, ctx
}

func bruneDeterministicNode(t *testing.T, index int) types.NodeAccount {
	t.Helper()
	label := fmt.Sprintf("brune-node-%d", index)
	address := rujiraSimulationAddress(label)
	secp := secp256k1.GenPrivKeyFromSecret([]byte(label + "-secp")).PubKey()
	secpBech32, err := cosmos.Bech32ifyPubKey(cosmos.Bech32PubKeyTypeAccPub, secp)
	require.NoError(t, err)
	secpKey, err := common.NewPubKey(secpBech32)
	require.NoError(t, err)
	edBech32, err := cosmos.Bech32ifyPubKey(cosmos.Bech32PubKeyTypeAccPub,
		secp256k1.GenPrivKeyFromSecret([]byte(label+"-ed-slot")).PubKey())
	require.NoError(t, err)
	edKey, err := common.NewPubKey(edBech32)
	require.NoError(t, err)
	consensus := ed25519.GenPrivKeyFromSecret([]byte(label + "-consensus")).PubKey()
	consensusKey, err := cosmos.Bech32ifyPubKey(cosmos.Bech32PubKeyTypeConsPub, consensus)
	require.NoError(t, err)
	node := types.NewNodeAccount(address, types.NodeStatus_Active,
		common.PubKeySet{Secp256k1: secpKey, Ed25519: edKey}, consensusKey,
		cosmos.NewUint(1000*common.One), common.Address(address.String()), 1)
	node.ActiveBlockHeight = 10
	node.IPAddress = "192.168.0.1"
	node.Type = types.NodeType_TypeValidator
	return node
}

// TestBruneGas measures the deployed bRUNE maker through FIN's public swap.
// The optional fixture never sends a transaction to the live chain.
func TestBruneGas(t *testing.T) {
	brunePath, finPath := os.Getenv("RUJ_BRUNE_WASM"), os.Getenv("RUJ_BRUNE_FIN_WASM")
	if brunePath == "" && finPath == "" {
		t.Skip("set RUJ_BRUNE_WASM and RUJ_BRUNE_FIN_WASM")
	}
	require.NotEmpty(t, brunePath)
	require.NotEmpty(t, finPath)
	bruneCode, err := os.ReadFile(brunePath)
	require.NoError(t, err)
	finCode, err := os.ReadFile(finPath)
	require.NoError(t, err)
	cases := []struct {
		name, operation string
		nodeCount       int
		amount          int64
	}{
		{"buy-1-node", "buy", 1, 100_000_000},
		{"buy-69-nodes", "buy", 69, 100_000_000},
		{"buy-32-swaps-69-nodes", "buy-stress", 69, 10_000_000},
		{"sell-1-tier", "sell", 1, 100_000},
		{"sell-many-tiers", "sell", 1, 10_000_000},
		{"sell-69-nodes", "sell", 69, 10_000_000},
		{"sell-active-node-only", "active-failure", 1, 100_000},
		{"sell-while-churning", "sell-churn", 1, 100_000},
		{"sell-after-bond-return", "returned", 1, 100_000},
		{"sell-after-native-leave-refund", "native-return", 1, 100_000},
		{"maker-not-selected", "order", 69, 10_000_000},
		{"maker-not-selected-32-same-block", "order-stress", 69, 10_000_000},
		{"maker-not-selected-32-next-blocks", "order-stress-blocks", 69, 10_000_000},
		{"maker-disabled-32-same-block", "order-control", 69, 10_000_000},
		{"maker-not-selected-32-one-node", "order-stress", 1, 10_000_000},
		{"refresh-cold-69-nodes", "refresh", 69, 0},
		{"refresh-warm-69-nodes", "refresh-warm", 69, 0},
		{"churn-state-refresh", "churn", 69, 0},
		{"revenue-after-quiet-period", "revenue", 69, 10_000_000},
	}
	selected := map[string]bool{}
	if raw := os.Getenv("RUJ_BRUNE_CASES"); raw != "" {
		for _, name := range strings.Split(raw, ",") {
			selected[name] = true
		}
	}
	known := map[string]bool{}
	for _, scenario := range cases {
		known[scenario.name] = true
	}
	for name := range selected {
		require.Truef(t, known[name], "unknown bRUNE case %q", name)
	}
	for _, scenario := range cases {
		if len(selected) > 0 && !selected[scenario.name] {
			continue
		}
		t.Run(scenario.name, func(t *testing.T) {
			runBruneGasCase(t, bruneCode, finCode, scenario.name, scenario.operation, scenario.nodeCount, scenario.amount)
		})
	}
}

type bruneGasFixture struct {
	app        *THORChainApp
	ctx        sdk.Context
	permission *wasmkeeper.PermissionedKeeper
	brune      sdk.AccAddress
	fin        sdk.AccAddress
	owner      sdk.AccAddress
	trader     sdk.AccAddress
	nodes      types.NodeAccounts
	mustJSON   func(any) []byte
}

func (f *bruneGasFixture) executeSwap(t *testing.T, ctx sdk.Context, denom string, input int64) (uint64, sdk.Events) {
	t.Helper()
	metered := ctx.WithEventManager(sdk.NewEventManager()).WithGasMeter(storetypes.NewGasMeter(100_000_000))
	_, err := f.permission.Execute(wasmtypes.WithTXCounter(metered, 1), f.fin, f.trader,
		[]byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`),
		sdk.NewCoins(sdk.NewInt64Coin(denom, input)))
	require.NoError(t, err)
	return metered.GasMeter().GasConsumed(), metered.EventManager().Events()
}

func setupBruneGasFixture(t *testing.T, bruneCode, finCode []byte, nodeCount int) *bruneGasFixture {
	t.Helper()
	sdk.GetConfig().SetBech32PrefixForAccount("thor", "thorpub")
	sdk.GetConfig().SetBech32PrefixForValidator("thorv", "thorvpub")
	sdk.GetConfig().SetBech32PrefixForConsensusNode("thorc", "thorcpub")
	initialNode := bruneDeterministicNode(t, 0)
	app, ctx := bruneSimulationFixtureWithNode(t, initialNode)
	ctx = ctx.WithChainID("thorchain-1").WithBlockHeight(28_618_201)
	app.ThorchainKeeper.SetMimir(ctx, "MinimumBondInRune", 100_000_000)
	app.ThorchainKeeper.SetMimir(ctx, "WasmArbSlipMinBps", 0)
	require.NoError(t, app.ThorchainKeeper.SetPrice(ctx, types.OraclePrice{Symbol: "RUNE", Price: "1"}))
	require.NoError(t, app.ThorchainKeeper.SetPrice(ctx, types.OraclePrice{Symbol: "BRUNE", Price: "1"}))
	nodes, err := app.ThorchainKeeper.ListActiveValidators(ctx)
	require.NoError(t, err)
	require.NotEmpty(t, nodes)
	release, err := os.ReadFile("../version")
	require.NoError(t, err)
	for i := 1; i < nodeCount; i++ {
		node := bruneDeterministicNode(t, i)
		nodes = append(nodes, node)
	}
	for _, node := range nodes {
		node.Version = strings.TrimSpace(string(release))
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
		// Live validators already have bank accounts. Without one, the first
		// native bond spends 1 RUNE creating it and distorts this fixture.
		funding := sdk.NewCoins(sdk.NewInt64Coin("rune", 1))
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, funding))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, node.NodeAddress, funding))
	}
	managers := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec,
		app.keys[types.StoreKey], app.BankKeeper,
		app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper, nil)
	require.NoError(t, managers.LoadManagerIfNecessary(ctx))
	ctx = thorchain.WithSimulationManager(ctx, managers)
	permission := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	owner := rujiraSimulationAddress("brune-owner")
	trader := rujiraSimulationAddress("brune-trader")
	feeOwner := rujiraSimulationAddress("brune-fees")
	mustJSON := func(value any) []byte {
		data, err := json.Marshal(value)
		require.NoError(t, err)
		return data
	}
	finID, _, err := permission.Create(ctx, owner, finCode, nil)
	require.NoError(t, err)
	fin, _, err := permission.Instantiate(ctx, finID, owner, owner, mustJSON(map[string]any{
		"denoms": []string{"x/brune", "rune"}, "oracles": []string{"BRUNE", "RUNE"},
		"market_makers": []any{}, "arb_market_makers": []any{}, "commits": []any{}, "arb_commits": []any{},
		"tick": 8, "range_delta": "0.05", "range_min": "1", "fee_taker": "0.0015",
		"fee_maker": "0.00075", "fee_range": "0.00025", "fee_address": feeOwner.String(),
	}), "brune-fin", nil)
	require.NoError(t, err)
	bruneID, _, err := permission.Create(ctx, owner, bruneCode, nil)
	require.NoError(t, err)
	brune, _, err := permission.Instantiate(ctx, bruneID, owner, owner, mustJSON(map[string]any{
		"fin_contract": fin.String(), "stake_contract": owner.String(),
		"target_utilization": "0.85", "min_node_fee": "0.2",
		"range":          map[string]string{"high": "0.99975", "low": "0.85", "step": "0.00025", "skew": "0"},
		"permissionless": false, "revenue_smear": 604800, "quarantine": map[string]int{"height": 10},
		"nodes_cache_ttl": 10, "max_bond": "20000000000000", "max_effective_bond": "95000000000000",
		"mint_cap": "514000000000000", "token_id": "brune",
		"token_metadata": map[string]any{
			"description": "bRUNE", "display": "bRUNE", "name": "Bonded RUNE", "symbol": "bRUNE",
			"uri": nil, "uri_hash": nil,
		},
	}), "brune-maker", nil)
	require.NoError(t, err)
	for _, node := range nodes {
		node.Bond = cosmos.ZeroUint()
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
		providers := types.NewBondProviders(node.NodeAddress)
		providers.NodeOperatorFee = cosmos.NewUint(2_000)
		providers.Providers = append(providers.Providers, types.NewBondProvider(brune))
		require.NoError(t, app.ThorchainKeeper.SetBondProviders(ctx, providers))
		_, err = app.WasmKeeper.Sudo(ctx, brune, mustJSON(map[string]any{"process_node": map[string]string{"addr": node.NodeAddress.String()}}))
		require.NoError(t, err)
	}
	_, err = app.WasmKeeper.Sudo(ctx, fin, mustJSON(map[string]any{"update_config": map[string]any{
		"market_makers": []string{brune.String()},
		"commits":       []any{map[string]any{"addr": brune.String(), "msg": mustJSON(map[string]any{"refresh_nodes": map[string]any{}})}},
	}}))
	require.NoError(t, err)
	finConfig, err := app.WasmKeeper.QuerySmart(ctx, fin, []byte(`{"config":{}}`))
	require.NoError(t, err)
	require.Contains(t, string(finConfig), `eyJyZWZyZXNoX25vZGVzIjp7fX0=`)
	coins := sdk.NewCoins(sdk.NewInt64Coin("rune", 10_000_000_000))
	require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, coins))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, trader, coins))
	return &bruneGasFixture{
		app: app, ctx: ctx, permission: permission, brune: brune, fin: fin, owner: owner,
		trader: trader, nodes: nodes, mustJSON: mustJSON,
	}
}

func runBruneRefreshCase(t *testing.T, fixture *bruneGasFixture, caseName, operation string, nodeCount int) {
	t.Helper()
	app, ctx := fixture.app, fixture.ctx
	permission, brune, fin := fixture.permission, fixture.brune, fixture.fin
	refresh := func(measured bool) uint64 {
		metered := ctx.WithGasMeter(storetypes.NewGasMeter(100_000_000))
		_, err := permission.Execute(wasmtypes.WithTXCounter(metered, 1), brune, fin,
			[]byte(`{"refresh_nodes":{}}`), nil)
		require.NoError(t, err)
		if measured {
			return metered.GasMeter().GasConsumed()
		}
		return 0
	}
	if operation == "refresh-warm" {
		refresh(false)
	}
	if operation == "churn" {
		node := fixture.nodes[0]
		node.Bond = cosmos.ZeroUint()
		node.RequestedToLeave = true
		require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
		_, err := app.WasmKeeper.Sudo(ctx, brune, fixture.mustJSON(map[string]any{"process_node": map[string]string{"addr": node.NodeAddress.String()}}))
		require.NoError(t, err)
	}
	gas := refresh(true)
	state, err := app.WasmKeeper.QuerySmart(ctx, brune, []byte(`{"state":{}}`))
	require.NoError(t, err)
	var parsed struct {
		Nodes struct {
			Nodes []struct {
				IsLeaving bool `json:"is_leaving"`
			} `json:"nodes"`
		} `json:"nodes"`
	}
	require.NoError(t, json.Unmarshal(state, &parsed))
	require.Len(t, parsed.Nodes.Nodes, nodeCount)
	leaving := 0
	for _, n := range parsed.Nodes.Nodes {
		if n.IsLeaving {
			leaving++
		}
	}
	if operation == "churn" {
		require.Equal(t, 1, leaving)
	}
	t.Logf("BRUNE_GAS case=%s nodes=%d operation=%s input=0 gas=%d", caseName, nodeCount, operation, gas)
	t.Logf("BRUNE_OUTCOME case=%s json=%s", caseName, fixture.mustJSON(map[string]int{"registered_nodes": len(parsed.Nodes.Nodes), "leaving_nodes": leaving}))
}

func runBruneRevenueCase(t *testing.T, fixture *bruneGasFixture, caseName string, nodeCount int, amount int64) {
	t.Helper()
	app, ctx, brune := fixture.app, fixture.ctx, fixture.brune
	// A funded maker first obtains a bonded position. An external RUNE
	// receipt then becomes unearned revenue at the next ordinary trade.
	fixture.executeSwap(t, ctx, "rune", 1_000_000_000)
	const surplus = int64(100_000_000)
	funds := sdk.NewCoins(sdk.NewInt64Coin("rune", surplus))
	require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, funds))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, brune, funds))
	gasRecognize, _ := fixture.executeSwap(t, ctx, "rune", amount)
	state, queryErr := app.WasmKeeper.QuerySmart(ctx, brune, []byte(`{"state":{}}`))
	require.NoError(t, queryErr)
	var recognized struct {
		Revenue struct {
			Pending string `json:"pending"`
			Due     string `json:"due"`
		} `json:"revenue"`
	}
	require.NoError(t, json.Unmarshal(state, &recognized))
	require.NotEqual(t, "0", recognized.Revenue.Pending)
	stakeBefore := app.BankKeeper.GetBalance(ctx, fixture.owner, "rune").Amount
	ctx = ctx.WithBlockHeight(ctx.BlockHeight() + 1).WithBlockTime(ctx.BlockTime().Add(604801 * time.Second))
	gasPay, _ := fixture.executeSwap(t, ctx, "rune", amount)
	stakeAfter := app.BankKeeper.GetBalance(ctx, fixture.owner, "rune").Amount
	require.True(t, stakeAfter.GT(stakeBefore), "mature rewards must reach the staking recipient")
	state, queryErr = app.WasmKeeper.QuerySmart(ctx, brune, []byte(`{"state":{}}`))
	require.NoError(t, queryErr)
	var paid struct {
		Revenue struct {
			Pending string `json:"pending"`
			Due     string `json:"due"`
		} `json:"revenue"`
	}
	require.NoError(t, json.Unmarshal(state, &paid))
	expectedPayment, parseErr := strconv.ParseInt(recognized.Revenue.Pending, 10, 64)
	require.NoError(t, parseErr)
	require.Equal(t, expectedPayment, stakeAfter.Sub(stakeBefore).Int64(), "mature pending rewards must be paid once")
	require.Equal(t, "0", paid.Revenue.Pending, "completed release must clear pending rewards")
	outcome := fixture.mustJSON(map[string]string{
		"pending_after_recognition": recognized.Revenue.Pending,
		"due_after_recognition":     recognized.Revenue.Due,
		"pending_after_payment":     paid.Revenue.Pending,
		"due_after_payment":         paid.Revenue.Due,
		"staking_rune_delta":        stakeAfter.Sub(stakeBefore).String(),
	})
	t.Logf("BRUNE_GAS case=%s nodes=%d operation=revenue input=%d transactions=2 gas=%d max_gas=%d recognition_gas=%d payment_gas=%d", caseName, nodeCount, amount, gasRecognize+gasPay, max(gasRecognize, gasPay), gasRecognize, gasPay)
	t.Logf("BRUNE_OUTCOME case=%s json=%s", caseName, outcome)
}

func runBruneGasCase(t *testing.T, bruneCode, finCode []byte, caseName, operation string, nodeCount int, amount int64) {
	fixture := setupBruneGasFixture(t, bruneCode, finCode, nodeCount)
	app, ctx := fixture.app, fixture.ctx
	permission, brune, fin := fixture.permission, fixture.brune, fixture.fin
	trader, nodes, mustJSON := fixture.trader, fixture.nodes, fixture.mustJSON
	var err error
	if operation == "refresh" || operation == "refresh-warm" || operation == "churn" {
		runBruneRefreshCase(t, fixture, caseName, operation, nodeCount)
		return
	}
	if operation == "revenue" {
		runBruneRevenueCase(t, fixture, caseName, nodeCount, amount)
		return
	}
	if operation == "order" || operation == "order-stress" || operation == "order-stress-blocks" || operation == "order-control" {
		orderOwner := rujiraSimulationAddress("brune-order-owner")
		orderFunds := sdk.NewCoins(sdk.NewInt64Coin("x/brune", 1_000_000_000))
		require.NoError(t, app.BankKeeper.MintCoins(ctx, types.ModuleName, orderFunds))
		require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, types.ModuleName, orderOwner, orderFunds))
		_, err = permission.Execute(wasmtypes.WithTXCounter(ctx, 1), fin, orderOwner,
			[]byte(`{"order":[[["base",{"fixed":"0.9"},"1000000000"]],null]}`), orderFunds)
		require.NoError(t, err)
		if operation == "order-control" {
			_, err = app.WasmKeeper.Sudo(ctx, fin, mustJSON(map[string]any{"update_config": map[string]any{
				"market_makers": []string{}, "commits": []any{},
			}}))
			require.NoError(t, err)
		}
	}
	beforeRune := app.BankKeeper.GetBalance(ctx, trader, "rune").Amount
	beforeBrune := app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount
	var measuredEvents sdk.Events
	swap := func(denom string, input int64, measured bool) uint64 {
		gas, events := fixture.executeSwap(t, ctx, denom, input)
		if measured {
			measuredEvents = append(measuredEvents, events...)
			return gas
		}
		return 0
	}
	var gas uint64
	maxGas := uint64(0)
	transactions := 1
	if operation == "buy-stress" {
		transactions = 32
		for i := 0; i < transactions; i++ {
			before := app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount
			used := swap("rune", amount, true)
			after := app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount
			require.Truef(t, after.GT(before), "stress buy %d did not fill", i+1)
			gas += used
			if used > maxGas {
				maxGas = used
			}
		}
		require.Positive(t, app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Int64())
	} else if operation == "order-stress" || operation == "order-stress-blocks" || operation == "order-control" {
		transactions = 32
		for i := 0; i < transactions; i++ {
			if operation == "order-stress-blocks" {
				ctx = ctx.WithBlockHeight(ctx.BlockHeight() + 1)
			}
			before := app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount
			used := swap("rune", amount, true)
			gain := app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Sub(before)
			require.Truef(t, gain.IsPositive(), "fixed order failed to fill trade %d", i+1)
			gas += used
			if used > maxGas {
				maxGas = used
			}
		}
	} else if operation == "buy" || operation == "order" {
		gas = swap("rune", amount, true)
		require.Positive(t, app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Int64(), "maker must fill the buy")
	} else {
		swap("rune", 1_000_000_000, false)
		var bondedNode types.NodeAccount
		for _, candidate := range nodes {
			providers, providerErr := app.ThorchainKeeper.GetBondProviders(ctx, candidate.NodeAddress)
			require.NoError(t, providerErr)
			bonded := false
			for _, provider := range providers.Providers {
				if provider.BondAddress.String() == brune.String() && !provider.Bond.IsZero() {
					bonded = true
				}
			}
			if !bonded {
				continue
			}
			bondedNode, err = app.ThorchainKeeper.GetNodeAccount(ctx, candidate.NodeAddress)
			require.NoError(t, err)
			break
		}
		require.False(t, bondedNode.NodeAddress.Empty(), "setup buy must bond a node")
		if operation == "sell" {
			// Two live bRUNE nodes were bonded while on Standby at the
			// baseline date. A Standby bond exercises the unbond request path.
			node := bondedNode
			node.Status = types.NodeStatus_Standby
			require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
			_, err = app.WasmKeeper.Sudo(ctx, brune, mustJSON(map[string]any{"process_node": map[string]string{"addr": node.NodeAddress.String()}}))
			require.NoError(t, err)
		}
		if operation == "native-return" {
			// Use THORNode's LEAVE and UNBOND handlers. LEAVE marks the
			// Standby node for exit. The operator then requests the bRUNE
			// provider's bond through the native refund path.
			node := bondedNode
			node.Status = types.NodeStatus_Standby
			node.StatusSince = 10
			require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
			mgr := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec,
				app.keys[types.StoreKey], app.BankKeeper, app.AccountKeeper,
				app.UpgradeKeeper, app.WasmKeeper, nil)
			require.NoError(t, mgr.LoadManagerIfNecessary(ctx))
			beforeReturn := app.BankKeeper.GetBalance(ctx, brune, "rune").Amount
			metered := ctx.WithGasMeter(storetypes.NewGasMeter(100_000_000)).WithEventManager(sdk.NewEventManager())
			msg := types.NewMsgLeave(common.Tx{
				ID: common.TxID("BRUNE-BENCH-LEAVE"), FromAddress: node.BondAddress,
			}, node.NodeAddress, node.NodeAddress)
			_, err = thorchain.NewLeaveHandler(mgr).Run(metered, msg)
			require.NoError(t, err)
			unbond := types.NewMsgUnBond(common.Tx{
				ID: common.TxID("BRUNE-BENCH-UNBOND"), FromAddress: node.BondAddress,
			}, node.NodeAddress, cosmos.ZeroUint(), node.BondAddress, brune, node.NodeAddress)
			_, err = thorchain.NewUnBondHandler(mgr).Run(metered, unbond)
			require.NoError(t, err)
			returned := app.BankKeeper.GetBalance(ctx, brune, "rune").Amount.Sub(beforeReturn)
			require.True(t, returned.IsPositive(), "native UNBOND must return bRUNE's bond")
			updated, err := app.ThorchainKeeper.GetNodeAccount(ctx, node.NodeAddress)
			require.NoError(t, err)
			require.True(t, updated.Bond.IsZero(), "native UNBOND must clear the node bond")
			require.Equal(t, types.NodeStatus_Disabled, updated.Status, "completed exit must disable the node")
			t.Logf("BRUNE_NATIVE case=%s leave_unbond_gas=%d returned_rune=%s", caseName, metered.GasMeter().GasConsumed(), returned.String())
		}
		if operation == "sell-churn" || operation == "returned" {
			node := bondedNode
			if operation == "returned" {
				bondReturned := sdk.NewCoins(sdk.NewInt64Coin("rune", 850_000_000))
				require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(ctx, thorchain.BondName, brune, bondReturned))
				providers, err := app.ThorchainKeeper.GetBondProviders(ctx, node.NodeAddress)
				require.NoError(t, err)
				found := false
				for i := range providers.Providers {
					if providers.Providers[i].BondAddress.String() == brune.String() {
						providers.Providers[i].Bond = cosmos.ZeroUint()
						found = true
					}
				}
				require.True(t, found, "bRUNE provider must exist")
				require.NoError(t, app.ThorchainKeeper.SetBondProviders(ctx, providers))
				node.Bond = cosmos.ZeroUint()
			}
			node.RequestedToLeave = true
			require.NoError(t, app.ThorchainKeeper.SetNodeAccount(ctx, node))
			_, err = app.WasmKeeper.Sudo(ctx, brune, mustJSON(map[string]any{"process_node": map[string]string{"addr": node.NodeAddress.String()}}))
			require.NoError(t, err)
		}
		beforeRune = app.BankKeeper.GetBalance(ctx, trader, "rune").Amount
		beforeBrune = app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount
		if operation == "active-failure" {
			// The direct permission keeper does not provide a transaction-level
			// rollback. Discard its cache when the native leave rejects.
			cached, write := ctx.CacheContext()
			metered := cached.WithEventManager(sdk.NewEventManager()).WithGasMeter(storetypes.NewGasMeter(100_000_000))
			_, err = permission.Execute(wasmtypes.WithTXCounter(metered, 1), fin, trader,
				[]byte(`{"swap":{"yolo":{"to":null,"callback":null}}}`),
				sdk.NewCoins(sdk.NewInt64Coin("x/brune", amount)))
			if err != nil {
				require.ErrorContains(t, err, "leave message cannot have a non-zero coin amount")
				outcome := mustJSON(map[string]string{
					"result":             "native-leave-rejected",
					"trader_rune_delta":  app.BankKeeper.GetBalance(ctx, trader, "rune").Amount.Sub(beforeRune).String(),
					"trader_brune_delta": app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Sub(beforeBrune).String(),
				})
				t.Logf("BRUNE_GAS case=%s nodes=%d operation=%s input=%d transactions=1 gas=%d max_gas=%d", caseName, nodeCount, operation, amount, metered.GasMeter().GasConsumed(), metered.GasMeter().GasConsumed())
				t.Logf("BRUNE_OUTCOME case=%s json=%s", caseName, outcome)
				return
			}
			write()
			require.True(t, app.BankKeeper.GetBalance(ctx, trader, "rune").Amount.GT(beforeRune))
			outcome := mustJSON(map[string]string{
				"result":             "filled",
				"trader_rune_delta":  app.BankKeeper.GetBalance(ctx, trader, "rune").Amount.Sub(beforeRune).String(),
				"trader_brune_delta": app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Sub(beforeBrune).String(),
			})
			t.Logf("BRUNE_GAS case=%s nodes=%d operation=%s input=%d transactions=1 gas=%d max_gas=%d", caseName, nodeCount, operation, amount, metered.GasMeter().GasConsumed(), metered.GasMeter().GasConsumed())
			t.Logf("BRUNE_OUTCOME case=%s json=%s", caseName, outcome)
			return
		}
		gas = swap("x/brune", amount, true)
		after := app.BankKeeper.GetBalance(ctx, trader, "rune").Amount
		require.True(t, after.GT(beforeRune), "maker must fill the sell")
	}
	assertBruneTradeOutcome(t, app, ctx, brune, trader, measuredEvents, caseName,
		operation, nodeCount, amount, transactions, gas, maxGas, beforeRune, beforeBrune)
}

// Keep measured execution separate from checks and logging of its economic result.
func assertBruneTradeOutcome(t *testing.T, app *THORChainApp, ctx sdk.Context,
	brune, trader sdk.AccAddress, measuredEvents sdk.Events, caseName, operation string,
	nodeCount int, amount int64, transactions int, gas, maxGas uint64,
	beforeRune, beforeBrune sdkmath.Int,
) {
	t.Helper()
	tradeCounts := map[string]int{}
	for _, event := range measuredEvents {
		if event.Type != "wasm-rujira-fin/trade" {
			continue
		}
		for _, attribute := range event.Attributes {
			if attribute.Key == "price" {
				price := attribute.Value
				switch {
				case strings.HasPrefix(price, brune.String()):
					tradeCounts["brune-maker"]++
				case strings.HasPrefix(price, "fixed:"):
					tradeCounts["fixed-order"]++
				default:
					require.FailNowf(t, "unexpected trade source", "price=%s", price)
				}
			}
		}
	}
	require.NotEmpty(t, tradeCounts)
	if operation == "order" || operation == "order-stress" || operation == "order-stress-blocks" || operation == "order-control" {
		require.Positive(t, tradeCounts["fixed-order"])
		require.Zero(t, tradeCounts["brune-maker"])
		if transactions > 1 {
			require.GreaterOrEqual(t, tradeCounts["fixed-order"], transactions)
		}
	} else {
		require.Positive(t, tradeCounts["brune-maker"])
	}
	if operation == "buy-stress" {
		require.GreaterOrEqual(t, tradeCounts["brune-maker"], transactions)
	}
	if caseName == "sell-many-tiers" || caseName == "sell-69-nodes" {
		require.Greater(t, tradeCounts["brune-maker"], 1)
	}
	state, err := app.WasmKeeper.QuerySmart(ctx, brune, []byte(`{"state":{}}`))
	require.NoError(t, err)
	var parsed struct {
		Minted string `json:"minted"`
		Nodes  struct {
			Bond  string `json:"bond"`
			Nodes []struct {
				IsLeaving bool `json:"is_leaving"`
			} `json:"nodes"`
		} `json:"nodes"`
	}
	require.NoError(t, json.Unmarshal(state, &parsed))
	visibleNodes := nodeCount
	if operation == "native-return" {
		visibleNodes = 0
	}
	require.Len(t, parsed.Nodes.Nodes, visibleNodes)
	minted, err := strconv.ParseInt(parsed.Minted, 10, 64)
	require.NoError(t, err)
	bonded, err := strconv.ParseInt(parsed.Nodes.Bond, 10, 64)
	require.NoError(t, err)
	switch operation {
	case "buy", "buy-stress":
		require.Positive(t, minted)
		require.Positive(t, bonded, "native bond must execute")
	case "sell":
		require.Less(t, minted, int64(1_000_000_000))
		require.LessOrEqual(t, bonded, int64(850_000_000), "bond cannot increase on sale")
	case "sell-churn":
		require.Equal(t, int64(850_000_000), bonded, "bond awaits node churn")
	case "returned", "native-return":
		require.Zero(t, bonded, "returned bond is liquid")
		require.Less(t, minted, int64(1_000_000_000))
	case "order", "order-stress", "order-stress-blocks", "order-control":
		require.Zero(t, minted)
		require.Zero(t, bonded)
	}
	leaving := 0
	for _, n := range parsed.Nodes.Nodes {
		if n.IsLeaving {
			leaving++
		}
	}
	if operation == "sell-churn" || operation == "returned" {
		require.Equal(t, 1, leaving)
	}
	outcome, err := json.Marshal(map[string]any{
		"trader_rune_delta":  app.BankKeeper.GetBalance(ctx, trader, "rune").Amount.Sub(beforeRune).String(),
		"trader_brune_delta": app.BankKeeper.GetBalance(ctx, trader, "x/brune").Amount.Sub(beforeBrune).String(),
		"minted":             parsed.Minted, "bonded": parsed.Nodes.Bond, "trade_counts": tradeCounts,
		"leaving_nodes": leaving,
	})
	require.NoError(t, err)
	if transactions == 1 {
		maxGas = gas
	}
	t.Logf("BRUNE_GAS case=%s nodes=%d operation=%s input=%d transactions=%d gas=%d max_gas=%d", caseName, nodeCount, operation, amount, transactions, gas, maxGas)
	t.Logf("BRUNE_OUTCOME case=%s json=%s", caseName, outcome)
}
