"""The demo grace period: a published server whose probe fails stays for up to `grace_days` failed days."""

import json
import unittest

from support import AggregateCase, server_row

DAYS = [f"2026-12-{d:02d}" for d in range(1, 10)]
GOOD, D1, D2, D3, D4 = DAYS[:5]


class GraceTest(AggregateCase):
    def setUp(self):
        super().setUp()
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", grace_days=3)
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)

    def rows(self):
        return {r["name"]: r for r in self.site_rows()}

    def stored(self):
        return sorted(p.name for p in (self.data / "data" / "servers").iterdir() if p.is_dir())

    def fail_b(self, date, **kwargs):
        directory = self.artifacts / "grade-srv-b"
        (directory / "snapshot.json").unlink(missing_ok=True)
        (directory / "error.txt").write_text("timed out after 120s waiting for the server to answer initialize\n", encoding="utf-8")
        (directory / "index.json").write_text(json.dumps([{"name": "srv-b", "errorKind": "timeout"}]), encoding="utf-8")
        return self.aggregate(date, **kwargs)

    def test_stays_for_three_failed_days_then_recovers(self):
        self.aggregate(DAYS[0])
        before = self.history("srv-b")
        for date in (D1, D2, D3):
            self.grade("srv-a", "A", 90)
            self.fail_b(date)
            self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
            row = self.rows()["srv-b"]
            self.assertEqual((row["grade"], row["lastChecked"]), ("A", GOOD))
            self.assertEqual(self.state("srv-b")["failing_since"], D1)
            self.assertEqual(self.history("srv-b"), before)
            self.assertFalse((self.server_dir("srv-b") / "error.txt").exists())
        self.grade("srv-b", "A", 80)
        self.aggregate(D4)
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.assertEqual(self.rows()["srv-b"]["lastChecked"], D4)
        self.assertIsNone(self.state("srv-b")["failing_since"])
        self.assertEqual([h["d"] for h in self.history("srv-b")], [GOOD, D4])
        self.assertEqual(self.history("srv-b")[0], before[0])

    def test_a_success_resets_the_count(self):
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.fail_b(D2)
        self.grade("srv-b", "A", 80)
        self.aggregate(D3)
        for date in (D4, DAYS[5], DAYS[6]):
            self.fail_b(date)
            self.assertIn("srv-b", self.site_names())
        self.fail_b(DAYS[7])
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_four_failed_days_drop_it_on_the_fourth(self):
        self.aggregate(GOOD)
        for date in (D1, D2, D3):
            self.fail_b(date)
            self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        output = self.fail_b(D4)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])
        self.assertFalse((self.site / "servers" / "srv-b.html").exists())
        self.assertFalse((self.site / "og" / "srv-b.png").exists())
        self.assertNotIn("srv-b", output)

    def test_a_regrade_below_a_drops_it_at_once(self):
        self.aggregate(GOOD)
        self.grade("srv-b", "B", 80)
        self.aggregate(D1)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_a_regrade_below_a_ends_grace_inside_the_window(self):
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.grade("srv-b", "B", 80)
        self.aggregate(D2)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_below_the_minimum_public_grade_is_hidden_at_once(self):
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.grade("srv-b", "F", 10)
        self.aggregate(D2)
        self.assertEqual(self.stored(), ["srv-a"])
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_an_unresolved_version_counts_as_a_failure(self):
        self.aggregate(GOOD)
        for date in (D1, D2, D3):
            self.set_plan(["srv-a"], unresolved=["srv-b"])
            self.aggregate(date)
            self.assertIn("srv-b", self.site_names(), date)
            self.assertEqual(self.rows()["srv-b"]["lastChecked"], GOOD)
            self.assertEqual([h["d"] for h in self.history("srv-b")], [GOOD])
        self.set_plan(["srv-a"], unresolved=["srv-b"])
        self.aggregate(D4)
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_a_server_that_was_never_published_gets_no_grace(self):
        self.configure([server_row("srv-a"), server_row("srv-b"), server_row("srv-new")], public_set="demo", grace_days=3)
        self.aggregate(GOOD)
        self.set_plan(["srv-a", "srv-b"], unresolved=["srv-new"])
        output = self.aggregate(D1)
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.assertNotIn("srv-new", self.stored())
        self.assertNotIn("srv-new", output)

    def test_a_server_that_was_dropped_for_a_low_grade_gets_no_grace(self):
        self.grade("srv-b", "B", 80)
        self.aggregate(GOOD)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.fail_b(D1)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_grace_days_zero_behaves_as_before(self):
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", grace_days=0)
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_grace_days_missing_behaves_as_zero(self):
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo")
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_one_day_of_grace(self):
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", grace_days=1)
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.fail_b(D2)
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_a_server_in_grace_counts_toward_the_cap_and_ranks_by_its_last_report(self):
        self.configure([server_row("srv-a"), server_row("srv-b"), server_row("srv-c")], public_set="demo",
                       grace_days=3, demo_max=2)
        self.grade("srv-a", "A", 70)
        self.grade("srv-b", "A", 80)
        self.aggregate(GOOD)
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.fail_b(D1)
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.grade("srv-c", "A", 95)
        self.fail_b(D2)
        self.assertEqual(self.site_names(), ["srv-b", "srv-c"])
        self.assertEqual(self.stored(), ["srv-b", "srv-c"])

    def test_the_run_summary_names_no_failing_server(self):
        self.aggregate(GOOD)
        output = self.fail_b(D1)
        self.assertNotIn("srv-b", output)
        self.assertIn("- kept: 1", output)

    def test_stale_state_without_a_failure_today_is_not_kept(self):
        self.aggregate(GOOD)
        self.set_plan(["srv-a"])
        self.aggregate(D1)
        self.assertEqual(self.site_names(), ["srv-a"])

    def test_a_gap_in_runs_counts_toward_the_limit(self):
        self.aggregate(GOOD)
        self.fail_b(DAYS[6])
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_a_date_before_the_last_good_check_gets_no_grace(self):
        self.aggregate(D2)
        self.fail_b(GOOD)
        self.assertEqual(self.stored(), ["srv-a"])

    def test_a_failing_rerun_after_a_success_the_same_day_keeps_the_success(self):
        self.aggregate(GOOD)
        self.fail_b(GOOD)
        row = self.rows()["srv-b"]
        self.assertEqual((row["grade"], row["lastChecked"]), ("A", GOOD))
        self.assertNotIn("note", row)
        self.assertIsNone(self.state("srv-b")["failing_since"])
        self.assertEqual([h["d"] for h in self.history("srv-b")], [GOOD])

    def test_exclusion_disabling_or_opting_out_during_grace_drops_it_at_once(self):
        cases = {
            "excluded": ([server_row("srv-a"), server_row("srv-b")], {"demo_exclude": {"srv-b": "Withdrawn"}}),
            "disabled": ([server_row("srv-a"), server_row("srv-b", enabled=False)], {}),
            "opted out": ([server_row("srv-a"), server_row("srv-b", enabled=False, opted_out=True)], {}),
        }
        for name, (rows, top) in cases.items():
            with self.subTest(name):
                self.aggregate(GOOD)
                self.fail_b(D1)
                self.assertIn("srv-b", self.site_names())
                self.configure(rows, plan_ids=["srv-a"], public_set="demo", grace_days=3, **top)
                self.aggregate(D2)
                self.assertEqual(self.site_names(), ["srv-a"])
                self.assertEqual(self.stored(), ["srv-a"])
                self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", grace_days=3)
                self.grade("srv-b", "A", 80)
                self.aggregate(D3)

    def test_a_regrade_of_the_stored_report_below_a_drops_it_during_grace(self):
        self.aggregate(GOOD)
        self.fail_b(D1)
        self.assertIn("srv-b", self.site_names())
        self.fail_b(D2, env={"STUB_REGRADE": "srv-b=B"})
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.stored(), ["srv-a"])

    def test_no_error_text_is_published(self):
        self.aggregate(GOOD)
        self.fail_b(D1)
        text = json.dumps(self.site_rows())
        self.assertNotIn("error", text.lower())
        self.assertNotIn("failing", text.lower())

    def test_the_note_is_present_only_while_in_grace(self):
        note = "The latest check didn't complete. Showing the last good result from 1 Dec 2026."
        self.aggregate(GOOD)
        self.assertNotIn("note", self.rows()["srv-b"])
        self.fail_b(D1)
        self.assertEqual(self.rows()["srv-b"]["note"], note)
        self.assertNotIn("note", self.rows()["srv-a"])
        self.fail_b(D2)
        self.assertEqual(self.rows()["srv-b"]["note"], note)
        self.grade("srv-b", "A", 80)
        self.aggregate(D3)
        self.assertNotIn("note", self.rows()["srv-b"])


if __name__ == "__main__":
    unittest.main()
