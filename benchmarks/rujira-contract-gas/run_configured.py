#!/usr/bin/env python3
"""Run selected Rujira gas comparisons in one composed THORNode checkout."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arb-manifest", type=Path, required=True)
    parser.add_argument("--swap-manifest", type=Path, required=True)
    parser.add_argument("--fin", action="store_true",
                        help="also measure FIN scaling with the FIN and Swap in --swap-manifest")
    parser.add_argument("--fin-operations", action="store_true",
                        help="also measure FIN order and range operations with --swap-manifest")
    parser.add_argument("--fin-sustained", action="store_true",
                        help="also measure a continuing 12-block FIN market with --swap-manifest")
    parser.add_argument("--brune-manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    context = json.loads(Path(os.environ["RUJIRA_SIM_COMPOSED_CONTEXT"]).read_text())
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    review = False
    suites = [("arb", args.arb_manifest, "arb", []), ("swap", args.swap_manifest, "swap", [])]
    if args.fin:
        suites.append(("fin", args.swap_manifest, "fin", []))
    if args.fin_operations:
        suites.append(("fin", args.swap_manifest, "fin-operations", ["--suite", "operations"]))
    if args.fin_sustained:
        suites.append(("fin", args.swap_manifest, "fin-sustained", ["--suite", "sustained"]))
    if args.brune_manifest:
        suites.append(("brune", args.brune_manifest, "brune", []))
    for runner, manifest, directory, options in suites:
        result = subprocess.run([sys.executable, str(HERE / f"{runner}.py"),
                                 "--version", context["version"], *options,
                                 str(manifest.resolve()), str(out / directory)], check=False)
        if result.returncode not in (0, 2):
            raise SystemExit(result.returncode)
        review |= result.returncode == 2
    if review:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
