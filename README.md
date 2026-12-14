# Rujira simulation node

This repository contains simulator tooling and two public `wasmd` forks. THORNode source is fetched only from `thorchain/thornode-private` using each developer's own GitLab access. It runs local WASM against a contract's existing address and storage, and replays the actual scheduler and native EndBlock queues inside discarded state. Nothing is broadcast by a simulation query.

## Configured build and run

[`SIM_CONFIG.json`](SIM_CONFIG.json) is the default build and run configuration. It selects the THORNode release, a private simulator hook ref, the public wasmd release and local hook source, build tags, binary, and dedicated node home. Change this file or set `RUJIRA_SIM_CONFIG` to another JSON file with the same fields. A new THORNode release needs a configuration change only when the selected private hook patch applies cleanly and its compatibility tests pass. An incompatible upstream API is rejected during patching or compilation; it must receive a reviewed shim update in the private repository.

The build tool authenticates through each developer's access to `thorchain/thornode-private`. It clones the selected release into ignored `.data`, calculates the simulator patch from two refs in that *private* repository, and applies it to the disposable clone. The [version-neutral Go module](harness/go.mod) supplies endpoint names and alias handling; the private shim connects it to THORNode's app, keepers, scheduler and CLI. Public wasmd comes from Go's verified module cache; only simulator hook files are overlaid onto it, and changed upstream hook sites fail closed. This public repository contains the reusable module and build tool, not THORNode source or the private shim. A local clone is accepted via `THORNODE_PRIVATE_SOURCE` only when its `origin` is the same private repository. The private repository's generated native libraries, if required, are built in the disposable clone.

The 3.22 configuration selects an installed Rust toolchain for its Zcash static library. Install that configured toolchain with `rustup` before the first build; later builds reuse a local source keyed library cache.

```sh
python3 scripts/configured.py build
python3 scripts/configured.py build --test # also run the composed simulator tests
scripts/run-node.sh
```

For another release, copy `SIM_CONFIG.json` to an ignored file under `.data`, set `ref`, `version`, `hooks_base`, and `hooks_ref` to compatible private refs, and select its `wasmd_version`, `wasmd_hooks_base`, `wasmd_hooks`, `native_library`, `build_tags`, and dedicated `node_home`. Then run `RUJIRA_SIM_CONFIG=.data/my-version.json python3 scripts/configured.py build` and `RUJIRA_SIM_CONFIG=.data/my-version.json scripts/run-node.sh`. The run command checks the binary's build manifest against that exact configuration before starting. It does not prepare a snapshot or modify an existing node home. Keep different chain versions in separate homes; never start a newer binary against an old database without the chain's actual upgrade path.

The sections below record the earlier fixed 3.21 and development profiles and their replay evidence. Their `make build-mainnet` and `make build-develop` targets remain available for those historical profiles. `make build` now builds the configured version.

| Profile | Node source | wasmd / wasmvm | Purpose |
| --- | --- | --- | --- |
| `mainnet` | private `bfc91c84` based on deployed `31bc1ae3` | `mainnet/wasmd`, `v0.54.10` / `v2.2.9` | Reproduce historical 3.21 mainnet state |
| `develop` | private `54d707b5` based on `d76a95e8` | `wasmd`, `v0.54.10` / `v2.2.9` | Test the upcoming native execution model |

Exact provenance and licenses are in [UPSTREAM.json](UPSTREAM.json), [mainnet/UPSTREAM.json](mainnet/UPSTREAM.json), and [THORNODE_SOURCE.json](THORNODE_SOURCE.json). `make prepare` clones the private, pinned branches into ignored `.data/private-sources`; a developer without access to the private repository cannot prepare or build the node. Set `THORNODE_PRIVATE_SOURCE` to an existing local clone only if its origin is that same private repository. Each node uses a Go `replace` pointing to its matching adjacent wasmd fork. The original checkouts and `~/.thornode` are not modified. Runtime data, caches and binaries are ignored by Git.

The mainnet 3.21.0 profile uses the release's actual scheduler, queue and secured-asset implementations. A zero-delay schedule is due at `H`, as on the development profile; historical mainnet 3.20.3 used `H+1`. The development fork remains separately pinned and is not the mainnet sync binary. It includes the production point-only `cosmos_kv` binding merged in THORNode !5320. Its simulation trace wrapper delegates to that unchanged binding. Pool/halt and storage codecs are validated through actual contract WASM; the development validation also exercises the 3.22.0 release gates.

The mainnet pin comes from the public node's
[`application_version.git_commit`](https://gateway.liquify.com/chain/thorchain_api/cosmos/base/tendermint/v1beta1/node_info),
not just its version string. The deployed `31bc1ae3` and published `v3.21.0`
tag `909528f1` both report 3.21.0 but differ in consensus code. In particular,
the deployed queue persists `SwapState.intermediate_rune`; omitting that field
changes state hashes when queue rows are rewritten. `mainnet/UPSTREAM.json`
records both revisions, and source parity covers the deployed queue schema
and generated codec as well as execution handlers.

Mainnet builds and tests require `-tags mainnet`: this selects the release's
mainnet store migrations and scheduled migrations. A default untagged build
selects no-op upgrade migrations and cannot sync across the 3.21 boundary,
even though ordinary simulation fixtures pass. The mainnet Makefile targets
set this flag explicitly, and the upgrade controller checks the replacement's
actual embedded Go build settings before stopping the old process.

## Build and checks

A Go 1.26 toolchain, C toolchain, Python 3.12+, curl and the platform's wasmvm support are required.

The first build needs authenticated Git access to `git@gitlab.com:thorchain/thornode-private.git`. `make prepare` can be run separately; build and test targets run it when needed. Preparation verifies the exact private commits and refuses a different remote or a dirty checkout.

```sh
make prepare
GOTOOLCHAIN=go1.26.10 make build
GOTOOLCHAIN=go1.26.10 make test-mainnet test check-upstream
```

`make build-mainnet` and `make build-develop` build individual profiles. Both build and test from the THORNode modules, whose resolved Sonic dependency is v1.15.1 and supports the required Go1.26 toolchain. Testing a standalone WASMD module uses its different pinned dependency graph: the development WASMD v1.14.0 Sonic dependency excludes Go1.26. For its isolated native-trace tests, use `cd wasmd && GOPROXY=off GOTOOLCHAIN=go1.25.13 go test -ldflags=-checklinkname=0 ./x/wasm/keeper -run '^TestSimulationNativeTrace' -count=1`. The corresponding mainnet standalone tests passed with Go1.26.9 and the same linker flag. These standalone commands do not build or sync a node; the normal `make` targets remain the full-profile checks. With a populated Go dependency cache, add `GOPROXY=off` to run without module downloads. The node binaries do not need the private THORChain signing library: the unchanged public TSS round constants, threshold helper and public-key conversion helper are copied from each pinned source into `common/tssmeta`. `scripts/public-tss-metadata.py --check [--profile mainnet]` verifies exact source equality. No signer is built or run.

The tests execute real WASM and native queue handlers. They cover two contracts sharing a code ID, address-specific substitution, immutable file contents within a request, missing/invalid files, nested queries, replies, discarded bank/storage changes, a pre-existing swap queue, scheduler failure reporting, actual secured-asset payout and parity with direct native queue execution. Digests of every application KV store must remain unchanged after replay. `make check-upstream` also verifies that the pinned scheduler store, queue engines, swap math, deposit/secured handlers and other critical native sources retain their upstream bytes.

The actual FIN and arbitrage actor corpus accepts `RUJIRA_FIN_WASM` and `RUJIRA_ARB_WASM` paths; it skips that optional corpus when neither is supplied. [benchmarks/README.md](benchmarks/README.md) documents measured gas, exact artifacts, backed native settlement, overlapping routes, native-budget rejection and legacy-queue rejection.

Optional [Rujira contract gas fixtures](benchmarks/rujira-contract-gas/README.md) measure mixed FIN and THORChain Swap executions, plus Ghost Credit and Vault executions including internal reads. They accept explicit Wasm paths and write local gas and outcome logs; no contract binary or mainnet state is committed.

The development VM preserves its upstream limits of **100 locals per function and 10,000 declared locals in total**. Earlier Rust optimization-level `3` FIN builds exceed the per-function limit. Build the contracts with Rust 1.81 and the repository's `wasm` profile (`opt-level = "s"`), then optimize the final FIN with **Binaryen 123 `-Oz`**. The final guarded FIN raw build has 10,380 total locals (maximum 80 per function), so that raw file fails the development total limit. The optimized FIN has 6,963 total and a maximum of 95 per function and passes both actual native VMs. The unoptimized final actor has 7,885 total and a maximum of 66 per function and also passes both. VM limits are unchanged.

```sh
# In the contracts repository; preserve separate raw and optimized files.
rustup run 1.81.0 cargo build --profile wasm --target wasm32-unknown-unknown \
  --lib -p rujira-fin -p rujira-thorchain-arb --locked
# Back in this simulator repository:
scripts/optimize-wasm.sh /absolute/raw/rujira_fin.wasm /absolute/final-fin.wasm
python3 scripts/wasm-locals.py --check-development \
  /absolute/final-fin.wasm /absolute/raw/rujira_thorchain_arb.wasm
```

`scripts/optimize-wasm.sh` requires the exact `wasm-opt version 123 (version_123)`, preserves the input, and accepts an explicit `WASM_OPT` binary path. The official ARM macOS Binaryen 123 archive SHA-256 is `74428be348c1a09863e7b642a1fa948cabf8ec9561052233d8288e941951725b`. The locals inspector is a packaging diagnostic; real native upload and replay remain authoritative. The [final validation record](examples/wasm-validation-fee-score-2026-10-19.json) records exact checksums and counts, and the [prepared-public native tests](examples/prepared-public-2026-10-19/README.md) verify the final pair under both VMs. Configure checksum attestation from the **optimized uploaded FIN's checksum**, since its code bytes differ from the raw build.

## Prepare and sync a dedicated mainnet node

These scripts default to `.data/mainnet/node`; they never change `HOME` or restore validator/signing keys. The fresh node identity is not a network validator. REST, gRPC and eBifrost listeners are disabled, and simulation RPC binds to loopback.

```sh
python3 scripts/bootstrap-mainnet.py
python3 scripts/fetch-snapshot.py --workers 16
python3 scripts/bootstrap-mainnet.py --snapshot .data/snapshots/HEIGHT_thorchain-1_pruned.tar.gz
scripts/run-node.sh
```

Use the exact snapshot path printed by `fetch-snapshot.py`. Downloads resume by verified byte ranges. The downloader selects the latest pruned mainnet snapshot with a published SHA-256 from Liquify, the provider used by the pinned upstream `scripts/test-sync.sh`; it verifies both size and SHA-256 before creating the `.verified` marker. The snapshot listing and checksum are saved alongside the archive. The installer only accepts regular files/directories under `data/` and `wasm/`, rejects traversal and links, skips consensus signing state/WAL, and refuses to overwrite an existing application database. Keep the archive unchanged after verification.

Bootstrap retrieves chunked genesis over HTTPS from the Liquify RPC named in upstream configuration, checks `thorchain-1`, records its SHA-256, and retains a public header at snapshot height plus one. Peer configuration comes from the pinned upstream state-sync peer. It refuses to prepare the node if the public release differs from the configured version; update the configuration before syncing a later release.

### Existing database across the 3.21 upgrade

An existing 3.20.3 database can continue normal block sync with its preserved
3.20.3 binary until the chain's upgrade halt. The prepared replacement is
`bin/thornode-sim-mainnet-3.21.0`; preserve the old executable as
`bin/thornode-sim-mainnet-3.20.3`. Run `scripts/sync-mainnet-upgrade.py --old-pid PID`
for the dedicated node process. It waits for the node's own `upgrade-info.json`
marker naming 3.21.0 and its boundary, stops only that process, atomically
replaces the generic binary, and restarts the same dedicated home. It preserves
the database and keys and does not restore or reverify a snapshot.

The controller writes `.data/mainnet/upgrade-progress.json`. `ready_for_replay`
requires the 3.21.0 app, completed sync, and a recent block timestamp.
`needs_attention` reports an unexpected node exit instead of skipping a height
or bypassing an upgrade. Logs remain under `.data/mainnet/`.
After an authorized node repair/restart, `--current-pid PID` resumes monitoring
the dedicated 3.21 process without replacing or restarting it again.

The deployed-source profile retains disposable simulation hooks and unchanged
public TSS adapters. Critical native sources, including the queue codec and
upgrade/migration handlers, match the deployed commit. The
[2026-11-03 deployment record](examples/mainnet-deployment-2026-11-03/README.md)
records the exact build, successful native sync beyond the restored snapshot,
and final-artifact checks. Synthetic queue fixtures use declared funding and
FIN opportunities; they are separate from the pending complete-state replay.

The October 19, 2026 snapshot at height `28,305,603` is 32,437,655,579 bytes compressed. Allow space for the archive, temporary ranges and extracted databases. Network transfer can take substantial time.

[Recorded local mainnet evidence](examples/synced-mainnet-2026-10-19/README.md) includes a matching committed application hash, actual FIN bytecode override, deterministic live-queue EndBlock repetitions and a discarded hypothetical sudo. The node was still catching up when those examples were captured.

Once RPC is ready, verify the local committed application hash against the public header for the following block:

```sh
python3 scripts/verify-node.py --output .data/mainnet/verification.json
curl -fsS http://127.0.0.1:26657/status
```

`catching_up: false` means the node has caught up; a successful hash check establishes the checked committed height even while it is catching up. Both commands are read-only. Keep the RPC private: simulation requests deliberately allow selecting local files and injecting arbitrary senders into discarded state.

To stop, interrupt the node process. To choose a different dedicated home, set `node_home` in a separate simulator configuration and pass that configuration to bootstrap and run with `RUJIRA_SIM_CONFIG`. The wrapper accepts additional native start flags. It does not run the upstream `render-config` command, whose paths target `~/.thornode`.

## Query a local WASM file

```sh
scripts/query.sh 'thor1CONTRACT:/absolute/path/contract.wasm' '{"config":{}}'
scripts/query.sh thor1CONTRACT '{"config":{}}' --override 'thor1OTHER:/absolute/path/other.wasm'
scripts/query.sh 'thor1CONTRACT:%2Fabsolute%2Fpath%2Fcontract.wasm' '{"config":{}}' --height 28305603
```

Replace the example addresses with existing contracts. A path is optional and may be URL encoded; it must resolve to an absolute local file. Overrides are selected by contract address, so other instances of the same code ID retain their original code. Multiple overrides work across nested smart queries, execution, native submessages, sudo and replies. Existing storage and contract/code metadata are preserved; replacement code must understand that storage schema. Each request reads and validates every override once, then uses an immutable content checksum even if the file changes during execution. The response includes the selected addresses, paths, checksums and compilation gas.

Overrides only exist in the opt-in `/rujira.sim/v1/query` and `/rujira.sim/v1/endblock` ABCI endpoints. A new isolated VM is created per request; its disk cache is separate from the consensus VM. Original code is copied lazily into that VM. Ordinary queries, transaction execution, code-ID lookup, consensus pinning and stored state use the unchanged upstream path. Endpoints reject requests unless the node starts with `--sim-enable`.

## Replay a real EndBlock scenario

Start from [examples/endblock.json](examples/endblock.json). A useful request has this shape:

```json
{
  "overrides": ["thor1FIN:/absolute/path/rujira_fin.wasm", "thor1PROVIDER:/absolute/path/rujira_thorchain_arb.wasm"],
  "schedules": [{"contract":"thor1FIN", "msg":{"arb":{}}}],
  "after_queries": [{"contract":"thor1PROVIDER", "msg":{"config":{}}}],
  "balances": ["thor1PROVIDER"],
  "gas_limit": 100000000
}
```

```sh
scripts/endblock.sh request.json --height 28305603
scripts/endblock.sh request.json --height 28305603 --repeat 10 > results/repeated.json
```

Create `results/` before redirecting output. `--repeat` prints one JSON object per run and pins all repetitions to the first selected committed snapshot height. Use the same height, block time and WASM checksums when comparing variants.

`wasm_calls` records each real smart query, execution and reply with its JSON payload, nesting depth, inclusive SDK gas and error/panic. Nested costs overlap their parent; do not add a reply to the enclosing execution. The tracer is scoped to the disposable simulation context and preserves original panics for the native scheduler to handle. `native_queries` separately records each actual allowlisted gRPC path, caller, depth, request/response byte counts, SDK gas and error. These costs overlap their enclosing WASM call. The private collector is bounded to 4,096 records; all later queries still execute normally.

For native cost diagnosis, the query endpoint accepts `native_probes` instead of `msg`: an array of `{ "path": "/types.Query/Pool", "data": "BASE64_PROTOBUF" }`, with `contract` naming an existing contract. Up to 64 probes run through the exact production contract query handler and allowlist. Results retain response bytes, errors and total probe gas; unsupported paths remain rejected. This grants no additional native query access. Pure probes can run while WASM execution is halted.

The response contains the before/after native queues, emitted events, requested bank balances and after-queries, per-job scheduler gas and failures, total SDK gas, preparation time and execution time. Scheduled failures that upstream logs and swallows are visible in `scheduled[].error`; bounded native diagnostics are also returned. Compilation/preparation time is reported separately from execution. `preparations`, `preparation_events` and `preparation_gas_used` separately report hypothetical migration and sudo setup. Scheduler gas is added explicitly because each job has its own upstream meter. The native scheduler's per-job ceiling and per-height message limit still apply.

The replay retains the snapshot's real queue. It creates fresh native managers and runs the application module manager's actual EndBlock ordering, including the scheduler, regular queue, advanced queue and later native managers. It never invokes THORChain quote simulation, clears the queue, resets pool depths or sets `CtxSimulationMode`.

Request fields:

- `execution_height`: defaults to committed height plus one. It cannot precede the snapshot height.
- `block_time`: optional RFC3339 time. Otherwise, the scenario assumes six seconds per advanced height.
- `policy_overrides`: optional explicit local governance assumptions. Only `{"mimir":"HaltWasmGlobal","value":0,"reason":"..."}` is supported. A nonempty reason is required; the result records original and selected values. The real policy remains untouched, and every other native gate still applies. Omit this field to preserve actual native halt behavior.
- `uploads`: optional `{ "ref": "fin_candidate", "uploader": "thor1ADMIN", "wasm_path": "/absolute/path/rujira_fin.wasm" }` entries perform actual native code uploads before instantiation and migration. Each reference maps to its genuine stored code ID in `code_refs`; `preparations` records its real checksum and gas. References are distinct from address aliases. Files are read once, and native halt/deployer policy applies.
- `instantiations`: optional local deployments before migrations. Each uses a unique `ref`, real `creator`, `label`, UTF-8 `salt` (1..64 bytes), `msg`, optional `admin`/`funds`, and exactly one existing `code_id` or absolute `wasm_path`. A file uses the actual native WASM manager, including global halt, deployer, checksum and admin policy (`uploader` defaults to creator) and the real `Instantiate2` handler. Native chain policy also applies to migration, sudo and selected pre-EndBlock executions. The result records code/checksum, resulting address and gas. Each path is read once, and all code/accounts/storage are discarded.
- Aliases such as `$arb` refer to an earlier instantiation's `ref`. Use them as contract/sender/balance/transfer addresses or exact JSON string values in later preparation and execution messages. Replies return the resolved `aliases`. Inputs and embedded non-alias bytes remain unchanged.
- `transfers`: optional `{ "from": "thor1...", "to": "$arb", "amount": [{"denom":"rune","amount":"100000000"}] }` funding after instantiation. The real native send handler enforces source balances, coin validity, halt and module restrictions. The simulator cannot mint funding or clear debt. Selected funders and privileged actions are explicit counterfactual assumptions; no signatures or signed-transaction ante are reconstructed.
- `migrations`: optional hypothetical upgrades, run before sudo and executions. Each supplies `contract` and `msg`; `admin` defaults to the actual stored admin, `code_id` defaults to the current stored code ID, and optional `current_code_id` asserts that observed version. The real keeper enforces admin and code permissions; an address override selects candidate migration bytecode. Candidate migration logic still enforces its own debt, pending queue and settlement prerequisites. Use `code_ref` to select an explicit upload reference instead of a numeric `code_id`; specifying both is rejected. Native migration updates the child contract metadata to the actual new code ID/checksum, enabling ordinary on-chain checksum attestation. It preserves contract storage and bank balances according to the candidate migration entry point; FIN uses JSON `null`. No metadata is fabricated. A mere address override deliberately leaves the old metadata unchanged and cannot establish a new-code attestation.
- `sudos`: optional hypothetical governance calls, with `contract` and `msg`, run after migrations. They accept no sender or funds. These deliberately model privileged setup only inside discarded simulation state; they confer no production authority.
- `executions`: optional contract calls before EndBlock with explicit `contract`, `sender`, `msg` and `funds`. These model selected contract executions, without signed transaction decoding, ante validation or mempool ordering. They run at the selected execution height with transaction context.
- `schedules`: optional jobs added through the real scheduler keeper at the execution height. On mainnet 3.21.0 and the development profile, `After=0` is due that same height. Existing jobs are preserved and full slots fail normally. The native scheduler fixes the execution sender; omit `sender` and `funds` here. Historical 3.20.3 requests used a separate `schedule_height`; that field is no longer needed.
- `after_queries` and `balances`: observations of discarded final state.
- `gas_limit`: defaults to 100 million SDK gas, maximum one billion. At most 16 override specs and a 1 MiB request body are accepted.

An overridden arbitrage actor does not acquire a configuration merely by replacing an old swap contract's bytecode. A live migration scenario must provide its actual migration message and satisfy its legacy debt/queue/settlement checks, then optionally unpause it and configure FIN's providers using `sudos`. If those prerequisites fail, the entire scenario fails without retaining any preparations. The tool never injects raw configuration storage or fake loan balances.

The private `/rujira.sim/v1/sequence` endpoint and Go API `SimulateSequenceOnContext` replay 1..100 consecutive EndBlocks in one outer discarded cache. Send `{"steps":[FIRST_REQUEST,NEXT_REQUEST]}` with `python3 scripts/request.py sequence.json --height HEIGHT --sequence`. Every step advances exactly one height and runs the actual native EndBlock, including regular and advanced queues; skipped heights and non-advancing explicit timestamps reject. Real chain writes from each successful step feed the next, and the original parent remains unchanged even if a later step fails. This lets a public FIN Arb transaction prepare the real next-height scheduler group while the intervening native queue executes. It does not reconstruct BeginBlock or future signed transactions.

Genuine code uploads, instantiated address aliases and upload references persist between steps. Up to 16 distinct uploaded checksums carry immutable byte copies into the next isolated VM; actual CodeInfo and contract storage come only from the previous native keeper writes. The consensus VM/cache receives no candidate bytes or pins. Each step retains its own gas, errors, queues and events; compilation/import time is preparation, not native job execution. The synthetic regression migrates and instantiates real code, settles an existing queue in the intervening EndBlock, then executes those stored artifacts in the later VM while asserting every parent KV store remains unchanged.

This is a deterministic EndBlock scenario against a committed snapshot, not a reconstruction of an entire historical block. It does not run BeginBlock, replay signed transactions, predict future mempool entries or reproduce future validator decisions. Results establish what the pinned native handlers do for the supplied state and injected actions. Production execution guarantees need their own state coverage and protocol argument.

For development-profile scenarios, set `RUJIRA_SIM_PROFILE=develop` and point `RUJIRA_SIM_HOME` at an independently prepared development home. Never share a running node's database between profiles. `scripts/import-pinned.sh` can export a separate pristine development baseline for reviewing local fork changes.

## Capture height-pinned native query inputs

`examples/native-28308739/` preserves eight raw protobuf responses at one explicit committed height, decoded queue presence fields and a public following-block header. The 47 queue entries all have native version `1` and a state object. The REST queue formatter intentionally omits those fields; their absence in REST is not evidence of legacy queue entries.

```sh
cd mainnet/thornode
GOTOOLCHAIN=go1.26.9 go run ../../scripts/capture-native-state.go \
  -height 28308739 -out /absolute/new/capture-directory
```

The capture rejects mismatched response heights and records checksums and provenance. These public inputs support coverage analysis; a collection of query responses is not a full application snapshot for EndBlock replay.
