#!/usr/bin/env python3
"""Compare optional Rujira benchmark gas and post-execution outcomes."""

import argparse
import json
import re
from pathlib import Path


def read_metadata(directory: Path) -> dict[str, str]:
    result = {}
    for line in (directory / "metadata.txt").read_text().splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            result[key] = value
    return result


def collect(directory: Path, suite: str) -> dict[str, dict]:
    logs = [directory / "all.log"] if suite in ("ghost", "brune") else sorted(directory.glob("*.log"))
    if not logs or any(not log.is_file() for log in logs):
        raise ValueError(f"missing {suite} test logs in {directory}")
    rows = {}
    for log in logs:
        for line in log.read_text().splitlines():
            if suite == "ghost":
                match = re.search(r"GHOST_GAS case=([^ ]+) .*?(?:total_gas|gas)=(\d+)", line)
                if match:
                    rows.setdefault(match[1], {})["gas"] = int(match[2])
                match = re.search(r"GHOST_OUTCOME case=([^ ]+) json=(\{.*\})", line)
                if match:
                    rows.setdefault(match[1], {})["outcome"] = json.loads(match[2])
            elif suite == "brune":
                match = re.search(r"BRUNE_GAS case=([^ ]+) .*?gas=(\d+)", line)
                if match:
                    rows.setdefault(match[1], {})["gas"] = int(match[2])
                match = re.search(r"BRUNE_OUTCOME case=([^ ]+) json=(\{.*\})", line)
                if match:
                    rows.setdefault(match[1], {})["outcome"] = json.loads(match[2])
            else:
                name = log.stem
                for marker, gas_field, key in (
                    ("MIXED_FIN direction=", "gas", name),
                    ("MIXED_SWAP queue_entries=", "lifecycle_gas", name + "/lifecycle"),
                ):
                    if marker in line:
                        match = re.search(rf"\b{gas_field}=(\d+)", line)
                        if match:
                            rows.setdefault(key, {})["gas"] = int(match[1])
                for marker, key in (
                    ("MIXED_FIN_OUTCOME json=", name),
                    ("MIXED_SWAP_OUTCOME json=", name + "/lifecycle"),
                ):
                    if marker in line:
                        rows.setdefault(key, {})["outcome"] = json.loads(line.split(marker, 1)[1])
    if not rows:
        raise ValueError(f"no benchmark rows in {directory}")
    return rows


def differing_paths(before, after, prefix="") -> list[str]:
    if isinstance(before, dict) and isinstance(after, dict):
        paths = []
        missing = object()
        for key in sorted(before.keys() | after.keys()):
            path = f"{prefix}.{key}" if prefix else key
            paths.extend(differing_paths(before.get(key, missing), after.get(key, missing), path))
        return paths
    if before != after:
        return [prefix]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("fin", "ghost", "brune"))
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    args = parser.parse_args()
    before_meta, after_meta = read_metadata(args.before), read_metadata(args.after)
    for key in ("simulator_commit", "go_version", "legacy_locals"):
        if before_meta.get(key) != after_meta.get(key):
            print(f"WARNING: {key} differs: {before_meta.get(key)} vs {after_meta.get(key)}")
    before_rows, after_rows = collect(args.before, args.suite), collect(args.after, args.suite)
    print("| Case | Before gas | After gas | Change | Outcome |")
    print("| --- | ---: | ---: | ---: | --- |")
    changed = False
    for name in sorted(before_rows.keys() | after_rows.keys()):
        old, new = before_rows.get(name, {}), after_rows.get(name, {})
        old_gas, new_gas = old.get("gas"), new.get("gas")
        delta = f"{(new_gas / old_gas - 1) * 100:+.1f}%" if old_gas and new_gas is not None else "—"
        if not old or not new:
            verdict = "unmatched case"
        elif old_gas is None or new_gas is None:
            verdict = "missing gas"
            changed = True
        elif "outcome" not in old or "outcome" not in new:
            verdict = "missing outcome"
            changed = True
        else:
            paths = differing_paths(old["outcome"], new["outcome"])
            verdict = "same" if not paths else "REVIEW: " + ", ".join(paths[:8]) + ("…" if len(paths) > 8 else "")
            changed |= bool(paths)
        print(f"| {name} | {old_gas if old_gas is not None else '—'} | {new_gas if new_gas is not None else '—'} | {delta} | {verdict} |")
    return 2 if changed else 0


if __name__ == "__main__":
    raise SystemExit(main())
