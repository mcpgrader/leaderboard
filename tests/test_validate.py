"""scripts/validate.py: schema errors, top-level settings, the env allowlist and the --base review summary."""

from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support
from support import dump_servers, server_row

import validate


class ValidateCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def write(self, name: str, text: str) -> str:
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def run_validate(self, rows=None, text=None, base_rows=None, summary=False, **top):
        """Run main() in process. Returns (exit code, stdout, stderr, job summary text)."""
        args = ["validate.py", self.write("servers.yaml", text if text is not None else dump_servers(rows, **top))]
        if base_rows is not None:
            args += ["--base", self.write("base.yaml", dump_servers(base_rows))]
        env = {k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY"}
        summary_path = self.root / "summary.md"
        if summary:
            env["GITHUB_STEP_SUMMARY"] = str(summary_path)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", args), mock.patch.dict(os.environ, env, clear=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = validate.main()
        text_summary = summary_path.read_text(encoding="utf-8") if summary_path.is_file() else ""
        return code, out.getvalue(), err.getvalue(), text_summary

    def assert_valid(self, **kwargs):
        code, out, err, _ = self.run_validate(**kwargs)
        self.assertEqual(code, 0, err)
        return out

    def assert_invalid(self, expected: str, **kwargs):
        """Exit 1 with a problem line containing `expected`."""
        code, _, err, _ = self.run_validate(**kwargs)
        self.assertEqual(code, 1, f"expected a validation failure, stderr was: {err!r}")
        self.assertIn(expected, err)
        return err


class EntrySchemaTest(ValidateCase):
    def test_valid_file_passes_and_counts_rows(self):
        out = self.assert_valid(rows=[server_row("srv-a"), server_row("srv-b", "requires-login")])
        self.assertIn("ok: 2 rows, 0 variants, 1 graded, 1 requires-login", out)

    def test_missing_required_field(self):
        row = server_row("srv-a")
        del row["maintainer"]
        self.assert_invalid("srv-a: missing required field `maintainer`", rows=[row])

    def test_unknown_field_and_state_fields_are_rejected_with_a_hint(self):
        err = self.assert_invalid("srv-a: unknown field `colour`", rows=[server_row("srv-a", colour="red", last_checked="2026-01-01")])
        self.assertIn("unknown field `last_checked` (state lives on the data branch)", err)

    def test_bad_id_forms(self):
        for ident in ("Srv-A", "srv--a", "-srv", "srv_a", "a" * 61):
            with self.subTest(ident=ident):
                self.assert_invalid("id must match a-z0-9 with single dashes", rows=[server_row(ident)])

    def test_duplicate_ids(self):
        rows = [server_row("srv-a"), server_row("srv-a", launch={"url": "https://example.invalid/other"})]
        self.assert_invalid("srv-a: duplicate id (also servers[0])", rows=rows)

    def test_duplicate_launch_target_in_two_rows(self):
        rows = [server_row("srv-a"), server_row("srv-b", launch={"url": "https://example.invalid/srv-a/"})]
        self.assert_invalid("srv-b: launch url `https://example.invalid/srv-a` is already used by `srv-a`", rows=rows)

    def test_duplicate_yaml_key_is_a_file_error(self):
        text = "servers:\n- id: a\n  id: b\n"
        code, _, err, _ = self.run_validate(text=text)
        self.assertEqual(code, 1)
        self.assertIn("duplicate key 'id'", err)

    def test_file_without_servers_list(self):
        code, _, err, _ = self.run_validate(text="min_public_grade: D\n")
        self.assertEqual(code, 1)
        self.assertIn("expected a top-level `servers:` list", err)

    def test_enum_fields(self):
        cases = {
            "transport must be stdio or remote": {"transport": "pipe"},
            "auth must be none, api-key or oauth": {"auth": "basic"},
            "mode must be graded or requires-login": {"mode": "probe"},
        }
        for expected, override in cases.items():
            with self.subTest(expected=expected):
                self.assert_invalid(expected, rows=[server_row("srv-a", **override)])

    def test_launch_must_match_transport(self):
        self.assert_invalid("a remote server must launch with `url`", rows=[
            server_row("srv-a", launch={"npm": "some-package"})])
        self.assert_invalid("a stdio server must launch with npm, pypi or docker", rows=[
            server_row("srv-a", transport="stdio", launch={"url": "https://example.invalid/x"})])

    def test_launch_shapes(self):
        self.assert_invalid("launch must have exactly one key", rows=[server_row("srv-a", launch={"url": "https://e.invalid", "npm": "x"})])
        self.assert_invalid("is not one of npm, pypi, docker, url", rows=[server_row("srv-a", launch={"git": "x"})])
        self.assert_invalid("launch.url must be an https URL", rows=[server_row("srv-a", launch={"url": "http://example.invalid"})])
        self.assert_invalid("launch.url must not contain userinfo", rows=[server_row("srv-a", launch={"url": "https://user@example.invalid/x"})])
        self.assert_invalid("is not a valid npm package name", rows=[server_row(
            "srv-a", transport="stdio", launch={"npm": "Bad Name"})])

    def test_auth_mode_rules(self):
        self.assert_invalid("an oauth server cannot be graded", rows=[server_row("srv-a", auth="oauth")])
        self.assert_invalid("a server with auth none is graded", rows=[server_row("srv-a", "requires-login", auth="none")])
        self.assert_invalid("a docker server is listed, not run", rows=[server_row(
            "srv-a", transport="stdio", launch={"docker": "example/image:1"}, auth="api-key")])

    def test_remote_takes_no_args(self):
        self.assert_invalid("a remote server takes no args", rows=[server_row("srv-a", args=["--x"])])

    def test_opted_out_and_paused_rules(self):
        self.assert_invalid("opted_out requires enabled: false", rows=[server_row("srv-a", opted_out=True)])
        self.assert_invalid("enabled: false needs a paused_reason", rows=[server_row("srv-a", enabled=False)])
        self.assert_invalid("paused_reason requires enabled: false", rows=[server_row("srv-a", paused_reason="x")])
        self.assert_valid(rows=[server_row("srv-a", enabled=False, opted_out=True)])
        self.assert_valid(rows=[server_row("srv-a", enabled=False, paused_reason="Paused for a fix")])

    def test_network_and_install_scripts_only_for_stdio(self):
        self.assert_invalid("network only applies to stdio servers", rows=[server_row("srv-a", network=True)])
        self.assert_invalid("install_scripts only applies to stdio servers", rows=[server_row("srv-a", install_scripts=True)])

    def test_secret_like_values_are_rejected(self):
        self.assert_invalid("looks like a secret or credential", rows=[server_row(
            "srv-a", transport="stdio", launch={"npm": "some-package"}, args=["--token", "ghp_" + "a" * 30])])
        self.assert_invalid("looks like a secret or credential", rows=[server_row(
            "srv-a", popularity={"score": 1, "evidence": "Bearer " + "x" * 30})])

    def test_popularity_rules(self):
        self.assert_invalid("popularity.score must be a number", rows=[server_row("srv-a", popularity={"score": "high", "evidence": "x"})])
        self.assert_invalid("unknown popularity field `rank`", rows=[server_row("srv-a", popularity={"score": 1, "evidence": "x", "rank": 1})])

    def test_variants(self):
        variant = {"id": "local", "transport": "stdio", "launch": {"npm": "local-package"}, "args": [], "auth": "none"}
        self.assert_valid(rows=[server_row("srv-a", variants=[variant])])
        self.assert_invalid("duplicate variant id `local`", rows=[server_row(
            "srv-a", variants=[variant, dict(variant, launch={"npm": "other-package"})])])
        self.assert_invalid("unknown variant field `extra`", rows=[server_row("srv-a", variants=[dict(variant, extra=1)])])
        self.assert_invalid("variants must be a non-empty list", rows=[server_row("srv-a", variants=[])])


class FieldRulesTest(ValidateCase):
    def stdio(self, **overrides):
        return server_row("srv-a", **{"transport": "stdio", "launch": {"npm": "some-package"}, **overrides})

    def test_invalid_values_each_name_their_field(self):
        variant = {"id": "local", "transport": "stdio", "launch": {"npm": "local-package"}, "args": [], "auth": "none"}
        cases = [
            ("launch.pypi `bad name` is not a valid PyPI project name", self.stdio(launch={"pypi": "bad name"})),
            ("launch.docker `Bad Image` is not a valid image name", self.stdio(launch={"docker": "Bad Image"}, auth="api-key", mode="requires-login")),
            ("launch.npm must be a non-empty string", self.stdio(launch={"npm": ""})),
            ("launch must have exactly one key", server_row("srv-a", launch="https://example.invalid")),
            ("args must be a list of strings", self.stdio(args="--flag")),
            ("args[1] has control characters or is too long", self.stdio(args=["ok", "bad\x07arg"])),
            ("args[0] has control characters or is too long", self.stdio(args=["x" * 301])),
            ("auth_env must be a list of environment variable names", self.stdio(auth="api-key", auth_env=["lower"])),
            ("auth_env must be empty when auth is none", self.stdio(auth_env=["SOME_KEY"])),
            ("official must be true or false", server_row("srv-a", official="yes")),
            ("category must be a lowercase slug", server_row("srv-a", category="Not A Slug")),
            ("name must be a non-empty string", server_row("srv-a", name=" padded ")),
            ("homepage must be an https URL", server_row("srv-a", homepage="http://example.invalid")),
            ("repo must be an https URL", server_row("srv-a", repo="git://example.invalid/x")),
            ("vendor must be a lowercase slug", server_row("srv-a", vendor="Vendor X")),
            ("enabled must be true or false", server_row("srv-a", enabled="yes")),
            ("paused_reason must be a short non-empty string", server_row("srv-a", enabled=False, paused_reason="")),
            ("bin must be an executable name", self.stdio(bin="../x")),
            ("bin only applies to npm and pypi servers", server_row("srv-a", bin="tool")),
            ("anonymous_env must be a list of environment variable names", self.stdio(auth="api-key", anonymous_env="KEY")),
            ("anonymous_env only applies to graded servers that need credentials", self.stdio(anonymous_env=["SOME_KEY"])),
            ("popularity must be a mapping", server_row("srv-a", popularity=5)),
            ("popularity.evidence must be a non-empty string", server_row("srv-a", popularity={"score": 1, "evidence": ""})),
            ("variants[0]: must be a mapping", server_row("srv-a", variants=["x"])),
            ("variants[0]: missing required field `launch`", server_row("srv-a", variants=[{k: v for k, v in variant.items() if k != "launch"}])),
            ("variants[0]: id must match a-z0-9 with single dashes", server_row("srv-a", variants=[dict(variant, id="Bad Id")])),
            ("variants[0]: transport must be stdio or remote", server_row("srv-a", variants=[dict(variant, transport="pipe")])),
            ("variants[0]: auth must be none, api-key or oauth", server_row("srv-a", variants=[dict(variant, auth="basic")])),
            ("variants[0]: a stdio server must launch with npm, pypi or docker", server_row("srv-a", variants=[dict(variant, launch={"url": "https://e.invalid/x"})])),
        ]
        for expected, row in cases:
            with self.subTest(expected=expected):
                self.assert_invalid(expected, rows=[row])

    def test_rows_that_are_not_mappings(self):
        self.assert_invalid("servers[0]: must be a mapping", rows=["just a string"])

    def test_token_like_launch_values_are_rejected_but_package_names_are_not(self):
        self.assert_invalid("looks like a secret or credential", rows=[self.stdio(args=["A" * 40])])
        self.assert_invalid("looks like a secret or credential", rows=[server_row("srv-a", homepage="https://user:pass@example.invalid/x")])
        self.assert_valid(rows=[self.stdio(launch={"npm": "a" * 40 + "-server"})])

    def test_a_valid_row_with_every_optional_field(self):
        row = self.stdio(vendor="vendor-x", repo="https://example.invalid/repo", bin="tool", network=True, install_scripts=True,
                         auth="api-key", auth_env=["SOME_KEY"], anonymous_env=["SOME_KEY"], env={"GIT_PYTHON_REFRESH": "quiet"},
                         variants=[{"id": "remote", "name": "Remote", "transport": "remote", "launch": {"url": "https://example.invalid/mcp"},
                                    "args": [], "auth": "oauth", "auth_env": ["TOKEN"]}])
        self.assert_valid(rows=[row])


class EnvAllowlistTest(ValidateCase):
    def stdio(self, **overrides):
        return server_row("srv-a", transport="stdio", launch={"npm": "some-package"}, **overrides)

    def test_allowed_name_and_value_pass(self):
        self.assert_valid(rows=[self.stdio(env={"GIT_PYTHON_REFRESH": "quiet"})])

    def test_unlisted_name_is_rejected_with_the_way_to_add_it(self):
        err = self.assert_invalid("env name `LD_PRELOAD`", rows=[self.stdio(env={"LD_PRELOAD": "/tmp/x.so"})])
        self.assertIn("not in ENV_ALLOWED in scripts/common.py", err)

    def test_unlisted_value_for_a_listed_name_is_rejected(self):
        self.assert_invalid("env `GIT_PYTHON_REFRESH`: allowed values: quiet", rows=[self.stdio(env={"GIT_PYTHON_REFRESH": "raise"})])

    def test_non_string_value_is_rejected(self):
        self.assert_invalid("env `GIT_PYTHON_REFRESH`: allowed values", rows=[self.stdio(env={"GIT_PYTHON_REFRESH": True})])

    def test_env_must_be_a_non_empty_mapping(self):
        self.assert_invalid("env must be a non-empty mapping", rows=[self.stdio(env={})])
        self.assert_invalid("env must be a non-empty mapping", rows=[self.stdio(env=["GIT_PYTHON_REFRESH"])])

    def test_env_only_for_graded_stdio(self):
        self.assert_invalid("env only applies to graded stdio servers", rows=[
            server_row("srv-a", env={"GIT_PYTHON_REFRESH": "quiet"})])
        self.assert_invalid("env only applies to graded stdio servers", rows=[
            self.stdio(env={"GIT_PYTHON_REFRESH": "quiet"}, mode="requires-login", auth="api-key")])


FIXTURE = Path(__file__).resolve().parent / "fixtures" / "servers_cli.yaml"
RELEASE = {
    "version": "1.2.3",
    "url": "https://github.com/example/tool/releases/download/v1.2.3/tool.tar.gz",
    "sha256": "a" * 64,
    "archive": "tar.gz",
    "bin_path": "tool/bin/tool",
}


def cli_row(ident="cli-a", **overrides):
    row = server_row(ident, kind="cli")
    del row["transport"]
    row["launch"] = {"npm": "some-cli"}
    row.update(overrides)
    return row


class CliRowsTest(ValidateCase):
    def release(self, **overrides):
        return cli_row(launch={"release": {**RELEASE, **overrides}})

    def test_fixture_with_every_launch_form_is_valid(self):
        code, out, err, _ = self.run_validate(text=FIXTURE.read_text(encoding="utf-8"))
        self.assertEqual(code, 0, err)
        self.assertIn("4 rows", out)

    def test_each_launch_form_is_valid(self):
        for launch in ({"npm": "some-cli"}, {"pypi": "some-cli"}, {"release": RELEASE}, {"image": "node"}):
            with self.subTest(launch=launch):
                self.assert_valid(rows=[cli_row(launch=launch)])

    def test_release_hosts(self):
        base = "https://github.com/example/tool/releases/download/v1/tool.zip"
        for url in (base, "https://dl.k8s.io/release/v1.30.0/bin/linux/amd64/kubectl",
                    "https://static.rust-lang.org/dist/x.tar.xz", "https://get.helm.sh/helm-v3.15.0-linux-amd64.tar.gz", "https://download.docker.com/linux/static/stable/x.tgz"):
            with self.subTest(url=url):
                self.assert_valid(rows=[self.release(url=url)])
        bad = {
            "launch.release.url host must be github.com or one of": "https://example.com/tool.tar.gz",
            "launch.release.url must be an https URL": "http://github.com/example/tool/releases/download/v1/tool.zip",
            "launch.release.url on github.com must be": "https://github.com/example/tool/archive/v1.zip",
            "launch.release.url must not contain userinfo": "https://user@github.com/example/tool/releases/download/v1/t.zip",
            "launch.release.url must not name a port": "https://github.com:8443/example/tool/releases/download/v1/t.zip",
            "launch.release.url must not have empty or dot path segments": "https://github.com/example/tool/releases/download/../t.zip",
            "launch.release.url host must be": "https://dl.k8s.io.evil.invalid/x",
        }
        for expected, url in bad.items():
            with self.subTest(expected=expected):
                self.assert_invalid(expected, rows=[self.release(url=url)])

    def test_release_fields(self):
        cases = {
            "launch.release.sha256 must be 64 hex characters": self.release(sha256="abc"),
            "launch.release.version is not a valid version": self.release(version="latest now"),
            "launch.release.archive must be one of": self.release(archive="rar"),
            "launch.release.bin_path must be a relative path": self.release(bin_path="../tool"),
            "launch.release.bin_path must be a relative path ": self.release(bin_path="a/../tool"),
            "launch.release.bin_path must be a relative path  ": self.release(bin_path="/usr/bin/tool"),
            "unknown launch.release field `extra`": self.release(extra="x"),
            "launch.release must be a mapping": cli_row(launch={"release": "https://github.com/a/b"}),
        }
        for expected, row in cases.items():
            with self.subTest(expected=expected):
                self.assert_invalid(expected.strip(), rows=[row])
        missing = dict(RELEASE)
        del missing["sha256"]
        self.assert_invalid("launch.release is missing `sha256`", rows=[cli_row(launch={"release": missing})])

    def test_image_must_be_a_key_in_images_json(self):
        self.assert_invalid("launch.image `nope` is not a key in scripts/images.json", rows=[cli_row(launch={"image": "nope"})])

    def test_launch_keys_for_a_cli(self):
        self.assert_invalid("is not one of npm, pypi, release, image for a CLI", rows=[cli_row(launch={"url": "https://example.invalid/x"})])
        self.assert_invalid("is not one of npm, pypi, release, image for a CLI", rows=[cli_row(launch={"docker": "x/y:1"})])
        self.assert_invalid("launch must have exactly one key", rows=[cli_row(launch={"npm": "a-cli", "pypi": "a-cli"})])

    def test_rows_that_a_cli_cannot_have(self):
        cases = {
            "a CLI has no transport": cli_row(transport="stdio"),
            "a CLI is graded offline: network cannot be true": cli_row(network=True),
            "a CLI has no `install_scripts`": cli_row(install_scripts=False),
            "a CLI has no `anonymous_env`": cli_row(anonymous_env=["SOME_KEY"]),
            "a CLI has no `variants`": cli_row(variants=[]),
            "a CLI has auth none": cli_row(auth="api-key"),
            "a CLI is graded: use mode graded": cli_row(mode="requires-login", auth="none"),
            "kind must be mcp or cli": server_row("cli-a", kind="tool"),
        }
        for expected, row in cases.items():
            with self.subTest(expected=expected):
                self.assert_invalid(expected, rows=[row])

    def test_network_false_and_args_prefix_are_fine(self):
        self.assert_valid(rows=[cli_row(network=False, args=["python3", "-m", "pip"], launch={"image": "python"})])
        self.assert_invalid("args[0] has control characters", rows=[cli_row(args=["bad\x07"])])

    def test_env_on_a_cli_uses_the_allowlist(self):
        quiet = {"GH_NO_UPDATE_NOTIFIER": "1", "DO_NOT_TRACK": "1", "NO_UPDATE_NOTIFIER": "1",
                 "CHECKPOINT_DISABLE": "1", "DOCKER_CLI_HINTS": "false", "DENO_NO_UPDATE_CHECK": "1"}
        self.assert_valid(rows=[cli_row(env=quiet)])
        self.assert_invalid("env `DOCKER_CLI_HINTS`: allowed values: false", rows=[cli_row(env={"DOCKER_CLI_HINTS": "true"})])
        self.assert_invalid("env name `LD_PRELOAD`", rows=[cli_row(env={"LD_PRELOAD": "x"})])

    def test_ids_are_unique_across_both_kinds(self):
        self.assert_invalid("duplicate id", rows=[server_row("same-id"), cli_row("same-id")])

    def test_the_same_image_may_back_two_cli_rows(self):
        self.assert_valid(rows=[cli_row("cli-a", launch={"image": "python"}), cli_row("cli-b", launch={"image": "python"})])

    def test_base_comparison_handles_release_rows(self):
        rows = [self.release()]
        code, _, err, _ = self.run_validate(rows=rows, base_rows=rows)
        self.assertEqual(code, 0, err)

    def test_cli_public_must_be_a_bool(self):
        self.assert_valid(rows=[server_row("srv-a")], cli_public=True)
        self.assert_valid(rows=[server_row("srv-a")], cli_public=False)
        for value in ("yes", 1, None):
            with self.subTest(value=value):
                self.assert_invalid("cli_public must be true or false", rows=[server_row("srv-a")], cli_public=value)


class TopLevelSettingsTest(ValidateCase):
    rows = [server_row("srv-a"), server_row("srv-b")]

    def test_valid_settings_pass(self):
        self.assert_valid(rows=self.rows, min_public_grade="C", public_set="demo", demo_max=3, demo_min_grade="B",
                          demo_exclude={"srv-b": "Not cleared"})

    def test_bad_min_public_grade(self):
        for value in ("G", "a", "AB", "", 5, None, ["A"]):
            with self.subTest(value=value):
                self.assert_invalid("min_public_grade: min_public_grade must be one of A, B, C, D, F",
                                    rows=self.rows, min_public_grade=value)

    def test_bad_demo_min_grade(self):
        for value in ("G", "a", 1, None):
            with self.subTest(value=value):
                self.assert_invalid("public_set: demo_min_grade must be one of A, B, C, D, F",
                                    rows=self.rows, public_set="demo", demo_min_grade=value)

    def test_bad_public_set(self):
        for value in ("both", "DEMO", True, None):
            with self.subTest(value=value):
                self.assert_invalid("public_set: public_set must be one of demo, full", rows=self.rows, public_set=value)

    def test_demo_max_out_of_range_or_not_an_int(self):
        for value in (0, -1, 1.5, "10", True, None, [3]):
            with self.subTest(value=value):
                self.assert_invalid("demo_max must be a whole number of at least 1", rows=self.rows, demo_max=value)

    def test_bad_grace_days(self):
        for value in (-1, 15, 1.5, "3", True, None, [3]):
            with self.subTest(value=value):
                self.assert_invalid("grace_days must be a whole number from 0 to 14", rows=self.rows, grace_days=value)

    def test_grace_days_bounds_are_accepted(self):
        for value in (0, 3, 14):
            with self.subTest(value=value):
                self.assert_valid(rows=self.rows, public_set="demo", grace_days=value)

    def test_demo_max_of_one_is_accepted(self):
        self.assert_valid(rows=self.rows, demo_max=1)

    def test_demo_exclude_with_unknown_id(self):
        err = self.assert_invalid("demo_exclude: ghost is not an id in servers", rows=self.rows, demo_exclude={"ghost": "Reason"})
        self.assertNotIn("srv-a", err.split("demo_exclude")[0], "an unrelated id must not be blamed")

    def test_demo_exclude_shape_errors(self):
        self.assert_invalid("demo_exclude must be a mapping of id to reason", rows=self.rows, demo_exclude=["srv-a"])
        self.assert_invalid("needs a reason", rows=self.rows, demo_exclude={"srv-a": "  "})
        self.assert_invalid("needs a reason", rows=self.rows, demo_exclude={"srv-a": None})
        self.assert_invalid("has an invalid id", rows=self.rows, demo_exclude={"Not An Id": "reason"})

    def test_each_bad_setting_is_reported_once_alongside_row_errors(self):
        bad_row = server_row("srv-a")
        del bad_row["name"]
        _, _, err, _ = self.run_validate(rows=[bad_row], min_public_grade="Z", demo_max=0, public_set="demo")
        self.assertIn("min_public_grade must be one of", err)
        self.assertIn("demo_max must be a whole number", err)
        self.assertIn("missing required field `name`", err)
        self.assertIn("problem(s) in", err)


class BaseComparisonTest(ValidateCase):
    def stdio(self, ident="srv-a", **overrides):
        return server_row(ident, transport="stdio", launch={"npm": f"{ident}-package"}, **overrides)

    def test_network_change_is_listed_in_stdout_and_job_summary(self):
        code, out, _, summary = self.run_validate(
            rows=[self.stdio(network=True)], base_rows=[self.stdio()], summary=True)
        self.assertEqual(code, 0)
        line = "- `srv-a`: `network` changed to `true`. Review before merging."
        self.assertIn(line, out)
        self.assertIn(line, summary)
        self.assertIn("### Changes that need a careful review", summary)

    def test_install_scripts_turned_off_is_reported_as_false(self):
        _, out, _, _ = self.run_validate(rows=[self.stdio()], base_rows=[self.stdio(install_scripts=True)])
        self.assertIn("`install_scripts` changed to `false`", out)

    def test_new_row_with_network_true_is_reported(self):
        _, out, _, _ = self.run_validate(rows=[self.stdio("srv-b", network=True)], base_rows=[])
        self.assertIn("`srv-b`: `network` changed to `true`", out)

    def test_unchanged_flags_produce_no_summary(self):
        code, out, _, summary = self.run_validate(
            rows=[self.stdio(network=True)], base_rows=[self.stdio(network=True)], summary=True)
        self.assertEqual(code, 0)
        self.assertNotIn("careful review", out)
        self.assertEqual(summary, "")

    def test_explicit_false_is_the_same_as_absent(self):
        _, out, _, _ = self.run_validate(rows=[self.stdio(network=False)], base_rows=[self.stdio()])
        self.assertNotIn("careful review", out)

    def test_env_change_is_reported(self):
        _, out, _, _ = self.run_validate(
            rows=[self.stdio(env={"GIT_PYTHON_REFRESH": "quiet"})], base_rows=[self.stdio()])
        self.assertIn("`srv-a`: `env` changed to `{'GIT_PYTHON_REFRESH': 'quiet'}`", out)

    def test_removing_an_opted_out_entry_fails(self):
        base = [server_row("srv-gone", enabled=False, opted_out=True)]
        self.assert_invalid("srv-gone: this entry opted out and must stay", rows=[server_row("srv-a")], base_rows=base)

    def test_opted_out_entry_that_is_re_enabled_fails(self):
        base = [server_row("srv-a", enabled=False, opted_out=True)]
        self.assert_invalid("must stay as enabled: false, opted_out: true", rows=[server_row("srv-a")], base_rows=base)

    def test_re_adding_the_url_of_an_opted_out_entry_under_a_new_id_fails(self):
        base = [server_row("srv-old", enabled=False, opted_out=True, launch={"url": "https://example.invalid/shared"})]
        rows = [server_row("srv-old", enabled=False, opted_out=True, launch={"url": "https://example.invalid/shared"}),
                server_row("srv-new", launch={"url": "https://example.invalid/shared"})]
        err = self.assert_invalid("srv-new: re-adds the package or URL of opted-out entry `srv-old`", rows=rows, base_rows=base)
        self.assertIn("already used by", err, "the plain duplicate check also fires")

    def test_a_malformed_row_is_reported_not_a_crash_when_the_base_has_an_opted_out_entry(self):
        base = [server_row("srv-old", enabled=False, opted_out=True)]
        broken = server_row("srv-new")
        del broken["launch"]
        err = self.assert_invalid("srv-new: missing required field `launch`", rows=[server_row("srv-old", enabled=False, opted_out=True), broken],
                                  base_rows=base)
        self.assertNotIn("Traceback", err)

    def test_kept_opted_out_entry_passes(self):
        row = server_row("srv-a", enabled=False, opted_out=True)
        self.assert_valid(rows=[row], base_rows=[row])

    def test_unreadable_base_file_is_an_error(self):
        args = ["validate.py", self.write("servers.yaml", dump_servers([server_row("srv-a")])), "--base", str(self.root / "missing.yaml")]
        err = io.StringIO()
        with mock.patch("sys.argv", args), contextlib.redirect_stderr(err):
            self.assertEqual(validate.main(), 1)
        self.assertIn("cannot read base file", err.getvalue())


class RepositoryFileTest(unittest.TestCase):
    def test_servers_yaml_in_the_repository_is_valid(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", ["validate.py", str(support.REPO / "servers.yaml")]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = validate.main()
        self.assertEqual(code, 0, err.getvalue())


class HelperTest(unittest.TestCase):
    def test_https_url(self):
        self.assertIsNone(validate.https_url("https://example.invalid/x"))
        self.assertIsNone(validate.https_url("https://example.invalid/x?a=1", allow_query=True))
        self.assertEqual(validate.https_url("https://example.invalid/x?a=1"), "must not contain a query string or fragment")
        self.assertEqual(validate.https_url("ftp://example.invalid"), "must be an https URL")
        self.assertEqual(validate.https_url(5), "must be a string")
        self.assertEqual(validate.https_url("https://[::1"), "is not a URL")


if __name__ == "__main__":
    unittest.main()
