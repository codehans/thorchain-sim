package keeper

import (
	"fmt"
	vmtypes "github.com/CosmWasm/wasmvm/v2/types"
	sdk "github.com/cosmos/cosmos-sdk/types"
)

// SimulationGRPCQuery uses the exact normal contract QueryHandler and allowlist.
// It exists only on a private disposable simulation context.
func (k Keeper) SimulationGRPCQuery(ctx sdk.Context, caller sdk.AccAddress, path string, data []byte) ([]byte, error) {
	if _, ok := simulationFromContext(ctx); !ok {
		return nil, fmt.Errorf("native query probes require private simulation context")
	}
	if !k.HasContractInfo(ctx, caller) {
		return nil, fmt.Errorf("native query probe caller must be an existing contract")
	}
	query := k.newQueryHandler(ctx, caller)
	return query.Query(vmtypes.QueryRequest{Grpc: &vmtypes.GrpcQuery{Path: path, Data: data}}, k.runtimeGasForContract(ctx))
}
