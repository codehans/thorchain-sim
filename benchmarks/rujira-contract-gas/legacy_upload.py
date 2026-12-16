"""Allow exact historical Wasm to be freshly uploaded in an optional test binary.

This changes only static upload validation in a composed, disposable THORNode
checkout. The original source and both Wasm binaries remain untouched.
"""

import hashlib
import os
from pathlib import Path


def prepare(node: Path, stage: Path):
    setting = os.environ.get("RUJ_PERF_LEGACY_LOCALS")
    if setting is None:
        return {}, {"legacy_upload_locals": 100}
    if setting != "1":
        raise ValueError("RUJ_PERF_LEGACY_LOCALS must be 1 when set")
    if not os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT"):
        raise ValueError("legacy upload allowance requires a disposable configured checkout")

    source = node / "app/app.go"
    original = source.read_text(encoding="utf-8")
    keeper = "\tapp.WasmKeeper = wasmkeeper.NewKeeper("
    config = "\t\twasmtypes.VMConfig{},"
    if original.count(keeper) != 1 or original.count(config) != 1:
        raise ValueError("THORNode Wasm keeper initialization changed")
    if original.index(config) < original.index(keeper):
        raise ValueError("VM config is not in the Wasm keeper initialization")

    patched = original.replace(
        keeper,
        "\tperfVMConfig := wasmtypes.VMConfig{}\n"
        "\tperfLocals := uint32(200)\n"
        "\tperfVMConfig.WasmLimits.MaxFunctionLocals = &perfLocals\n"
        + keeper,
        1,
    ).replace(config, "\t\tperfVMConfig,", 1)
    staged = stage / "rujira_perf_legacy_app.go"
    staged.write_text(patched, encoding="utf-8", newline="\n")
    digest = lambda data: hashlib.sha256(data).hexdigest()
    return {str(source): str(staged)}, {
        "legacy_upload_locals": 200,
        "legacy_app_original_sha256": digest(source.read_bytes()),
        "legacy_app_effective_sha256": digest(staged.read_bytes()),
    }
