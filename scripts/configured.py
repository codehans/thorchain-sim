#!/usr/bin/env python3
"""Build and run a disposable THORNode simulator from private, configured refs.

The hook patch is calculated inside the authenticated private checkout. This
public tool never contains or downloads a copy of private THORNode source for
someone who lacks access to that repository.
"""

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "SIM_CONFIG.json"
COMMIT = re.compile(r"[0-9a-f]{40}\Z")


def command(*argv, cwd=None, env=None, capture=False, input=None):
    completed = subprocess.run(
        argv, cwd=cwd, env=env, input=input, check=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    return completed.stdout if capture else None


def git(*argv, cwd=None):
    return command("git", *argv, cwd=cwd, capture=True).decode().strip()


def inside_root(path):
    resolved = (ROOT / path).resolve()
    if not resolved.is_relative_to(ROOT):
        raise ValueError(f"configured path escapes the sim workspace: {path}")
    return resolved


def read_config(path):
    config = json.loads(path.read_text())
    required = {"repository", "ref", "version", "hooks_base", "hooks_ref", "wasmd_version",
                "wasmd_hooks_base", "wasmd_hooks",
                "build_tags", "binary", "node_home", "cache_dir", "rpc_listen", "run_args"}
    missing = required - config.keys()
    if missing:
        raise ValueError(f"missing configuration: {', '.join(sorted(missing))}")
    if config["repository"] != "git@gitlab.com:thorchain/thornode-private.git":
        raise ValueError("the configured repository must be the access-controlled THORNode remote")
    if not COMMIT.fullmatch(config["hooks_base"]):
        raise ValueError("hooks_base must be a full private commit ID")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-.][A-Za-z0-9.]+)?", config["version"]):
        raise ValueError("version must be an explicit THORNode release version")
    for key in ("wasmd_hooks", "binary", "node_home", "cache_dir"):
        inside_root(config[key])
    for key in ("wasmd_version", "wasmd_hooks_base"):
        if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", config[key]):
            raise ValueError(f"{key} must be an explicit public wasmd release")
    if config.get("native_library"):
        if Path(config["native_library"]).is_absolute() or ".." in Path(config["native_library"]).parts:
            raise ValueError("native_library must stay inside the selected THORNode checkout")
    if not isinstance(config["build_tags"], list) or not all(re.fullmatch(r"[A-Za-z0-9_]+", x) for x in config["build_tags"]):
        raise ValueError("build_tags must be a list of Go build tags")
    if not isinstance(config["run_args"], list) or not all(isinstance(x, str) for x in config["run_args"]):
        raise ValueError("run_args must be a list of arguments")
    if config.get("native_build") and (
        not isinstance(config["native_build"], list)
        or not all(isinstance(x, str) and x for x in config["native_build"])
    ):
        raise ValueError("native_build must be an argument list")
    if config.get("rust_toolchain") and not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", config["rust_toolchain"]):
        raise ValueError("rust_toolchain must be a pinned installed Rust release")
    return config


def authorized_source(source, repository):
    if source == repository:
        return source
    checkout = Path(source).expanduser().resolve()
    if not (checkout / ".git").exists():
        raise ValueError("source must be the private remote or an authenticated local clone")
    if git("remote", "get-url", "origin", cwd=checkout) not in (
        repository, "https://gitlab.com/thorchain/thornode-private.git",
        "https://gitlab.com/thorchain/thornode-private",
    ):
        raise ValueError("local source must have thornode-private as its origin")
    return str(checkout)


def resolve_ref(source, ref):
    if ref.startswith("origin/"):
        return git("rev-parse", ref + "^{commit}", cwd=source)
    for candidate in ("refs/tags/" + ref, "refs/remotes/origin/" + ref, ref):
        try:
            return git("rev-parse", candidate + "^{commit}", cwd=source)
        except subprocess.CalledProcessError:
            pass
    raise ValueError(f"private ref not found: {ref}")


def manifest_for(config, source_commit, hook_commit):
    return {"ref": config["ref"], "version": config["version"],
            "source_commit": source_commit, "hooks_base": config["hooks_base"],
            "hooks_ref": config["hooks_ref"], "hooks_commit": hook_commit,
            "build_tags": config["build_tags"],
            "rust_toolchain": config.get("rust_toolchain"),
            "wasmd_version": config["wasmd_version"],
            "wasmd_hooks_base": config["wasmd_hooks_base"],
            "wasmd_hooks": config["wasmd_hooks"],
            "harness_sha256": harness_digest()}


def harness_digest():
    digest = hashlib.sha256()
    for path in sorted((ROOT / "harness").glob("*.go")) + [ROOT / "harness/go.mod"]:
        if path.name.endswith("_test.go"):
            continue
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def binary_manifest_path(config):
    return inside_root(config["binary"] + ".json")


def module_source(version):
    cache = Path(go_modcache())
    archive = cache / "cache/download/github.com/!cosm!wasm/wasmd/@v" / (version + ".ziphash")
    extracted = cache / "github.com/!cosm!wasm" / ("wasmd@" + version)
    if archive.is_file() and extracted.is_dir() and (extracted / "go.mod").is_file():
        return extracted
    result = subprocess.run(
        ["go", "mod", "download", "-json", "github.com/CosmWasm/wasmd@" + version],
        capture_output=True, text=True, check=False,
    )
    metadata = json.loads(result.stdout or "{}")
    if result.returncode == 0 and metadata.get("Dir"):
        return Path(metadata["Dir"])
    # Go's extracted, checksum-verified module can be present even when an
    # offline host cannot re-fetch its .mod metadata from the proxy.
    raise ValueError(f"cannot load verified public wasmd {version}: {metadata.get('Error', result.stderr.strip())}")


def go_modcache():
    return command("go", "env", "GOMODCACHE", capture=True).decode().strip()


def prepare_wasmd(config, destination):
    """Apply only our wasm keeper hooks to the selected, verified public release."""
    base = module_source(config["wasmd_hooks_base"])
    target = module_source(config["wasmd_version"])
    hooks = inside_root(config["wasmd_hooks"])
    if not (hooks / "go.mod").is_file():
        raise ValueError("configured public wasmd hook source is missing")
    shutil.copytree(target, destination)
    for directory in (destination, *(p for p in destination.rglob("*") if p.is_dir())):
        directory.chmod(directory.stat().st_mode | 0o700)
    changed = 0
    for local_file in hooks.rglob("*"):
        if not local_file.is_file():
            continue
        relative = local_file.relative_to(hooks)
        original = base / relative
        if original.is_file() and local_file.read_bytes() == original.read_bytes():
            continue
        upstream = target / relative
        if upstream.is_file() and original.is_file() and upstream.read_bytes() != original.read_bytes():
            raise ValueError(f"wasmd {config['wasmd_version']} changed a hook site: {relative}")
        if upstream.is_file() and not original.is_file():
            raise ValueError(f"wasmd {config['wasmd_version']} now owns hook path: {relative}")
        output = destination / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists():
            output.unlink()
        shutil.copy2(local_file, output)
        changed += 1
    if not changed:
        raise ValueError("wasmd hook source has no changes from its declared base")


def native_cache_path(checkout):
    source = checkout / "chain/zec"
    if not source.is_dir():
        raise ValueError("configured native library has no matching chain/zec source")
    digest = hashlib.sha256()
    for folder, directories, files in os.walk(source):
        directories[:] = sorted(x for x in directories if x not in ("target", "go", ".git"))
        for name in sorted(files):
            path = Path(folder) / name
            digest.update(str(path.relative_to(source)).encode())
            digest.update(path.read_bytes())
    digest.update(platform.system().encode())
    digest.update(platform.machine().encode())
    return inside_root(".data/configured/native-cache") / (digest.hexdigest() + ".a")


def run_post_build(argv, checkout, config, target, hook_commit, ldflags, env, stage):
    """Run local tooling while the composed private source still exists."""
    context = {
        "node": str(checkout), "version": config["version"],
        "source_commit": target, "hooks_commit": hook_commit,
        "wasmd_version": config["wasmd_version"],
        "build_tags": config["build_tags"], "ldflags": ldflags,
    }
    path = stage / "composed-context.json"
    path.write_text(json.dumps(context, indent=2) + "\n")
    command(*argv, cwd=ROOT,
            env=dict(env, RUJIRA_SIM_COMPOSED_CONTEXT=str(path)))


def build(config, source_argument, test=False, post_build=None):
    source = authorized_source(source_argument, config["repository"])
    work_parent = inside_root(".data/configured/work")
    work_parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="thornode-", dir=work_parent))
    checkout = stage / "thornode"
    try:
        command("git", "clone", "--quiet", "--no-checkout", source, str(checkout))
        target = resolve_ref(checkout, config["ref"])
        hook_commit = resolve_ref(checkout, config["hooks_ref"])
        command("git", "-C", str(checkout), "checkout", "--quiet", "--detach", target)
        # Refresh stat data before applying the shim on mounted filesystems.
        command("git", "-C", str(checkout), "update-index", "--refresh")
        patch = command("git", "diff", "--binary", config["hooks_base"], hook_commit,
                        cwd=checkout, capture=True)
        command("git", "merge-base", "--is-ancestor", config["hooks_base"], hook_commit, cwd=checkout)
        if not patch:
            raise ValueError("selected private hook ref contains no simulator patch")
        try:
            command("git", "apply", "--3way", "--whitespace=nowarn", "-",
                    cwd=checkout, input=patch, capture=True)
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or b"").decode(errors="replace").strip()
            raise ValueError("simulator shim does not apply to this THORNode ref; "
                             f"select a compatible private hook ref: {detail}") from exc
        prepare_wasmd(config, stage / "wasmd")
        # A copy also works on mounted drives that do not support symlinks.
        shutil.copytree(ROOT / "harness", stage / "harness")
        command("go", "mod", "edit",
                "-require=github.com/codehans/thorchain-sim/harness@v0.0.0",
                "-replace=github.com/codehans/thorchain-sim/harness=../harness",
                cwd=checkout)
        library = config.get("native_library")
        env = os.environ.copy()
        env.setdefault("GOCACHE", str(inside_root(".data/go-build-cache")))
        if library:
            lib_path = checkout / library
            if not lib_path.is_file():
                cached = native_cache_path(checkout)
                lib_path.parent.mkdir(parents=True, exist_ok=True)
                if cached.is_file():
                    shutil.copy2(cached, lib_path)
                else:
                    if not config.get("native_build"):
                        raise ValueError(f"native library missing in private checkout: {library}")
                    native_env = env.copy()
                    native_env.setdefault("ZEC_SKIP_BINDGEN", "1")
                    if config.get("rust_toolchain"):
                        cargo = command("rustup", "which", "cargo", "--toolchain",
                                        config["rust_toolchain"], capture=True).decode().strip()
                        native_env["PATH"] = str(Path(cargo).parent) + os.pathsep + native_env.get("PATH", "")
                    try:
                        if (native_env.get("CARGO_TARGET_DIR")
                                and config["native_build"] == ["make", "zec-lib"]):
                            # THORNode's ZEC build script assumes Cargo's default
                            # target directory. Keep the Cargo cache on the selected
                            # drive, then place the library where the Go build needs it.
                            native_env["RUSTFLAGS"] = "-C prefer-dynamic=no"
                            command("cargo", "build", "--release", "--no-default-features",
                                    "--features", "uniffi", cwd=checkout / "chain/zec",
                                    env=native_env, capture=True)
                            target_lib = Path(native_env["CARGO_TARGET_DIR"]).resolve() / "release/libzec.a"
                            if not target_lib.is_file():
                                raise ValueError(f"native library missing after Cargo build: {target_lib}")
                            shutil.copy2(target_lib, lib_path)
                        else:
                            command(*config["native_build"], cwd=checkout, env=native_env, capture=True)
                    except subprocess.CalledProcessError as exc:
                        detail = (exc.stderr or b"").decode(errors="replace").strip()
                        raise ValueError(f"native library build failed: {detail}") from exc
                    if lib_path.is_file():
                        cached.parent.mkdir(parents=True, exist_ok=True)
                        tmp = cached.with_name(cached.name + ".new")
                        shutil.copy2(lib_path, tmp)
                        os.replace(tmp, cached)
            if not lib_path.is_file():
                raise ValueError(f"native build did not produce {library}")
            if platform.system() == "Darwin":
                env["CGO_LDFLAGS"] = f"-Wl,-no_warn_duplicate_libraries -Wl,-w {lib_path}"
            else:
                env["CGO_LDFLAGS"] = f"-static-libgcc -static-libstdc++ -Wl,--allow-multiple-definition {lib_path} -lm -ldl -lpthread"
        ldflags = " ".join(
            f"-X {name}={value}" for name, value in (
                ("gitlab.com/thorchain/thornode/v3/constants.Version", config["version"]),
                ("gitlab.com/thorchain/thornode/v3/constants.GitCommit", target),
                ("github.com/cosmos/cosmos-sdk/version.Name", "RujiraSim"),
                ("github.com/cosmos/cosmos-sdk/version.AppName", "thornode-sim"),
                ("github.com/cosmos/cosmos-sdk/version.Version", config["version"]),
                ("github.com/cosmos/cosmos-sdk/version.Commit", target),
            )
        )
        if test:
            command("go", "test", "-tags", ",".join(config["build_tags"]),
                    "-ldflags", ldflags, "./app", "./cmd/thornode",
                    "github.com/CosmWasm/wasmd/x/wasm/keeper",
                    "-run", "^TestSimulation", "-count=1", cwd=checkout, env=env)
        output = inside_root(config["binary"])
        output.parent.mkdir(parents=True, exist_ok=True)
        candidate = output.with_name(output.name + ".new")
        command("go", "build", "-tags", ",".join(config["build_tags"]), "-trimpath",
                "-ldflags", ldflags, "-o", str(candidate), "./cmd/thornode", cwd=checkout, env=env)
        os.replace(candidate, output)
        manifest = binary_manifest_path(config)
        tmp = manifest.with_name(manifest.name + ".new")
        tmp.write_text(json.dumps(manifest_for(config, target, hook_commit), indent=2) + "\n")
        os.replace(tmp, manifest)
        print(f"built {config['version']} from private ref {target[:12]} with shim {hook_commit[:12]}")
        if post_build:
            run_post_build(post_build, checkout, config, target, hook_commit, ldflags, env, stage)
    finally:
        shutil.rmtree(stage)


def run(config, arguments):
    binary = inside_root(config["binary"])
    if not binary.is_file():
        raise ValueError("configured simulator binary is missing; build it first")
    manifest = json.loads(binary_manifest_path(config).read_text())
    for key in ("ref", "version", "hooks_base", "hooks_ref", "build_tags",
                "wasmd_version", "wasmd_hooks_base", "wasmd_hooks", "rust_toolchain"):
        if manifest.get(key) != config.get(key):
            raise ValueError(f"binary was built with a different {key}; rebuild before running")
    if manifest.get("harness_sha256") != harness_digest():
        raise ValueError("the version-neutral harness changed; rebuild before running")
    home = inside_root(config["node_home"])
    if not (home / "config/genesis.json").is_file():
        raise ValueError("configured node home has no genesis; restore a trusted snapshot first")
    cache = inside_root(config["cache_dir"])
    cache.mkdir(parents=True, exist_ok=True)
    os.execv(binary, [str(binary), "start", "--home", str(home), "--sim-enable",
                     "--sim-cache-dir", str(cache), "--rpc.laddr", config["rpc_listen"],
                     *config["run_args"], *arguments])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path(os.environ.get("RUJIRA_SIM_CONFIG", DEFAULT_CONFIG)))
    sub = parser.add_subparsers(dest="action", required=True)
    build_parser = sub.add_parser("build", help="build from the configured private source and shim refs")
    build_parser.add_argument("--source", default=os.environ.get("THORNODE_PRIVATE_SOURCE"))
    build_parser.add_argument("--test", action="store_true", help="run simulator integration tests on the composed source")
    build_parser.add_argument("--post-build", nargs=argparse.REMAINDER,
                              help="run a local command against the composed source before cleanup")
    run_parser = sub.add_parser("run", help="run the binary matching this configuration")
    run_parser.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    config = read_config(args.config)
    if args.action == "build":
        build(config, args.source or config["repository"], test=args.test,
              post_build=args.post_build)
    else:
        run(config, args.args[1:] if args.args[:1] == ["--"] else args.args)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError, OSError) as exc:
        print(f"configured simulator failed: {exc}", file=sys.stderr)
        sys.exit(1)
