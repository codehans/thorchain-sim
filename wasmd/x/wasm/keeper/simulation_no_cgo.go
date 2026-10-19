//go:build !cgo

package keeper

import (
	"fmt"
	sdk "github.com/cosmos/cosmos-sdk/types"
)

func (k Keeper) NewSimulationContext(ctx sdk.Context, specs []string, cacheDir string) (sdk.Context, []SimulationCode, func(), error) {
	return ctx, nil, nil, fmt.Errorf("WASM simulation requires CGO and libwasmvm")
}
