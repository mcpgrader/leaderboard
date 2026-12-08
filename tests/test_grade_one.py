"""scripts/grade_one.py: the sandbox command lines, error kinds, and what leaves the grading job.

subprocess.run is patched: no Docker, npm, pip or mcpgrader is started. A fake stands in for them and writes
the files they would write into the directories that were mounted for them.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import support
from support import plan_entry

import grade_one

REAL_RUN = subprocess.run
IMAGES = json.loads((support.SCRIPTS / "images.json").read_text(encoding="utf-8"))
SECRET_GRADE, SECRET_SCORE = "B", 77123


def npm_entry(**overrides):
    fields = dict(kind="npm", package="demo-pkg", version="1.0.0", integrity="", url="")
    return plan_entry("srv-npm", **{**fields, **overrides})


def mounts(cmd: list[str]) -> dict[str, tuple[str, str]]:
    """container path -> (host path, mode) of every -v in a docker command."""
    found = {}
    for index, part in enumerate(cmd):
        if part == "-v":
            host, container, *mode = cmd[index + 1].split(":")
            found[container] = (host, mode[0] if mode else "rw")
    return found


def option(cmd: list[str], flag: str) -> str:
    return cmd[cmd.index(flag) + 1]


class Fake:
    """Stands in for docker (and for npm, pip and mcpgrader with --isolation none). Records every command."""

    def __init__(self):
        self.calls: list[dict] = []
        self.install_rc, self.install_out = 0, b""
        self.grade_rc, self.grade_out = 0, b""
        self.raise_on: dict[str, BaseException] = {}   # "install" or "grade" -> exception
        self.install_files = self.write_npm_package
        self.grade_files = self.write_batch_output

    def write_npm_package(self, pkg: Path, entry_id: str):
        root = pkg / "node_modules" / "demo-pkg"
        (root / "bin").mkdir(parents=True)
        (root / "package.json").write_text(json.dumps({"version": "1.0.0", "bin": "bin/run.js"}), encoding="utf-8")
        (root / "bin" / "run.js").write_text("//", encoding="utf-8")

    def write_batch_output(self, out: Path, entry_id: str, cfg_text: str):
        (out / entry_id).mkdir()
        (out / entry_id / "snapshot.json").write_text(json.dumps({"tools": []}), encoding="utf-8")
        (out / entry_id / "report.json").write_text(json.dumps({"grade": SECRET_GRADE, "score": SECRET_SCORE}), encoding="utf-8")
        (out / entry_id / "report.md").write_text(f"# grade {SECRET_GRADE}\n", encoding="utf-8")
        (out / entry_id / "leak.txt").write_text("not for upload", encoding="utf-8")
        (out / "index.json").write_text(json.dumps([
            {"name": entry_id, "grade": SECRET_GRADE, "score": SECRET_SCORE, "target": {"type": "http", "url": "https://x"}},
        ]), encoding="utf-8")

    def phase(self, cmd: list[str]) -> str | None:
        if cmd[0] == "docker" and cmd[1] == "run":
            return "install" if option(cmd, "--name").startswith("lb-install-") else "grade"
        if cmd[0] == "npm" or cmd[1:3] == ["-m", "pip"]:
            return "install"
        if Path(cmd[0]).name == "mcpgrader":
            return "grade"
        return None

    def __call__(self, cmd, **kwargs):
        if cmd[0] == "git":
            return REAL_RUN(cmd, **kwargs)
        phase = self.phase(cmd)
        self.calls.append({"cmd": list(cmd), "phase": phase, "kwargs": kwargs})
        if cmd[0] == "docker" and cmd[1] == "rm":
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        if phase in self.raise_on:
            raise self.raise_on[phase]
        if phase == "install":
            if self.install_rc == 0:
                self.install_files(Path(self.host_dir(cmd, "/pkg")), "")
            return subprocess.CompletedProcess(cmd, self.install_rc, self.install_out, None)
        if phase == "grade":
            if self.grade_rc in (0, 2):
                cfg = Path(self.host_dir(cmd, "/cfg")) / "one.toml"
                self.grade_files(Path(self.host_dir(cmd, "/out")), self.entry_id, cfg.read_text(encoding="utf-8"))
            return subprocess.CompletedProcess(cmd, self.grade_rc, self.grade_out, None)
        raise AssertionError(f"unexpected command {cmd}")

    entry_id = "srv-npm"

    def host_dir(self, cmd, container):
        """The host directory behind a container path (docker), or the one named on the command line (none)."""
        if cmd[0] == "docker":
            return mounts(cmd)[container][0]
        if container == "/cfg":
            return str(Path(cmd[cmd.index("batch") + 1]).parent)
        if container == "/out":
            return option(cmd, "--out")
        return option(cmd, "--prefix" if cmd[0] == "npm" else "--target")

    def of(self, phase: str) -> list[dict]:
        return [c for c in self.calls if c["phase"] == phase]


class GradeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.fake = Fake()
        for patcher in (
            mock.patch("subprocess.run", self.fake),
            mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_main(self, entry, *extra, isolation="docker"):
        entry_file = self.root / "entry.json"
        entry_file.write_text(json.dumps(entry), encoding="utf-8")
        self.out = self.root / "grade-out"
        self.fake.entry_id = entry["id"] if isinstance(entry.get("id"), str) else "x"
        argv = ["grade_one.py", "--entry", str(entry_file), "--out", str(self.out),
                "--mcpgrader", str(self.root / "bin" / "mcpgrader"), "--isolation", isolation,
                "--work", str(self.root / "work"), "--examples", str(self.root / "examples"), *extra]
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", argv), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = grade_one.main()
        self.assertEqual(code, 0, "grade_one must exit 0 whatever happened to the server")
        self.stdout = stdout.getvalue()
        return self.stdout

    def uploaded(self) -> set[str]:
        return {p.name for p in self.out.iterdir()} if self.out.is_dir() else set()

    def error_text(self) -> str:
        return (self.out / "error.txt").read_text(encoding="utf-8")


class SandboxArgvTest(GradeCase):
    """The docker command lines, built by Runner and captured instead of executed."""

    def grade_cmd(self, entry=None, **kwargs):
        self.fake.calls.clear()
        self.run_main(entry or npm_entry(), **kwargs)
        (call,) = self.fake.of("grade")
        return call["cmd"]

    def test_default_grading_container_has_no_network_and_a_read_only_root(self):
        cmd = self.grade_cmd()
        self.assertEqual(cmd[:3], ["docker", "run", "--rm"])
        self.assertEqual(option(cmd, "--network"), "none")
        self.assertIn("--read-only", cmd)
        self.assertEqual(option(cmd, "--cap-drop"), "ALL")
        self.assertEqual(option(cmd, "--security-opt"), "no-new-privileges")
        self.assertNotIn("--privileged", cmd)
        self.assertEqual(option(cmd, "--user"), f"{os.getuid()}:{os.getgid()}")
        for limit in ("--pids-limit", "--memory", "--cpus"):
            self.assertIn(limit, cmd)

    def test_network_true_is_the_only_way_a_stdio_server_gets_a_network(self):
        self.assertEqual(option(self.grade_cmd(npm_entry(network=True)), "--network"), "bridge")
        self.assertEqual(option(self.grade_cmd(npm_entry(network=False)), "--network"), "none")

    def test_a_remote_server_needs_the_network(self):
        self.assertEqual(option(self.grade_cmd(plan_entry("srv-r")), "--network"), "bridge")

    def test_only_the_documented_mounts_and_none_writable_except_out(self):
        cmd = self.grade_cmd()
        found = mounts(cmd)
        self.assertEqual(set(found), {"/opt/mcpgrader", "/cfg", "/out", "/pkg", "/tmp/example"})
        writable = {container for container, (_, mode) in found.items() if mode != "ro"}
        self.assertEqual(writable, {"/out"})
        self.assertEqual(Path(found["/opt/mcpgrader"][0]).resolve(), (self.root / "bin").resolve())
        for host, _ in found.values():
            self.assertNotIn("docker.sock", host)
            self.assertNotEqual(host, "/", "the host root must never be mounted")
        self.assertNotIn("--volumes-from", cmd)
        self.assertNotIn("--device", cmd)
        self.assertNotIn("--mount", cmd, "mounts must go through the audited -v list")

    def test_a_remote_gets_no_package_mount(self):
        found = mounts(self.grade_cmd(plan_entry("srv-r")))
        self.assertNotIn("/pkg", found)
        self.assertEqual(set(found), {"/opt/mcpgrader", "/cfg", "/out", "/tmp/example"})

    def test_image_is_the_pinned_digest_and_the_command_is_mcpgrader_batch(self):
        cmd = self.grade_cmd()
        self.assertIn("@sha256:", IMAGES["node"])
        tail = cmd[cmd.index(IMAGES["node"]):]
        self.assertEqual(tail, [IMAGES["node"], "/opt/mcpgrader/mcpgrader", "--no-interactive", "batch", "/cfg/one.toml", "--out", "/out"])

    def test_pypi_servers_use_the_python_image(self):
        self.fake.install_files = self.write_pypi_package
        entry = plan_entry("srv-py", kind="pypi", package="some-pkg", version="2.0.0")
        cmd = self.grade_cmd(entry)
        self.assertIn(IMAGES["python"], cmd)
        self.assertNotIn(IMAGES["node"], cmd)

    @staticmethod
    def write_pypi_package(pkg: Path, entry_id: str):
        info = pkg / "some_pkg-2.0.0.dist-info"
        info.mkdir(parents=True)
        (info / "METADATA").write_text("Version: 2.0.0\n", encoding="utf-8")
        (info / "entry_points.txt").write_text("[console_scripts]\nsome-pkg = some_pkg:main\n", encoding="utf-8")

    def test_container_names_are_unique_per_run_and_carry_the_id(self):
        self.run_main(npm_entry())
        names = [option(c["cmd"], "--name") for c in self.fake.calls if c["cmd"][1] == "run"]
        self.assertEqual(len(names), 2)
        self.assertTrue(names[0].startswith("lb-install-srv-npm-"))
        self.assertTrue(names[1].startswith("lb-grade-srv-npm-"))
        self.assertNotEqual(names[0], names[1])

    def test_install_container_mounts_only_the_package_dir_and_keeps_install_scripts_off(self):
        self.run_main(npm_entry())
        (call,) = self.fake.of("install")
        cmd = call["cmd"]
        self.assertEqual(set(mounts(cmd)), {"/pkg"})
        self.assertIn("--ignore-scripts", cmd)
        self.assertIn("demo-pkg@1.0.0", cmd)
        self.assertEqual(option(cmd, "--cap-drop"), "ALL")
        self.assertNotIn("none", [option(cmd, "--network")] if "--network" in cmd else [], "an install needs the network")
        self.assertNotIn("--privileged", cmd)

    def test_install_scripts_flag_is_the_only_thing_that_turns_scripts_on(self):
        self.run_main(npm_entry(install_scripts=True))
        self.assertNotIn("--ignore-scripts", self.fake.of("install")[0]["cmd"])

    def test_pypi_install_refuses_source_builds_unless_install_scripts(self):
        self.fake.install_files = self.write_pypi_package
        entry = plan_entry("srv-py", kind="pypi", package="some-pkg", version="2.0.0")
        self.run_main(entry)
        cmd = self.fake.of("install")[0]["cmd"]
        self.assertIn("--only-binary=:all:", cmd)
        self.assertIn("some-pkg==2.0.0", cmd)
        self.fake.calls.clear()
        self.run_main(dict(entry, install_scripts=True))
        self.assertNotIn("--only-binary=:all:", self.fake.of("install")[0]["cmd"])

    def test_timeouts_and_no_stdin(self):
        self.run_main(npm_entry())
        install, grade = self.fake.of("install")[0], self.fake.of("grade")[0]
        self.assertEqual(install["kwargs"]["timeout"], grade_one.INSTALL_TIMEOUT)
        self.assertEqual(grade["kwargs"]["timeout"], grade_one.GRADE_TIMEOUT)
        for call in (install, grade):
            self.assertIs(call["kwargs"]["stdin"], subprocess.DEVNULL)

    def test_isolation_none_runs_on_the_host_without_docker(self):
        self.run_main(npm_entry(), isolation="none")
        self.assertFalse([c for c in self.fake.calls if c["cmd"][0] == "docker"])
        install, grade = self.fake.of("install")[0]["cmd"], self.fake.of("grade")[0]["cmd"]
        self.assertEqual(install[:2], ["npm", "install"])
        self.assertIn("--ignore-scripts", install)
        self.assertEqual(Path(grade[0]).name, "mcpgrader")


class ErrorKindsTest(GradeCase):
    def test_install_failure(self):
        self.fake.install_rc, self.fake.install_out = 1, b"npm ERR! 404 Not Found\n"
        out = self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"error.txt"})
        self.assertEqual(self.error_text(), "install failed (exit 1): npm ERR! 404 Not Found\n")
        self.assertEqual(out, "srv-npm: install failed\n")
        self.assertEqual(self.fake.of("grade"), [], "nothing is graded when the install failed")

    def test_install_timeout_removes_the_container(self):
        self.fake.raise_on["install"] = subprocess.TimeoutExpired("docker", 300)
        self.run_main(npm_entry())
        self.assertEqual(self.error_text(), f"install failed (exit 124): timed out after {grade_one.INSTALL_TIMEOUT} s\n")
        removed = [c["cmd"] for c in self.fake.calls if c["cmd"][:3] == ["docker", "rm", "-f"]]
        self.assertEqual(len(removed), 1)
        self.assertTrue(removed[0][3].startswith("lb-install-srv-npm-"))
        self.assertEqual(self.fake.of("grade"), [])

    def test_grading_failure(self):
        self.fake.grade_rc, self.fake.grade_out = 1, b"panic: boom\n"
        out = self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"error.txt"}, "a failed run uploads no partial result")
        self.assertEqual(self.error_text(), "grading failed (exit 1): panic: boom\n")
        self.assertEqual(out, "srv-npm: grading failed (exit 1)\n")

    def test_grading_timeout_removes_the_container(self):
        self.fake.raise_on["grade"] = subprocess.TimeoutExpired("docker", 300)
        self.run_main(npm_entry())
        self.assertEqual(self.error_text(), f"grading failed (exit 124): timed out after {grade_one.GRADE_TIMEOUT} s\n")
        removed = [c["cmd"] for c in self.fake.calls if c["cmd"][:3] == ["docker", "rm", "-f"]]
        self.assertTrue(removed and removed[0][3].startswith("lb-grade-srv-npm-"))

    def test_docker_missing_is_exit_127(self):
        self.fake.raise_on["install"] = FileNotFoundError(2, "No such file or directory")
        self.run_main(npm_entry())
        self.assertEqual(self.error_text(), "install failed (exit 127): cannot run docker: No such file or directory\n")

    def test_exit_code_2_means_some_probe_error_and_is_not_a_failure(self):
        self.fake.grade_rc = 2
        self.assertEqual(self.run_main(npm_entry()), "srv-npm: probed (exit 2)\n")
        self.assertIn("snapshot.json", self.uploaded())

    def test_package_that_cannot_be_run(self):
        self.fake.install_files = lambda pkg, entry_id: None   # installed nothing
        out = self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"error.txt"})
        self.assertTrue(self.error_text().startswith("cannot run the package: cannot read the installed package.json"))
        self.assertEqual(out, "srv-npm: cannot run the package\n")
        self.assertEqual(self.fake.of("grade"), [])

    def test_invalid_plan_entry_runs_nothing(self):
        self.run_main(npm_entry(kind="docker"))
        self.assertEqual(self.error_text(), "invalid plan entry: invalid kind\n")
        self.assertEqual(self.fake.calls, [])

    def test_error_text_is_bounded_and_free_of_control_characters(self):
        self.fake.install_rc = 1
        self.fake.install_out = b"\x1b[31mred\x1b[0m " + b"x" * 1000 + b"END\x00\x07"
        self.run_main(npm_entry())
        text = self.error_text()
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\x00", text)
        self.assertTrue(text.rstrip("\n").endswith("END"), "the tail of the output is kept")
        self.assertLessEqual(len(text), len("install failed (exit 1): ") + grade_one.ERROR_CHARS + 1)

    def test_a_stale_output_directory_is_cleared(self):
        self.out = self.root / "grade-out"
        self.out.mkdir()
        (self.out / "stale.txt").write_text("old", encoding="utf-8")
        self.fake.install_rc = 1
        self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"error.txt"})


class UploadedFilesTest(GradeCase):
    def test_only_snapshot_and_the_reduced_index_are_uploaded_and_no_grade_is_printed(self):
        out = self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"snapshot.json", "index.json"})
        self.assertEqual(json.loads((self.out / "index.json").read_text(encoding="utf-8")), [])
        for name in self.uploaded():
            text = (self.out / name).read_text(encoding="utf-8")
            self.assertNotIn(str(SECRET_SCORE), text)
            self.assertNotIn("grade", text.lower())
        self.assertEqual(out, "srv-npm: probed (exit 0)\n")
        for word in (SECRET_GRADE + " ", str(SECRET_SCORE), "grade", "score"):
            self.assertNotIn(word, out)

    def test_index_keeps_error_kinds_and_nothing_else(self):
        def write(out, entry_id, cfg_text):
            self.fake.write_batch_output(out, entry_id, cfg_text)
            (out / "index.json").write_text(json.dumps([
                {"name": entry_id, "grade": "F", "score": SECRET_SCORE, "errorKind": "timeout", "errorDetail": "secret"},
                {"name": "x", "errorKind": 5}, "junk", {"errorKind": "dns_failure", "target": {"url": "https://x"}},
            ]), encoding="utf-8")
        self.fake.grade_files = write
        self.run_main(npm_entry())
        text = (self.out / "index.json").read_text(encoding="utf-8")
        self.assertEqual(json.loads(text), [{"errorKind": "timeout"}, {"errorKind": "dns_failure"}])
        self.assertNotIn(str(SECRET_SCORE), text)

    def test_probe_error_txt_is_uploaded_when_there_is_no_snapshot(self):
        def write(out, entry_id, cfg_text):
            (out / entry_id).mkdir()
            (out / entry_id / "error.txt").write_text("connection refused\n", encoding="utf-8")
            (out / entry_id / "report.md").write_text("# F\n", encoding="utf-8")
        self.fake.grade_files = write
        self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), {"error.txt"})
        self.assertEqual(self.error_text(), "connection refused\n")

    def test_symlinked_results_are_not_followed(self):
        secret = self.root / "secret.txt"
        secret.write_text("TOP SECRET", encoding="utf-8")

        def write(out, entry_id, cfg_text):
            (out / entry_id).mkdir()
            (out / entry_id / "snapshot.json").symlink_to(secret)
            (out / entry_id / "error.txt").symlink_to(secret)
            (out / "index.json").symlink_to(secret)
        self.fake.grade_files = write
        self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), set())

    def test_nothing_produced_uploads_nothing(self):
        self.fake.grade_files = lambda out, entry_id, cfg_text: None
        self.run_main(npm_entry())
        self.assertEqual(self.uploaded(), set())

    def test_remote_config_carries_the_user_agent(self):
        seen = {}

        def write(out, entry_id, cfg_text):
            seen["toml"] = tomllib.loads(cfg_text)["server"][0]
            self.fake.write_batch_output(out, entry_id, cfg_text)
        self.fake.grade_files = write
        self.run_main(plan_entry("srv-r"))
        self.assertEqual(seen["toml"]["url"], "https://example.invalid/srv-r")
        self.assertEqual(seen["toml"]["user_agent"], "mcpgrader-leaderboard (+https://github.com/mcpgrader/leaderboard)")
        self.assertEqual(self.fake.of("install"), [], "a remote has nothing to install")

    def test_stdio_config_runs_the_installed_package_from_the_container_path(self):
        seen = {}

        def write(out, entry_id, cfg_text):
            seen["toml"] = tomllib.loads(cfg_text)["server"][0]
            self.fake.write_batch_output(out, entry_id, cfg_text)
        self.fake.grade_files = write
        self.run_main(npm_entry(args=["--x"]))
        self.assertEqual(seen["toml"]["command"], ["node", "/pkg/node_modules/demo-pkg/bin/run.js", "--x"])


class HelperTest(unittest.TestCase):
    def test_clean_text(self):
        self.assertEqual(grade_one.clean_text("  a\x00b\x1bc\x7f \n"), "abc")
        self.assertEqual(grade_one.clean_text("keep\ttabs\nand newlines"), "keep\ttabs\nand newlines")
        self.assertEqual(grade_one.clean_text("0123456789", limit=4), "6789")

    def test_prepare_examples_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}):
            root = Path(tmp) / "example"
            grade_one.prepare_examples(root)
            grade_one.prepare_examples(root)
            self.assertEqual((root / "fs" / "hello.txt").read_text(encoding="utf-8"), "hello\n")
            self.assertTrue((root / "repo" / ".git").is_dir())
            self.assertIn("kubeconfig", (root / "k8s.toml").read_text(encoding="utf-8"))
            log = REAL_RUN(["git", "-C", str(root / "repo"), "log", "--oneline"], capture_output=True, text=True, check=True)
            self.assertEqual(len(log.stdout.splitlines()), 1, "a second call must not add commits")


if __name__ == "__main__":
    unittest.main()
