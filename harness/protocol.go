// Package harness contains the version-neutral simulator wire protocol and
// alias handling. Native execution is supplied by a thin private THORNode shim.
package harness

import (
	"bytes"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	QueryPath    = "/rujira.sim/v1/query"
	EndBlockPath = "/rujira.sim/v1/endblock"
	SequencePath = "/rujira.sim/v1/sequence"
)

func IsSimulationPath(path string) bool {
	return path == QueryPath || path == EndBlockPath || path == SequencePath
}

// ResolveAddress changes only declared aliases; it never interprets ordinary
// address strings as expressions.
func ResolveAddress(value string, aliases map[string]string) (string, error) {
	if !strings.HasPrefix(value, "$") {
		return value, nil
	}
	resolved, ok := aliases[value]
	if !ok {
		return "", fmt.Errorf("unknown simulation alias %s", value)
	}
	return resolved, nil
}

// ResolveJSON substitutes exact string aliases while retaining JSON numbers
// verbatim. If nothing changes it preserves the caller's original bytes.
func ResolveJSON(input json.RawMessage, aliases map[string]string) (json.RawMessage, error) {
	if len(aliases) == 0 || len(input) == 0 {
		return input, nil
	}
	decoder := json.NewDecoder(bytes.NewReader(input))
	decoder.UseNumber()
	var value any
	if err := decoder.Decode(&value); err != nil {
		return nil, err
	}
	changed := false
	var visit func(any) (any, error)
	visit = func(v any) (any, error) {
		switch item := v.(type) {
		case string:
			if strings.HasPrefix(item, "$") {
				address, ok := aliases[item]
				if !ok {
					return nil, fmt.Errorf("unknown simulation alias %s", item)
				}
				changed = true
				return address, nil
			}
		case []any:
			for i, child := range item {
				next, err := visit(child)
				if err != nil {
					return nil, err
				}
				item[i] = next
			}
		case map[string]any:
			for key, child := range item {
				next, err := visit(child)
				if err != nil {
					return nil, err
				}
				item[key] = next
			}
		}
		return v, nil
	}
	value, err := visit(value)
	if err != nil {
		return nil, err
	}
	if !changed {
		return input, nil
	}
	return json.Marshal(value)
}
