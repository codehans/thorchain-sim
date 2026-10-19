// Run from mainnet/thornode: go run ../../scripts/capture-native-state.go -out /absolute/output
package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"time"

	rpcclient "github.com/cometbft/cometbft/rpc/client"
	rpchttp "github.com/cometbft/cometbft/rpc/client/http"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/cosmos/gogoproto/proto"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

func main() {
	if err := capture(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
func capture() error {
	sdk.GetConfig().SetBech32PrefixForAccount("thor", "thorpub")
	sdk.GetConfig().SetBech32PrefixForValidator("thorv", "thorvpub")
	sdk.GetConfig().SetBech32PrefixForConsensusNode("thorc", "thorcpub")
	rpc := flag.String("rpc", "https://gateway.liquify.com/chain/thorchain_rpc", "public Comet RPC endpoint")
	height := flag.Int64("height", 0, "committed height; default latest minus five")
	output := flag.String("out", "", "new output directory")
	flag.Parse()
	if *output == "" {
		return fmt.Errorf("-out is required")
	}
	if _, err := os.Stat(*output); !os.IsNotExist(err) {
		return fmt.Errorf("output directory must not already exist")
	}
	client, err := rpchttp.New(*rpc, "")
	if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
	defer cancel()
	status, err := client.Status(ctx)
	if err != nil {
		return err
	}
	if status.NodeInfo.Network != "thorchain-1" {
		return fmt.Errorf("unexpected chain %s", status.NodeInfo.Network)
	}
	if *height == 0 {
		*height = status.SyncInfo.LatestBlockHeight - 5
	}
	if err = os.MkdirAll(*output, 0755); err != nil {
		return err
	}
	manifest := map[string]any{"rpc": *rpc, "height": *height, "chain_id": status.NodeInfo.Network, "captured_utc": time.Now().UTC(), "queries": map[string]any{}}
	save := func(name string, value any) error {
		data, err := json.MarshalIndent(value, "", "  ")
		if err != nil {
			return err
		}
		return os.WriteFile(filepath.Join(*output, name), append(data, '\n'), 0600)
	}
	queries := []struct {
		name, path        string
		request, response proto.Message
	}{
		{"pools", "/types.Query/Pools", &types.QueryPoolsRequest{}, &types.QueryPoolsResponse{}},
		{"asgard", "/types.Query/BalanceModule", &types.QueryBalanceModuleRequest{Name: "asgard"}, &types.QueryBalanceModuleResponse{}},
		{"queue", "/types.Query/SwapQueue", &types.QuerySwapQueueRequest{}, &types.QuerySwapQueueResponse{}},
	}
	for _, key := range []string{"MinSwapsPerBlock", "MaxSwapsPerBlock", "AdvSwapQueueRapidSwapMax", "EnableAdvSwapQueue", "StreamingLimitSwapMaxAge", "HaltWasmGlobal", "WasmPermissionless"} {
		queries = append(queries, struct {
			name, path        string
			request, response proto.Message
		}{"mimir-" + key, "/types.Query/MimirWithKey", &types.QueryMimirWithKeyRequest{Key: key}, &types.QueryMimirWithKeyResponse{}})
	}
	for _, query := range queries {
		request, err := proto.Marshal(query.request)
		if err != nil {
			return err
		}
		response, err := client.ABCIQueryWithOptions(ctx, query.path, request, rpcclient.ABCIQueryOptions{Height: *height})
		if err != nil {
			return err
		}
		if response.Response.Code != 0 {
			return fmt.Errorf("%s: %s", query.path, response.Response.Log)
		}
		if response.Response.Height != *height {
			return fmt.Errorf("%s returned height %d rather than %d", query.path, response.Response.Height, *height)
		}
		if err = proto.Unmarshal(response.Response.Value, query.response); err != nil {
			return err
		}
		if err = save(query.name+".json", query.response); err != nil {
			return err
		}
		if err = os.WriteFile(filepath.Join(*output, query.name+".protobuf"), response.Response.Value, 0600); err != nil {
			return err
		}
		digest := sha256.Sum256(response.Response.Value)
		manifest["queries"].(map[string]any)[query.name] = map[string]any{"path": query.path, "response_height": response.Response.Height, "protobuf_sha256": hex.EncodeToString(digest[:])}
		if queue, ok := query.response.(*types.QuerySwapQueueResponse); ok {
			fields := make([]map[string]any, 0, len(queue.SwapQueue))
			for _, swap := range queue.SwapQueue {
				fields = append(fields, map[string]any{"tx_id": swap.Tx.ID.String(), "index": swap.Index, "version": int(swap.Version), "state_present": swap.State != nil, "source": swap.Tx.Coins.String(), "target": swap.TargetAsset.String()})
			}
			if err = save("queue-presence.json", fields); err != nil {
				return err
			}
		}
	}
	next := *height + 1
	block, err := client.Block(ctx, &next)
	if err != nil {
		return err
	}
	if err = save("following-block.json", block); err != nil {
		return err
	}
	manifest["following_block_hash"] = block.BlockID.Hash.String()
	manifest["committed_app_hash"] = hex.EncodeToString(block.Block.AppHash)
	if err = save("PROVENANCE.json", manifest); err != nil {
		return err
	}
	fmt.Printf("Captured native state at H%d in %s\n", *height, *output)
	return nil
}
