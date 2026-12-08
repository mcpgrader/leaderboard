"""scripts/stage.py: the batch TOML written for a plan entry, and the checks on the installed package."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import support
from support import plan_entry

import stage
from common import ANONYMOUS_PLACEHOLDER, USER_AGENT


def npm_entry(**overrides):
    fields = dict(kind="npm", package="@scope/pkg", version="1.2.3", integrity="sha512-good", url="")
    return plan_entry("srv-npm", **{**fields, **overrides})


def pypi_entry(**overrides):
    fields = dict(kind="pypi", package="Some-Pkg", version="2.0.0", integrity="sha256:ab", url="")
    return plan_entry("srv-py", **{**fields, **overrides})


class StageCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.pkg = Path(self._tmp.name) / "pkg"
        self.pkg.mkdir()

    def install_npm(self, package="@scope/pkg", version="1.2.3", bin="bin/run.js", lock_integrity="sha512-good", files=("bin/run.js",)):
        root = self.pkg / "node_modules" / package
        root.mkdir(parents=True)
        info = {"name": package, "version": version}
        if bin is not None:
            info["bin"] = bin
        (root / "package.json").write_text(json.dumps(info), encoding="utf-8")
        for name in files:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text("// js\n", encoding="utf-8")
        if lock_integrity is not None:
            (self.pkg / "node_modules" / ".package-lock.json").write_text(json.dumps(
                {"packages": {f"node_modules/{package}": {"integrity": lock_integrity}}}), encoding="utf-8")

    def install_pypi(self, dist="Some_Pkg-2.0.0.dist-info", version="2.0.0", scripts="[console_scripts]\nsome-pkg = some_pkg.cli:main\n"):
        info = self.pkg / dist
        info.mkdir()
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: Some-Pkg\nVersion: {version}\n", encoding="utf-8")
        if scripts is not None:
            (info / "entry_points.txt").write_text(scripts, encoding="utf-8")

    def build(self, entry, runtime="/pkg", python="python3"):
        return tomllib.loads(stage.build_config(entry, self.pkg, runtime, python))["server"][0]


class RemoteTest(StageCase):
    def test_remote_gets_the_identifying_user_agent_and_no_command(self):
        text = stage.build_config(plan_entry("srv-r"), self.pkg, "/pkg")
        server = tomllib.loads(text)["server"][0]
        self.assertEqual(server["name"], "srv-r")
        self.assertEqual(server["url"], "https://example.invalid/srv-r")
        self.assertEqual(server["user_agent"], USER_AGENT)
        self.assertIn("mcpgrader-leaderboard", server["user_agent"])
        self.assertNotIn("command", server)
        self.assertNotIn("env", server, "a remote has no environment to set")
        self.assertEqual(server["timeout"], stage.PROBE_TIMEOUT)
        self.assertEqual(server["args"], {"no_warmup": True})
        self.assertNotIn("header", text.lower(), "the User-Agent must not be sent as a credential header")

    def test_stdio_entries_get_no_user_agent(self):
        self.install_npm()
        self.assertNotIn("user_agent", self.build(npm_entry()))

    def test_remote_url_must_be_https(self):
        for url in ("http://example.invalid", "", None, "file:///etc/passwd"):
            with self.subTest(url=url):
                with self.assertRaisesRegex(stage.StageError, "invalid url"):
                    stage.build_config(plan_entry("srv-r", url=url), self.pkg, "/pkg")


class NpmTest(StageCase):
    def test_runs_the_installed_script_with_node_from_the_runtime_dir(self):
        self.install_npm()
        server = self.build(npm_entry(args=["--flag", "value with \"quotes\" and \\ and \n newline"]), runtime="/pkg")
        self.assertEqual(server["command"], ["node", "/pkg/node_modules/@scope/pkg/bin/run.js",
                                             "--flag", "value with \"quotes\" and \\ and \n newline"])
        self.assertNotIn("env", server)

    def test_runtime_dir_differs_from_host_dir(self):
        self.install_npm()
        server = self.build(npm_entry(), runtime="/somewhere/else")
        self.assertEqual(server["command"][1], "/somewhere/else/node_modules/@scope/pkg/bin/run.js")

    def test_never_goes_through_npx(self):
        self.install_npm()
        self.assertNotIn("npx", self.build(npm_entry())["command"])

    def test_env_combines_anonymous_placeholders_and_fixed_settings(self):
        self.install_npm()
        server = self.build(npm_entry(anonymous_env=["SOME_KEY"], env={"GIT_PYTHON_REFRESH": "quiet"}))
        self.assertEqual(server["env"], {"SOME_KEY": ANONYMOUS_PLACEHOLDER, "GIT_PYTHON_REFRESH": "quiet"})

    def test_bin_as_string_uses_the_unscoped_name(self):
        self.install_npm(bin="cli.js", files=("cli.js",))
        self.assertTrue(self.build(npm_entry())["command"][1].endswith("/@scope/pkg/cli.js"))

    def test_several_executables_need_a_bin_unless_one_matches_the_package_name(self):
        self.install_npm(bin={"other": "bin/other.js", "pkg": "bin/pkg.js"}, files=("bin/other.js", "bin/pkg.js"))
        self.assertTrue(self.build(npm_entry())["command"][1].endswith("bin/pkg.js"))
        self.assertTrue(self.build(npm_entry(bin="other"))["command"][1].endswith("bin/other.js"))
        with self.assertRaisesRegex(stage.StageError, "`bin: nope` is not one of the executables: other, pkg"):
            self.build(npm_entry(bin="nope"))

    def test_several_executables_without_a_match_is_an_error(self):
        self.install_npm(bin={"a": "bin/a.js", "b": "bin/b.js"}, files=("bin/a.js", "bin/b.js"))
        with self.assertRaisesRegex(stage.StageError, "the package has 2 executables; set `bin`"):
            self.build(npm_entry())

    def test_version_mismatch(self):
        self.install_npm(version="9.9.9")
        with self.assertRaisesRegex(stage.StageError, "installed version is not the pinned version"):
            self.build(npm_entry())

    def test_integrity_mismatch_with_the_install_lock(self):
        self.install_npm(lock_integrity="sha512-different")
        with self.assertRaisesRegex(stage.StageError, "does not match the pinned npm integrity"):
            self.build(npm_entry())

    def test_missing_lock_or_integrity_is_not_an_error(self):
        self.install_npm(lock_integrity=None)
        self.build(npm_entry())

    def test_script_outside_the_package_is_refused(self):
        self.install_npm(bin="../../../evil.js")
        (self.pkg / "evil.js").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(stage.StageError, "outside the package or missing"):
            self.build(npm_entry())

    def test_script_that_is_a_symlink_out_of_the_package_is_refused(self):
        self.install_npm(files=())
        outside = self.pkg / "outside.js"
        outside.write_text("x", encoding="utf-8")
        link = self.pkg / "node_modules" / "@scope" / "pkg" / "bin"
        link.mkdir()
        (link / "run.js").symlink_to(outside)
        with self.assertRaisesRegex(stage.StageError, "outside the package or missing"):
            self.build(npm_entry())

    def test_missing_script_package_json_or_bin(self):
        self.install_npm(files=())
        with self.assertRaisesRegex(stage.StageError, "outside the package or missing"):
            self.build(npm_entry())
        with self.assertRaisesRegex(stage.StageError, "cannot read the installed package.json"):
            self.build(npm_entry(package="not-installed"))
        self.pkg = self.pkg.parent / "pkg2"
        self.pkg.mkdir()
        self.install_npm(bin=None)
        with self.assertRaisesRegex(stage.StageError, "has no executable"):
            self.build(npm_entry())


class PypiTest(StageCase):
    def test_console_script_is_run_through_python_with_pythonpath(self):
        self.install_pypi()
        server = self.build(pypi_entry(args=["--x"]), runtime="/pkg", python="python")
        command = server["command"]
        self.assertEqual(command[:2], ["python", "-c"])
        self.assertEqual(command[3:], ["--x"])
        self.assertIn("importlib.import_module('some_pkg.cli')", command[2])
        self.assertIn("sys.argv[0] = 'some-pkg'", command[2])
        self.assertEqual(server["env"]["PYTHONPATH"], "/pkg")
        self.assertEqual(server["env"]["PYTHONDONTWRITEBYTECODE"], "1")

    def test_generated_code_is_valid_python(self):
        self.install_pypi()
        compile(self.build(pypi_entry())["command"][2], "<stage>", "exec")

    def test_dotted_attribute_entry_point_and_extras(self):
        self.install_pypi(scripts="[console_scripts]\nsome-pkg = some_pkg.cli:app.run [extra]\n")
        code = self.build(pypi_entry())["command"][2]
        self.assertIn("'app.run'.split('.')", code)

    def test_fixed_env_is_merged_before_pythonpath(self):
        self.install_pypi()
        env = self.build(pypi_entry(env={"GIT_PYTHON_REFRESH": "quiet"}, anonymous_env=["K"]))["env"]
        self.assertEqual(env["GIT_PYTHON_REFRESH"], "quiet")
        self.assertEqual(env["K"], ANONYMOUS_PLACEHOLDER)
        self.assertIn("PYTHONPATH", env)

    def test_version_mismatch(self):
        self.install_pypi(version="1.0.0")
        with self.assertRaisesRegex(stage.StageError, "installed version is not the pinned version"):
            self.build(pypi_entry())

    def test_missing_or_ambiguous_metadata(self):
        with self.assertRaisesRegex(stage.StageError, "cannot find the installed package metadata"):
            self.build(pypi_entry())
        self.install_pypi()
        self.install_pypi(dist="Some_Pkg-1.0.0.dist-info", version="1.0.0")
        with self.assertRaisesRegex(stage.StageError, "cannot find the installed package metadata"):
            self.build(pypi_entry())

    def test_no_console_scripts(self):
        self.install_pypi(scripts=None)
        with self.assertRaisesRegex(stage.StageError, "no console scripts"):
            self.build(pypi_entry())
        self.pkg = self.pkg.parent / "pkg2"
        self.pkg.mkdir()
        self.install_pypi(scripts="[other]\nx = y:z\n")
        with self.assertRaisesRegex(stage.StageError, "no console scripts"):
            self.build(pypi_entry())

    def test_unsupported_entry_point(self):
        self.install_pypi(scripts="[console_scripts]\nsome-pkg = not a module path\n")
        with self.assertRaisesRegex(stage.StageError, "unsupported console script entry point"):
            self.build(pypi_entry())

    def test_name_normalisation_finds_the_dist_info(self):
        self.install_pypi(dist="some_pkg-2.0.0.dist-info")
        self.build(pypi_entry(package="SOME.pkg"))


class CheckEntryTest(unittest.TestCase):
    def assert_refused(self, message, **overrides):
        base = npm_entry()
        base.update(overrides)
        with self.assertRaisesRegex(stage.StageError, message):
            stage.check_entry(base)

    def test_valid_entries_pass(self):
        stage.check_entry(npm_entry())
        stage.check_entry(pypi_entry())
        stage.check_entry(plan_entry("srv-r"))

    def test_each_invalid_field_has_its_own_error(self):
        cases = [
            ("invalid id", {"id": "Bad Id"}),
            ("invalid id", {"id": None}),
            ("invalid kind", {"kind": "docker"}),
            ("invalid package name", {"package": "x; rm -rf /"}),
            ("invalid package name", {"package": ""}),
            ("invalid version", {"version": "1.0 && echo"}),
            ("invalid version", {"version": ""}),
            ("invalid args", {"args": "--flag"}),
            ("invalid args", {"args": [1]}),
            ("invalid bin", {"bin": "../x"}),
            ("invalid anonymous_env", {"anonymous_env": ["lower"]}),
            ("invalid env", {"env": {"LD_PRELOAD": "x"}}),
            ("invalid env", {"env": {"GIT_PYTHON_REFRESH": "raise"}}),
            ("invalid env", {"env": ["GIT_PYTHON_REFRESH"]}),
        ]
        for message, override in cases:
            with self.subTest(override=override):
                self.assert_refused(message, **override)

    def test_pypi_names_are_checked_with_the_pypi_rule(self):
        with self.assertRaisesRegex(stage.StageError, "invalid package name"):
            stage.check_entry(pypi_entry(package="bad name"))

    def test_build_config_checks_the_entry_first(self):
        with self.assertRaisesRegex(stage.StageError, "invalid version"):
            stage.build_config(npm_entry(version="bad version"), Path("/nonexistent"), "/pkg")


class CommandLineTest(StageCase):
    def run_main(self, entry):
        entry_file = Path(self._tmp.name) / "entry.json"
        entry_file.write_text(json.dumps(entry), encoding="utf-8")
        out = Path(self._tmp.name) / "one.toml"
        argv = ["stage.py", "--entry", str(entry_file), "--pkg-dir", str(self.pkg), "--out", str(out)]
        err = io.StringIO()
        with mock.patch("sys.argv", argv), contextlib.redirect_stderr(err):
            code = stage.main()
        return code, out, err.getvalue()

    def test_writes_the_toml(self):
        code, out, _ = self.run_main(plan_entry("srv-r"))
        self.assertEqual(code, 0)
        self.assertEqual(tomllib.loads(out.read_text(encoding="utf-8"))["server"][0]["name"], "srv-r")

    def test_a_stage_error_exits_1_and_writes_nothing(self):
        code, out, err = self.run_main(npm_entry())
        self.assertEqual(code, 1)
        self.assertIn("error: cannot read the installed package.json", err)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
