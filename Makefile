GO ?= go
GOFLAGS ?=
DEVELOP_COMMIT := d76a95e8769ea4f85e9509b77f4dc9c26e6bd6fd
MAINNET_COMMIT := 31bc1ae34ee6486e8ae7a2aca4e2db5a0a6ca5a5
DEVELOP_LDFLAGS := -X gitlab.com/thorchain/thornode/v3/constants.Version=3.20.0 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=$(DEVELOP_COMMIT) -X github.com/cosmos/cosmos-sdk/version.Name=RujiraSim -X github.com/cosmos/cosmos-sdk/version.AppName=thornode-sim -X github.com/cosmos/cosmos-sdk/version.Version=3.20.0 -X github.com/cosmos/cosmos-sdk/version.Commit=$(DEVELOP_COMMIT)
MAINNET_LDFLAGS := -X gitlab.com/thorchain/thornode/v3/constants.Version=3.21.0 -X gitlab.com/thorchain/thornode/v3/constants.GitCommit=$(MAINNET_COMMIT) -X github.com/cosmos/cosmos-sdk/version.Name=RujiraSim -X github.com/cosmos/cosmos-sdk/version.AppName=thornode-sim-mainnet -X github.com/cosmos/cosmos-sdk/version.Version=3.21.0 -X github.com/cosmos/cosmos-sdk/version.Commit=$(MAINNET_COMMIT)

.PHONY: prepare prepare-develop prepare-mainnet build build-configured build-develop build-mainnet test test-mainnet check-upstream
prepare: prepare-mainnet prepare-develop
prepare-develop:
	python3 scripts/prepare-thornode.py --profile develop
prepare-mainnet:
	python3 scripts/prepare-thornode.py --profile mainnet
build: build-configured
build-configured:
	python3 scripts/configured.py build
build-develop: prepare-develop
	mkdir -p bin
	cd thornode && $(GO) build $(GOFLAGS) -tags mainnet -trimpath -ldflags '$(DEVELOP_LDFLAGS)' -o ../bin/thornode-sim ./cmd/thornode
build-mainnet: prepare-mainnet
	mkdir -p bin
	cd mainnet/thornode && $(GO) build $(GOFLAGS) -tags mainnet -trimpath -ldflags '$(MAINNET_LDFLAGS)' -o ../../bin/thornode-sim-mainnet ./cmd/thornode

test: prepare-develop
	python3 scripts/public-tss-metadata.py --check
	cd thornode && $(GO) test $(GOFLAGS) -tags mainnet -ldflags '$(DEVELOP_LDFLAGS)' ./app ./cmd/thornode -run '^TestSimulation' -count=1
	cd thornode && $(GO) test $(GOFLAGS) -tags mainnet -ldflags '$(DEVELOP_LDFLAGS)' github.com/CosmWasm/wasmd/x/wasm/keeper -run '^TestSimulation' -count=1
test-mainnet: prepare-mainnet
	python3 scripts/public-tss-metadata.py --profile mainnet --check
	cd mainnet/thornode && $(GO) test $(GOFLAGS) -tags mainnet -ldflags '$(MAINNET_LDFLAGS)' ./app ./cmd/thornode github.com/CosmWasm/wasmd/x/wasm/keeper -run '^TestSimulation' -count=1

check-upstream: prepare
	python3 scripts/public-tss-metadata.py --check
	python3 scripts/public-tss-metadata.py --profile mainnet --check
	shasum -a 256 -c NATIVE_SOURCES.sha256
	cd mainnet && shasum -a 256 -c NATIVE_SOURCES.sha256
