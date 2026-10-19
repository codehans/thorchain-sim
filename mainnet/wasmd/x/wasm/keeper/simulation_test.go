//go:build cgo

package keeper

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"github.com/CosmWasm/wasmd/x/wasm/keeper/testdata"
	"github.com/CosmWasm/wasmd/x/wasm/types"
	wasmvm "github.com/CosmWasm/wasmvm/v2"
	vmtypes "github.com/CosmWasm/wasmvm/v2/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"
	"os"
	"path/filepath"
	"testing"
)

func simulationWasm(t *testing.T, path, tag string) {
	t.Helper()
	code := append([]byte(nil), testdata.ReflectContractWasm()...)
	section := append([]byte{byte(len(tag))}, []byte(tag)...)
	var length [10]byte
	n := binary.PutUvarint(length[:], uint64(len(section)))
	code = append(code, 0)
	code = append(code, length[:n]...)
	code = append(code, section...)
	require.NoError(t, os.WriteFile(path, code, 0600))
}
func TestSimulationAddressOverridesAreImmutableAndScoped(t *testing.T) {
	ctx, ks := CreateTestInput(t, false, ReflectCapabilities)
	first := InstantiateReflectExampleContract(t, ctx, ks)
	second, _, err := ks.ContractKeeper.Instantiate(ctx, first.CodeID, first.CreatorAddr, nil, []byte(`{}`), "same code", nil)
	require.NoError(t, err)
	path := filepath.Join(t.TempDir(), "local.wasm")
	simulationWasm(t, path, "first-version")
	simCtx, manifest, cleanup, err := ks.WasmKeeper.NewSimulationContext(ctx, []string{first.Contract.String() + ":" + path}, "")
	require.NoError(t, err)
	defer cleanup()
	_, original, _, err := ks.WasmKeeper.contractInstance(ctx, first.Contract)
	require.NoError(t, err)
	_, overridden, _, err := ks.WasmKeeper.contractInstance(simCtx, first.Contract)
	require.NoError(t, err)
	_, unaffected, _, err := ks.WasmKeeper.contractInstance(simCtx, second)
	require.NoError(t, err)
	require.NotEqual(t, original.CodeHash, overridden.CodeHash)
	require.Equal(t, original.CodeHash, unaffected.CodeHash)
	require.Equal(t, original, *ks.WasmKeeper.GetCodeInfo(ctx, first.CodeID))
	_, err = ks.WasmKeeper.wasmVM.GetCode(overridden.CodeHash)
	require.Error(t, err)
	require.NoError(t, os.WriteFile(path, []byte("now invalid"), 0600))
	data, err := ks.WasmKeeper.QuerySmart(simCtx, first.Contract, []byte(`{"owner":{}}`))
	require.NoError(t, err)
	baseline, err := ks.WasmKeeper.QuerySmart(ctx, first.Contract, []byte(`{"owner":{}}`))
	require.NoError(t, err)
	require.JSONEq(t, string(data), string(baseline))
	simulationWasm(t, path, "second-version")
	_, changed, cleanChanged, err := ks.WasmKeeper.NewSimulationContext(ctx, []string{first.Contract.String() + ":" + path}, "")
	require.NoError(t, err)
	defer cleanChanged()
	require.NotEqual(t, manifest[0].Checksum, changed[0].Checksum)
}
func TestSimulationRejectsMissingDuplicateInvalidFiles(t *testing.T) {
	ctx, ks := CreateTestInput(t, false, ReflectCapabilities)
	instance := InstantiateReflectExampleContract(t, ctx, ks)
	path := filepath.Join(t.TempDir(), "local.wasm")
	spec := instance.Contract.String() + ":" + path
	_, _, _, err := ks.WasmKeeper.NewSimulationContext(ctx, []string{spec}, "")
	require.ErrorContains(t, err, "read override")
	require.NoError(t, os.WriteFile(path, []byte("invalid"), 0600))
	_, _, _, err = ks.WasmKeeper.NewSimulationContext(ctx, []string{spec}, "")
	require.ErrorContains(t, err, "compile override")
	simulationWasm(t, path, "valid")
	_, _, _, err = ks.WasmKeeper.NewSimulationContext(ctx, []string{spec, spec}, "")
	require.ErrorContains(t, err, "duplicate override")
	_, _, err = ParseSimulationContract(instance.Contract.String() + ":relative.wasm")
	require.Error(t, err)
}

type simulationSpy struct {
	types.WasmEngine
	queries map[string][]byte
	replies [][]byte
}

func (s *simulationSpy) Query(code wasmvm.Checksum, env vmtypes.Env, msg []byte, store wasmvm.KVStore, api wasmvm.GoAPI, q wasmvm.Querier, meter wasmvm.GasMeter, limit uint64, cost vmtypes.UFraction) (*vmtypes.QueryResult, uint64, error) {
	s.queries[env.Contract.Address] = append([]byte(nil), code...)
	return s.WasmEngine.Query(code, env, msg, store, api, q, meter, limit, cost)
}
func (s *simulationSpy) Reply(code wasmvm.Checksum, env vmtypes.Env, reply vmtypes.Reply, store wasmvm.KVStore, api wasmvm.GoAPI, q wasmvm.Querier, meter wasmvm.GasMeter, limit uint64, cost vmtypes.UFraction) (*vmtypes.ContractResult, uint64, error) {
	s.replies = append(s.replies, append([]byte(nil), code...))
	return s.WasmEngine.Reply(code, env, reply, store, api, q, meter, limit, cost)
}
func TestSimulationNestedQueriesRepliesAndDiscardedWrites(t *testing.T) {
	parent, ks := CreateTestInput(t, false, ReflectCapabilities)
	first := InstantiateReflectExampleContract(t, parent, ks)
	second := InstantiateReflectExampleContract(t, parent, ks)
	pathA, pathB := filepath.Join(t.TempDir(), "a.wasm"), filepath.Join(t.TempDir(), "b.wasm")
	simulationWasm(t, pathA, "outer")
	simulationWasm(t, pathB, "inner")
	ctx, _ := parent.CacheContext()
	ctx, _, cleanup, err := ks.WasmKeeper.NewSimulationContext(ctx, []string{first.Contract.String() + ":" + pathA, second.Contract.String() + ":" + pathB}, "")
	require.NoError(t, err)
	defer cleanup()
	sim, ok := simulationFromContext(ctx)
	require.True(t, ok)
	spy := &simulationSpy{WasmEngine: sim.engine.WasmEngine, queries: map[string][]byte{}}
	sim.engine.WasmEngine = spy
	msg, err := json.Marshal(testdata.ReflectQueryMsg{Chain: &testdata.ChainQuery{Request: &vmtypes.QueryRequest{Wasm: &vmtypes.WasmQuery{Smart: &vmtypes.SmartQuery{ContractAddr: second.Contract.String(), Msg: []byte(`{"owner":{}}`)}}}}})
	require.NoError(t, err)
	_, err = ks.WasmKeeper.QuerySmart(ctx, first.Contract, msg)
	require.NoError(t, err)
	require.Equal(t, []byte(sim.overrides[first.Contract.String()]), spy.queries[first.Contract.String()])
	require.Equal(t, []byte(sim.overrides[second.Contract.String()]), spy.queries[second.Contract.String()])
	recipient := RandomAccountAddress(t)
	execute, err := json.Marshal(testdata.ReflectHandleMsg{ReflectSubMsg: &testdata.ReflectSubPayload{Msgs: []vmtypes.SubMsg{{ID: 7, ReplyOn: vmtypes.ReplyAlways, Msg: vmtypes.CosmosMsg{Bank: &vmtypes.BankMsg{Send: &vmtypes.SendMsg{ToAddress: recipient.String(), Amount: []vmtypes.Coin{{Denom: "denom", Amount: "1"}}}}}}}}})
	require.NoError(t, err)
	_, err = ks.ContractKeeper.Execute(ctx, first.Contract, first.CreatorAddr, execute, nil)
	require.NoError(t, err)
	trace := ks.WasmKeeper.SimulationTrace(ctx)
	require.Len(t, trace, 4)
	require.Equal(t, "query", trace[0].Kind)
	require.Equal(t, second.Contract.String(), trace[0].Contract)
	require.EqualValues(t, 1, trace[0].Depth)
	require.EqualValues(t, 0, trace[1].Depth)
	require.Equal(t, "reply", trace[2].Kind)
	require.Equal(t, "execute", trace[3].Kind)
	require.GreaterOrEqual(t, trace[3].GasUsed, trace[2].GasUsed)
	require.Empty(t, ks.WasmKeeper.SimulationTrace(parent))
	require.Len(t, spy.replies, 1)
	require.Equal(t, []byte(sim.overrides[first.Contract.String()]), spy.replies[0])
	require.Equal(t, sdk.NewInt64Coin("denom", 1), ks.BankKeeper.GetBalance(ctx, recipient, "denom"))
	require.True(t, ks.BankKeeper.GetBalance(parent, recipient, "denom").IsZero())
	_, err = ks.WasmKeeper.QuerySmart(parent, first.Contract, []byte(`{"sub_msg_result":{"id":7}}`))
	require.Error(t, err)
}

func TestSimulationMigrationSelectsAddressOverrideAndPreservesPermissions(t *testing.T) {
	parent, ks := CreateTestInput(t, false, AvailableCapabilities)
	instance := InstantiateHackatomExampleContract(t, parent, ks)
	original := ks.WasmKeeper.GetCodeInfo(parent, instance.CodeID).CodeHash
	path := filepath.Join(t.TempDir(), "migrate.wasm")
	code := append(append([]byte(nil), testdata.HackatomContractWasm()...), []byte{0, 2, 1, 'x'}...)
	require.NoError(t, os.WriteFile(path, code, 0600))
	child, _ := parent.CacheContext()
	ctx, manifest, cleanup, err := ks.WasmKeeper.NewSimulationContext(child, []string{instance.Contract.String() + ":" + path}, "")
	require.NoError(t, err)
	defer cleanup()
	simulation, _ := simulationFromContext(ctx)
	spy := &simulationMigrationSpy{WasmEngine: simulation.engine.WasmEngine}
	simulation.engine.WasmEngine = spy
	verifier := RandomAccountAddress(t)
	msg, err := json.Marshal(map[string]string{"verifier": verifier.String()})
	require.NoError(t, err)
	_, err = ks.ContractKeeper.Migrate(ctx, instance.Contract, RandomAccountAddress(t), instance.CodeID, msg)
	require.Error(t, err)
	require.Empty(t, spy.checksums)
	_, err = ks.ContractKeeper.Migrate(ctx, instance.Contract, instance.CreatorAddr, instance.CodeID, msg)
	require.NoError(t, err)
	require.Len(t, spy.checksums, 1)
	require.Equal(t, manifest[0].Checksum, fmt.Sprintf("%x", spy.checksums[0]))
	require.NotEqual(t, original, spy.checksums[0])
	require.NotEqual(t, string(ks.WasmKeeper.QueryRaw(parent, instance.Contract, []byte("config"))), string(ks.WasmKeeper.QueryRaw(ctx, instance.Contract, []byte("config"))))
	require.Equal(t, original, ks.WasmKeeper.GetCodeInfo(parent, instance.CodeID).CodeHash)
	require.Equal(t, original, ks.WasmKeeper.GetCodeInfo(ctx, instance.CodeID).CodeHash)
}

type simulationMigrationSpy struct {
	types.WasmEngine
	checksums [][]byte
}

func (s *simulationMigrationSpy) MigrateWithInfo(checksum wasmvm.Checksum, env vmtypes.Env, msg []byte, info vmtypes.MigrateInfo, store wasmvm.KVStore, api wasmvm.GoAPI, q wasmvm.Querier, meter wasmvm.GasMeter, limit uint64, cost vmtypes.UFraction) (*vmtypes.ContractResult, uint64, error) {
	s.checksums = append(s.checksums, append([]byte(nil), checksum...))
	return s.WasmEngine.MigrateWithInfo(checksum, env, msg, info, store, api, q, meter, limit, cost)
}

func TestSimulationTraceRetainsGasAndRethrowsPanics(t *testing.T) {
	parent, ks := CreateTestInput(t, false, ReflectCapabilities)
	instance := InstantiateReflectExampleContract(t, parent, ks)
	simulation := &simulationContext{}
	ctx := parent.WithValue(simulationContextKey{}, simulation)
	require.PanicsWithValue(t, "original panic", func() {
		var err error
		defer ks.WasmKeeper.traceSimulationCall(ctx, "execute", instance.Contract, []byte(`{}`))(&err)
		ctx.GasMeter().ConsumeGas(17, "simulation trace test")
		panic("original panic")
	})
	trace := ks.WasmKeeper.SimulationTrace(ctx)
	require.Len(t, trace, 1)
	require.EqualValues(t, 17, trace[0].GasUsed)
	require.Equal(t, "panic: original panic", trace[0].Error)
	require.Zero(t, simulation.traceDepth)
	require.Empty(t, ks.WasmKeeper.SimulationTrace(parent))
}
