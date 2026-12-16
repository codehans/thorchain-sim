#!/usr/bin/env python3
"""Measure a pinned FIN and Arb pair twice per build in the local mainnet simulator."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SUITE = HERE / "arb_gas_test.go"
CASES = {
    "flat": 1, "small": 1, "reverse": 1, "ladder": 1,
    "queue-1": 1, "queue-9": 1, "queue-49": 1, "unfunded": 1,
    "shared": 2, "independent": 2, "busy": 2,
    "batch-5": 5, "batch-10": 10, "batch-20": 20,
}
GAS_FIELDS = {"control_gas", "total_gas", "native_gas", "scheduled_gas", "jobs"}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def output(*args, cwd=ROOT, stdin=None):
    return subprocess.check_output(args, cwd=cwd, text=True, input=stdin).strip()


def save(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def run_metadata(node, upstream, flags, version, artifacts, fixture, runner, **extra):
    """Record the pins shared by every configured contract gas comparison."""
    metadata = {
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "artifacts": artifacts, "repetitions": 2,
        "simulator": output("git", "rev-parse", "HEAD"),
        "node_commit": upstream["thornode"]["commit"], "node_version": version,
        "wasmd": upstream["wasmd"]["version"], "wasmvm": upstream["runtime"]["wasmvm"],
        "go": output("go", "version", cwd=node), "ldflags": flags,
        "fixture_sha256": sha(fixture), "runner_sha256": sha(runner),
    }
    context_path = os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT")
    if context_path:
        metadata["configured_profile"] = {
            key: value for key, value in json.loads(Path(context_path).read_text()).items()
            if key != "node"
        }
    metadata.update(extra)
    return metadata


def compile_fixture(node, stage, flags, name, replacements):
    """Compile an optional Go fixture into a disposable simulator test binary."""
    overlay = stage / "overlay.json"
    save(overlay, {"Replace": replacements})
    binary = stage / name
    subprocess.run(["go", "test", "-mod=readonly", "-tags", "mainnet", "-c",
                    "-vet=off", "-ldflags", "-s -w " + flags,
                    "-overlay", str(overlay), "-o", str(binary), "./app"], cwd=node, check=True)
    return binary


def parse(log):
    """Reject truncated logs, missing jobs and unexpected work, even after a zero exit."""
    rows = [json.loads(line.split("ARB_GAS ", 1)[1])
            for line in log.splitlines() if "ARB_GAS " in line]
    expected = [(case, i // 2 + 1, min(2, n - i))
                for case, n in CASES.items() for i in range(0, n, 2)]
    if [(r["case"], r["step"], r["markets"]) for r in rows] != expected:
        raise ValueError("unexpected, incomplete or duplicated Arb workload")
    for row in rows:
        case, count = row["case"], row["markets"]
        jobs = row["jobs"]
        if (len(jobs) != 5 * count or min(jobs) <= 0 or max(jobs) > row["job_limit"]
                or sum(jobs) != row["scheduled_gas"]
                or row["total_gas"] != row["native_gas"] + row["scheduled_gas"]
                or not 0 < row["control_gas"] < row["total_gas"]):
            raise ValueError(f"{case}: inconsistent gas measurements")
        fills = {"flat": 0, "unfunded": 0, "shared": 1}.get(case, count)
        queued = {"queue-1": 1, "queue-9": 9, "queue-49": 49, "busy": 48}.get(case, 0)
        delta = int(row["arb_delta"])
        if (row["queue_before"] != queued or row["queue_after"] != 0
                or (queued and not row["trader"].endswith("btc-btc"))
                or len(row["lots"]) != fills or len(row["market_balances"]) != count
                or row["delta_denom"] != ("btc-btc" if case == "reverse" else "rune")
                or (delta <= 0 if fills else delta != 0)):
            raise ValueError(f"{case}: unexpected settlement")
    return rows


def summary(rows):
    return {
        "total": sum(r["total_gas"] for r in rows),
        "incremental": sum(r["total_gas"] - r["control_gas"] for r in rows),
        "scheduled": sum(r["scheduled_gas"] for r in rows),
        "peak_block": max(r["total_gas"] for r in rows),
        "peak_job": max(max(r["jobs"]) for r in rows),
        "peak_fraction": max(max(r["jobs"]) / r["job_limit"] for r in rows),
    }


def compare(before, after):
    """Keep resource usage independent from amounts, fills and settlement."""
    report = {}
    for case in CASES:
        left, right = ([r for r in run if r["case"] == case] for run in (before, after))
        if len(left) != len(right) or not left:
            raise ValueError(f"{case}: unmatched workload")
        changed = sorted({key for a, b in zip(left, right) for key in (a.keys() | b.keys()) - GAS_FIELDS
                          if a.get(key) != b.get(key)})
        if any(a["control_gas"] != b["control_gas"] for a, b in zip(left, right)):
            changed.append("control_gas")
        base, candidate = summary(left), summary(right)
        pct = {k: round(100 * (candidate[k] / base[k] - 1), 2) for k in base}
        report[case] = {"baseline": base, "candidate": candidate,
                        "change_pct": pct, "changed_fields": changed}
    return report


def render(report, version, diagnostic):
    title = ("Diagnostic only" if diagnostic else "Local comparison") + " on THORNode " + version
    lines = ["# " + title, "", "Synthetic FIN + THORChain Arb. Gas in SDK units. "
             "Totals cover every block of each case. Peak job is the largest individual scheduled job.",
             "", "| Case | Baseline total | Candidate total | Change | Baseline peak job | "
             "Candidate peak job | Job limit used | Changed outcomes or control |",
             "|---|---:|---:|---:|---:|---:|---:|---|"]
    for case, diff in report.items():
        a, b = diff["baseline"], diff["candidate"]
        change = diff["change_pct"]["total"]
        changed = ", ".join(diff["changed_fields"]) or "None"
        lines.append(f"| {case} | {a['total']:,} | {b['total']:,} | {change:+.2f}% | "
                     f"{a['peak_job']:,} | {b['peak_job']:,} | {b['peak_fraction']:.1%} | {changed} |")
    return "\n".join(lines) + "\n"


def artifacts(manifest, dest, contracts=("fin", "arb")):
    """Stage only local copies, then measure exactly the hashed bytes."""
    inputs = json.loads(manifest.read_text())
    paths = {}
    for build in ("baseline", "candidate"):
        entry = inputs[build]
        if not entry["source"].strip():
            raise ValueError(f"{build}: missing revision or code IDs")
        paths[build] = {}
        for contract in contracts:
            info = entry[contract]
            path = manifest.parent / info["path"]
            staged = dest / f"{build}-{contract}.wasm"
            staged.write_bytes(path.read_bytes())
            if sha(staged) != info["sha256"]:
                raise ValueError(f"{build} {contract}: Wasm SHA-256 mismatch")
            paths[build][contract] = str(staged)
            del info["path"]
    return inputs, paths


def verify_profile(version):
    context_path = os.environ.get("RUJIRA_SIM_COMPOSED_CONTEXT")
    if context_path:
        context = json.loads(Path(context_path).read_text())
        if version != context["version"]:
            raise SystemExit(f"Requested THORNode {version}, simulator pins {context['version']}. No run started.")
        node = Path(context["node"]).resolve()
        if (not (node / "app").is_dir() or
                output("git", "rev-parse", "HEAD", cwd=node) != context["source_commit"]):
            raise SystemExit("Composed THORNode source differs from the configured build")
        upstream = {
            "thornode": {"commit": context["source_commit"], "hooks_commit": context["hooks_commit"]},
            "wasmd": {"version": context["wasmd_version"]},
            "runtime": {"wasmvm": output("go", "list", "-m", "-f", "{{.Version}}",
                                          "github.com/CosmWasm/wasmvm/v2", cwd=node)},
        }
        return node, upstream, context["ldflags"]
    upstream = json.loads((ROOT / "mainnet/UPSTREAM.json").read_text())
    pin = upstream["thornode"]
    if version != pin["release"]:
        raise SystemExit(f"Requested THORNode {version}, simulator pins {pin['release']}. No run started.")
    subprocess.run(["python3", "scripts/prepare-thornode.py", "--profile", "mainnet", "--check"],
                   cwd=ROOT, check=True)
    node = (ROOT / "mainnet/thornode").resolve()
    if (version != (node / "version").read_text().strip()
            or output("git", "rev-parse", "HEAD", cwd=node) != pin["commit"]):
        raise SystemExit("THORNode checkout differs from mainnet/UPSTREAM.json")
    if output("git", "status", "--porcelain", "--", "mainnet/wasmd", "mainnet/UPSTREAM.json",
              "THORNODE_SOURCE.json", "Makefile", "scripts/prepare-thornode.py"):
        raise SystemExit("Use the pinned simulator build files and wasmd tree")
    flags = output("make", "-s", "--no-print-directory", "-f", "Makefile", "-f", "-", "arb-flags",
                   stdin="arb-flags:\n\t@echo '$(MAINNET_LDFLAGS)'\n")
    if not any(x.endswith(f"/constants.Version={version}") for x in flags.split()):
        raise SystemExit("Mainnet linker flags do not set the requested version")
    return node, upstream, flags


def measure(binary, node, inputs, out):
    env = dict(os.environ, RUJIRA_FIN_WASM=inputs["fin"], RUJIRA_ARB_WASM=inputs["arb"])
    env.pop("RUJ_PERF_LEGACY_LOCALS", None)
    out.mkdir()
    reference = None
    for attempt in (1, 2):
        log = out / f"run-{attempt}.log"
        with log.open("w") as stream:
            result = subprocess.run([str(binary), "-test.v", "-test.run=^TestRujiraArbGas$"],
                                    cwd=node / "app", env=env, stdout=stream, stderr=subprocess.STDOUT)
        if result.returncode:
            raise SystemExit(f"{out.name} run {attempt} failed. See {log}")
        rows = parse(log.read_text())
        if reference is not None and reference != rows:
            raise SystemExit(f"{out.name} gas or outcomes changed between repetitions. See {out}")
        reference = rows
    save(out / "results.json", reference)
    print(f"{out.name}: {len(CASES)} cases matched twice.", flush=True)
    return reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="exact THORNode release required for this run")
    parser.add_argument("--diagnostic", action="store_true", help="explicitly label a rehearsal")
    parser.add_argument("manifest", type=Path, help="local JSON file with artifacts and expected SHA-256")
    parser.add_argument("out", type=Path, help="new output directory")
    args = parser.parse_args()
    node, upstream, flags = verify_profile(args.version)
    out = args.out.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        manifest, inputs = artifacts(args.manifest.resolve(), stage)
        metadata = run_metadata(node, upstream, flags, args.version, manifest,
                                SUITE, Path(__file__), diagnostic=args.diagnostic)
        out.mkdir(parents=True, exist_ok=False)
        save(out / "metadata.json", metadata)
        # One binary, one native profile and the same Go overlay for both builds.
        binary = compile_fixture(node, stage, flags, "arb.test",
                                 {str(node / "app/rujira_arb_gas_test.go"): str(SUITE)})
        baseline = measure(binary, node, inputs["baseline"], out / "baseline")
        candidate = measure(binary, node, inputs["candidate"], out / "candidate")
    report = compare(baseline, candidate)
    save(out / "comparison.json", report)
    details = (f"\nMeasured {metadata['started_utc'][:10]} UTC. "
               f"Baseline {manifest['baseline']['source']}. Candidate {manifest['candidate']['source']}.\n")
    (out / "comparison.md").write_text(render(report, args.version, args.diagnostic) + details)
    print(f"Results in {out}")
    if any(row["changed_fields"] for row in report.values()):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
