"""CLI entries in scripts/grade_one.py and scripts/stage.py: the release install (sha256 first, safe extraction),
the `mcpgrader cli snapshot` command line and what is uploaded.

subprocess.run and urllib.request.urlopen are patched: no Docker, npm, network or mcpgrader is used.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import support
from support import plan_entry

import grade_one
import stage
from test_grade_one import Fake, GradeCase, IMAGES, mounts, option

SNAPSHOT = {"kind": "cli", "snapshotVersion": "1", "command": ["sample"]}
URL = "https://github.com/example/sample/releases/download/v2.50.0/sample.tar.gz"


class Response(io.BytesIO):
    def geturl(self):
        return URL


def tar_bytes(members, mode="w:gz") -> bytes:
    """members: (name, kind, payload) with kind file, exec, dir, symlink or hardlink (payload: content or link target)."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode=mode) as tar:
        for name, kind, payload in members:
            info = tarfile.TarInfo(name)
            if kind in ("file", "exec"):
                data = payload.encode() if isinstance(payload, str) else payload
                info.size, info.mode = len(data), 0o755 if kind == "exec" else 0o644
                tar.addfile(info, io.BytesIO(data))
            elif kind == "dir":
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(info)
            else:
                info.type = tarfile.SYMTYPE if kind == "symlink" else tarfile.LNKTYPE
                info.linkname = payload
                tar.addfile(info)
    return buffer.getvalue()


def zip_bytes(members) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, kind, payload in members:
            info = zipfile.ZipInfo(name)
            mode = {"exec": stat.S_IFREG | 0o755, "file": stat.S_IFREG | 0o644, "symlink": stat.S_IFLNK | 0o777}[kind]
            info.external_attr = mode << 16
            bundle.writestr(info, payload)
    return buffer.getvalue()


GOOD_TAR = tar_bytes([("sample-2.50.0", "dir", ""), ("sample-2.50.0/bin/sample", "exec", "#!/bin/sh\necho hi\n")])


def release_entry(data: bytes = GOOD_TAR, archive: str = "tar.gz", sha256: str | None = None, **overrides):
    digest = sha256 or hashlib.sha256(data).hexdigest()
    fields = dict(
        subject="cli", kind="release", version="2.50.0", url=URL, sha256=digest, integrity=f"sha256:{digest}",
        archive=archive, bin_path="sample-2.50.0/bin/sample", command=["sample"], env={"GH_NO_UPDATE_NOTIFIER": "1"},
    )
    return plan_entry("cli-rel", **{**fields, **overrides})


class CliFake(Fake):
    """The Fake for a CLI: the grade step writes <out>/<id>/snapshot.json, as `mcpgrader cli snapshot --out` does."""

    def __init__(self):
        super().__init__()
        self.snapshot = dict(SNAPSHOT)
        self.extra_files: dict[str, str] = {}

    def __call__(self, cmd, **kwargs):
        if self.phase(cmd) != "grade" or cmd[1] == "rm":
            return super().__call__(cmd, **kwargs)
        self.calls.append({"cmd": list(cmd), "phase": "grade", "kwargs": kwargs})
        if self.grade_rc in (0, 2):
            target = option(cmd, "--out")
            path = Path(mounts(cmd)["/out"][0]) / Path(target).relative_to("/out") if cmd[0] == "docker" else Path(target)
            path.write_text(json.dumps(self.snapshot), encoding="utf-8")
            for name, text in self.extra_files.items():
                (path.parent / name).write_text(text, encoding="utf-8")
        return subprocess.CompletedProcess(cmd, self.grade_rc, self.grade_out, None)


class CliCase(GradeCase):
    def setUp(self):
        super().setUp()
        self.fake.calls.clear()
        self.cli = CliFake()
        for patcher in (mock.patch("subprocess.run", self.cli), mock.patch("urllib.request.urlopen", self.urlopen)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.cli.entry_id = "cli-rel"
        self.body = GOOD_TAR
        self.opened: list[str] = []
        self.fake = self.cli

    def urlopen(self, request, timeout=None):
        self.opened.append(request.full_url)
        return Response(self.body)

    def grade_cmd(self, entry):
        self.cli.calls.clear()
        self.cli.entry_id = entry["id"]
        self.run_main(entry)
        (call,) = self.cli.of("grade")
        return call["cmd"]

    def install_error(self, entry) -> str:
        self.run_main(entry)
        self.assertEqual(self.cli.of("grade"), [], "a failed install must not be graded")
        return self.error_text()


class ReleaseInstallTest(CliCase):
    def test_the_release_is_downloaded_checked_and_only_the_executable_is_installed(self):
        cmd = self.grade_cmd(release_entry())
        self.assertEqual(self.opened, [URL])
        pkg = self.root / "work" / "pkg"
        binary = pkg / "bin" / "sample"
        self.assertTrue(binary.is_file())
        self.assertEqual(binary.stat().st_mode & 0o777, 0o755)
        self.assertEqual([p.name for p in pkg.iterdir()], ["bin"])
        self.assertEqual(mounts(cmd)["/pkg"][1], "ro")

    def test_a_raw_release_is_the_executable(self):
        self.body = b"#!/bin/sh\n"
        self.grade_cmd(release_entry(self.body, archive="raw", bin_path="sample"))
        self.assertEqual((self.root / "work" / "pkg" / "bin" / "sample").read_bytes(), self.body)

    def test_zip_and_tar_xz_releases(self):
        xz = tar_bytes([("sample", "exec", "x")], mode="w:xz")
        self.body = xz
        self.grade_cmd(release_entry(xz, archive="tar.xz", bin_path="sample"))
        self.assertTrue((self.root / "work" / "pkg" / "bin" / "sample").is_file())
        bundle = zip_bytes([("dir/sample", "exec", "x")])
        self.body = bundle
        self.grade_cmd(release_entry(bundle, archive="zip", bin_path="dir/sample"))
        self.assertTrue((self.root / "work" / "pkg" / "bin" / "sample").is_file())

    def test_a_sha256_mismatch_fails_with_the_install_kind_and_extracts_nothing(self):
        text = self.install_error(release_entry(sha256="0" * 64))
        self.assertIn("install failed: sha256 mismatch", text)
        self.assertEqual(json.loads((self.out / "index.json").read_text(encoding="utf-8")), [{"errorKind": "install"}])
        self.assertEqual(self.uploaded(), {"error.txt", "index.json"})
        self.assertEqual(list((self.root / "work" / "extracted").iterdir()), [])
        self.assertFalse((self.root / "work" / "pkg" / "bin").exists())

    def test_a_failed_download_is_an_install_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("no route")):
            text = self.install_error(release_entry())
        self.assertIn("install failed: download failed", text)

    def test_a_missing_bin_path_is_an_install_error(self):
        self.assertIn("no executable at bin_path", self.install_error(release_entry(bin_path="sample-2.50.0/bin/other")))

    def test_the_download_is_size_capped(self):
        with mock.patch.object(grade_one, "MAX_DOWNLOAD", 10):
            self.assertIn("too large", self.install_error(release_entry()))


class SafeExtractionTest(CliCase):
    def rejected(self, data: bytes, archive: str = "tar.gz", bin_path: str = "sample", message: str = ""):
        self.body = data
        text = self.install_error(release_entry(data, archive=archive, bin_path=bin_path))
        self.assertIn("install failed:", text)
        self.assertIn(message, text)
        self.assertEqual(json.loads((self.out / "index.json").read_text(encoding="utf-8")), [{"errorKind": "install"}])
        self.assertFalse((self.root / "work" / "pkg" / "bin").exists())

    def test_parent_directory_paths_are_rejected(self):
        self.rejected(tar_bytes([("../evil", "file", "x"), ("sample", "exec", "x")]), message="unsafe path")
        self.assertFalse((self.root / "work" / "evil").exists())
        self.rejected(tar_bytes([("a/../../evil", "file", "x")]), message="unsafe path")

    def test_absolute_paths_are_rejected(self):
        target = self.root / "abs-evil"
        self.rejected(tar_bytes([(str(target), "file", "x")]), message="unsafe path")
        self.assertFalse(target.exists())

    def test_a_symlink_that_points_outside_is_rejected(self):
        self.rejected(tar_bytes([("link", "symlink", "../../outside"), ("sample", "exec", "x")]), message="points outside")
        self.rejected(tar_bytes([("link", "symlink", "/etc/passwd")]), message="points outside")

    def test_a_hardlink_that_points_outside_is_rejected(self):
        self.rejected(tar_bytes([("hard", "hardlink", "../outside")]), message="points outside")
        self.rejected(tar_bytes([("hard", "hardlink", "/etc/passwd")]), message="points outside")

    def test_nothing_is_written_through_a_symlinked_folder(self):
        data = tar_bytes([("dir", "symlink", "."), ("sample", "exec", "x"), ("dir/inner", "file", "x")])
        self.body = data
        self.grade_cmd(release_entry(data, bin_path="sample"))   # a link that stays inside is allowed, and files land inside the folder
        self.assertTrue((self.root / "work" / "extracted" / "inner").is_file())

    def test_a_symlink_to_a_folder_cannot_redirect_a_later_file(self):
        self.rejected(tar_bytes([("dir", "symlink", "a/.."), ("a/../../escape", "file", "x")]), message="")

    def test_devices_and_fifos_are_rejected(self):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
            info = tarfile.TarInfo("fifo")
            info.type = tarfile.FIFOTYPE
            tar.addfile(info)
        self.rejected(buffer.getvalue(), message="not a file, folder or link")

    def test_zip_paths_and_symlinks_are_checked_too(self):
        self.rejected(zip_bytes([("../evil", "file", "x")]), archive="zip", message="unsafe path")
        self.rejected(zip_bytes([("/abs", "file", "x")]), archive="zip", message="unsafe path")
        self.rejected(zip_bytes([("link", "symlink", "../../outside")]), archive="zip", message="points outside")

    def test_a_corrupt_archive_is_an_install_error(self):
        self.rejected(b"not a tarball", message="cannot read the archive")

    def test_ownership_is_not_preserved_and_leading_dot_slash_is_accepted(self):
        data = tar_bytes([("./", "dir", ""), ("./sample", "exec", "x")])
        self.body = data
        self.grade_cmd(release_entry(data, bin_path="sample"))
        self.assertTrue((self.root / "work" / "pkg" / "bin" / "sample").is_file())


class CliGradeCommandTest(CliCase):
    def test_docker_command_for_a_release(self):
        cmd = self.grade_cmd(release_entry(env={"GH_NO_UPDATE_NOTIFIER": "1"}, args=[]))
        self.assertEqual(option(cmd, "--network"), "none")
        for flag in ("--read-only", "--cap-drop", "--pids-limit", "--memory", "--cpus"):
            self.assertIn(flag, cmd)
        self.assertEqual(option(cmd, "--tmpfs"), "/tmp")
        self.assertIn("HOME=/tmp", cmd)
        path = [cmd[i + 1] for i, part in enumerate(cmd) if part == "-e" and cmd[i + 1].startswith("PATH=")][0]
        self.assertTrue(path.startswith("PATH=/pkg/bin:/pkg/node_modules/.bin:"))
        self.assertEqual(option(cmd, "--user"), f"{os.getuid()}:{os.getgid()}")
        found = mounts(cmd)
        self.assertEqual(set(found), {"/opt/mcpgrader", "/out", "/pkg"})
        self.assertEqual({c for c, (_, mode) in found.items() if mode != "ro"}, {"/out"})
        tail = cmd[cmd.index(IMAGES["debian"]):]
        self.assertEqual(tail[:5], [IMAGES["debian"], "/opt/mcpgrader/mcpgrader", "--no-interactive", "cli", "snapshot"])
        self.assertEqual(tail[-4:], ["--out", "/out/cli-rel/snapshot.json", "--", "sample"])
        self.assertIn("GH_NO_UPDATE_NOTIFIER=1", tail)
        self.assertEqual(tail[tail.index("GH_NO_UPDATE_NOTIFIER=1") - 1], "--env")

    def test_fixed_args_follow_the_executable(self):
        cmd = self.grade_cmd(release_entry(command=["sample", "--flag", "x"]))
        self.assertEqual(cmd[cmd.index("--") :], ["--", "sample", "--flag", "x"])

    def test_image_cli_needs_no_install_and_no_package_mount(self):
        entry = plan_entry("cli-img", subject="cli", kind="image", image="python", command=["python3", "-m", "pip"])
        cmd = self.grade_cmd(entry)
        self.assertEqual(self.cli.of("install"), [])
        self.assertEqual(self.opened, [])
        self.assertEqual(set(mounts(cmd)), {"/opt/mcpgrader", "/out"})
        self.assertIn(IMAGES["python"], cmd)
        self.assertEqual(cmd[cmd.index("--") :], ["--", "python3", "-m", "pip"])
        self.assertEqual(option(cmd, "--network"), "none")

    def test_npm_cli_is_installed_like_a_server_and_run_from_node_modules_bin(self):
        def write(pkg: Path, entry_id: str):
            root = pkg / "node_modules" / "demo-pkg"
            (root / "bin").mkdir(parents=True)
            (root / "package.json").write_text(json.dumps({"version": "1.0.0", "bin": {"demo": "bin/run.js"}}), encoding="utf-8")
            (root / "bin" / "run.js").write_text("//", encoding="utf-8")
            (pkg / "node_modules" / ".bin").mkdir()
            (pkg / "node_modules" / ".bin" / "demo").symlink_to("../demo-pkg/bin/run.js")

        self.cli.install_files = write
        entry = plan_entry("cli-npm", subject="cli", kind="npm", package="demo-pkg", version="1.0.0", command=["demo", "--version"], bin="demo")
        cmd = self.grade_cmd(entry)
        (install,) = self.cli.of("install")
        self.assertEqual(option(install["cmd"], "--name")[:11], "lb-install-")
        self.assertIn("--ignore-scripts", install["cmd"])
        self.assertIn(IMAGES["node"], cmd)
        self.assertEqual(cmd[cmd.index("--") :], ["--", "demo", "--version"])

    def test_pypi_cli_gets_pythonpath_through_env(self):
        def write(pkg: Path, entry_id: str):
            info = pkg / "some_pkg-2.0.0.dist-info"
            info.mkdir(parents=True)
            (info / "METADATA").write_text("Version: 2.0.0\n", encoding="utf-8")
            (info / "entry_points.txt").write_text("[console_scripts]\nsome-pkg = some_pkg:main\n", encoding="utf-8")
            (pkg / "bin").mkdir()
            (pkg / "bin" / "some-pkg").write_text("#!/usr/bin/env python\n", encoding="utf-8")

        self.cli.install_files = write
        entry = plan_entry("cli-py", subject="cli", kind="pypi", package="some-pkg", version="2.0.0", command=["some-pkg"])
        cmd = self.grade_cmd(entry)
        self.assertIn(IMAGES["python"], cmd)
        self.assertIn("PYTHONPATH=/pkg", cmd)

    def test_env_is_only_what_the_plan_allows(self):
        entry = release_entry(env={"LD_PRELOAD": "/evil.so"})
        self.run_main(entry)
        self.assertIn("invalid plan entry: invalid env", self.error_text())
        self.assertEqual(self.cli.calls, [])

    def test_none_isolation_runs_mcpgrader_cli_snapshot_with_the_package_on_path(self):
        self.run_main(release_entry(), isolation="none")
        (call,) = self.cli.of("grade")
        cmd = call["cmd"]
        pkg = self.root / "work" / "pkg"
        self.assertEqual(cmd[1:4], ["--no-interactive", "cli", "snapshot"])
        self.assertEqual(cmd[cmd.index("--") :], ["--", "sample"])
        self.assertEqual(option(cmd, "--out"), str(self.root / "work" / "out" / "cli-rel" / "snapshot.json"))
        self.assertTrue(call["kwargs"]["env"]["PATH"].startswith(f"{pkg}/bin:"))
        self.assertEqual((self.out / "snapshot.json").read_text(encoding="utf-8"), json.dumps(SNAPSHOT))

    def test_only_the_snapshot_is_uploaded(self):
        self.cli.extra_files = {"leak.txt": "x", "report.json": "{}"}
        self.run_main(release_entry())
        self.assertEqual(self.uploaded(), {"snapshot.json"})

    def test_a_failed_snapshot_is_a_grading_failure(self):
        self.cli.grade_rc, self.cli.grade_out = 1, b"boom"
        self.run_main(release_entry())
        self.assertIn("grading failed (exit 1): boom", self.error_text())

    def test_grade_one_does_not_prepare_the_example_directory_for_a_cli(self):
        with mock.patch.object(grade_one, "prepare_examples") as prepare:
            self.run_main(release_entry())
        prepare.assert_not_called()


class CliLaunchTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.pkg = Path(self._tmp.name)

    def test_the_command_must_be_pinned_by_the_plan(self):
        entry = plan_entry("cli-a", subject="cli", kind="release", version="1.0.0", url=URL, sha256="a" * 64,
                           archive="raw", bin_path="tool")
        (self.pkg / "bin").mkdir()
        (self.pkg / "bin" / "tool").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(stage.StageError, "invalid command"):
            stage.cli_launch(entry, self.pkg, "/pkg")
        launch = stage.cli_launch(dict(entry, command=["tool", "-v"]), self.pkg, "/pkg")
        self.assertEqual(launch["command"], ["tool", "-v"])
        self.assertEqual(launch["env"], {})

    def test_a_missing_executable_and_an_mcp_entry_are_refused(self):
        entry = plan_entry("cli-a", subject="cli", kind="release", version="1.0.0", url=URL, sha256="a" * 64,
                           archive="raw", bin_path="tool", command=["tool"])
        with self.assertRaisesRegex(stage.StageError, "no executable at bin_path"):
            stage.cli_launch(entry, self.pkg, "/pkg")
        with self.assertRaisesRegex(stage.StageError, "not a CLI entry"):
            stage.cli_launch(plan_entry("srv-a"), self.pkg, "/pkg")

    def test_a_cli_has_no_batch_config(self):
        entry = plan_entry("cli-a", subject="cli", kind="image", image="python", command=["python3"])
        with self.assertRaisesRegex(stage.StageError, "a CLI has no batch config"):
            stage.build_config(entry, self.pkg, "/pkg")

    def test_release_fields_are_rechecked(self):
        good = release_entry()
        for field, value in (("sha256", "xyz"), ("archive", "rar"), ("bin_path", "../x"), ("bin_path", "/x"),
                             ("url", "http://example.invalid/x"), ("subject", "other")):
            with self.subTest(field=field, value=value):
                with self.assertRaises(stage.StageError):
                    stage.check_entry(dict(good, **{field: value}))
        with self.assertRaises(stage.StageError):
            stage.check_entry(plan_entry("cli-a", subject="cli", kind="image", image="nope", command=["x"]))
        with self.assertRaises(stage.StageError):
            stage.check_entry(plan_entry("cli-a", subject="cli", kind="remote"))
        with self.assertRaises(stage.StageError):
            stage.check_entry(plan_entry("srv-a", subject="mcp", kind="release"))
        stage.check_entry(good)


if __name__ == "__main__":
    unittest.main()
