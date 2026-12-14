#!/usr/bin/env python3
"""Materialize pinned simulator profiles from an access-controlled THORNode repo."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "THORNODE_SOURCE.json").read_text())
PRIVATE_REMOTE = CONFIG["repository"]
PRIVATE_REMOTE_ALIASES = {
    PRIVATE_REMOTE,
    "https://gitlab.com/thorchain/thornode-private.git",
    "https://gitlab.com/thorchain/thornode-private",
}


def git(*args, cwd=None):
    return subprocess.check_output(["git", *map(str, args)], cwd=cwd, text=True).strip()


def authorized_source(source):
    if source in PRIVATE_REMOTE_ALIASES:
        return source
    path = Path(source).expanduser().resolve()
    if not (path / ".git").exists():
        raise ValueError("source must be the private THORNode remote or a local Git checkout")
    origin = git("remote", "get-url", "origin", cwd=path)
    if origin not in PRIVATE_REMOTE_ALIASES:
        raise ValueError("local checkout must have thorchain/thornode-private as origin")
    return str(path)


def verified_checkout(profile, spec):
    checkout = ROOT / ".data" / "private-sources" / profile / "thornode"
    link = ROOT / spec["link"]
    wasmd = ROOT / spec["wasmd"]
    adjacent = checkout.parent / "wasmd"
    if not checkout.is_dir() or not (checkout / ".git").exists():
        raise ValueError(f"{profile}: private source is missing; run make prepare-{profile}")
    if git("rev-parse", "HEAD", cwd=checkout) != spec["commit"]:
        raise ValueError(f"{profile}: private source does not match its pinned commit")
    if git("remote", "get-url", "origin", cwd=checkout) not in PRIVATE_REMOTE_ALIASES:
        raise ValueError(f"{profile}: source origin is not the private THORNode repository")
    if git("status", "--porcelain", cwd=checkout):
        raise ValueError(f"{profile}: private source has local changes")
    if not adjacent.is_symlink() or adjacent.resolve() != wasmd.resolve():
        raise ValueError(f"{profile}: adjacent wasmd is not the pinned local fork")
    if not link.is_symlink() or link.resolve() != checkout.resolve():
        raise ValueError(f"{profile}: simulator source link is missing or incorrect")
    return checkout


def prepare(profile, spec, source):
    checkout = ROOT / ".data" / "private-sources" / profile / "thornode"
    link = ROOT / spec["link"]
    wasmd = ROOT / spec["wasmd"]
    adjacent = checkout.parent / "wasmd"
    if checkout.exists() or checkout.is_symlink():
        return verified_checkout(profile, spec)
    if link.exists() or link.is_symlink():
        raise ValueError(f"{link}: remove the old source directory before preparing")
    checkout.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="thornode-", dir=checkout.parent))
    try:
        # The private remote enforces each user's GitLab permissions. A local
        # source is accepted only when its origin points to that same remote.
        subprocess.run(
            ["git", "clone", "--quiet", "--branch", spec["branch"], "--single-branch", source, str(stage / "thornode")],
            check=True,
        )
        clone = stage / "thornode"
        if subprocess.run(
            ["git", "-C", str(clone), "merge-base", "--is-ancestor", spec["commit"], "HEAD"],
            check=False,
        ).returncode != 0:
            raise ValueError(f"{profile}: private branch does not contain its pinned commit")
        subprocess.run(["git", "-C", str(clone), "remote", "set-url", "origin", PRIVATE_REMOTE], check=True)
        subprocess.run(["git", "-C", str(clone), "checkout", "--quiet", "--detach", spec["commit"]], check=True)
        os.replace(clone, checkout)
        adjacent.symlink_to(os.path.relpath(wasmd, adjacent.parent), target_is_directory=True)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(checkout, link.parent), target_is_directory=True)
        return verified_checkout(profile, spec)
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=["develop", "mainnet", "all"], default="all")
    parser.add_argument("--check", action="store_true", help="verify an existing checkout without Git network access")
    parser.add_argument("--source", default=os.environ.get("THORNODE_PRIVATE_SOURCE", PRIVATE_REMOTE),
                        help="private remote or a local clone whose origin is that remote")
    args = parser.parse_args()
    source = None if args.check else authorized_source(args.source)
    profiles = CONFIG["profiles"] if args.profile == "all" else {args.profile: CONFIG["profiles"][args.profile]}
    for profile, spec in profiles.items():
        if not re.fullmatch(r"[0-9a-f]{40}", spec["commit"]):
            raise ValueError(f"{profile}: invalid pin")
        checkout = verified_checkout(profile, spec) if args.check else prepare(profile, spec, source)
        print(f"{profile}: authenticated private source at {spec['commit'][:12]} ({checkout})")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(f"private THORNode preparation failed: {exc}", file=sys.stderr)
        sys.exit(1)
