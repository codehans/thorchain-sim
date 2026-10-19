//go:build cgo

package keeper

import (
	"encoding/hex"
	"fmt"
	"io"
	"math"
	"os"

	"github.com/CosmWasm/wasmd/x/wasm/types"
	wasmvm "github.com/CosmWasm/wasmvm/v2"
	sdk "github.com/cosmos/cosmos-sdk/types"
)

// NewSimulationContext loads each override exactly once, preserving its content
// for nested calls and replies even if the source file changes during execution.
// It changes no chain state or consensus VM cache. Call cleanup after the request.
// cacheDir is an isolated simulation cache; use an empty value for a temporary one.
func (k Keeper) NewSimulationContext(ctx sdk.Context, specs []string, cacheDir string) (sdk.Context, []SimulationCode, func(), error) {
	if len(specs) > 16 {
		return ctx, nil, nil, fmt.Errorf("at most 16 WASM overrides per request")
	}
	removeDir := false
	if cacheDir == "" {
		var err error
		cacheDir, err = os.MkdirTemp("", "rujira-wasm-sim-")
		if err != nil {
			return ctx, nil, nil, err
		}
		removeDir = true
	}
	config := k.simulationVMConfig
	config.Cache.BaseDir = cacheDir
	vm, err := wasmvm.NewVMWithConfig(config, false)
	if err != nil {
		if removeDir {
			_ = os.RemoveAll(cacheDir)
		}
		return ctx, nil, nil, err
	}
	cleanup := func() {
		vm.Cleanup()
		if removeDir {
			_ = os.RemoveAll(cacheDir)
		}
	}
	fail := func(err error) (sdk.Context, []SimulationCode, func(), error) { cleanup(); return ctx, nil, nil, err }
	engine := &simulationEngine{WasmEngine: vm, original: k.wasmVM, loaded: map[string]bool{}}
	simulation := &simulationContext{engine: engine, overrides: map[string]wasmvm.Checksum{}}
	manifest := make([]SimulationCode, 0, len(specs))
	for _, spec := range specs {
		address, path, err := ParseSimulationContract(spec)
		if err != nil {
			return fail(err)
		}
		addr, err := sdk.AccAddressFromBech32(address)
		if err != nil {
			return fail(err)
		}
		if !k.HasContractInfo(ctx, addr) {
			return fail(types.ErrNoSuchContractFn(address))
		}
		if path == "" {
			continue
		}
		if _, exists := simulation.overrides[address]; exists {
			return fail(fmt.Errorf("duplicate override for %s", address))
		}
		file, err := os.Open(path)
		if err != nil {
			return fail(fmt.Errorf("read override %s: %w", address, err))
		}
		code, readErr := io.ReadAll(io.LimitReader(file, int64(types.MaxWasmSize)+1))
		closeErr := file.Close()
		if readErr != nil {
			return fail(readErr)
		}
		if closeErr != nil {
			return fail(closeErr)
		}
		if len(code) > types.MaxWasmSize {
			return fail(fmt.Errorf("WASM override exceeds %d bytes", types.MaxWasmSize))
		}
		checksum, gas, err := vm.StoreCode(code, math.MaxUint64)
		if err != nil {
			return fail(fmt.Errorf("compile override %s: %w", address, err))
		}
		engine.loaded[string(checksum)] = true
		simulation.overrides[address] = append(wasmvm.Checksum(nil), checksum...)
		manifest = append(manifest, SimulationCode{Address: address, Path: path, Checksum: hex.EncodeToString(checksum), CompileGas: gas})
	}
	return withSimulationNativeTrace(ctx.WithValue(simulationContextKey{}, simulation)), manifest, cleanup, nil
}
