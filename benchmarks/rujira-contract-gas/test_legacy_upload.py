import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import legacy_upload


class LegacyUploadTest(unittest.TestCase):
    def test_default_does_not_change_source(self):
        with patch.dict(os.environ, {}, clear=True), tempfile.TemporaryDirectory() as root:
            path = Path(root)
            self.assertEqual(legacy_upload.prepare(path, path), ({}, {"legacy_upload_locals": 100}))

    def test_opt_in_changes_only_staged_keeper_config(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "app").mkdir()
            source = path / "app/app.go"
            original = "\tapp.WasmKeeper = wasmkeeper.NewKeeper(\n\t\twasmtypes.VMConfig{},\n\t)\n"
            source.write_text(original, encoding="utf-8")
            with patch.dict(os.environ, {"RUJ_PERF_LEGACY_LOCALS": "1",
                                              "RUJIRA_SIM_COMPOSED_CONTEXT": "configured"}):
                replacement, metadata = legacy_upload.prepare(path, path)
            self.assertEqual(source.read_text(encoding="utf-8"), original)
            self.assertEqual(metadata["legacy_upload_locals"], 200)
            staged = Path(replacement[str(source)]).read_text(encoding="utf-8")
            self.assertIn("MaxFunctionLocals = &perfLocals", staged)
            self.assertIn("\t\tperfVMConfig,", staged)

    def test_opt_in_refuses_an_unrecognized_keeper(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root)
            (path / "app").mkdir()
            (path / "app/app.go").write_text("no Wasm keeper", encoding="utf-8")
            with patch.dict(os.environ, {"RUJ_PERF_LEGACY_LOCALS": "1",
                                              "RUJIRA_SIM_COMPOSED_CONTEXT": "configured"}):
                with self.assertRaisesRegex(ValueError, "initialization changed"):
                    legacy_upload.prepare(path, path)


if __name__ == "__main__":
    unittest.main()
