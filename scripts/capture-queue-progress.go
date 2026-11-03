// Capture progress vectors using the deployed native MsgSwap implementation.
// Run from mainnet/thornode with -tags mainnet against retained protobuf inputs.
package main

import (
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"

	"github.com/cosmos/gogoproto/proto"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

type vector struct {
	Swap      string `json:"swap"`
	Input     string `json:"input"`
	Target    string `json:"target"`
	Successes uint64 `json:"successes"`
	Done      bool   `json:"done"`
}

type capture struct {
	SHA256  string   `json:"sha256"`
	Vectors []vector `json:"vectors"`
}

func main() {
	if len(os.Args) < 3 {
		panic("usage: capture-queue-progress OUTPUT INPUT.protobuf...")
	}
	result := struct {
		NativeCommit string    `json:"native_commit"`
		Captures     []capture `json:"captures"`
	}{NativeCommit: "31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5"}
	for _, path := range os.Args[2:] {
		data, err := os.ReadFile(path)
		must(err)
		var queue types.QuerySwapQueueResponse
		must(proto.Unmarshal(data, &queue))
		digest := sha256.Sum256(data)
		item := capture{SHA256: hex.EncodeToString(digest[:])}
		for _, swap := range queue.SwapQueue {
			wire, err := proto.Marshal(swap)
			must(err)
			input, target := swap.NextSize()
			item.Vectors = append(item.Vectors, vector{
				Swap:  base64.StdEncoding.EncodeToString(wire),
				Input: input.String(), Target: target.String(),
				Successes: swap.SuccessCount(), Done: swap.IsDone(),
			})
		}
		result.Captures = append(result.Captures, item)
	}
	data, err := json.MarshalIndent(result, "", "  ")
	must(err)
	must(os.WriteFile(os.Args[1], append(data, '\n'), 0644))
	fmt.Printf("Captured %d native queue progress sets\n", len(result.Captures))
}

func must(err error) {
	if err != nil {
		panic(err)
	}
}
