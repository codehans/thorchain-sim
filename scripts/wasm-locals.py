#!/usr/bin/env python3
"""Report declared WASM locals; native VM validation remains authoritative."""
import argparse
import hashlib
import json
from pathlib import Path


def unsigned(data, offset):
    value = 0
    for shift in range(0, 70, 7):
        if offset >= len(data):
            raise ValueError("truncated unsigned LEB128")
        byte = data[offset]
        offset += 1
        value |= (byte & 127) << shift
        if byte < 128:
            return value, offset
    raise ValueError("oversized unsigned LEB128")


def inspect(path):
    data = path.read_bytes()
    if data[:8] != b'\0asm\x01\0\0\0':
        raise ValueError(f"{path}: expected WASM version 1")
    offset, counts = 8, []
    while offset < len(data):
        section = data[offset]
        size, start = unsigned(data, offset + 1)
        end = start + size
        if end > len(data):
            raise ValueError("truncated WASM section")
        if section == 10:
            functions, cursor = unsigned(data, start)
            for _ in range(functions):
                body_size, body_start = unsigned(data, cursor)
                body_end = body_start + body_size
                if body_end > end:
                    raise ValueError("truncated function body")
                groups, cursor = unsigned(data, body_start)
                total = 0
                for _ in range(groups):
                    count, cursor = unsigned(data, cursor)
                    total += count
                    if cursor >= body_end:
                        raise ValueError("truncated local declaration")
                    # Candidate Rust contracts use the one-byte numeric value
                    # types supported by these pinned CosmWasm VMs.
                    if data[cursor] not in (0x7f, 0x7e, 0x7d, 0x7c, 0x7b, 0x70, 0x6f):
                        raise ValueError("unsupported typed local declaration")
                    cursor += 1
                counts.append(total)
                cursor = body_end
            if cursor != end:
                raise ValueError("unexpected code section suffix")
        offset = end
    if not counts:
        raise ValueError("no function bodies")
    return {"path": str(path), "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data), "defined_functions": len(counts),
            "total_declared_locals": sum(counts),
            "max_declared_locals_per_function": max(counts),
            "development_local_limits_pass": sum(counts) <= 10000 and max(counts) <= 100}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wasm", nargs="+", type=Path)
    parser.add_argument("--check-development", action="store_true")
    args = parser.parse_args()
    results = [inspect(path) for path in args.wasm]
    print(json.dumps(results, indent=2))
    if args.check_development and any(not row['development_local_limits_pass'] for row in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
