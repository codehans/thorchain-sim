package app

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"testing"
	"time"

	"cosmossdk.io/log"
	wasmkeeper "github.com/CosmWasm/wasmd/x/wasm/keeper"
	"github.com/CosmWasm/wasmd/x/wasm/keeper/testdata"
	vmtypes "github.com/CosmWasm/wasmvm/v2/types"
	abci "github.com/cometbft/cometbft/abci/types"
	tmproto "github.com/cometbft/cometbft/proto/tendermint/types"
	dbm "github.com/cosmos/cosmos-db"
	"github.com/cosmos/cosmos-sdk/runtime"
	servertypes "github.com/cosmos/cosmos-sdk/server/types"
	simtestutil "github.com/cosmos/cosmos-sdk/testutil/sims"
	sdk "github.com/cosmos/cosmos-sdk/types"
	authtypes "github.com/cosmos/cosmos-sdk/x/auth/types"
	"github.com/stretchr/testify/require"
	"gitlab.com/thorchain/thornode/v3/common"
	"gitlab.com/thorchain/thornode/v3/common/cosmos"
	"gitlab.com/thorchain/thornode/v3/x/thorchain"
	thortypes "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

func simulationFixture(t *testing.T) (*THORChainApp, sdk.Context) {
	return simulationFixtureWithOptions(t, false)
}

type simulationPerformanceOptions struct {
	servertypes.AppOptions
}

func (o simulationPerformanceOptions) Get(key string) interface{} {
	if key == performanceLegacyLocalsOption {
		return true
	}
	return o.AppOptions.Get(key)
}

func simulationPerformanceFixture(t *testing.T) (*THORChainApp, sdk.Context) {
	t.Helper()
	return simulationFixtureWithOptions(t, os.Getenv("RUJ_PERF_LEGACY_LOCALS") == "1")
}

func simulationFixtureWithOptions(t *testing.T, legacyLocals bool) (*THORChainApp, sdk.Context) {
	return simulationFixtureWithNode(t, legacyLocals, nil)
}

func simulationFixtureWithNode(t *testing.T, legacyLocals bool, initialNode *thortypes.NodeAccount) (*THORChainApp, sdk.Context) {
	t.Helper()
	sdk.GetConfig().SetBech32PrefixForAccount("thor", "thorpub")
	sdk.GetConfig().SetBech32PrefixForValidator("thorv", "thorvpub")
	sdk.GetConfig().SetBech32PrefixForConsensusNode("thorc", "thorcpub")
	appOptions := NewTestAppOptionsWithFlagHome(t.TempDir())
	if legacyLocals {
		appOptions = simulationPerformanceOptions{AppOptions: appOptions}
	}
	app := NewChainApp(log.NewNopLogger(), dbm.NewMemDB(), nil, true, appOptions, nil)
	ctx := app.NewUncachedContext(false, tmproto.Header{Height: 100, Time: time.Date(2026, 10, 19, 12, 0, 0, 0, time.UTC), ChainID: "sim-test"})
	genesis := app.BasicModuleManager.DefaultGenesis(app.appCodec)
	nativeGenesis := thorchain.DefaultGenesisState()
	if initialNode == nil {
		nativeGenesis.NodeAccounts = thortypes.NodeAccounts{thortypes.GetRandomValidatorNode(thortypes.NodeStatus_Active)}
	} else {
		nativeGenesis.NodeAccounts = thortypes.NodeAccounts{*initialNode}
	}
	nativeGenesis.Vaults = []thortypes.Vault{thortypes.GetRandomVault()}
	genesis[thortypes.ModuleName] = app.legacyAmino.MustMarshalJSON(nativeGenesis)
	data, err := json.Marshal(genesis)
	require.NoError(t, err)
	_, err = app.InitChainer(ctx, &abci.RequestInitChain{AppStateBytes: data})
	require.NoError(t, err)
	app.ThorchainKeeper.SetMimir(ctx, "EnableAdvSwapQueue", 1)
	app.ThorchainKeeper.SetMimir(ctx, "PoolCycle", 100000)
	app.ThorchainKeeper.SetMimir(ctx, "BankSendEnabled", 1)
	app.ThorchainKeeper.SetMimir(ctx, "EnableUSDFees", 0)
	app.ThorchainKeeper.SetMimir(ctx, "WasmPermissionless", 1)
	// Synthetic setup permits deployment; replayed chain policy is never changed.
	app.ThorchainKeeper.SetMimir(ctx, "WasmDeployEnabled", 1)
	return app, ctx
}

func TestSimulationPerformanceLegacyLocalsIsFixtureOnly(t *testing.T) {
	t.Setenv("RUJ_PERF_LEGACY_LOCALS", "1")
	ordinary := performanceVMConfig(NewTestAppOptionsWithFlagHome(t.TempDir()))
	require.Nil(t, ordinary.WasmLimits.MaxFunctionLocals)
	fixture := performanceVMConfig(simulationPerformanceOptions{AppOptions: NewTestAppOptionsWithFlagHome(t.TempDir())})
	require.NotNil(t, fixture.WasmLimits.MaxFunctionLocals)
	require.Equal(t, uint32(200), *fixture.WasmLimits.MaxFunctionLocals)
	nodeOptions := NewTestAppOptionsWithFlagHome(t.TempDir()).(simtestutil.AppOptionsMap)
	nodeOptions[TestApp] = false
	node := performanceVMConfig(simulationPerformanceOptions{AppOptions: nodeOptions})
	require.Nil(t, node.WasmLimits.MaxFunctionLocals)
}
func simulationStateDigest(app *THORChainApp, ctx sdk.Context) string {
	names := make([]string, 0, len(app.keys))
	for name := range app.keys {
		names = append(names, name)
	}
	sort.Strings(names)
	hash := sha256.New()
	for _, name := range names {
		hash.Write([]byte(name))
		iter := ctx.KVStore(app.keys[name]).Iterator(nil, nil)
		for ; iter.Valid(); iter.Next() {
			hash.Write(iter.Key())
			hash.Write(iter.Value())
		}
		iter.Close()
	}
	return hex.EncodeToString(hash.Sum(nil))
}
func TestSimulationEndBlockUsesRealSchedulerQueueAndDiscardsState(t *testing.T) {
	app, parent := simulationFixture(t)
	scheduler := authtypes.NewModuleAddress("scheduler")
	permission := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	codeID, _, err := permission.Create(parent, scheduler, testdata.ReflectContractWasm(), nil)
	require.NoError(t, err)
	contract, _, err := permission.Instantiate(parent, codeID, scheduler, nil, []byte(`{}`), "scheduled-reflector", nil)
	require.NoError(t, err)
	funds := sdk.NewCoins(sdk.NewInt64Coin("rune", 1_000_000_000))
	require.NoError(t, app.BankKeeper.MintCoins(parent, thortypes.ModuleName, funds))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(parent, thortypes.ModuleName, contract, funds))
	require.NoError(t, app.BankKeeper.MintCoins(parent, thortypes.ModuleName, sdk.NewCoins(sdk.NewInt64Coin("rune", 1_000_000_000_000))))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToModule(parent, thortypes.ModuleName, thorchain.AsgardName, sdk.NewCoins(sdk.NewInt64Coin("rune", 1_000_000_000_000))))
	pool := thorchain.NewPool()
	pool.Asset = common.BTCAsset
	pool.Status = thortypes.PoolStatus_Available
	pool.Decimals = 8
	pool.BalanceRune = cosmos.NewUint(100_000_000_000)
	pool.BalanceAsset = cosmos.NewUint(100_000_000_000)
	pool.LPUnits = cosmos.NewUint(100_000_000_000)
	require.NoError(t, app.ThorchainKeeper.SetPool(parent, pool))
	deposit := thortypes.NewMsgDeposit(common.Coins{common.NewCoin(common.RuneAsset(), cosmos.NewUint(100_000_000))}, "=:BTC-BTC:"+contract.String()+":0/1/1", contract)
	encoded, err := deposit.Marshal()
	require.NoError(t, err)
	execute, err := json.Marshal(testdata.ReflectHandleMsg{Reflect: &testdata.ReflectPayload{Msgs: []vmtypes.CosmosMsg{{Any: &vmtypes.AnyMsg{TypeURL: "/types.MsgDeposit", Value: encoded}}}}})
	require.NoError(t, err)
	// Keep a real pre-existing native queue item. Replay must neither clear it
	// before execution nor consume it in the parent state.
	existingOwner := thortypes.GetRandomBech32Addr()
	require.NoError(t, app.BankKeeper.MintCoins(parent, thortypes.ModuleName, sdk.NewCoins(sdk.NewInt64Coin("rune", 20_000_000))))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(parent, thortypes.ModuleName, existingOwner, sdk.NewCoins(sdk.NewInt64Coin("rune", 20_000_000))))
	managers := thorchain.NewManagers(app.ThorchainKeeper, app.appCodec, runtime.NewKVStoreService(app.keys[thortypes.StoreKey]), app.BankKeeper, app.AccountKeeper, app.UpgradeKeeper, app.WasmKeeper)
	require.NoError(t, managers.LoadManagerIfNecessary(parent))
	existing := thortypes.NewMsgDeposit(common.Coins{common.NewCoin(common.RuneAsset(), cosmos.NewUint(20_000_000))}, "=:BTC-BTC:"+contract.String()+":0/1/1", existingOwner)
	_, err = thorchain.NewDepositHandler(managers).Run(parent, existing)
	require.NoError(t, err)
	before := simulationStateDigest(app, parent)
	result, err := app.SimulateOnContext(parent, true, SimulationRequest{Schedules: []SimulationCall{{Contract: contract.String(), Msg: execute}}, Balances: []string{contract.String()}})
	require.NoError(t, err)
	require.Len(t, result.QueueBefore, 1)
	require.Len(t, result.Scheduled, 1)
	require.Empty(t, result.Scheduled[0].Error)
	require.Empty(t, result.QueueAfter)
	foundSwapEvent := false
	for _, event := range result.Events {
		if event.Type == "swap" {
			foundSwapEvent = true
		}
	}
	require.True(t, foundSwapEvent, "ModuleManager EndBlock events must be retained in the response")
	require.True(t, result.Balances[contract.String()].AmountOf(common.BTCAsset.GetSecuredAsset().Native()).IsPositive(), "native swap must settle as a real secured-asset bank credit")
	require.Equal(t, before, simulationStateDigest(app, parent))
	require.True(t, app.BankKeeper.GetBalance(parent, contract, common.BTCAsset.GetSecuredAsset().Native()).IsZero())
	second, err := app.SimulateOnContext(parent, true, SimulationRequest{Schedules: []SimulationCall{{Contract: contract.String(), Msg: execute}}, Balances: []string{contract.String()}})
	require.NoError(t, err)
	require.Equal(t, result.Balances, second.Balances)
	require.Equal(t, result.QueueAfter, second.QueueAfter)
	require.Equal(t, before, simulationStateDigest(app, parent))
	// Compare against the native queue managers directly without simulation
	// mode, WASM overrides, or the replay's context-specific message routing.
	actual, _ := parent.CacheContext()
	actual = actual.WithBlockHeight(result.ExecutionHeight).WithBlockTime(result.BlockTime).WithEventManager(sdk.NewEventManager())
	_, err = thorchain.NewDepositHandler(managers).Run(actual, deposit)
	require.NoError(t, err)
	require.NoError(t, managers.SwapQ().EndBlock(actual, managers))
	require.NoError(t, managers.AdvSwapQueueMgr().EndBlock(actual, managers, false))
	require.Equal(t, result.Balances[contract.String()], app.BankKeeper.GetAllBalances(actual, contract))
	require.Equal(t, before, simulationStateDigest(app, parent))
	failed, err := app.SimulateOnContext(parent, true, SimulationRequest{Schedules: []SimulationCall{{Contract: contract.String(), Msg: json.RawMessage(`{"invalid":{}}`)}}})
	require.NoError(t, err)
	require.Len(t, failed.Scheduled, 1)
	require.NotEmpty(t, failed.Scheduled[0].Error)
	require.Equal(t, before, simulationStateDigest(app, parent))
}
func TestSimulationEndpointsAreDisabledByDefault(t *testing.T) {
	app, _ := simulationFixture(t)
	response, err := app.Query(t.Context(), &abci.RequestQuery{Path: SimulationEndBlockPath, Data: []byte(`{}`)})
	require.NoError(t, err)
	require.NotZero(t, response.Code)
	require.Contains(t, response.Log, "disabled")
}

func TestSimulationPreparationsUseRealMigrationAndSudoWithoutCommitting(t *testing.T) {
	app, parent := simulationFixture(t)
	owner, recipient, newVerifier := thortypes.GetRandomBech32Addr(), thortypes.GetRandomBech32Addr(), thortypes.GetRandomBech32Addr()
	permission := wasmkeeper.NewDefaultPermissionKeeper(&app.WasmKeeper)
	codeID, _, err := permission.Create(parent, owner, testdata.HackatomContractWasm(), nil)
	require.NoError(t, err)
	init, err := json.Marshal(map[string]string{"verifier": owner.String(), "beneficiary": owner.String()})
	require.NoError(t, err)
	contract, _, err := permission.Instantiate(parent, codeID, owner, owner, init, "prepared-migration", nil)
	require.NoError(t, err)
	require.NoError(t, app.BankKeeper.MintCoins(parent, thortypes.ModuleName, sdk.NewCoins(sdk.NewInt64Coin("rune", 100))))
	require.NoError(t, app.BankKeeper.SendCoinsFromModuleToAccount(parent, thortypes.ModuleName, contract, sdk.NewCoins(sdk.NewInt64Coin("rune", 100))))
	path := filepath.Join(t.TempDir(), "candidate.wasm")
	code := append(append([]byte(nil), testdata.HackatomContractWasm()...), []byte{0, 2, 1, 'x'}...)
	require.NoError(t, os.WriteFile(path, code, 0600))
	migrate, err := json.Marshal(map[string]string{"verifier": newVerifier.String()})
	require.NoError(t, err)
	sudo, err := json.Marshal(map[string]any{"steal_funds": map[string]any{"recipient": recipient.String(), "amount": sdk.NewCoins(sdk.NewInt64Coin("rune", 17))}})
	require.NoError(t, err)
	request := SimulationRequest{Overrides: []string{contract.String() + ":" + path}, Migrations: []SimulationMigration{{Contract: contract.String(), CurrentCodeID: codeID, Msg: migrate}}, Sudos: []SimulationCall{{Contract: contract.String(), Msg: sudo}}, Contract: contract.String(), Msg: json.RawMessage(`{"verifier":{}}`), Balances: []string{recipient.String(), contract.String()}}
	before := simulationStateDigest(app, parent)
	result, err := app.SimulateOnContext(parent, false, request)
	require.NoError(t, err)
	require.Len(t, result.Preparations, 2)
	require.Positive(t, result.PreparationGasUsed)
	require.NotEmpty(t, result.PreparationEvents)
	require.Contains(t, string(result.Data), newVerifier.String())
	require.Equal(t, "17", result.Balances[recipient.String()].AmountOf("rune").String())
	require.Equal(t, "83", result.Balances[contract.String()].AmountOf("rune").String())
	require.Equal(t, before, simulationStateDigest(app, parent))
	request.Migrations[0].Admin = recipient.String()
	_, err = app.SimulateOnContext(parent, false, request)
	require.ErrorContains(t, err, "unauthorized")
	require.Equal(t, before, simulationStateDigest(app, parent))
	request.Migrations[0].Admin = ""
	request.Migrations[0].CurrentCodeID = codeID + 1
	_, err = app.SimulateOnContext(parent, false, request)
	require.ErrorContains(t, err, "current code ID")
	require.Equal(t, before, simulationStateDigest(app, parent))
}
