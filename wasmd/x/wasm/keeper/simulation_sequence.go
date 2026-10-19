package keeper

import (
	"context"
	"fmt"
	"sort"
)

// CreatedSimulationCodes copies bytes passed through actual private StoreCode
// calls. It exposes neither chain metadata nor the consensus VM cache.
func (k Keeper) CreatedSimulationCodes(ctx context.Context) map[string][]byte {
	result := map[string][]byte{}
	if simulation, ok := simulationFromContext(ctx); ok {
		for checksum, code := range simulation.engine.created {
			result[checksum] = append([]byte(nil), code...)
		}
	}
	return result
}

// ImportSimulationCodes carries genuine earlier uploads into a later isolated
// VM. Chain CodeInfo must come from the earlier real StoreCode cache writes;
// this method creates no metadata or state and never touches the consensus VM.
func (k Keeper) ImportSimulationCodes(ctx context.Context, codes map[string][]byte) error {
	simulation, ok := simulationFromContext(ctx)
	if !ok {
		return fmt.Errorf("code carryover requires a private simulation context")
	}
	if len(codes) > 16 {
		return fmt.Errorf("at most 16 uploaded code checksums per sequence")
	}
	keys := make([]string, 0, len(codes))
	for checksum := range codes {
		keys = append(keys, checksum)
	}
	sort.Strings(keys)
	for _, checksum := range keys {
		actual, err := simulation.engine.WasmEngine.StoreCodeUnchecked(codes[checksum])
		if err != nil {
			return err
		}
		if string(actual) != checksum {
			return fmt.Errorf("simulation code carryover checksum mismatch")
		}
		simulation.engine.loaded[checksum] = true
	}
	return nil
}
