// Capture the RUNE/BTC FIN replay inputs at one committed local height.
// Run from mainnet/thornode with -tags mainnet; every query is read-only.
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

	wasm "github.com/CosmWasm/wasmd/x/wasm/types"
	rpcclient "github.com/cometbft/cometbft/rpc/client"
	rpchttp "github.com/cometbft/cometbft/rpc/client/http"
	sdk "github.com/cosmos/cosmos-sdk/types"
	bank "github.com/cosmos/cosmos-sdk/x/bank/types"
	"github.com/cosmos/gogoproto/proto"
	types "gitlab.com/thorchain/thornode/v3/x/thorchain/types"
)

func main() {
	sdk.GetConfig().SetBech32PrefixForAccount("thor", "thorpub")
	height := flag.Int64("height", 0, "height")
	out := flag.String("out", "", "output")
	flag.Parse()
	if *height == 0 || *out == "" {
		panic("height and out required")
	}
	client, err := rpchttp.New("http://127.0.0.1:26657", "")
	must(err)
	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Minute)
	defer cancel()
	must(os.MkdirAll(*out, 0755))
	facts := map[string]any{"height": *height, "captured_utc": time.Now().UTC()}
	hashes := map[string]string{}
	query := func(name, path string, req, res proto.Message) {
		data, e := proto.Marshal(req)
		must(e)
		r, e := client.ABCIQueryWithOptions(ctx, path, data, rpcclient.ABCIQueryOptions{Height: *height})
		must(e)
		if r.Response.Code != 0 {
			panic(r.Response.Log)
		}
		if r.Response.Height != *height {
			panic("height mismatch")
		}
		must(proto.Unmarshal(r.Response.Value, res))
		h := sha256.Sum256(r.Response.Value)
		hashes[name] = hex.EncodeToString(h[:])
		facts[name] = res
	}
	fin := "thor1qqql3tugjuwnslfgf9a9zfqenywn2h8zy9v025vh3398xtzpaqcsx5axyl"
	info := &wasm.QueryContractInfoResponse{}
	query("fin_contract", "/cosmwasm.wasm.v1.Query/ContractInfo", &wasm.QueryContractInfoRequest{Address: fin}, info)
	query("fin_code", "/cosmwasm.wasm.v1.Query/CodeInfo", &wasm.QueryCodeInfoRequest{CodeId: info.CodeID}, &wasm.QueryCodeInfoResponse{})
	for _, key := range []string{"contract_info", "config"} {
		res := &wasm.QueryRawContractStateResponse{}
		query("fin_raw_"+key, "/cosmwasm.wasm.v1.Query/RawContractState", &wasm.QueryRawContractStateRequest{Address: fin, QueryData: []byte(key)}, res)
		if len(res.Data) > 0 {
			facts["fin_decoded_"+key] = json.RawMessage(res.Data)
		}
	}
	query("mimirs", "/types.Query/MimirValues", &types.QueryMimirValuesRequest{}, &types.QueryMimirValuesResponse{})
	query("queue", "/types.Query/SwapQueue", &types.QuerySwapQueueRequest{}, &types.QuerySwapQueueResponse{})
	query("pools", "/types.Query/Pools", &types.QueryPoolsRequest{}, &types.QueryPoolsResponse{})
	query("asgard", "/types.Query/BalanceModule", &types.QueryBalanceModuleRequest{Name: "asgard"}, &types.QueryBalanceModuleResponse{})
	for i, address := range []string{fin, info.Admin, info.Creator, "thor1qqpda2lg2n2x765d4y9ydl0n4dhtaaay7wvn3v", "thor1pmvzkqdzx0eqkwhkrmq77apn4z7cuw4p3xcxme", "thor1gm8q2gr25nzzsxzdp2mpja4hyvyhjlr4s6krcsgv2y953uu0js3qhwpus7", "thor1n5a08r0zvmqca39ka2tgwlkjy9ugalutk7fjpzptfppqcccnat2ska5t4g"} {
		if address == "" {
			continue
		}
		name := fmt.Sprintf("balance_%d", i)
		facts[name+"_address"] = address
		query(name, "/cosmos.bank.v1beta1.Query/AllBalances", &bank.QueryAllBalancesRequest{Address: address}, &bank.QueryAllBalancesResponse{})
	}
	facts["response_sha256"] = hashes
	b, e := json.MarshalIndent(facts, "", "  ")
	must(e)
	must(os.WriteFile(filepath.Join(*out, "facts.json"), append(b, '\n'), 0600))
	fmt.Printf("Captured %d height-pinned queries at H%d\n", len(hashes), *height)
}
func must(err error) {
	if err != nil {
		panic(err)
	}
}
