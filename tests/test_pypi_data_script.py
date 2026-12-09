"""stage.py: a PyPI CLI whose wheel installs its binary as a data script (uv, ruff) instead of a console script."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import stage  # noqa: E402

ENTRY = {"package": "uv", "version": "0.13.13"}


class PyDataScript(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pkg = Path(tmp.name)
        dist = self.pkg / "uv-0.13.13.dist-info"
        dist.mkdir()
        (dist / "METADATA").write_text("Name: uv\nVersion: 0.13.13\n", encoding="utf-8")
        (self.pkg / "bin").mkdir()

    def record(self, *paths):
        (self.pkg / "uv-0.13.13.dist-info" / "RECORD").write_text(
            "".join(f"{p},sha256=x,1\n" for p in paths), encoding="utf-8")

    def binary(self):
        (self.pkg / "bin" / "uv").write_bytes(b"\x7fELF")

    def test_site_packages_relative_record_path(self):
        self.record("../../bin/uv")
        self.binary()
        self.assertTrue(stage.py_data_script(ENTRY, self.pkg, "uv"))

    def test_target_relative_record_path(self):
        self.record("bin/uv")
        self.binary()
        self.assertTrue(stage.py_data_script(ENTRY, self.pkg, "uv"))

    def test_a_file_not_in_record_is_refused(self):
        self.record("../../bin/uvx")
        self.binary()
        self.assertFalse(stage.py_data_script(ENTRY, self.pkg, "uv"))

    def test_a_symlink_is_refused(self):
        self.record("../../bin/uv")
        (self.pkg / "real").write_bytes(b"x")
        os.symlink(self.pkg / "real", self.pkg / "bin" / "uv")
        self.assertFalse(stage.py_data_script(ENTRY, self.pkg, "uv"))

    def test_another_version_is_refused(self):
        self.record("../../bin/uv")
        self.binary()
        with self.assertRaises(stage.StageError):
            stage.py_data_script(dict(ENTRY, version="0.1.0"), self.pkg, "uv")


if __name__ == "__main__":
    unittest.main()
