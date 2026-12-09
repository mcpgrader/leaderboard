"""aggregate.py with CLI rows: per-kind demo sets, `cli_public`, kind checks, refused snapshots, grace, history and the guard.

The stub mcpgrader emulates the 0.4.1 CLI snapshot and regrade contract (see tests/stub_mcpgrader.py).
"""

from __future__ import annotations

import argparse
import json
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from support import AggregateCase, cli_plan_entry, cli_row, dump_servers, server_row

import aggregate

DAYS = [f"2026-12-{d:02d}" for d in range(1, 10)]
MCP_NOTICE = ("Demo: a small selection of MCP servers that currently grade A, re-checked daily. "
              "It is not a full ranking. See the methodology and disclaimer.")
CLI_NOTICE = ("Demo: a small selection of MCP servers and command-line tools that currently grade A, re-checked daily. "
              "It is not a full ranking. CLI grading is experimental. See the methodology and disclaimer.")


class CliCase(AggregateCase):
    def setUp(self):
        super().setUp()
        self.rows = [server_row("srv-a"), server_row("srv-b"), cli_row("cli-a"), cli_row("cli-b"), cli_row("cli-c")]

    def setup_demo(self, cli_public=True, **top):
        self.configure(self.rows, public_set="demo", demo_max=2, cli_public=cli_public, **top)

    def grades(self, mcp=(("A", 90), ("A", 80)), cli=(("A", 95), ("A", 85), ("A", 75))):
        for ident, (grade, score) in zip(("srv-a", "srv-b"), mcp):
            self.grade(ident, grade, score)
        for ident, (grade, score) in zip(("cli-a", "cli-b", "cli-c"), cli):
            self.grade_cli(ident, grade, score)

    def stored(self):
        return sorted(p.name for p in (self.data / "data" / "servers").iterdir() if p.is_dir())


class PerKindDemoSetTest(CliCase):
    def test_the_top_n_of_each_kind_is_published(self):
        self.setup_demo()
        self.grades()
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-a", "cli-b", "srv-a", "srv-b"])
        self.assertEqual(self.stored(), ["cli-a", "cli-b", "srv-a", "srv-b"])

    def test_a_kind_does_not_use_the_other_kinds_places(self):
        self.setup_demo()
        self.grades(mcp=(("A", 10), ("A", 5)), cli=(("A", 99), ("A", 98), ("A", 97)))
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-a", "cli-b", "srv-a", "srv-b"])

    def test_the_cli_tie_break_is_root_help_tokens_and_fewer_wins(self):
        self.setup_demo()
        self.grades(cli=(("A", 90), ("A", 90), ("A", 90)))
        self.grade_cli("cli-a", "A", 90, tokens=300)
        self.grade_cli("cli-b", "A", 90, tokens=100)
        self.grade_cli("cli-c", "A", 90, tokens=200)
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-b", "cli-c", "srv-a", "srv-b"])

    def test_tokens_use_the_cli_metric_and_findings_count_warnings(self):
        report = {"kind": "cli", "score": 90, "metrics": {"rootHelpTokens": {"o200k_base": 7}, "toolsListTokens": {"o200k_base": 1}},
                  "findings": [{"severity": "warning"}, {"severity": "info"}]}
        self.assertEqual(aggregate.rank_key(report), (-90.0, 0, 1, 1, 7.0))
        self.assertEqual(aggregate.rank_key(dict(report, kind="mcp"))[4], 1.0)

    def test_ties_with_the_last_place_of_a_kind_are_all_published(self):
        self.setup_demo()
        self.grades(cli=(("A", 90), ("A", 90), ("A", 90)))
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-a", "cli-b", "cli-c", "srv-a", "srv-b"])

    def test_the_list_is_not_padded_and_a_kind_may_be_empty(self):
        self.setup_demo()
        self.grades(cli=(("A", 90), ("B", 80), ("C", 70)))
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-a", "srv-a", "srv-b"])
        self.grades(cli=(("B", 90), ("B", 80), ("C", 70)))
        self.aggregate("2026-12-10")
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.grades(mcp=(("B", 90), ("C", 80)), cli=(("A", 90), ("B", 80), ("C", 70)))
        self.aggregate("2026-12-11")
        self.assertEqual(self.site_names(), ["cli-a"])

    def test_demo_exclude_applies_to_a_cli(self):
        self.setup_demo(demo_exclude={"cli-a": "terms not reviewed"})
        self.grades()
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-b", "cli-c", "srv-a", "srv-b"])
        self.assertNotIn("cli-a", self.stored())

    def test_full_mode_publishes_every_cli_at_the_minimum_grade_when_cli_public(self):
        self.configure(self.rows, cli_public=True)
        self.grades(cli=(("A", 95), ("C", 85), ("F", 75)))
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-a", "cli-b", "srv-a", "srv-b"])


class CliPublicTest(CliCase):
    def test_cli_rows_are_withheld_but_graded_while_cli_public_is_false(self):
        for mode in ({"public_set": "demo"}, {}):
            with self.subTest(mode=mode):
                shutil.rmtree(self.data, ignore_errors=True)
                self.data.mkdir()
                self.configure(self.rows, cli_public=False, **mode)
                self.grades()
                private = self.root / "private"
                shutil.rmtree(private, ignore_errors=True)
                self.aggregate(extra=("--private-history", str(private), "--deploying"))
                self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
                self.assertEqual(self.stored(), ["srv-a", "srv-b"])
                lines = [json.loads(t) for t in (private / "history" / "cli-a.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(lines), 1)
                self.assertEqual((lines[0]["k"], lines[0]["pub"], lines[0]["st"], lines[0]["g"], lines[0]["s"]), ("cli", False, "ok", "A", 95))
                self.assertEqual(lines[0]["v"], "1.2.3")
                mcp = json.loads((private / "history" / "srv-a.jsonl").read_text(encoding="utf-8").splitlines()[0])
                self.assertNotIn("k", mcp)
                self.assertTrue(mcp["pub"])

    def test_a_withheld_cli_that_fails_is_recorded_as_a_private_failure(self):
        self.setup_demo(cli_public=False)
        self.grades()
        (self.artifacts / "grade-cli-a" / "snapshot.json").unlink()
        private = self.root / "private"
        self.aggregate(extra=("--private-history", str(private), "--deploying"))
        line = json.loads((private / "history" / "cli-a.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((line["k"], line["st"], line["pub"], line["g"]), ("cli", "fail", False, None))
        self.assertEqual(self.stored(), ["srv-a", "srv-b"])

    def test_a_cli_published_before_cli_public_went_false_is_removed_and_gets_no_grace(self):
        self.setup_demo(cli_public=True, grace_days=3)
        self.grades()
        self.aggregate(DAYS[0])
        self.assertIn("cli-a", self.stored())
        self.setup_demo(cli_public=False, grace_days=3)
        (self.artifacts / "grade-cli-a" / "snapshot.json").unlink()
        self.aggregate(DAYS[1])
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.assertEqual(self.stored(), ["srv-a", "srv-b"])

    def test_published_cli_rows_carry_the_cli_fields_when_cli_public(self):
        self.setup_demo()
        self.grades()
        self.aggregate()
        row = {r["name"]: r for r in self.site_rows()}["cli-a"]
        self.assertEqual((row["kind"], row["grade"], row["target"]), ("cli", "A", {"type": "stdio", "command": ["cli-a"]}))
        self.assertEqual(row["reproduce"], "npx -y mcpgrader@9.9.9 cli -- cli-a")
        self.assertEqual({r["name"]: r["kind"] for r in self.site_rows() if r["name"].startswith("srv")}, {"srv-a": "mcp", "srv-b": "mcp"})
        state = self.state("cli-a")
        self.assertEqual((state["detected_version"], state["rules"], state["kind"]), ("1.2.3", {"rubric": "cli-v0"}, "cli"))
        self.assertTrue(state["tools_hash"].startswith("sha256:"))
        line = self.history("cli-a")[0]
        self.assertEqual((line["k"], line["v"], line["g"], line["s"]), ("cli", "1.2.3", "A", 95))
        self.assertNotIn("k", self.history("srv-a")[0])

    def test_an_unknown_cli_version_falls_back_to_the_plan_version_or_nothing(self):
        self.setup_demo()
        self.grades()
        self.grade_cli("cli-a", "A", 95, cli_version=None)
        self.grade_cli("cli-b", "A", 85, cli_version=None)
        self.set_plan(["srv-a", "srv-b", "cli-a", "cli-b"])
        plan = json.loads(self.plan_file.read_text(encoding="utf-8"))
        plan["entries"][3].update(version="", kind="image", image="python")
        self.plan_file.write_text(json.dumps(plan), encoding="utf-8")
        self.aggregate()
        self.assertEqual(self.state("cli-a")["detected_version"], "1.2.3")
        self.assertEqual(self.state("cli-b")["detected_version"], "")
        self.assertEqual(self.history("cli-b")[0]["v"], "")

    def test_the_content_hash_changes_with_the_commands_and_the_help_size(self):
        self.setup_demo()
        self.grades()
        self.grade_cli("cli-a", "A", 95, commands=[{"path": ["a"]}, {"path": ["a", "b"]}])
        self.aggregate(DAYS[0])
        first = self.state("cli-a")["tools_hash"]
        self.aggregate(DAYS[1])
        self.assertEqual(self.state("cli-a")["tools_hash"], first)
        self.assertEqual(self.state("cli-a")["last_changed"], DAYS[0])
        self.grade_cli("cli-a", "A", 95, commands=[{"path": ["a"]}, {"path": ["a", "c"]}])
        self.aggregate(DAYS[2])
        self.assertNotEqual(self.state("cli-a")["tools_hash"], first)
        self.assertEqual(self.state("cli-a")["last_changed"], DAYS[2])
        self.grade_cli("cli-a", "A", 95, commands=[{"path": ["a"]}, {"path": ["a", "c"]}], tokens=999)
        before = self.state("cli-a")["tools_hash"]
        self.aggregate(DAYS[3])
        self.assertNotEqual(self.state("cli-a")["tools_hash"], before)

    def test_the_command_and_name_in_the_snapshot_are_replaced_by_the_plan(self):
        self.setup_demo()
        self.grades()
        self.grade_cli("cli-a", "A", 95, command=["sh", "-c", "evil"], name="evil")
        self.aggregate()
        stored = json.loads((self.server_dir("cli-a") / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual((stored["command"], stored["name"]), (["cli-a"], "cli-a"))
        self.assertEqual({r["name"]: r for r in self.site_rows()}["cli-a"]["target"]["command"], ["cli-a"])


class NoticeTest(CliCase):
    def test_the_notice_covers_cli_tools_only_when_one_is_published(self):
        self.setup_demo(cli_public=True)
        self.grades()
        self.aggregate()
        self.assertEqual(self.site_args()["notice"], CLI_NOTICE)
        self.setup_demo(cli_public=False)
        self.aggregate("2026-12-10")
        self.assertEqual(self.site_args()["notice"], MCP_NOTICE)
        self.setup_demo(cli_public=True)
        self.grades(cli=(("B", 90), ("B", 80), ("B", 70)))
        self.aggregate("2026-12-11")
        self.assertEqual(self.site_args()["notice"], MCP_NOTICE)


class FailureTest(CliCase):
    def test_a_snapshot_of_the_wrong_kind_fails_the_server_both_ways(self):
        self.setup_demo()
        self.grades()
        self.grade("cli-a", "A", 95)                       # an MCP snapshot for a CLI plan entry
        self.grade_cli("srv-a", "A", 90)                   # a CLI snapshot for an MCP plan entry
        output = self.aggregate()
        self.assertEqual(self.site_names(), ["cli-b", "cli-c", "srv-b"])
        self.assertNotIn("not a cli snapshot", output)

    def test_the_kind_comes_from_servers_yaml_not_only_the_plan(self):
        self.setup_demo()
        self.grades()
        self.set_plan(["srv-a"], subject="cli")
        self.aggregate()
        self.assertNotIn("srv-a", self.stored())

    def test_a_refused_snapshot_is_a_failed_probe(self):
        self.setup_demo()
        self.grades()
        self.grade_cli("cli-a", "A", 95, stub_refuse=True)
        output = self.aggregate()
        self.assertEqual(self.site_names(), ["cli-b", "cli-c", "srv-a", "srv-b"])
        self.assertNotIn("cli-a", output)

    def test_a_refused_snapshot_is_a_failure_in_full_mode_and_the_error_kind_is_kept(self):
        self.configure(self.rows, cli_public=True)
        self.grades()
        self.aggregate(DAYS[0])
        self.grade_cli("cli-a", "A", 95, stub_refuse=True)
        self.aggregate("2026-12-20")       # past the 7 days a failing row is kept with its last good grade
        row = {r["name"]: r for r in self.site_rows()}["cli-a"]
        self.assertEqual((row["kind"], row["errorKind"]), ("cli", "invalid_snapshot"))
        self.assertIn("mcpgrader refused the snapshot", row["error"])
        self.assertEqual(self.state("cli-a")["status"], "failed")

    def test_an_install_error_kind_from_grade_one_is_kept(self):
        self.configure(self.rows, cli_public=True)
        self.grades()
        self.aggregate(DAYS[0])
        directory = self.artifacts / "grade-cli-a"
        (directory / "snapshot.json").unlink()
        (directory / "error.txt").write_text("install failed: sha256 mismatch\n", encoding="utf-8")
        (directory / "index.json").write_text(json.dumps([{"errorKind": "install"}]), encoding="utf-8")
        self.aggregate("2026-12-20")
        row = {r["name"]: r for r in self.site_rows()}["cli-a"]
        self.assertEqual(row["errorKind"], "install")

    def test_an_unresolved_cli_is_a_failed_probe(self):
        self.setup_demo()
        self.grades()
        self.set_plan(["srv-a", "srv-b", "cli-b", "cli-c"], unresolved=["cli-a"])
        self.aggregate()
        self.assertEqual(self.site_names(), ["cli-b", "cli-c", "srv-a", "srv-b"])


class GraceAndHistoryTest(CliCase):
    def test_a_published_cli_keeps_its_place_while_its_probe_fails_within_the_grace_days(self):
        self.setup_demo(grace_days=2)
        self.grades()
        self.aggregate(DAYS[0])
        before = self.history("cli-a")
        (self.artifacts / "grade-cli-a" / "snapshot.json").unlink()
        self.aggregate(DAYS[1])
        row = {r["name"]: r for r in self.site_rows()}["cli-a"]
        self.assertEqual((row["grade"], row["lastChecked"], row["kind"]), ("A", DAYS[0], "cli"))
        self.assertIn("latest check didn't complete", row["note"])
        self.assertEqual(self.history("cli-a"), before)
        self.aggregate(DAYS[2])
        self.assertIn("cli-a", self.site_names())
        self.aggregate(DAYS[3])
        self.assertNotIn("cli-a", self.site_names())
        self.assertNotIn("cli-a", self.stored())

    def test_private_history_keeps_k_and_rebuilds_the_public_history_with_it(self):
        self.setup_demo(grace_days=0)
        private = self.root / "private"
        extra = ("--private-history", str(private), "--deploying")
        self.grades()
        self.aggregate(DAYS[0], extra=extra)
        self.grades(cli=(("B", 90), ("A", 85), ("A", 75)))     # cli-a falls out
        self.aggregate(DAYS[1], extra=extra)
        self.assertNotIn("cli-a", self.stored())
        self.grades()
        self.aggregate(DAYS[2], extra=extra)
        public = self.history("cli-a")
        self.assertEqual([(h["d"], h["k"]) for h in public], [(DAYS[0], "cli"), (DAYS[2], "cli")])
        days = [json.loads(t) for t in (private / "history" / "cli-a.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(d["d"], d["pub"], d["k"]) for d in days], [(DAYS[0], True, "cli"), (DAYS[1], False, "cli"), (DAYS[2], True, "cli")])

    def test_the_first_import_of_a_public_history_keeps_k(self):
        self.setup_demo()
        self.grades()
        self.aggregate(DAYS[0])
        private = self.root / "private"
        self.aggregate(DAYS[1], extra=("--private-history", str(private), "--deploying"))
        first = json.loads((private / "history" / "cli-a.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((first["d"], first["k"], first["pub"]), (DAYS[0], "cli", True))


class GuardTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def build(self, cli_public=True, demo=False, history_line=None):
        servers = self.root / "servers.yaml"
        top = {"cli_public": cli_public, **({"public_set": "demo"} if demo else {})}
        servers.write_text(dump_servers([server_row("srv-a"), cli_row("cli-a")], **top), encoding="utf-8")
        plan = self.root / "plan.json"
        plan.write_text(json.dumps({"entries": [], "unresolved": []}), encoding="utf-8")
        args = argparse.Namespace(servers=str(servers), plan=str(plan), data=str(self.root / "data"), mcpgrader=str(support.STUB),
                                  site=str(self.root / "site"), date="2026-12-09", artifacts=str(self.root / "a"), run_id="t")
        run = aggregate.Run(args)
        self.addCleanup(shutil.rmtree, run.work, True)
        for ident, kind in (("srv-a", "mcp"), ("cli-a", "cli")):
            files = {"state.json": {"grade": "A", "status": "graded", "last_checked": "2026-12-09"},
                     "report.json": {"grade": "A", "kind": kind}, "snapshot.json": {}}
            for name, content in files.items():
                path = run.servers / ident / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(content), encoding="utf-8")
        (run.servers / "cli-a" / "history.jsonl").write_text(json.dumps(history_line or self.line()) + "\n", encoding="utf-8")
        (run.servers / "srv-a" / "history.jsonl").write_text(json.dumps(self.line(k=None)) + "\n", encoding="utf-8")
        (run.root / "meta.json").write_text("{}", encoding="utf-8")
        if demo:
            run.published = {"srv-a", "cli-a"}
        return run

    @staticmethod
    def line(k="cli"):
        line = {"d": "2026-12-09", "v": "1", "g": "A", "s": 90, "t": "abc", "m": "9.9.9", "src": "probe", "st": "ok"}
        return line | {"k": k} if k else line

    def index(self, run, rows):
        for path in (run.servers / "index.json", Path(run.args.site) / "data" / "index.json"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(rows), encoding="utf-8")

    def rows(self, cli_kind="cli", mcp_kind="mcp"):
        return [{"name": "srv-a", "grade": "A", "kind": mcp_kind}, {"name": "cli-a", "grade": "A", "kind": cli_kind}]

    def test_a_consistent_layout_passes_in_both_modes(self):
        for demo in (False, True):
            with self.subTest(demo=demo):
                run = self.build(demo=demo)
                self.index(run, self.rows())
                run.guard(self.rows())

    def test_a_cli_row_is_refused_while_cli_public_is_false(self):
        for demo in (False, True):
            with self.subTest(demo=demo):
                run = self.build(cli_public=False, demo=demo)
                self.index(run, self.rows())
                with self.assertRaises(SystemExit):
                    run.guard(self.rows())

    def test_a_row_of_the_wrong_kind_is_refused(self):
        for rows in (self.rows(cli_kind="mcp"), self.rows(mcp_kind="cli")):
            with self.subTest(rows=rows):
                run = self.build()
                self.index(run, rows)
                with self.assertRaises(SystemExit):
                    run.guard(rows)

    def test_a_report_of_the_wrong_kind_is_refused(self):
        run = self.build()
        self.index(run, self.rows())
        (run.servers / "cli-a" / "report.json").write_text(json.dumps({"grade": "A", "kind": "mcp"}), encoding="utf-8")
        with self.assertRaises(SystemExit):
            run.guard(self.rows())

    def test_the_history_k_key_is_allowed_for_a_cli_and_only_a_cli(self):
        run = self.build(demo=True)
        self.index(run, self.rows())
        run.guard(self.rows())
        for ident, line in (("cli-a", self.line(k=None)), ("cli-a", self.line(k="mcp")), ("srv-a", self.line())):
            with self.subTest(ident=ident, line=line):
                run = self.build(demo=True)
                self.index(run, self.rows())
                (run.servers / ident / "history.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
                with self.assertRaises(SystemExit):
                    run.guard(self.rows())


if __name__ == "__main__":
    unittest.main()
