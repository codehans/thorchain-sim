#!/usr/bin/env python3
"""Hand the dedicated syncing node from 3.20.3 to 3.21.0 at its upgrade halt."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
UPGRADE = "3.21.0"


def upgrade_ready(marker, height, old_alive):
    boundary = marker.get("height")
    return (marker.get("name") == UPGRADE and isinstance(boundary, int)
            and boundary > 0 and (height >= boundary - 1 or not old_alive))


def node_is_current(status, boundary):
    if not status or status["catching_up"] or int(status["latest_block_height"]) < boundary:
        return False
    stamp = datetime.fromisoformat(status["latest_block_time"].replace("Z", "+00:00"))
    return abs((datetime.now(timezone.utc) - stamp).total_seconds()) < 120


def process_command(pid):
    result = subprocess.run(["ps", "-ww", "-p", str(pid), "-o", "args="],
                            capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else ""


def read_rpc(path):
    with urllib.request.urlopen("http://127.0.0.1:26657/" + path, timeout=5) as response:
        return json.load(response)["result"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-pid", type=int, required=True)
    args = parser.parse_args()
    home = ROOT / ".data/mainnet/node"
    state = ROOT / ".data/mainnet/upgrade-progress.json"
    next_binary = ROOT / "bin/thornode-sim-mainnet-3.21.0"
    binary = ROOT / "bin/thornode-sim-mainnet"
    assert subprocess.check_output([str(next_binary), "version"]).decode().strip() == UPGRADE
    command = process_command(args.old_pid)
    assert command.startswith(str(binary) + " start ") and str(home) in command
    phase, last_height, child, boundary = "syncing_3.20.3", 0, None, None
    while True:
        status, app_version = None, None
        try:
            status = read_rpc("status")["sync_info"]
            last_height = int(status["latest_block_height"])
            app_version = read_rpc("abci_info")["response"]["version"]
        except (OSError, ValueError, KeyError):
            pass
        progress = {"phase": phase, "height": last_height, "release": app_version,
                    "catching_up": status.get("catching_up") if status else None,
                    "upgrade_height": boundary,
                    "updated_utc": datetime.now(timezone.utc).isoformat()}
        if phase == "syncing_3.20.3":
            marker_path = home / "data/upgrade-info.json"
            marker = json.loads(marker_path.read_text()) if marker_path.exists() else {}
            command = process_command(args.old_pid)
            if upgrade_ready(marker, last_height, bool(command)):
                if command:
                    assert command.startswith(str(binary) + " start ") and str(home) in command
                    os.kill(args.old_pid, signal.SIGINT)
                    for _ in range(60):
                        if not process_command(args.old_pid):
                            break
                        time.sleep(1)
                    else:
                        raise RuntimeError("old node did not stop; preserving database locks")
                replacement = binary.with_suffix(".upgrade")
                shutil.copy2(next_binary, replacement)
                os.replace(replacement, binary)
                with (ROOT / ".data/mainnet/sync-3.21.0.log").open("ab") as log:
                    child = subprocess.Popen([str(ROOT / "scripts/run-node.sh")],
                                             cwd=ROOT, stdin=subprocess.DEVNULL,
                                             stdout=log, stderr=subprocess.STDOUT,
                                             start_new_session=True)
                phase = "syncing_3.21.0"
                boundary = marker["height"]
                progress.update(phase=phase, node_pid=child.pid, upgrade_height=boundary)
            elif not command:
                progress.update(phase="needs_attention", error="old node stopped before upgrade halt")
        else:
            if child.poll() is not None:
                progress.update(phase="needs_attention", error="upgraded node exited", exit_code=child.returncode)
            elif app_version == UPGRADE and node_is_current(status, boundary):
                progress.update(phase="ready_for_replay", node_pid=child.pid)
        temporary = state.with_suffix(".tmp")
        temporary.write_text(json.dumps(progress, indent=2) + "\n")
        os.replace(temporary, state)
        if progress["phase"] in ("needs_attention", "ready_for_replay"):
            return
        time.sleep(10)


if __name__ == "__main__":
    main()
