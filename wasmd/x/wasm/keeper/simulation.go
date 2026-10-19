package keeper

import (
	"context"
	"encoding/json"
	"fmt"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"net/url"
	"path/filepath"
	"strings"

	"github.com/CosmWasm/wasmd/x/wasm/types"
	wasmvm "github.com/CosmWasm/wasmvm/v2"
)

type simulationContextKey struct{}
type simulationContext struct {
	engine     *simulationEngine
	overrides  map[string]wasmvm.Checksum
	trace      []SimulationCallTrace
	traceDepth uint32
}

// SimulationCode describes immutable code selected for one disposable request.
type SimulationCode struct {
	Address    string `json:"address"`
	Path       string `json:"path"`
	Checksum   string `json:"checksum"`
	CompileGas uint64 `json:"compile_gas"`
}

// ParseSimulationContract separates a contract address and optional absolute
// WASM path. Parsing happens before the normal Bech32 address validation.
func ParseSimulationContract(spec string) (string, string, error) {
	address, path, hasPath := strings.Cut(spec, ":")
	if !hasPath {
		return address, "", nil
	}
	decoded, err := url.PathUnescape(path)
	if err != nil {
		return "", "", fmt.Errorf("decode WASM path: %w", err)
	}
	if address == "" || !filepath.IsAbs(decoded) {
		return "", "", fmt.Errorf("override must be address:/absolute/file.wasm")
	}
	return address, filepath.Clean(decoded), nil
}

func simulationFromContext(ctx context.Context) (*simulationContext, bool) {
	simulation, ok := ctx.Value(simulationContextKey{}).(*simulationContext)
	return simulation, ok
}

func (k Keeper) wasmEngine(ctx context.Context) types.WasmEngine {
	if simulation, ok := simulationFromContext(ctx); ok {
		return simulation.engine
	}
	return k.wasmVM
}

// simulationEngine never touches the consensus VM's pinned/memory caches.
// Original code is copied lazily from the consensus VM into the simulation VM.
type simulationEngine struct {
	types.WasmEngine
	original types.WasmEngine
	loaded   map[string]bool
	created  map[string][]byte
}

func (e *simulationEngine) ensure(checksum wasmvm.Checksum) error {
	key := string(checksum)
	if e.loaded[key] {
		return nil
	}
	code, err := e.original.GetCode(checksum)
	if err != nil {
		return fmt.Errorf("load original WASM %x: %w", checksum, err)
	}
	actual, err := e.WasmEngine.StoreCodeUnchecked(code)
	if err != nil {
		return err
	}
	if string(actual) != key {
		return fmt.Errorf("WASM checksum mismatch: %x != %x", actual, checksum)
	}
	e.loaded[key] = true
	return nil
}

func (e *simulationEngine) Pin(checksum wasmvm.Checksum) error {
	if err := e.ensure(checksum); err != nil {
		return err
	}
	return e.WasmEngine.Pin(checksum)
}
func (e *simulationEngine) SyncPinnedCodes(checksums []wasmvm.Checksum) error {
	for _, checksum := range checksums {
		if err := e.ensure(checksum); err != nil {
			return err
		}
	}
	return e.WasmEngine.SyncPinnedCodes(checksums)
}

// SimulationCallTrace reports inclusive SDK gas for a real keeper entry point.
// Nested calls overlap their parents and must not be summed as disjoint costs.
type SimulationCallTrace struct {
	Kind     string          `json:"kind"`
	Contract string          `json:"contract"`
	Msg      json.RawMessage `json:"msg,omitempty"`
	Depth    uint32          `json:"depth"`
	GasUsed  uint64          `json:"gas_used"`
	Error    string          `json:"error,omitempty"`
}

func (k Keeper) SimulationTrace(ctx context.Context) []SimulationCallTrace {
	if simulation, ok := simulationFromContext(ctx); ok {
		return append([]SimulationCallTrace(nil), simulation.trace...)
	}
	return nil
}

func (k Keeper) traceSimulationCall(ctx context.Context, kind string, address sdk.AccAddress, msg []byte) func(*error) {
	simulation, ok := simulationFromContext(ctx)
	if !ok {
		return func(*error) {}
	}
	meter := sdk.UnwrapSDKContext(ctx).GasMeter()
	initial := meter.GasConsumed()
	depth := simulation.traceDepth
	simulation.traceDepth++
	record := SimulationCallTrace{Kind: kind, Contract: address.String(), Msg: append([]byte(nil), msg...), Depth: depth}
	return func(err *error) {
		simulation.traceDepth--
		record.GasUsed = meter.GasConsumed() - initial
		recovered := recover()
		if recovered != nil {
			record.Error = fmt.Sprintf("panic: %v", recovered)
		} else if err != nil && *err != nil {
			record.Error = (*err).Error()
		}
		if len(simulation.trace) < 256 {
			simulation.trace = append(simulation.trace, record)
		}
		if recovered != nil {
			panic(recovered)
		}
	}
}
