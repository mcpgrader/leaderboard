"""scripts/plan.py: which servers are planned, and how versions are pinned. No network: fetch_json is patched."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

import support
from support import cli_row, dump_servers, server_row

import plan


def npm_row(ident, package=None, **overrides):
    return server_row(ident, transport="stdio", launch={"npm": package or f"{ident}-pkg"}, **overrides)


def pypi_row(ident, package=None, **overrides):
    return server_row(ident, transport="stdio", launch={"pypi": package or f"{ident}-pkg"}, **overrides)


class Registry:
    """A fake registry: URL -> JSON document, recording every URL asked for."""

    def __init__(self, documents=None):
        self.documents = documents or {}
        self.requested: list[str] = []

    def __call__(self, url):
        self.requested.append(url)
        for prefix, document in self.documents.items():
            if url.startswith(prefix):
                if isinstance(document, Exception):
                    raise document
                return document
        raise AssertionError(f"unexpected registry request: {url}")


NPM_OK = {"version": "1.2.3", "dist": {"integrity": "sha512-abc"}}
PYPI_OK = {"info": {"version": "2.0.0"}, "urls": [
    {"packagetype": "sdist", "digests": {"sha256": "ffff"}},
    {"packagetype": "bdist_wheel", "yanked": True, "digests": {"sha256": "yanked"}},
    {"packagetype": "bdist_wheel", "digests": {"sha256": "abcd"}},
]}


class PlanCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.registry = Registry({"https://registry.npmjs.org/": NPM_OK, "https://pypi.org/pypi/": PYPI_OK})
        patcher = mock.patch.object(plan, "fetch_json", self.registry)
        patcher.start()
        self.addCleanup(patcher.stop)
        # Any attempt to reach the network past fetch_json is a bug in the test.
        guard = mock.patch("urllib.request.urlopen", side_effect=AssertionError("network access"))
        guard.start()
        self.addCleanup(guard.stop)

    def run_plan(self, rows, *args, base_rows=None, **top):
        servers = self.root / "servers.yaml"
        servers.write_text(dump_servers(rows, **top), encoding="utf-8")
        out = self.root / "plan.json"
        argv = ["--servers", str(servers), "--out", str(out), *args]
        if base_rows is not None:
            base = self.root / "base.yaml"
            base.write_text(dump_servers(base_rows), encoding="utf-8")
            argv += ["--changed-from", str(base)]
        stdout, stderr = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", ["plan.py", *argv]), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = plan.main()
        result = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else None
        return code, result, stdout.getvalue(), stderr.getvalue()

    def planned(self, rows, *args, **kwargs):
        code, result, _, err = self.run_plan(rows, *args, **kwargs)
        self.assertEqual(code, 0, err)
        return [e["id"] for e in result["entries"]]


class SelectionTest(PlanCase):
    def test_default_plans_every_enabled_graded_server_in_file_order(self):
        rows = [server_row("srv-b"), server_row("srv-a"), server_row("srv-c")]
        self.assertEqual(self.planned(rows), ["srv-b", "srv-a", "srv-c"])

    def test_ids_selects_only_those_in_the_given_order(self):
        rows = [server_row("srv-a"), server_row("srv-b"), server_row("srv-c")]
        self.assertEqual(self.planned(rows, "--ids", "srv-c,srv-a"), ["srv-c", "srv-a"])

    def test_ids_tolerates_spaces_blanks_and_repeats(self):
        rows = [server_row("srv-a"), server_row("srv-b")]
        self.assertEqual(self.planned(rows, "--ids", " srv-b , ,srv-b,srv-a,"), ["srv-b", "srv-a"])

    def test_empty_ids_means_everything(self):
        rows = [server_row("srv-a"), server_row("srv-b")]
        self.assertEqual(self.planned(rows, "--ids", ""), ["srv-a", "srv-b"])

    def test_unknown_id_is_an_error_and_writes_no_plan(self):
        code, result, _, err = self.run_plan([server_row("srv-a")], "--ids", "srv-a,ghost")
        self.assertEqual(code, 1)
        self.assertIn("unknown id `ghost`", err)
        self.assertIsNone(result)

    def test_malformed_id_is_an_error(self):
        code, _, _, err = self.run_plan([server_row("srv-a")], "--ids", "../etc/passwd")
        self.assertEqual(code, 1)
        self.assertIn("unknown id", err)

    def test_paused_opted_out_and_requires_login_are_not_planned(self):
        rows = [
            server_row("srv-ok"),
            server_row("srv-paused", enabled=False, paused_reason="Paused"),
            server_row("srv-out", enabled=False, opted_out=True),
            server_row("srv-login", "requires-login"),
        ]
        self.assertEqual(self.planned(rows), ["srv-ok"])
        self.assertEqual(self.planned(rows, "--ids", "srv-paused,srv-out,srv-login,srv-ok"), ["srv-ok"],
                         "naming a server in --ids must not override its state")

    def test_cli_rows_are_planned_with_a_subject_and_mcp_rows_too(self):
        rows = [server_row("srv-a"), cli_row("cli-a")]
        self.assertEqual(self.planned(rows, cli_public=True), ["srv-a", "cli-a"])
        self.assertEqual(self.planned(rows, "--ids", "cli-a", cli_public=True), ["cli-a"])
        _, result, _, _ = self.run_plan(rows, cli_public=True)
        self.assertEqual({e["id"]: e["subject"] for e in result["entries"]}, {"srv-a": "mcp", "cli-a": "cli"})

    def test_cli_rows_are_not_planned_while_cli_public_is_false(self):
        rows = [server_row("srv-a"), cli_row("cli-a")]
        for top in ({}, {"cli_public": False}):
            self.assertEqual(self.planned(rows, **top), ["srv-a"])
            self.assertEqual(self.planned(rows, "--ids", "cli-a,srv-a", **top), ["srv-a"])
        self.assertEqual(self.registry.requested, [], "a withheld CLI must not be looked up")

    def test_disabled_and_excluded_cli_rows_are_not_planned(self):
        rows = [cli_row("cli-a", enabled=False, paused_reason="x"), cli_row("cli-b"), cli_row("cli-c")]
        self.assertEqual(self.planned(rows, public_set="demo", demo_exclude={"cli-c": "terms"}, cli_public=True), ["cli-b"])

    def test_docker_launch_is_not_planned(self):
        rows = [server_row("srv-docker", "requires-login", transport="stdio", launch={"docker": "example/img:1"}, auth="api-key"),
                server_row("srv-docker-graded", transport="stdio", launch={"docker": "example/img:2"}, auth="api-key")]
        self.assertEqual(self.planned(rows), [])
        self.assertEqual(self.registry.requested, [])

    def test_demo_exclude_is_skipped_in_demo_mode_only(self):
        rows = [server_row("srv-a"), server_row("srv-x")]
        exclude = {"srv-x": "Not cleared"}
        self.assertEqual(self.planned(rows, public_set="demo", demo_exclude=exclude), ["srv-a"])
        self.assertEqual(self.planned(rows, "--ids", "srv-x", public_set="demo", demo_exclude=exclude), [])
        self.assertEqual(self.planned(rows, public_set="full", demo_exclude=exclude), ["srv-a", "srv-x"])
        self.assertEqual(self.planned(rows, demo_exclude=exclude), ["srv-a", "srv-x"], "no public_set means full")

    def test_excluded_server_is_never_looked_up(self):
        self.planned([npm_row("srv-x")], public_set="demo", demo_exclude={"srv-x": "Not cleared"})
        self.assertEqual(self.registry.requested, [], "an excluded server must not be probed or queried")


class ChangedFromTest(PlanCase):
    def rows(self, n=4, **overrides):
        return [server_row(f"srv-{i}", **overrides) for i in range(n)]

    def test_new_and_modified_entries_are_added_to_ids(self):
        head = [server_row("srv-0"), server_row("srv-1", name="Renamed"), server_row("srv-2"), server_row("srv-new")]
        base = [server_row("srv-0"), server_row("srv-1"), server_row("srv-2")]
        self.assertEqual(self.planned(head, "--ids", "srv-0", base_rows=base), ["srv-0", "srv-1", "srv-new"])

    def test_max_changed_caps_only_the_changed_entries(self):
        head = [server_row(f"srv-{i}") for i in range(5)]
        got = self.planned(head, "--ids", "srv-4", "--max-changed", "2", base_rows=[])
        self.assertEqual(got, ["srv-4", "srv-0", "srv-1"], "the --ids entry is extra to the cap")

    def test_max_changed_zero_adds_nothing(self):
        head = self.rows(3)
        self.assertEqual(self.planned(head, "--ids", "srv-0", "--max-changed", "0", base_rows=[]), ["srv-0"])

    def test_default_cap_is_five(self):
        head = self.rows(8)
        self.assertEqual(len(self.planned(head, "--ids", "srv-0", base_rows=[])), 6)

    def test_an_id_already_chosen_does_not_use_up_the_cap(self):
        head = self.rows(4)
        got = self.planned(head, "--ids", "srv-0", "--max-changed", "1", base_rows=[])
        self.assertEqual(got, ["srv-0", "srv-1"])

    def test_nothing_changed_and_no_ids_plans_nothing(self):
        head = self.rows(3)
        self.assertEqual(self.planned(head, base_rows=head), [])

    def test_a_changed_entry_that_is_paused_is_still_not_planned(self):
        head = [server_row("srv-0"), server_row("srv-1", enabled=False, paused_reason="Paused")]
        self.assertEqual(self.planned(head, base_rows=[], ), ["srv-0"])

    def test_a_changed_demo_excluded_entry_is_not_planned(self):
        head = [server_row("srv-0"), server_row("srv-x")]
        self.assertEqual(self.planned(head, base_rows=[], public_set="demo", demo_exclude={"srv-x": "Not cleared"}), ["srv-0"])


class PinningTest(PlanCase):
    def plan_one(self, row):
        code, result, out, err = self.run_plan([row])
        self.assertEqual(code, 0, err)
        return result, out

    def test_npm_entry_is_pinned_with_integrity(self):
        result, _ = self.plan_one(npm_row("srv-a", "@scope/pkg", args=["--flag"], bin="tool", network=True,
                                          install_scripts=True, env={"GIT_PYTHON_REFRESH": "quiet"}))
        entry = result["entries"][0]
        self.assertEqual(entry, {
            "id": "srv-a", "subject": "mcp", "kind": "npm", "package": "@scope/pkg", "version": "1.2.3", "integrity": "sha512-abc",
            "url": "", "bin": "tool", "args": ["--flag"], "network": True, "install_scripts": True,
            "anonymous_env": [], "env": {"GIT_PYTHON_REFRESH": "quiet"},
        })
        self.assertEqual(self.registry.requested, ["https://registry.npmjs.org/@scope%2Fpkg/latest"])

    def test_network_and_install_scripts_default_to_false(self):
        result, _ = self.plan_one(npm_row("srv-a"))
        self.assertIs(result["entries"][0]["network"], False)
        self.assertIs(result["entries"][0]["install_scripts"], False)

    def test_pypi_entry_uses_the_first_unyanked_wheel_digest(self):
        result, _ = self.plan_one(pypi_row("srv-a", "some_pkg", anonymous_env=["SOME_KEY"], auth="api-key"))
        entry = result["entries"][0]
        self.assertEqual((entry["kind"], entry["version"], entry["integrity"]), ("pypi", "2.0.0", "sha256:abcd"))
        self.assertEqual(entry["anonymous_env"], ["SOME_KEY"])
        self.assertEqual(self.registry.requested, ["https://pypi.org/pypi/some_pkg/json"])

    def test_remote_entry_needs_no_lookup(self):
        result, _ = self.plan_one(server_row("srv-a"))
        entry = result["entries"][0]
        self.assertEqual((entry["kind"], entry["url"], entry["package"], entry["version"]),
                         ("remote", "https://example.invalid/srv-a", "", ""))
        self.assertEqual(self.registry.requested, [])

    def test_pypi_without_a_usable_version_is_unresolved(self):
        self.registry.documents = {"https://pypi.org/pypi/": {"info": {"version": "not a version!"}, "urls": []}}
        _, result, _, _ = self.run_plan([pypi_row("srv-a")])
        self.assertIn("PyPI returned no usable version", result["unresolved"][0]["reason"])

    def test_lookup_failures_are_reported_as_unresolved_and_do_not_stop_the_plan(self):
        self.registry.documents = {
            "https://registry.npmjs.org/bad-dep-pkg": dict(NPM_OK, deprecated="use another"),
            "https://registry.npmjs.org/no-version-pkg": {"dist": {}},
            "https://registry.npmjs.org/weird-version-pkg": {"version": "1.0; rm -rf /"},
            "https://registry.npmjs.org/down-pkg": urllib.error.URLError("boom"),
            "https://registry.npmjs.org/bad-json-pkg": json.JSONDecodeError("x", "", 0),
            "https://pypi.org/pypi/nowheel-pkg": {"info": {"version": "1.0"}, "urls": [{"packagetype": "sdist"}]},
            "https://registry.npmjs.org/good-pkg": NPM_OK,
        }
        rows = [npm_row(i) for i in ("bad-dep", "no-version", "weird-version", "down", "bad-json", "good")] + [pypi_row("nowheel")]
        code, result, out, _ = self.run_plan(rows)
        self.assertEqual(code, 0)
        self.assertEqual([e["id"] for e in result["entries"]], ["good"])
        reasons = {u["id"]: u["reason"] for u in result["unresolved"]}
        self.assertEqual(sorted(reasons), ["bad-dep", "bad-json", "down", "no-version", "nowheel", "weird-version"])
        self.assertIn("deprecated", reasons["bad-dep"])
        self.assertIn("no usable version", reasons["no-version"])
        self.assertIn("no wheel", reasons["nowheel"])
        self.assertTrue(all(r.startswith("could not pin a version: ") for r in reasons.values()))
        self.assertIn("planned 1 server(s), 6 unresolved", out)

    def test_reason_is_one_line_and_bounded(self):
        self.registry.documents = {"https://registry.npmjs.org/": ValueError("line one\n" + "x" * 500)}
        _, result, _, _ = self.run_plan([npm_row("srv-a")])
        reason = result["unresolved"][0]["reason"]
        self.assertNotIn("\n", reason)
        self.assertLessEqual(len(reason), len("could not pin a version: ") + 200)

    def test_a_registry_response_that_is_not_an_object_is_unresolved_not_a_crash(self):
        self.registry.documents = {"https://registry.npmjs.org/": ["not", "an", "object"]}
        code, result, _, err = self.run_plan([npm_row("srv-a"), server_row("srv-b")])
        self.assertEqual(code, 0, err)
        self.assertEqual([e["id"] for e in result["entries"]], ["srv-b"])
        self.assertEqual([u["id"] for u in result["unresolved"]], ["srv-a"])

    def test_a_registry_response_with_the_wrong_nested_types_is_unresolved_not_a_crash(self):
        self.registry.documents = {"https://pypi.org/pypi/": {"info": ["x"], "urls": "y"}}
        code, result, _, err = self.run_plan([pypi_row("srv-a"), server_row("srv-b")])
        self.assertEqual(code, 0, err)
        self.assertEqual([u["id"] for u in result["unresolved"]], ["srv-a"])

    def test_plan_file_is_stable_json(self):
        self.run_plan([server_row("srv-a")])
        text = (self.root / "plan.json").read_text(encoding="utf-8")
        self.assertTrue(text.endswith("}\n"))
        self.assertEqual(json.loads(text)["unresolved"], [])


class CliPlanTest(PlanCase):
    SHA = "0123456789ABCDEF0123456789abcdef0123456789abcdef0123456789abcdef"
    RELEASE = {"version": "2.50.0", "url": "https://github.com/example/sample/releases/download/v2.50.0/sample.tar.gz",
               "sha256": SHA, "archive": "tar.gz", "bin_path": "sample_2.50.0/bin/sample"}

    def entry(self, row):
        _, result, _, err = self.run_plan([row], cli_public=True)
        self.assertEqual(result["unresolved"], [], err)
        return result["entries"][0]

    def test_npm_cli_resolves_its_version_like_a_server(self):
        entry = self.entry(cli_row("cli-a", launch={"npm": "@scope/some-cli"}, bin=None, args=["--x"]))
        self.assertEqual((entry["subject"], entry["kind"], entry["version"], entry["integrity"]), ("cli", "npm", "1.2.3", "sha512-abc"))
        self.assertEqual(entry["command"], ["some-cli", "--x"])
        self.assertEqual(self.registry.requested, ["https://registry.npmjs.org/@scope%2Fsome-cli/latest"])

    def test_pypi_cli_resolves_its_version_like_a_server(self):
        entry = self.entry(cli_row("cli-a", launch={"pypi": "some_cli"}, bin="sc"))
        self.assertEqual((entry["subject"], entry["kind"], entry["version"], entry["command"]), ("cli", "pypi", "2.0.0", ["sc"]))

    def test_release_cli_uses_the_pinned_values_with_no_lookup(self):
        entry = self.entry(cli_row("cli-a", launch={"release": self.RELEASE}, bin=None))
        self.assertEqual((entry["kind"], entry["version"], entry["url"]), ("release", "2.50.0", self.RELEASE["url"]))
        self.assertEqual((entry["sha256"], entry["archive"], entry["bin_path"]), (self.SHA.lower(), "tar.gz", "sample_2.50.0/bin/sample"))
        self.assertEqual((entry["integrity"], entry["command"]), (f"sha256:{self.SHA.lower()}", ["sample"]))
        self.assertEqual(self.registry.requested, [], "a release is never looked up, and never `latest`")

    def test_image_cli_uses_the_image_key_and_has_no_version(self):
        entry = self.entry(cli_row("cli-a", launch={"image": "python"}, bin=None, args=["python3", "-m", "pip"]))
        self.assertEqual((entry["kind"], entry["image"], entry["version"], entry["command"]), ("image", "python", "", ["python3", "-m", "pip"]))
        self.assertEqual(self.registry.requested, [])

    def test_cli_env_is_carried_into_the_plan(self):
        entry = self.entry(cli_row("cli-a", env={"GH_NO_UPDATE_NOTIFIER": "1"}))
        self.assertEqual(entry["env"], {"GH_NO_UPDATE_NOTIFIER": "1"})


class FetchJsonTest(unittest.TestCase):
    def fake_response(self, body: bytes):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.read.side_effect = lambda n=-1: body[:n] if n >= 0 else body
        return response

    def test_sends_the_identifying_user_agent_and_parses_json(self):
        with mock.patch("urllib.request.urlopen", return_value=self.fake_response(b'{"a": 1}')) as urlopen:
            self.assertEqual(plan.fetch_json("https://registry.example.invalid/x"), {"a": 1})
        request = urlopen.call_args.args[0]
        self.assertTrue(request.get_header("User-agent").startswith("mcpgrader-leaderboard"))
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 30)

    def test_a_json_array_is_refused(self):
        with mock.patch("urllib.request.urlopen", return_value=self.fake_response(b"[1, 2]")):
            with self.assertRaisesRegex(ValueError, "not a JSON object"):
                plan.fetch_json("https://registry.example.invalid/x")

    def test_oversized_response_is_refused(self):
        body = b" " * (plan.MAX_RESPONSE + 1)
        with mock.patch("urllib.request.urlopen", return_value=self.fake_response(body)):
            with self.assertRaisesRegex(ValueError, "too large"):
                plan.fetch_json("https://registry.example.invalid/x")


class PlanEntryErrorsTest(unittest.TestCase):
    def test_invalid_package_names_are_refused_before_any_lookup(self):
        with mock.patch.object(plan, "fetch_json", side_effect=AssertionError("lookup")):
            with self.assertRaisesRegex(ValueError, "invalid npm package name"):
                plan.plan_entry(npm_row("srv-a", "Not Valid"))
            with self.assertRaisesRegex(ValueError, "invalid PyPI project name"):
                plan.plan_entry(pypi_row("srv-a", "-bad"))


if __name__ == "__main__":
    unittest.main()
