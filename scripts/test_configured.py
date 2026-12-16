"""Safety checks for composing private THORNode and public WASM sources."""

import json
import shutil
import tempfile
import unittest
import sys
from pathlib import Path
from unittest.mock import patch

import configured


class ConfiguredBuildTests(unittest.TestCase):
    def setUp(self):
        (configured.ROOT / ".data").mkdir(exist_ok=True)
        self.scratch = Path(tempfile.mkdtemp(dir=configured.ROOT / ".data"))

    def tearDown(self):
        shutil.rmtree(self.scratch)

    def test_public_checkout_cannot_supply_private_source(self):
        with self.assertRaisesRegex(ValueError, "thornode-private"):
            configured.authorized_source(str(configured.ROOT),
                                         "git@gitlab.com:thorchain/thornode-private.git")

    def test_wasmd_hooks_preserve_new_upstream_code_and_reject_changed_sites(self):
        base = self.scratch / "base"
        target = self.scratch / "target"
        hooks = self.scratch / "hooks"
        for root, content in ((base, "original"), (target, "original"), (hooks, "hook")):
            keeper = root / "x/wasm/keeper"
            keeper.mkdir(parents=True)
            (keeper / "keeper.go").write_text(content)
            (root / "go.mod").write_text("module github.com/CosmWasm/wasmd\n")
        (target / "x/wasm/new-release.go").write_text("new upstream behavior")
        config = {"wasmd_hooks_base": "base", "wasmd_version": "target",
                  "wasmd_hooks": str(hooks)}
        with patch.object(configured, "module_source", side_effect=lambda version: self.scratch / version):
            configured.prepare_wasmd(config, self.scratch / "combined")
            self.assertEqual("hook", (self.scratch / "combined/x/wasm/keeper/keeper.go").read_text())
            self.assertEqual("new upstream behavior",
                             (self.scratch / "combined/x/wasm/new-release.go").read_text())
            (target / "x/wasm/keeper/keeper.go").write_text("changed upstream behavior")
            with self.assertRaisesRegex(ValueError, "changed a hook site"):
                configured.prepare_wasmd(config, self.scratch / "rejected")

    def test_run_rejects_binary_built_for_another_version(self):
        config = configured.read_config(configured.DEFAULT_CONFIG).copy()
        config["binary"] = str(self.scratch / "thornode-sim")
        binary = Path(config["binary"])
        binary.write_bytes(b"not executed")
        manifest = configured.manifest_for(config, "a" * 40, "b" * 40)
        manifest["version"] = "3.21.0"
        configured.binary_manifest_path(config).write_text(json.dumps(manifest))
        with self.assertRaisesRegex(ValueError, "different version"):
            configured.run(config, [])

    def test_native_start_flags_pass_through_the_wrapper_boundary(self):
        with patch.object(sys, "argv", ["configured.py", "run", "--", "--log_level", "debug"]):
            with patch.object(configured, "run") as runner:
                configured.main()
        self.assertEqual(["--log_level", "debug"], runner.call_args.args[1])

    def test_post_build_runs_before_source_cleanup_with_pinned_context(self):
        source = self.scratch / "composed-thornode"
        source.mkdir()
        config = configured.read_config(configured.DEFAULT_CONFIG)
        with patch.object(configured, "command") as run:
            configured.run_post_build(["python3", "bench.py"], source, config,
                                      "a" * 40, "b" * 40, "flags", {"GOCACHE": "cache"},
                                      self.scratch)
        path = self.scratch / "composed-context.json"
        context = json.loads(path.read_text())
        self.assertEqual(str(source), context["node"])
        self.assertEqual(("a" * 40, "b" * 40),
                         (context["source_commit"], context["hooks_commit"]))
        self.assertEqual(config["version"], context["version"])
        self.assertEqual(("python3", "bench.py"), run.call_args.args)
        self.assertEqual(str(path), run.call_args.kwargs["env"]["RUJIRA_SIM_COMPOSED_CONTEXT"])


if __name__ == "__main__":
    unittest.main()
