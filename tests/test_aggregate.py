"""scripts/aggregate.py beyond tests/test_min_public_grade.py and tests/test_demo_set.py: publishing rules,
stored state, history, failure handling, the arguments passed to `mcpgrader site`, and the allowlist guard.
Runs against the stub mcpgrader."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

import support
from support import AggregateCase, dump_servers, server_row

import aggregate
from common import is_public_grade


def rows_for(*ids, **overrides):
    return [server_row(i, **overrides) for i in ids]


class DemoRulesTest(AggregateCase):
    def demo(self, rows, **top):
        self.configure(rows, public_set="demo", demo_min_grade=top.pop("demo_min_grade", "A"), **top)

    def test_exactly_the_cap_is_published_and_one_more_cuts_the_lowest(self):
        ids = [f"srv-{n}" for n in range(4)]
        self.demo(rows_for(*ids), demo_max=3)
        for n, ident in enumerate(ids):
            self.grade(ident, "A", 90 - n)
        self.aggregate()
        self.assertEqual(self.site_names(), ids[:3])
        self.demo(rows_for(*ids[:3]), demo_max=3)
        self.aggregate("2026-12-10")
        self.assertEqual(self.site_names(), ids[:3])

    def test_rows_are_ordered_by_score_and_a_lower_score_never_beats_a_higher_one(self):
        self.demo(rows_for("srv-a", "srv-b", "srv-c"), demo_max=2)
        self.grade("srv-a", "A", 70)
        self.grade("srv-b", "A", 95)
        self.grade("srv-c", "A", 80)
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-b", "srv-c"])

    def test_demo_min_grade_b_admits_b_but_not_c(self):
        self.demo(rows_for("srv-a", "srv-b", "srv-c"), demo_min_grade="B")
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "B", 85)
        self.grade("srv-c", "C", 99)
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])

    def test_demo_min_grade_overrides_min_public_grade(self):
        self.demo(rows_for("srv-a", "srv-b"), min_public_grade="F")
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "D", 99)
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_server_that_regrades_below_the_minimum_loses_its_history(self):
        self.demo(rows_for("srv-a", "srv-b"))
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.aggregate("2026-12-08")
        self.assertTrue((self.server_dir("srv-b") / "history.jsonl").is_file())
        self.grade("srv-b", "B", 80)
        self.aggregate("2026-12-09")
        self.assertFalse(self.server_dir("srv-b").exists(), "history of a server that left the set is deleted")

    def test_zero_or_missing_scores_sort_last_without_crashing(self):
        self.demo(rows_for("srv-a", "srv-b"), demo_max=1)
        self.grade("srv-a", "A", 0)
        (self.artifacts / "grade-srv-b").mkdir(parents=True)
        (self.artifacts / "grade-srv-b" / "snapshot.json").write_text(json.dumps({"grade": "A"}), encoding="utf-8")
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-b"], "the stub scores a missing score as 50, which beats 0")

    def test_demo_set_requires_the_server_to_be_listed_enabled_and_graded(self):
        rows = [server_row("srv-a"), server_row("srv-paused"), server_row("srv-login", "requires-login")]
        self.configure(rows, plan_ids=["srv-a", "srv-paused", "srv-login"], public_set="demo")
        self.grade("srv-a", "A", 90)
        self.grade("srv-paused", "A", 99)
        self.grade("srv-login", "A", 99)
        self.aggregate("2026-12-08")
        rows[1].update(enabled=False, paused_reason="Paused for a fix")
        self.configure(rows, plan_ids=["srv-a", "srv-paused", "srv-login"], public_set="demo")
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertFalse(self.server_dir("srv-paused").exists())
        self.assertFalse(self.server_dir("srv-login").exists())
        self.assertIn("- paused: 0", output)
        self.assertIn("- requires-login: 0", output)


class FullModeTest(AggregateCase):
    def test_min_public_grade_b_publishes_a_and_b_only(self):
        ids = ["srv-a", "srv-b", "srv-c", "srv-f"]
        self.configure(rows_for(*ids), min_public_grade="B")
        for ident, grade in zip(ids, "ABCF"):
            self.grade(ident, grade, 80)
        output = self.aggregate()
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.assertIn("- graded: 2", output)
        for hidden in ("srv-c", "srv-f"):
            self.assertNotIn(hidden, output)
            self.assertFalse(self.server_dir(hidden).exists())

    def test_min_public_grade_f_publishes_everything_that_graded(self):
        self.configure(rows_for("srv-a", "srv-f"), min_public_grade="F")
        self.grade("srv-a", "A")
        self.grade("srv-f", "F")
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-a", "srv-f"])

    def test_an_empty_grade_is_never_published_in_either_mode(self):
        for mode in ("full", "demo"):
            with self.subTest(mode=mode):
                shutil.rmtree(self.data / "data", ignore_errors=True)
                shutil.rmtree(self.artifacts, ignore_errors=True)
                self.configure(rows_for("srv-a", "srv-blank"), public_set=mode, min_public_grade="F")
                self.grade("srv-a", "A")
                self.grade("srv-blank", "")
                output = self.aggregate()
                self.assertEqual(self.site_names(), ["srv-a"])
                self.assertNotIn("srv-blank", output)
                self.assertFalse(self.server_dir("srv-blank").exists())

    def test_default_minimum_is_d(self):
        self.configure(rows_for("srv-d", "srv-f"))
        self.grade("srv-d", "D")
        self.grade("srv-f", "F")
        self.aggregate()
        self.assertEqual(self.site_names(), ["srv-d"])

    def test_requires_login_rows_are_listed_unranked_in_full_mode_only(self):
        rows = [server_row("srv-a"), server_row("srv-login", "requires-login")]
        self.configure(rows, public_set="full")
        self.grade("srv-a", "A")
        output = self.aggregate()
        self.assertIn("- requires-login: 1", output)
        by_name = {r["name"]: r for r in self.site_rows()}
        self.assertEqual(sorted(by_name), ["srv-a", "srv-login"])
        login = by_name["srv-login"]
        self.assertIsNone(login["grade"])
        self.assertEqual(login["note"], "Requires login: submit a snapshot")
        self.assertEqual(login["mode"], "requires-login")
        self.assertTrue((self.site / "servers" / "srv-login.html").is_file())
        self.assertFalse(self.server_dir("srv-login").exists(), "nothing is stored for a server that is never run")

        self.configure(rows, public_set="demo")
        output = self.aggregate("2026-12-10")
        self.assertIn("- requires-login: 0", output)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertFalse((self.site / "servers" / "srv-login.html").exists())

    def test_paused_server_with_a_stored_public_grade_shows_a_paused_row(self):
        rows = [server_row("srv-a"), server_row("srv-b")]
        self.configure(rows)
        self.grade("srv-a", "A")
        self.grade("srv-b", "B")
        self.aggregate("2026-12-08")
        rows[1].update(enabled=False, paused_reason="Fixing a crash.")
        self.configure(rows)
        output = self.aggregate("2026-12-09")
        self.assertIn("- paused: 1", output)
        paused = {r["name"]: r for r in self.site_rows()}["srv-b"]
        self.assertIsNone(paused["grade"])
        self.assertEqual(paused["note"], "Paused: Fixing a crash. Last good check 2026-12-08.")
        self.assertTrue(self.server_dir("srv-b").is_dir(), "its state is kept so it can come back")

    def test_paused_server_in_demo_mode_is_gone(self):
        rows = [server_row("srv-a"), server_row("srv-b", enabled=False, paused_reason="Paused")]
        self.configure(rows, plan_ids=["srv-a"], public_set="demo")
        self.grade("srv-a", "A")
        output = self.aggregate()
        self.assertIn("- paused: 0", output)
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_opted_out_entry_is_removed_even_if_it_was_public(self):
        rows = [server_row("srv-a"), server_row("srv-b")]
        self.configure(rows)
        self.grade("srv-a", "A")
        self.grade("srv-b", "A")
        self.aggregate("2026-12-08")
        rows[1].update(enabled=False, opted_out=True)
        self.configure(rows)
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertFalse(self.server_dir("srv-b").exists())
        self.assertNotIn("srv-b", output)

    def test_plan_entries_for_ids_that_are_not_graded_rows_are_ignored(self):
        rows = [server_row("srv-a"), server_row("srv-paused", enabled=False, paused_reason="Paused"),
                server_row("srv-login", "requires-login")]
        self.configure(rows, plan_ids=["srv-a", "srv-paused", "srv-login", "not-listed", "../escape"])
        for ident in ("srv-a", "srv-paused", "srv-login", "not-listed"):
            self.grade(ident, "A")
        self.aggregate()
        stored = sorted(p.name for p in (self.data / "data" / "servers").iterdir() if p.is_dir())
        self.assertEqual(stored, ["srv-a"])
        self.assertFalse((self.root / "escape").exists())


class FailureHandlingTest(AggregateCase):
    def setUp(self):
        super().setUp()
        self.configure(rows_for("srv-a", "srv-b"))
        self.grade("srv-a", "A")
        self.grade("srv-b", "B")
        self.aggregate("2026-12-01")

    def fail_b(self, date):
        self.remove_artifact("srv-b") if (self.artifacts / "grade-srv-b").exists() else None
        return self.aggregate(date)

    def test_a_failing_server_is_kept_for_seven_days_then_shown_as_failing(self):
        output = self.fail_b("2026-12-08")
        self.assertIn("- kept: 1", output)
        self.assertEqual(self.state("srv-b")["status"], "failed")
        self.assertEqual(self.state("srv-b")["failing_since"], "2026-12-08")
        self.assertTrue((self.server_dir("srv-b") / "snapshot.json").is_file())
        self.assertIn("srv-b", self.site_names())

        output = self.fail_b("2026-12-09")
        self.assertIn("- failed: 1", output)
        self.assertIn("- kept: 0", output)
        self.assertFalse((self.server_dir("srv-b") / "snapshot.json").exists(), "after 7 days the old result is dropped")
        row = {r["name"]: r for r in self.site_rows()}["srv-b"]
        self.assertIsNone(row["grade"])
        self.assertTrue(row["error"].startswith("Not graded, failing since 2026-12-08: "))
        self.assertEqual(self.state("srv-b")["failing_since"], "2026-12-08", "failing_since keeps its first day")
        self.assertEqual(self.history("srv-b")[-1]["st"], "fail")

    def test_the_failure_text_is_stored_and_printed_without_the_id(self):
        output = self.fail_b("2026-12-02")
        self.assertEqual((self.server_dir("srv-b") / "error.txt").read_text(encoding="utf-8"),
                         "the grading job uploaded no result\n")
        self.assertNotIn("srv-b", output)

    def test_recovery_clears_failure_state(self):
        self.fail_b("2026-12-02")
        self.grade("srv-b", "B")
        self.aggregate("2026-12-03")
        state = self.state("srv-b")
        self.assertEqual((state["status"], state["failing_since"], state["last_success"]), ("graded", None, "2026-12-03"))
        self.assertFalse((self.server_dir("srv-b") / "error.txt").exists())

    def test_unresolved_plan_entry_counts_as_a_failure(self):
        self.set_plan(["srv-a"], unresolved=["srv-b"])
        output = self.aggregate("2026-12-02")
        self.assertIn("- kept: 1", output)
        self.assertEqual(self.state("srv-b")["status"], "failed")

    def test_error_kind_from_the_index_is_shown_on_the_failed_row(self):
        directory = self.artifacts / "grade-srv-b"
        (directory / "snapshot.json").unlink()
        (directory / "error.txt").write_text("could not connect\n", encoding="utf-8")
        (directory / "index.json").write_text(json.dumps([{"errorKind": "dns_failure"}, {"errorKind": "made_up"}]), encoding="utf-8")
        self.aggregate("2026-12-09")
        row = {r["name"]: r for r in self.site_rows()}["srv-b"]
        self.assertEqual(row["errorKind"], "dns_failure")
        self.assertIn("could not connect", row["error"])

    def test_bad_artifacts_are_failures_with_a_fixed_reason(self):
        cases = {
            "the grading job uploaded unexpected files": lambda d: (d / "evil.sh").write_text("x", encoding="utf-8"),
            "the grading job uploaded a file that is too large": lambda d: (d / "error.txt").write_bytes(b"x" * (aggregate.MAX_FILE + 1)),
            "the snapshot is not valid JSON": lambda d: (d / "snapshot.json").write_text("[1, 2]", encoding="utf-8"),
            "the grading job produced no snapshot": lambda d: (d / "snapshot.json").unlink(),
        }
        for reason, mutate in cases.items():
            with self.subTest(reason=reason):
                shutil.rmtree(self.artifacts / "grade-srv-b", ignore_errors=True)
                self.grade("srv-b", "B")
                mutate(self.artifacts / "grade-srv-b")
                self.aggregate("2026-12-02")
                self.assertEqual((self.server_dir("srv-b") / "error.txt").read_text(encoding="utf-8"), reason + "\n")
                self.assertEqual(self.state("srv-b")["status"], "failed")

    def test_too_much_data_in_an_artifact(self):
        for name in ("report.json", "report.md", "error.txt"):
            (self.artifacts / "grade-srv-b" / name).write_bytes(b"x" * (4 * 1024 * 1024))
        self.aggregate("2026-12-02")
        self.assertEqual((self.server_dir("srv-b") / "error.txt").read_text(encoding="utf-8"),
                         "the grading job uploaded too much data\n")

    def test_a_snapshot_mcpgrader_cannot_load_or_grade_is_a_failure_with_a_fixed_reason(self):
        for reason, snapshot in (("the snapshot could not be loaded by mcpgrader", {"grade": "A", "stub_exit": 1}),
                                 ("the snapshot could not be graded", {"grade": None})):
            with self.subTest(reason=reason):
                (self.artifacts / "grade-srv-b" / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")
                self.aggregate("2026-12-02")
                self.assertEqual((self.server_dir("srv-b") / "error.txt").read_text(encoding="utf-8"), reason + "\n")

    def test_the_run_stops_when_the_stored_snapshots_cannot_be_regraded(self):
        stored = self.server_dir("srv-a") / "snapshot.json"
        stored.write_text(json.dumps({"grade": "A", "stub_exit": 1}), encoding="utf-8")
        shutil.rmtree(self.site)
        done = self.run_aggregate("2026-12-02")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("regrading the stored snapshots failed", done.all_output)
        self.assertFalse(self.site.exists(), "no site is built from data that could not be regraded")

    def test_a_symlinked_artifact_directory_is_refused(self):
        shutil.rmtree(self.artifacts / "grade-srv-b")
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "snapshot.json").write_text(json.dumps({"grade": "A", "score": 100}), encoding="utf-8")
        (self.artifacts / "grade-srv-b").symlink_to(elsewhere)
        self.aggregate("2026-12-02")
        self.assertEqual(self.state("srv-b")["status"], "failed")
        self.assertEqual(self.state("srv-b")["grade"], "B", "the symlinked A must not be graded")

    def test_a_symlinked_file_in_an_artifact_is_refused(self):
        secret = self.root / "secret.json"
        secret.write_text(json.dumps({"grade": "A", "score": 100}), encoding="utf-8")
        (self.artifacts / "grade-srv-b" / "snapshot.json").unlink()
        (self.artifacts / "grade-srv-b" / "snapshot.json").symlink_to(secret)
        self.aggregate("2026-12-02")
        self.assertEqual(self.state("srv-b")["status"], "failed")

    def test_stderr_tail_of_a_snapshot_is_blanked_before_it_is_stored(self):
        self.grade("srv-b", "C", stderrTail="SECRET-TOKEN-IN-STDERR")   # a new grade, so the snapshot is stored again
        self.aggregate("2026-12-02")
        stored = (self.server_dir("srv-b") / "snapshot.json").read_text(encoding="utf-8")
        self.assertNotIn("SECRET-TOKEN-IN-STDERR", stored)
        self.assertEqual(json.loads(stored)["stderrTail"], "")


class HistoryAndStateTest(AggregateCase):
    def setUp(self):
        super().setUp()
        self.configure(rows_for("srv-a"))

    def test_one_history_line_per_day_appended(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        self.aggregate("2026-12-09")
        self.assertEqual([h["d"] for h in self.history("srv-a")], ["2026-12-08", "2026-12-09"])
        first = self.history("srv-a")[0]
        self.assertEqual((first["g"], first["s"], first["st"], first["src"]), ("A", 90, "ok", "probe"))
        self.assertEqual(first["t"], self.state("srv-a")["tools_hash"][7:15])

    def test_a_second_run_on_the_same_day_replaces_the_line(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        self.grade("srv-a", "A", 80)
        self.aggregate("2026-12-08")
        history = self.history("srv-a")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["s"], 80)

    def test_only_the_last_line_is_replaced(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-07")
        self.aggregate("2026-12-08")
        self.grade("srv-a", "B", 70)
        self.aggregate("2026-12-08")
        history = self.history("srv-a")
        self.assertEqual([(h["d"], h["g"]) for h in history], [("2026-12-07", "A"), ("2026-12-08", "B")])

    def test_history_lines_are_compact_and_sorted(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        line = (self.server_dir("srv-a") / "history.jsonl").read_text(encoding="utf-8").splitlines()[0]
        self.assertNotIn(" ", line)
        self.assertEqual(list(json.loads(line)), sorted(json.loads(line)))

    def test_a_corrupt_last_line_is_kept_and_a_new_line_appended(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        path = self.server_dir("srv-a") / "history.jsonl"
        path.write_text(path.read_text(encoding="utf-8") + "{broken\n", encoding="utf-8")
        self.aggregate("2026-12-09")
        lines = path.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[1], "{broken")

    def test_failure_history_line_has_no_grade(self):
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        self.remove_artifact("srv-a")
        self.aggregate("2026-12-09")
        last = self.history("srv-a")[-1]
        self.assertEqual((last["st"], last["g"], last["s"]), ("fail", None, None))

    def test_last_checked_moves_every_run_last_changed_only_on_a_new_version_or_tools(self):
        self.set_plan(["srv-a"], kind="npm", package="demo-pkg", version="1.0.0", url="")
        self.grade("srv-a", "A", tools=[{"hash": "h1"}])
        self.aggregate("2026-12-01")
        state = self.state("srv-a")
        self.assertEqual((state["last_checked"], state["last_changed"], state["detected_version"]), ("2026-12-01",) * 2 + ("1.0.0",))

        self.aggregate("2026-12-02")
        state = self.state("srv-a")
        self.assertEqual((state["last_checked"], state["last_changed"]), ("2026-12-02", "2026-12-01"))

        self.set_plan(["srv-a"], kind="npm", package="demo-pkg", version="1.1.0", url="")
        self.aggregate("2026-12-03")
        state = self.state("srv-a")
        self.assertEqual((state["last_checked"], state["last_changed"], state["detected_version"]), ("2026-12-03", "2026-12-03", "1.1.0"))

        self.grade("srv-a", "A", tools=[{"hash": "h1"}, {"hash": "h2"}])
        self.aggregate("2026-12-04")
        state = self.state("srv-a")
        self.assertEqual((state["last_checked"], state["last_changed"]), ("2026-12-04", "2026-12-04"))

        self.aggregate("2026-12-05")
        self.assertEqual(self.state("srv-a")["last_changed"], "2026-12-04")

        row = self.site_rows()[0]
        self.assertEqual((row["lastChecked"], row["lastChanged"], row["detectedVersion"]), ("2026-12-05", "2026-12-04", "1.1.0"))

    def test_tools_hash_ignores_tool_order(self):
        self.grade("srv-a", "A", tools=[{"hash": "h1"}, {"hash": "h2"}])
        self.aggregate("2026-12-01")
        self.grade("srv-a", "A", tools=[{"hash": "h2"}, {"hash": "h1"}])
        self.aggregate("2026-12-02")
        self.assertEqual(self.state("srv-a")["last_changed"], "2026-12-01")

    def test_remote_without_a_pinned_version_uses_the_version_the_server_reports(self):
        self.grade("srv-a", "A", server_version="4.5.6")
        self.aggregate("2026-12-01")
        self.assertEqual(self.state("srv-a")["detected_version"], "4.5.6")
        self.grade("srv-a", "A", server_version="4.5.7")
        self.aggregate("2026-12-02")
        self.assertEqual(self.state("srv-a")["last_changed"], "2026-12-02")

    def test_snapshot_is_rewritten_only_on_a_material_change(self):
        self.grade("srv-a", "A", 90, marker="first")
        self.aggregate("2026-12-01")
        self.grade("srv-a", "A", 90, marker="second")
        self.aggregate("2026-12-02")
        stored = json.loads((self.server_dir("srv-a") / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["marker"], "first", "an unchanged grade, version and tools keeps the stored snapshot")
        self.grade("srv-a", "B", 90, marker="third")
        self.aggregate("2026-12-03")
        stored = json.loads((self.server_dir("srv-a") / "snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(stored["marker"], "third")

    def test_state_has_the_reproduce_command_and_pinned_version(self):
        self.set_plan(["srv-a"], kind="npm", package="@scope/demo", version="1.0.0", integrity="sha512-x", url="", args=["--a"])
        self.grade("srv-a", "A")
        self.aggregate("2026-12-01")
        state = self.state("srv-a")
        self.assertEqual(state["reproduce"], "npx -y mcpgrader@9.9.9 -- npx -y @scope/demo@1.0.0 --a")
        self.assertEqual(state["pinned"], {"kind": "npm", "package": "@scope/demo", "version": "1.0.0", "integrity": "sha512-x"})

    def test_rows_carry_the_listing_fields_and_a_pinned_target(self):
        rows = [server_row("srv-a", vendor="vendor-x", category="databases", official=True, name="Display A",
                           transport="stdio", launch={"npm": "@scope/demo"}, args=["--a"])]
        self.configure(rows)
        self.set_plan(["srv-a"], kind="npm", package="@scope/demo", version="1.0.0", url="", args=["--a"])
        self.grade("srv-a", "A")
        self.aggregate("2026-12-01")
        row = self.site_rows()[0]
        # The site's vendor label is the maintainer's display name; the `vendor` slug only groups rows.
        self.assertEqual((row["displayName"], row["vendor"], row["category"], row["official"], row["source"]),
                         ("Display A", "Test", "databases", True, "probe"))
        self.assertEqual(row["target"], {"type": "stdio", "command": ["npx", "-y", "@scope/demo@1.0.0", "--a"]})
        self.assertEqual(row["reproduce"], "npx -y mcpgrader@9.9.9 -- npx -y @scope/demo@1.0.0 --a")

    def test_meta_json(self):
        self.grade("srv-a", "A")
        self.aggregate("2026-12-01", extra=["--run-id", "12345"])
        meta = json.loads((self.data / "data" / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual((meta["date"], meta["run"], meta["mcpgrader"]), ("2026-12-01", "12345", "9.9.9"))
        self.assertEqual(meta["counts"]["graded"], 1)


class SiteArgumentsTest(AggregateCase):
    def setUp(self):
        super().setUp()
        self.configure(rows_for("srv-a"))
        self.grade("srv-a", "A")

    def argv(self):
        return self.site_args()["argv"]

    def value(self, flag):
        argv = self.argv()
        return argv[argv.index(flag) + 1] if flag in argv else None

    def test_site_arguments_are_passed_through(self):
        self.aggregate(extra=["--base-url", "/leaderboard/", "--site-url", "https://example.invalid/leaderboard/",
                              "--policy-url", "https://example.invalid/policy", "--issues-url", "https://example.invalid/issues/new",
                              "--title", "My title"])
        self.assertEqual(self.value("--base-url"), "/leaderboard/")
        self.assertEqual(self.value("--site-url"), "https://example.invalid/leaderboard/")
        self.assertEqual(self.value("--policy-url"), "https://example.invalid/policy")
        self.assertEqual(self.value("--issues-url"), "https://example.invalid/issues/new")
        self.assertEqual(self.value("--title"), "My title")
        self.assertEqual(self.value("--date"), "2026-12-09")
        self.assertEqual(self.argv()[:1], ["site"])

    def test_defaults_leave_out_base_site_and_policy_url_and_point_at_the_repository(self):
        self.aggregate()
        self.assertNotIn("--base-url", self.argv())
        self.assertNotIn("--site-url", self.argv())
        # The policy pages come from docs/site; mcpgrader's built-in policy card is left out.
        self.assertNotIn("--policy-url", self.argv())
        self.assertEqual(self.value("--issues-url"), "https://github.com/mcpgrader/leaderboard/issues/new")
        self.assertEqual(self.value("--title"), "MCP server leaderboard")

    def test_every_policy_page_is_passed_as_slug_equals_file(self):
        self.aggregate()
        expected = [f"{p.stem}={p}" for p in sorted((support.REPO / "docs" / "site").glob("*.md"))]
        self.assertTrue(expected, "docs/site has pages")
        self.assertEqual(self.site_args()["pages"], expected)
        for slug in ("disclaimer", "methodology", "privacy", "notice-process", "maintainers"):
            self.assertTrue(any(p.startswith(slug + "=") for p in expected), slug)

    def test_notice_only_in_demo_mode(self):
        self.aggregate()
        self.assertIsNone(self.site_args()["notice"])
        self.configure(rows_for("srv-a"), public_set="demo")
        self.aggregate("2026-12-10")
        self.assertEqual(self.site_args()["notice"], aggregate.DEMO_NOTICE)
        self.assertLessEqual(len(aggregate.DEMO_NOTICE), 300, "mcpgrader refuses a notice over 300 characters")

    def test_invalid_date_is_refused(self):
        done = self.run_aggregate("2026-13-45")
        self.assertNotEqual(done.returncode, 0)


class SiteRefusalTest(AggregateCase):
    def setUp(self):
        super().setUp()
        self.configure(rows_for("srv-a"))
        self.grade("srv-a", "A")

    def assert_refused(self, done, keep):
        self.assertNotEqual(done.returncode, 0, done.all_output)
        self.assertIn("--site must be a directory of its own", done.all_output)
        self.assertTrue(keep.exists(), f"{keep} must survive a refused --site")

    def test_site_equal_to_the_working_directory(self):
        work = self.root / "cwd"
        work.mkdir()
        (work / "keep.txt").write_text("x", encoding="utf-8")
        done = self.run_aggregate(cwd=work, site=work)
        self.assert_refused(done, work / "keep.txt")

    def test_site_that_contains_the_data_directory(self):
        done = self.run_aggregate(site=self.root)
        self.assert_refused(done, self.data)

    def test_site_equal_to_the_servers_directory(self):
        self.aggregate("2026-12-08")
        done = self.run_aggregate("2026-12-09", site=self.data / "data" / "servers")
        self.assert_refused(done, self.server_dir("srv-a"))

    def test_nothing_is_stored_when_the_site_is_refused(self):
        done = self.run_aggregate(site=self.data)
        self.assertNotEqual(done.returncode, 0)
        self.assertFalse((self.data / "data" / "servers" / "srv-a").exists(), "refusal comes before any grading")

    def test_a_fresh_site_directory_is_replaced_not_merged(self):
        self.site.mkdir()
        (self.site / "old.html").write_text("old", encoding="utf-8")
        self.aggregate()
        self.assertFalse((self.site / "old.html").exists())


class CliWithheldTest(unittest.TestCase):
    """While `cli_public` is false, a servers.yaml row with `kind: cli` is never published (defence in depth)."""

    def build(self, demo: bool, cli_public: bool = False):
        root = Path(tempfile.mkdtemp(dir=self.root))
        cli = server_row("cli-a", kind="cli", launch={"npm": "some-cli"})
        del cli["transport"]
        top = {"cli_public": cli_public, **({"public_set": "demo"} if demo else {})}
        servers = root / "servers.yaml"
        servers.write_text(dump_servers([server_row("srv-a"), cli], **top), encoding="utf-8")
        plan = root / "plan.json"
        plan.write_text(json.dumps({"entries": [], "unresolved": []}), encoding="utf-8")
        args = argparse.Namespace(servers=str(servers), plan=str(plan), data=str(root / "data"), mcpgrader=str(support.STUB),
                                  site=str(root / "site"), date="2026-12-09", artifacts=str(root / "a"), run_id="t")
        run = aggregate.Run(args)
        self.addCleanup(shutil.rmtree, run.work, True)
        for ident in ("srv-a", "cli-a"):
            for name, content in (("state.json", {"grade": "A", "status": "graded", "last_checked": "2026-12-09"}),
                                  ("report.json", {"grade": "A", **({"kind": "cli"} if ident == "cli-a" else {})}), ("snapshot.json", {})):
                path = run.servers / ident / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(content), encoding="utf-8")
        return run

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_a_cli_row_is_not_in_the_published_set_or_the_stored_data(self):
        for demo in (False, True):
            with self.subTest(demo=demo):
                run = self.build(demo)
                run.hide_unpublished()
                self.assertFalse((run.servers / "cli-a").exists())
                self.assertTrue((run.servers / "srv-a").is_dir())
                self.assertTrue(run.gradable("cli-a"), "a withheld CLI is still graded, for the private history")
                if demo:
                    self.assertEqual(run.published, {"srv-a"})

    def test_cli_rows_are_published_once_cli_public_is_true(self):
        run = self.build(demo=False, cli_public=True)
        run.hide_unpublished()
        self.assertTrue((run.servers / "cli-a").is_dir())
        self.assertTrue(run.gradable("cli-a"))

    def test_the_guard_fails_on_a_stored_cli_row(self):
        for demo in (False, True):
            with self.subTest(demo=demo):
                run = self.build(demo)
                if demo:
                    run.published = {"srv-a", "cli-a"}
                index = [{"name": "srv-a", "grade": "A"}, {"name": "cli-a", "grade": "A"}]
                for path in (run.servers / "index.json", Path(run.args.site) / "data" / "index.json"):
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps([index[0]]), encoding="utf-8")
                (run.root / "meta.json").write_text("{}", encoding="utf-8")
                with self.assertRaises(SystemExit):
                    run.guard(index)

    def test_the_guard_accepts_the_same_layout_when_cli_public_is_true(self):
        run = self.build(demo=False, cli_public=True)
        index = [{"name": "srv-a", "grade": "A"}, {"name": "cli-a", "grade": "A", "kind": "cli"}]
        for path in (run.servers / "index.json", Path(run.args.site) / "data" / "index.json"):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(index), encoding="utf-8")
        (run.root / "meta.json").write_text("{}", encoding="utf-8")
        run.guard(index)


class GuardTest(unittest.TestCase):
    """aggregate.Run.guard, called directly on hand-built directories."""

    MESSAGE = "error: the data or the site holds output for a server that is not published"
    HIDDEN = "srv-hidden"

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def build(self, demo=False):
        """A clean layout with one published server, `srv-a`, and one requires-login row. Returns the Run and the index."""
        self.root_dir = Path(tempfile.mkdtemp(dir=self.root))
        data, site = self.root_dir / "data", self.root_dir / "site"
        rows = [server_row("srv-a"), server_row("srv-login", "requires-login"), server_row(self.HIDDEN)]
        top = {"public_set": "demo", "grace_days": 3} if demo else {}
        servers = self.root_dir / "servers.yaml"
        servers.write_text(dump_servers(rows, **top), encoding="utf-8")
        plan = self.root_dir / "plan.json"
        plan.write_text(json.dumps({"entries": [], "unresolved": []}), encoding="utf-8")
        args = argparse.Namespace(servers=str(servers), plan=str(plan), data=str(data), mcpgrader=str(support.STUB),
                                  site=str(site), date="2026-12-09", artifacts=str(self.root_dir / "a"), run_id="t")
        run = aggregate.Run(args)
        self.addCleanup(shutil.rmtree, run.work, True)
        index = [{"name": "srv-a", "grade": "A"}] + ([] if demo else [{"name": "srv-login", "grade": None}])
        self.write(run.servers / "index.json", json.dumps(index))
        self.write(site / "data" / "index.json", json.dumps(index))
        self.write(run.root / "meta.json", "{}")
        for name, content in (("state.json", {"grade": "A", "status": "graded", "last_checked": "2026-12-09"}), ("report.json", {"grade": "A"}),
                              ("snapshot.json", {}), ("history.jsonl", "")):
            self.write(run.servers / "srv-a" / name, json.dumps(content) if not isinstance(content, str) else content)
        self.write(site / "servers" / "srv-a.html", "<html></html>")
        self.write(site / "og" / "srv-a.png", "png")
        if demo:
            run.published = {"srv-a"}
        return run, index

    @staticmethod
    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def fails(self, run, index):
        with self.assertRaises(SystemExit) as caught:
            run.guard(index)
        message = str(caught.exception.code)
        self.assertEqual(message, self.MESSAGE)
        self.assertNotIn(self.HIDDEN, message, "the failure message must not name an id")
        return message

    def test_clean_layouts_pass(self):
        for demo in (False, True):
            with self.subTest(demo=demo):
                run, index = self.build(demo)
                run.guard(index)

    def mutations(self, run: aggregate.Run, site: Path):
        servers, root = run.servers, run.root
        hidden_row = json.dumps([{"name": "srv-a", "grade": "A"}, {"name": self.HIDDEN, "grade": "A"}])
        low_grade = json.dumps([{"name": "srv-a", "grade": "F"}])
        outside = self.root / "outside.txt"
        outside.write_text("x", encoding="utf-8")
        return {
            "stored index lists an unpublished server": lambda: self.write(servers / "index.json", hidden_row),
            "site index lists an unpublished server": lambda: self.write(site / "data" / "index.json", hidden_row),
            "stored index lists a grade below the minimum": lambda: self.write(servers / "index.json", low_grade),
            "site index lists a grade below the minimum": lambda: self.write(site / "data" / "index.json", low_grade),
            "page of an unpublished server": lambda: self.write(site / "servers" / f"{self.HIDDEN}.html", ""),
            "folder of an unpublished server under site/servers": lambda: (site / "servers" / self.HIDDEN).mkdir(),
            "social card of an unpublished server": lambda: self.write(site / "og" / f"{self.HIDDEN}.png", ""),
            "unknown file at the data root": lambda: self.write(root / "old.json", "{}"),
            "unknown folder at the data root": lambda: (root / "old").mkdir(),
            "meta.json is a directory": lambda: (root / "meta.json").unlink() or (root / "meta.json").mkdir(),
            "meta.json is a symlink": lambda: (root / "meta.json").unlink() or (root / "meta.json").symlink_to(outside),
            "stray file in servers": lambda: self.write(servers / "stray.txt", ""),
            "index.json is a symlink": lambda: (servers / "index.json").unlink() or (servers / "index.json").symlink_to(outside),
            "stored directory of an unpublished server": lambda: (servers / self.HIDDEN).mkdir(),
            "symlinked server directory": lambda: (servers / "srv-link").symlink_to(root),
            "unknown file in a server directory": lambda: self.write(servers / "srv-a" / "notes.txt", ""),
            "subdirectory in a server directory": lambda: (servers / "srv-a" / "sub").mkdir(),
            "symlink in a server directory": lambda: (servers / "srv-a" / "error.txt").symlink_to(outside),
            "stored state below the minimum": lambda: self.write(servers / "srv-a" / "state.json", json.dumps({"grade": "F"})),
            "stored report below the minimum": lambda: self.write(servers / "srv-a" / "report.json", json.dumps({"grade": "F"})),
        }

    def test_every_failure_path_stops_the_run_without_naming_an_id(self):
        names = list(self.mutations(*self._probe()))
        self.assertGreaterEqual(len(names), 20)
        for name in names:
            for demo in (False, True):
                with self.subTest(case=name, demo=demo):
                    run, index = self.build(demo)
                    self.mutations(run, Path(run.args.site))[name]()
                    self.fails(run, index)

    def _probe(self):
        run, _ = self.build()
        return run, Path(run.args.site)

    def stale_state(self, run, last_success, **extra):
        state = {"grade": "A", "status": "graded", "last_checked": last_success, "last_success": last_success, **extra}
        self.write(run.servers / "srv-a" / "state.json", json.dumps(state))

    def test_demo_guard_judges_grace_from_stored_state(self):
        run, index = self.build(demo=True)
        self.stale_state(run, "2026-12-07", failing_since="2026-12-08")
        run.guard(index)
        for last_success in ("2026-12-05", "2026-11-09", "2026-12-10"):
            with self.subTest(last_success=last_success):
                self.stale_state(run, last_success)
                self.fails(run, index)
        self.stale_state(run, "2026-12-07", grade="B")
        self.fails(run, index)

    def test_a_grade_below_the_minimum_in_the_index_is_judged_by_the_minimum(self):
        run, index = self.build()
        self.assertTrue(is_public_grade("D", run.minimum))
        self.write(run.servers / "index.json", json.dumps([{"name": "srv-a", "grade": "D"}]))
        self.write(Path(run.args.site) / "data" / "index.json", json.dumps([{"name": "srv-a", "grade": "D"}]))
        self.write(run.servers / "srv-a" / "state.json", json.dumps({"grade": "D"}))
        self.write(run.servers / "srv-a" / "report.json", json.dumps({"grade": "D"}))
        run.guard([{"name": "srv-a", "grade": "D"}])

    def test_an_unpublished_row_in_the_index_argument_is_not_trusted_without_evidence(self):
        run, index = self.build()
        # A server with a grade-less row, no requires-login mode and no stored public state is not public.
        self.write(run.servers / "index.json", json.dumps([{"name": self.HIDDEN, "grade": None}]))
        self.fails(run, [{"name": self.HIDDEN, "grade": None}])

    def test_demo_mode_trusts_the_published_set_not_the_index(self):
        run, index = self.build(demo=True)
        self.write(run.servers / "index.json", json.dumps([{"name": "srv-login", "grade": None}]))
        self.fails(run, [{"name": "srv-login", "grade": None}])


class SmallHelpersTest(unittest.TestCase):
    def test_clean_text_strips_controls_collapses_whitespace_and_bounds(self):
        self.assertEqual(aggregate.clean_text("a\x00b\n\n  c\t d\x7f"), "ab c d")
        self.assertEqual(len(aggregate.clean_text("x" * 1000)), aggregate.ERROR_CHARS)

    def test_is_public_grade(self):
        cases = [("A", "D", True), ("D", "D", True), ("F", "D", False), ("B-", "B", True), ("c+", "B", False),
                 (" a ", "A", True), ("", "F", False), (None, "F", False), ("Z", "F", False), (5, "F", False)]
        for grade, minimum, expected in cases:
            with self.subTest(grade=grade, minimum=minimum):
                self.assertIs(is_public_grade(grade, minimum), expected)

    def test_reproduce_command_for_each_kind(self):
        entry = {"launch": {"url": "https://example.invalid/x"}}
        remote = {"kind": "remote", "url": "https://example.invalid/x"}
        self.assertEqual(aggregate.reproduce_command(entry, remote, "0.3.2"), "npx -y mcpgrader@0.3.2 https://example.invalid/x")
        pypi = {"kind": "pypi", "package": "some-pkg", "version": "2.0", "bin": "tool", "args": ["--x", "a b"]}
        self.assertEqual(aggregate.reproduce_command(entry, pypi, "0.3.2"),
                         "npx -y mcpgrader@0.3.2 -- uvx --from some-pkg==2.0 tool --x 'a b'")

    def test_target_of_pins_versions(self):
        self.assertEqual(aggregate.target_of({"launch": {"npm": "@a/b"}, "args": ["x"]}, "1.0"),
                         {"type": "stdio", "command": ["npx", "-y", "@a/b@1.0", "x"]})
        self.assertEqual(aggregate.target_of({"launch": {"pypi": "p"}}, "2.0")["command"], ["uvx", "p==2.0"])
        self.assertEqual(aggregate.target_of({"launch": {"docker": "img:1"}})["command"], ["docker", "run", "-i", "--rm", "img:1"])

    def test_days_between(self):
        self.assertEqual(aggregate.days_between("2026-12-01", "2026-12-08"), 7)
        self.assertEqual(aggregate.days_between("2026-12-31", "2027-01-01"), 1)


if __name__ == "__main__":
    unittest.main()
