package keeper

import (
	"errors"
	"fmt"
	"testing"

	"cosmossdk.io/log"
	storetypes "cosmossdk.io/store/types"
	wasmvmtypes "github.com/CosmWasm/wasmvm/v2/types"
	cmtproto "github.com/cometbft/cometbft/proto/tendermint/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	banktypes "github.com/cosmos/cosmos-sdk/x/bank/types"
	"github.com/cosmos/gogoproto/proto"
	"github.com/stretchr/testify/require"
)

func nativeTraceContext() sdk.Context {
	ctx := sdk.NewContext(nil, cmtproto.Header{Height: 1}, false, log.NewNopLogger()).WithGasMeter(storetypes.NewGasMeter(100_000))
	ctx = ctx.WithValue(simulationContextKey{}, &simulationContext{traceDepth: 3})
	return withSimulationNativeTrace(ctx)
}

func TestSimulationNativeTraceSuccessAndCopyIsolation(t *testing.T) {
	ctx := nativeTraceContext()
	caller := sdk.AccAddress(make([]byte, 20))
	request := &wasmvmtypes.GrpcQuery{Path: "/test.Query/Balance", Data: []byte{1, 2, 3}}
	response := &banktypes.QuerySupplyOfResponse{Amount: sdk.NewInt64Coin("rune", 7)}
	wire, err := proto.Marshal(response)
	require.NoError(t, err)
	plugins := QueryPlugins{Grpc: func(received sdk.Context, query *wasmvmtypes.GrpcQuery) (proto.Message, error) {
		require.Equal(t, request, query)
		received.GasMeter().ConsumeGas(37, "native test work")
		return response, nil
	}}
	actual, err := plugins.HandleQuery(ctx, caller, wasmvmtypes.QueryRequest{Grpc: request})
	require.NoError(t, err)
	require.Equal(t, wire, actual)
	require.EqualValues(t, 37, ctx.GasMeter().GasConsumed())
	trace := (Keeper{}).SimulationNativeTrace(ctx)
	require.Equal(t, []SimulationNativeQueryTrace{{
		Path: request.Path, Caller: caller.String(), Depth: 3, GasUsed: 37,
		RequestBytes: len(request.Data), ResponseBytes: len(wire),
	}}, trace)
	trace[0].Path = "caller mutated its copy"
	require.Equal(t, request.Path, (Keeper{}).SimulationNativeTrace(ctx)[0].Path)
}

func TestSimulationNativeTracePreservesQueryErrorsAndPanics(t *testing.T) {
	for _, panicking := range []bool{false, true} {
		t.Run(fmt.Sprintf("panic_%v", panicking), func(t *testing.T) {
			ctx := nativeTraceContext()
			failure := errors.New("original native failure")
			plugins := QueryPlugins{Grpc: func(received sdk.Context, _ *wasmvmtypes.GrpcQuery) (proto.Message, error) {
				received.GasMeter().ConsumeGas(23, "native failing work")
				if panicking {
					panic(failure)
				}
				return nil, failure
			}}
			request := wasmvmtypes.QueryRequest{Grpc: &wasmvmtypes.GrpcQuery{Path: "/test.Query/Failure", Data: []byte{4, 5}}}
			if panicking {
				var recovered any
				func() {
					defer func() { recovered = recover() }()
					_, _ = plugins.HandleQuery(ctx, sdk.AccAddress(make([]byte, 20)), request)
				}()
				require.Same(t, failure, recovered, "tracing must rethrow the original panic value")
			} else {
				data, err := plugins.HandleQuery(ctx, sdk.AccAddress(make([]byte, 20)), request)
				require.Nil(t, data)
				require.Same(t, failure, err)
			}
			require.EqualValues(t, 23, ctx.GasMeter().GasConsumed())
			trace := (Keeper{}).SimulationNativeTrace(ctx)
			require.Len(t, trace, 1)
			require.EqualValues(t, 23, trace[0].GasUsed)
			require.Equal(t, 2, trace[0].RequestBytes)
			require.Zero(t, trace[0].ResponseBytes)
			if panicking {
				require.Equal(t, "panic: "+failure.Error(), trace[0].Error)
			} else {
				require.Equal(t, failure.Error(), trace[0].Error)
			}
		})
	}
}

func TestSimulationNativeTraceRequiresBothPrivateContexts(t *testing.T) {
	for _, includeSimulation := range []bool{false, true} {
		for _, includeCollector := range []bool{false, true} {
			if includeSimulation && includeCollector {
				continue
			}
			t.Run(fmt.Sprintf("simulation_%v_collector_%v", includeSimulation, includeCollector), func(t *testing.T) {
				ctx := sdk.NewContext(nil, cmtproto.Header{}, false, log.NewNopLogger()).WithGasMeter(storetypes.NewGasMeter(100))
				if includeSimulation {
					ctx = ctx.WithValue(simulationContextKey{}, &simulationContext{})
				}
				if includeCollector {
					ctx = withSimulationNativeTrace(ctx)
				}
				response := &banktypes.QuerySupplyOfResponse{Amount: sdk.NewInt64Coin("rune", 9)}
				wire, err := proto.Marshal(response)
				require.NoError(t, err)
				plugins := QueryPlugins{Grpc: func(received sdk.Context, _ *wasmvmtypes.GrpcQuery) (proto.Message, error) {
					received.GasMeter().ConsumeGas(7, "ordinary query work")
					return response, nil
				}}
				actual, err := plugins.HandleQuery(ctx, sdk.AccAddress(make([]byte, 20)), wasmvmtypes.QueryRequest{Grpc: &wasmvmtypes.GrpcQuery{Path: "/test.Query/Ordinary"}})
				require.NoError(t, err)
				require.Equal(t, wire, actual)
				require.EqualValues(t, 7, ctx.GasMeter().GasConsumed())
				require.Nil(t, (Keeper{}).SimulationNativeTrace(ctx))
			})
		}
	}
}

func TestSimulationNativeTraceBoundsDiagnosticMemoryWithoutSkippingQueries(t *testing.T) {
	ctx := nativeTraceContext()
	calls := 0
	plugins := QueryPlugins{Grpc: func(received sdk.Context, _ *wasmvmtypes.GrpcQuery) (proto.Message, error) {
		calls++
		received.GasMeter().ConsumeGas(1, "bounded trace query")
		return &banktypes.QuerySupplyOfResponse{Amount: sdk.NewInt64Coin("rune", 1)}, nil
	}}
	for i := 0; i < 4100; i++ {
		_, err := plugins.HandleQuery(ctx, sdk.AccAddress(make([]byte, 20)), wasmvmtypes.QueryRequest{Grpc: &wasmvmtypes.GrpcQuery{Path: "/test.Query/Bounded"}})
		require.NoError(t, err)
	}
	require.Equal(t, 4100, calls)
	require.EqualValues(t, 4100, ctx.GasMeter().GasConsumed())
	require.Len(t, (Keeper{}).SimulationNativeTrace(ctx), 4096)
}
