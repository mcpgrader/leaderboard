"""aggregate.py in `public_set: demo` mode, end to end with a stub mcpgrader."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_min_public_grade import AGGREGATE, HERE, STUB, plan_entry

PLAN = HERE.parent / "scripts" / "plan.py"

HEADER = """\
min_public_grade: D
public_set: {mode}
demo_max: 10
demo_min_grade: A
demo_exclude:
{exclude}
servers:
"""


def row(ident, mode="graded"):
    return f"""- id: {ident}
  name: {ident.title()}
  maintainer: Test
  official: false
  category: test
  homepage: https://example.invalid
  transport: remote
  launch:
    url: https://example.invalid/{ident}
  args: []
  auth: {'none' if mode == 'graded' else 'oauth'}
  mode: {mode}
  enabled: true
  popularity: {{score: 1.0, evidence: test}}
"""


class DemoSetTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data, self.site, self.artifacts = self.root / "data", self.root / "site", self.root / "artifacts"
        self.data.mkdir()

    def configure(self, graded, login=(), mode="demo", exclude=None, cap=10):
        exclude_text = "".join(f"  {k}: {v}\n" for k, v in (exclude or {}).items()) or "  {}\n"
        text = HEADER.format(mode=mode, exclude=exclude_text.rstrip("\n")).replace("demo_max: 10", f"demo_max: {cap}")
        text += "".join(row(i) for i in graded) + "".join(row(i, "requires-login") for i in login)
        (self.root / "servers.yaml").write_text(text, encoding="utf-8")
        (self.root / "plan.json").write_text(
            json.dumps({"entries": [plan_entry(i) for i in graded], "unresolved": []}), encoding="utf-8")

    def grade(self, ident, grade, score, **extra):
        directory = self.artifacts / f"grade-{ident}"
        directory.mkdir(parents=True, exist_ok=True)
        snapshot = {"grade": grade, "score": score, **extra}
        (directory / "snapshot.json").write_text(json.dumps(snapshot), encoding="utf-8")

    def aggregate(self, date="2026-12-09", ok=True, **env_extra):
        summary = self.root / "summary.md"
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), **env_extra)
        done = subprocess.run(
            [sys.executable, str(AGGREGATE), "--servers", str(self.root / "servers.yaml"),
             "--plan", str(self.root / "plan.json"), "--artifacts", str(self.artifacts),
             "--data", str(self.data), "--mcpgrader", str(STUB), "--site", str(self.site), "--date", date],
            capture_output=True, text=True, env=env, check=False,
        )
        output = done.stdout + done.stderr
        self.assertEqual(done.returncode == 0, ok, output)
        return output + (summary.read_text(encoding="utf-8") if summary.is_file() else "")

    def published(self):
        rows = json.loads((self.site / "data" / "index.json").read_text(encoding="utf-8"))
        stored = sorted(p.name for p in (self.data / "data" / "servers").iterdir() if p.is_dir())
        pages = sorted(p.stem for p in (self.site / "servers").glob("*.html"))
        names = sorted(r["name"] for r in rows)
        self.assertEqual(stored, names)
        self.assertEqual(pages, names)
        return names

    def test_top_ten_a_servers_by_score(self):
        ids = [f"srv-{n:02d}" for n in range(15)]
        self.configure(ids)
        for n, ident in enumerate(ids):
            if n < 12:
                self.grade(ident, "A", 90 - n)
            elif n == 12:
                self.grade(ident, "B", 99)
            elif n == 13:
                self.grade(ident, "C", 99)
            else:
                self.grade(ident, "F", 99)
        output = self.aggregate()
        self.assertEqual(self.published(), ids[:10])
        self.assertIn("- graded: 10", output)
        for ident in ids[10:]:
            self.assertNotIn(ident, output)

    def test_fewer_than_the_cap_is_never_padded(self):
        ids = ["srv-a1", "srv-a2", "srv-a3", "srv-b1", "srv-c1"]
        self.configure(ids)
        for ident, grade in zip(ids, "AAABC"):
            self.grade(ident, grade, 80)
        output = self.aggregate()
        self.assertEqual(self.published(), ids[:3])
        self.assertIn("- graded: 3", output)

    def test_a_full_tie_at_the_cut_shares_the_rank(self):
        ids = ["srv-c", "srv-a", "srv-b", "srv-d"]
        self.configure(ids, cap=2)
        for ident in ids[:3]:
            self.grade(ident, "A", 90)
        self.grade("srv-d", "A", 95)
        self.aggregate()
        # srv-d is first; the other three tie with the 2nd on every signal, so all share rank 2.
        self.assertEqual(self.published(), ["srv-a", "srv-b", "srv-c", "srv-d"])

    def test_tie_breaks_decide_the_cut(self):
        ids = ["srv-exact", "srv-warn", "srv-tokens", "srv-loser"]
        self.configure(ids, cap=3)
        tokens = lambda n: {"toolsListTokens": {"o200k_base": n}}
        self.grade("srv-exact", "A", 92, scoreExact=92.4, metrics=tokens(9000))
        self.grade("srv-warn", "A", 92, scoreExact=92.2, findings=[{"severity": "info"}], metrics=tokens(900))
        self.grade("srv-tokens", "A", 92, scoreExact=92.2, findings=[{"severity": "info"}], metrics=tokens(500))
        self.grade("srv-loser", "A", 92, scoreExact=92.2, findings=[{"severity": "warn"}], metrics=tokens(100))
        self.aggregate()
        self.assertEqual(self.published(), ["srv-exact", "srv-tokens", "srv-warn"])

    def test_demo_passes_hide_distribution(self):
        self.configure(["srv-a"])
        self.grade("srv-a", "A", 95)
        self.aggregate()
        args = json.loads((self.site / "stub-args.json").read_text(encoding="utf-8"))
        self.assertTrue(args["hide_distribution"])

    def test_card_date_is_the_run_date(self):
        self.configure(["srv-a"])
        self.grade("srv-a", "A", 95)
        self.aggregate(date="2026-12-09")
        args = json.loads((self.site / "stub-args.json").read_text(encoding="utf-8"))
        self.assertEqual(args["card_date"], "2026-12-09")

    def test_a_server_that_regrades_to_b_disappears(self):
        self.configure(["srv-a", "srv-b"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.aggregate("2026-12-08")
        self.assertEqual(self.published(), ["srv-a", "srv-b"])
        self.grade("srv-b", "B", 80)
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a"])
        self.assertFalse((self.data / "data" / "servers" / "srv-b").exists())
        self.assertFalse((self.site / "og" / "srv-b.png").exists())
        self.assertNotIn("srv-b", output)

    def test_a_stored_server_pushed_out_of_the_cap_is_removed(self):
        self.configure(["srv-a", "srv-b"], cap=2)
        self.grade("srv-a", "A", 70)
        self.grade("srv-b", "A", 60)
        self.aggregate("2026-12-08")
        self.configure(["srv-a", "srv-b", "srv-c"], cap=2)
        self.grade("srv-c", "A", 95)
        self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a", "srv-c"])

    def test_excluded_server_is_never_published(self):
        self.configure(["srv-a", "srv-b"], exclude={"srv-a": "Withdrawn at the maintainer's request"})
        self.grade("srv-a", "A", 99)
        self.grade("srv-b", "A", 80)
        output = self.aggregate()
        self.assertEqual(self.published(), ["srv-b"])
        self.assertNotIn("srv-a", output)

    def test_requires_login_and_failing_rows_are_absent(self):
        self.configure(["srv-a", "srv-f"], login=["srv-login"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-f", "A", 80)
        output = self.aggregate("2026-12-08")
        self.assertEqual(self.published(), ["srv-a", "srv-f"])
        self.assertIn("- requires-login: 0", output)
        (self.artifacts / "grade-srv-f" / "snapshot.json").unlink()
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a"])
        self.assertIn("- failed: 0", output)
        self.assertIn("- kept: 0", output)
        self.assertNotIn("srv-login", output)
        self.assertFalse((self.site / "servers" / "srv-login.html").exists())

    def test_guard_fails_on_a_page_outside_the_set(self):
        self.configure(["srv-a", "srv-b"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "B", 80)
        output = self.aggregate(ok=False, STUB_EXTRA_PAGE="srv-b")
        self.assertNotIn("srv-b", output)

    def test_old_layout_leftovers_are_removed(self):
        self.configure(["srv-a"])
        self.grade("srv-a", "A", 90)
        self.aggregate("2026-12-08")
        root = self.data / "data"
        (root / "servers" / "stray.txt").write_text("x", encoding="utf-8")
        (root / "servers" / "old-dir").mkdir()
        (root / "servers" / "old-dir" / "snapshot.json").write_text("{}", encoding="utf-8")
        (root / "old.json").write_text("x", encoding="utf-8")
        (root / "servers" / "srv-a" / "notes.txt").write_text("x", encoding="utf-8")
        (root / "servers" / "srv-a" / "sub").mkdir()
        self.aggregate("2026-12-09")
        self.assertEqual(sorted(p.name for p in root.iterdir()), ["meta.json", "servers"])
        self.assertEqual(sorted(p.name for p in (root / "servers").iterdir()), ["index.json", "srv-a"])
        self.assertEqual(
            sorted(p.name for p in (root / "servers" / "srv-a").iterdir()),
            ["history.jsonl", "report.json", "report.md", "snapshot.json", "state.json"])

    def test_stored_dir_of_an_id_no_longer_listed_is_removed(self):
        self.configure(["srv-a", "srv-gone"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-gone", "A", 80)
        self.aggregate("2026-12-08")
        self.configure(["srv-a"])
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a"])
        self.assertNotIn("srv-gone", output)

    def test_failed_probe_of_a_stored_a_server_drops_it_for_the_day(self):
        self.configure(["srv-a", "srv-b"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.aggregate("2026-12-08")
        (self.artifacts / "grade-srv-b" / "snapshot.json").unlink()
        output = self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a"])
        self.assertNotIn("srv-b", output)
        self.grade("srv-b", "A", 80)
        self.aggregate("2026-12-10")
        self.assertEqual(self.published(), ["srv-a", "srv-b"])

    def test_zero_a_servers_builds_an_empty_site(self):
        self.configure(["srv-b", "srv-c"])
        self.grade("srv-b", "B", 90)
        self.grade("srv-c", "C", 80)
        output = self.aggregate()
        self.assertEqual(self.published(), [])
        self.assertEqual(json.loads((self.data / "data" / "servers" / "index.json").read_text(encoding="utf-8")), [])
        self.assertIn("- graded: 0", output)

    def test_stale_last_checked_is_not_published(self):
        self.configure(["srv-a", "srv-b"])
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.aggregate("2026-12-08")
        self.configure(["srv-a", "srv-b"])
        (self.root / "plan.json").write_text(
            json.dumps({"entries": [plan_entry("srv-a")], "unresolved": []}), encoding="utf-8")
        self.aggregate("2026-12-09")
        self.assertEqual(self.published(), ["srv-a"])

    def test_plan_skips_excluded_servers(self):
        self.configure(["srv-a", "srv-x"], exclude={"srv-x": "Not cleared"})
        out = self.root / "planned.json"
        for mode, expected in (("demo", ["srv-a"]), ("full", ["srv-a", "srv-x"])):
            self.configure(["srv-a", "srv-x"], mode=mode, exclude={"srv-x": "Not cleared"})
            done = subprocess.run(
                [sys.executable, str(PLAN), "--servers", str(self.root / "servers.yaml"), "--ids", "srv-a,srv-x",
                 "--out", str(out)], capture_output=True, text=True, check=False)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual([e["id"] for e in json.loads(out.read_text(encoding="utf-8"))["entries"]], expected)

    def test_notice_and_pages_are_passed_in_demo_mode_only(self):
        self.configure(["srv-a"])
        self.grade("srv-a", "A", 90)
        self.aggregate()
        passed = json.loads((self.site / "stub-args.json").read_text(encoding="utf-8"))
        self.assertTrue(passed["notice"].startswith("Demo: a small selection"))
        self.configure(["srv-a"], mode="full")
        self.aggregate("2026-12-10")
        passed = json.loads((self.site / "stub-args.json").read_text(encoding="utf-8"))
        self.assertIsNone(passed["notice"])

    def test_full_mode_still_publishes_below_a(self):
        self.configure(["srv-a", "srv-b"], mode="full")
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "C", 80)
        self.aggregate()
        self.assertEqual(self.published(), ["srv-a", "srv-b"])


if __name__ == "__main__":
    unittest.main()
