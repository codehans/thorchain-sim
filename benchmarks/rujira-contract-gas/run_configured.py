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
    parser.add_argument("--brune-manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    context = json.loads(Path(os.environ["RUJIRA_SIM_COMPOSED_CONTEXT"]).read_text())
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=False)
    review = False
    suites = [("arb", args.arb_manifest), ("swap", args.swap_manifest)]
    if args.fin:
        suites.append(("fin", args.swap_manifest))
    if args.brune_manifest:
        suites.append(("brune", args.brune_manifest))
    for suite, manifest in suites:
        result = subprocess.run([sys.executable, str(HERE / f"{suite}.py"),
                                 "--version", context["version"],
                                 str(manifest.resolve()), str(out / suite)], check=False)
        if result.returncode not in (0, 2):
            raise SystemExit(result.returncode)
        review |= result.returncode == 2
    if review:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
