package keeper

import (
	"context"
	"fmt"

	wasmvmtypes "github.com/CosmWasm/wasmvm/v2/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/cosmos/gogoproto/proto"
)

// SimulationNativeQueryTrace measures one real native gRPC query, including
// response protobuf marshaling. Gas excludes WASM decoding/contract work. These
// nested records overlap the containing WASM call and must not be added to it.
// Payloads are not retained. The collector exists only in a disposable private
// simulation context; ordinary execution has no collector or trace mutation.
type SimulationNativeQueryTrace struct {
	Path          string `json:"path"`
	Caller        string `json:"caller"`
	Depth         uint32 `json:"depth"`
	GasUsed       uint64 `json:"gas_used"`
	RequestBytes  int    `json:"request_bytes"`
	ResponseBytes int    `json:"response_bytes"`
	Error         string `json:"error,omitempty"`
}

type simulationNativeTraceKey struct{}
type simulationNativeCollector struct{ entries []SimulationNativeQueryTrace }

func withSimulationNativeTrace(ctx sdk.Context) sdk.Context {
	return ctx.WithValue(simulationNativeTraceKey{}, &simulationNativeCollector{})
}

func (k Keeper) SimulationNativeTrace(ctx context.Context) []SimulationNativeQueryTrace {
	if _, ok := simulationFromContext(ctx); !ok {
		return nil
	}
	collector, ok := ctx.Value(simulationNativeTraceKey{}).(*simulationNativeCollector)
	if !ok {
		return nil
	}
	return append([]SimulationNativeQueryTrace(nil), collector.entries...)
}

func queryGrpcWithSimulationTrace(ctx sdk.Context, caller sdk.AccAddress,
	request *wasmvmtypes.GrpcQuery,
	query func(sdk.Context, *wasmvmtypes.GrpcQuery) (proto.Message, error),
) (response []byte, err error) {
	simulation, enabled := simulationFromContext(ctx)
	collector, present := ctx.Value(simulationNativeTraceKey{}).(*simulationNativeCollector)
	if !enabled || !present {
		message, queryErr := query(ctx, request)
		if queryErr != nil {
			return nil, queryErr
		}
		return proto.Marshal(message)
	}
	initial := ctx.GasMeter().GasConsumed()
	record := SimulationNativeQueryTrace{Path: request.Path, Caller: caller.String(), Depth: simulation.traceDepth, RequestBytes: len(request.Data)}
	defer func() {
		record.GasUsed = ctx.GasMeter().GasConsumed() - initial
		record.ResponseBytes = len(response)
		recovered := recover()
		if recovered != nil {
			record.Error = fmt.Sprintf("panic: %v", recovered)
		} else if err != nil {
			record.Error = err.Error()
		}
		if len(collector.entries) < 4096 {
			collector.entries = append(collector.entries, record)
		}
		if recovered != nil {
			panic(recovered)
		}
	}()
	message, err := query(ctx, request)
	if err != nil {
		return nil, err
	}
	return proto.Marshal(message)
}
