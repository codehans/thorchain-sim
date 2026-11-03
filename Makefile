GO ?= go
GOFLAGS ?=
DEVELOP_COMMIT := 0cfb286dda9ebe202cae378a51347806cfe2e088
MAINNET_COMMIT := 4fe4e93ce02737daccd1b36255d36e83f953d74b
DEVELOP_LDFLAGS := -X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.0 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=$(DEVELOP_COMMIT) -X github.com/cosmos/cosmos-sdk/version.Name=RujiraSim -X github.com/cosmos/cosmos-sdk/version.AppName=thornode-sim -X github.com/cosmos/cosmos-sdk/version.Version=3.20.0 -X github.com/cosmos/cosmos-sdk/version.Commit=$(DEVELOP_COMMIT)
MAINNET_LDFLAGS := -X gitlab.com/thorchain/thornode/v3/constants.Version=3.21.0 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=$(MAINNET_COMMIT) -X github.com/cosmos/cosmos-sdk/version.Name=RujiraSim -X github.com/cosmos/cosmos-sdk/version.AppName=thornode-sim-mainnet -X github.com/cosmos/cosmos-sdk/version.Version=3.21.0 -X github.com/cosmos/cosmos-sdk/version.Commit=$(MAINNET_COMMIT)

.PHONY: build build-develop build-mainnet test test-mainnet check-upstream
build: build-mainnet build-develop
build-develop:
	mkdir -p bin
	cd thornode && $(GO) build $(GOFLAGS) -trimpath -ldflags '$(DEVELOP_LDFLAGS)' -o ../bin/thornode-sim ./cmd/thornode
build-mainnet:
	mkdir -p bin
	cd mainnet/thornode && $(GO) build $(GOFLAGS) -tags mainnet -trimpath -ldflags '$(MAINNET_LDFLAGS)' -o ../../bin/thornode-sim-mainnet ./cmd/thornode

test:
	python3 scripts/public-tss-metadata.py --check
	cd thornode && $(GO) test $(GOFLAGS) -ldflags '$(DEVELOP_LDFLAGS)' ./app ./cmd/thornode -run '^TestSimulation' -count=1
	cd thornode && $(GO) test $(GOFLAGS) -ldflags '$(DEVELOP_LDFLAGS)' github.com/CosmWasm/wasmd/x/wasm/keeper -run '^TestSimulation' -count=1
test-mainnet:
	python3 scripts/public-tss-metadata.py --profile mainnet --check
	cd mainnet/thornode && $(GO) test $(GOFLAGS) -tags mainnet -ldflags '$(MAINNET_LDFLAGS)' ./app ./cmd/thornode github.com/CosmWasm/wasmd/x/wasm/keeper -run '^TestSimulation' -count=1

check-upstream:
	python3 scripts/public-tss-metadata.py --check
	python3 scripts/public-tss-metadata.py --profile mainnet --check
	shasum -a 256 -c NATIVE_SOURCES.sha256
	cd mainnet && shasum -a 256 -c NATIVE_SOURCES.sha256
