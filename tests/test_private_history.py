"""The private full grade history (--private-history): what it records, the public rebuild on re-entry, and the guard."""

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

import support
from support import AggregateCase, server_row

DAYS = [f"2026-12-{d:02d}" for d in range(1, 10)]
SECRET = "tok-SECRET-VALUE"


class PrivateHistoryCase(AggregateCase):
    def setUp(self):
        super().setUp()
        self.private = self.root / "private-history"
        self.configure([server_row("srv-a"), server_row("srv-b"), server_row("srv-c")],
                       public_set="demo", demo_max=2, grace_days=1)

    def run_private(self, date, deploying=True, **kwargs):
        extra = ("--private-history", str(self.private)) + (("--deploying",) if deploying else ())
        return self.run_aggregate(date, extra=extra, **kwargs)

    def day(self, date):
        done = self.run_private(date)
        self.assertEqual(done.returncode, 0, done.all_output)
        return done

    def private_lines(self, ident):
        path = self.private / "history" / f"{ident}.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def grades(self, a, b, c):
        for ident, (grade, score) in zip(("srv-a", "srv-b", "srv-c"), (a, b, c)):
            if grade is None:
                (self.artifacts / f"grade-{ident}" / "snapshot.json").unlink(missing_ok=True)
            else:
                self.grade(ident, grade, score)


class RecordingTest(PrivateHistoryCase):
    def test_records_days_outside_the_public_history(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))          # srv-c is cut by demo_max
        self.day(DAYS[0])
        self.grades(("A", 90), ("B", 60), ("A", 70))          # srv-b is below A
        self.day(DAYS[1])
        self.grades(("A", 90), (None, 0), ("A", 70))          # srv-b fails, no grace yet (never published)
        self.day(DAYS[2])
        self.grades((None, 0), ("A", 80), ("A", 70))          # srv-a fails: a grace day
        self.day(DAYS[3])
        self.grades((None, 0), ("A", 80), ("A", 70))          # srv-a fails again: dropped
        self.day(DAYS[4])
        a = {l["d"]: l for l in self.private_lines("srv-a")}
        self.assertEqual([a[d]["pub"] for d in DAYS[:5]], [True, True, True, True, False])
        self.assertEqual(a[DAYS[3]]["st"], "fail")
        self.assertEqual(a[DAYS[4]]["st"], "fail")
        b = {l["d"]: l for l in self.private_lines("srv-b")}
        self.assertEqual((b[DAYS[1]]["g"], b[DAYS[1]]["pub"]), ("B", False))
        self.assertEqual((b[DAYS[2]]["st"], b[DAYS[2]]["pub"]), ("fail", False))
        c = {l["d"]: l for l in self.private_lines("srv-c")}
        self.assertEqual((c[DAYS[0]]["g"], c[DAYS[0]]["pub"]), ("A", False))
        self.assertEqual(set(a[DAYS[0]]) - {"pub"}, {"d", "v", "g", "s", "t", "m", "src", "st"})

    def test_same_day_line_is_replaced(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        self.day(DAYS[0])
        self.assertEqual(len(self.private_lines("srv-a")), 1)

    def test_without_the_option_nothing_changes_and_no_private_directory(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.aggregate(DAYS[0])
        self.assertFalse(self.private.exists())

    def test_the_seed_marks_only_qualifying_lines_as_published(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.aggregate(DAYS[2])
        path = self.server_dir("srv-a") / "history.jsonl"
        good = self.history("srv-a")[0]
        stale = dict(good, d=DAYS[0], g="B")
        failed = dict(good, d=DAYS[1], g=None, s=None, st="fail")
        path.write_text("".join(json.dumps(l) + "\n" for l in (stale, failed, good)), encoding="utf-8")
        done = self.run_private(DAYS[3])
        by_day = {l["d"]: l["pub"] for l in self.private_lines("srv-a")}
        self.assertEqual(by_day, {DAYS[0]: False, DAYS[1]: False, DAYS[2]: True, DAYS[3]: True})
        self.assertNotEqual(done.returncode, 0, "the stale lines are still in the public file: the guard stops the run")

    def test_existing_public_history_is_seeded_as_published_days(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.aggregate(DAYS[0])
        self.day(DAYS[1])
        self.assertEqual([(l["d"], l["pub"]) for l in self.private_lines("srv-a")], [(DAYS[0], True), (DAYS[1], True)])

    def test_a_run_that_does_not_deploy_records_nothing_as_public(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        done = self.run_private(DAYS[0], deploying=False)
        self.assertEqual(done.returncode, 0, done.all_output)
        for ident in ("srv-a", "srv-b", "srv-c"):
            self.assertEqual([l["pub"] for l in self.private_lines(ident)], [False])
        self.day(DAYS[0])                                      # the same day, deployed: replaced with the real answer
        self.assertEqual([l["pub"] for l in self.private_lines("srv-a")], [True])
        self.assertEqual([l["pub"] for l in self.private_lines("srv-c")], [False])

    def test_a_server_removed_from_servers_yaml_loses_its_private_history(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", demo_max=2)
        self.day(DAYS[1])
        self.assertFalse((self.private / "history" / "srv-c.jsonl").exists())
        self.assertTrue((self.private / "history" / "srv-b.jsonl").exists())

    def test_lines_it_cannot_read_are_kept_as_they_are(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        path = self.private / "history" / "srv-a.jsonl"
        junk = [b"{broken", b"[1,2]", b'{"no":"date"}', b"\xff\xfe not utf-8 \x80"]
        path.write_bytes(b"".join(j + b"\n" for j in junk) + path.read_bytes())
        self.day(DAYS[1])
        data = path.read_bytes().split(b"\n")
        for j in junk:
            self.assertIn(j, data)
        self.assertEqual([l["d"] for l in self.private_lines_good("srv-a")], [DAYS[0], DAYS[1]])

    def private_lines_good(self, ident):
        out = []
        for raw in (self.private / "history" / f"{ident}.jsonl").read_bytes().split(b"\n"):
            try:
                value = json.loads(raw.decode("utf-8"))
            except ValueError:
                continue
            if isinstance(value, dict) and "d" in value:
                out.append(value)
        return out

    def test_opted_out_server_loses_its_private_history(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        self.configure([server_row("srv-a"), server_row("srv-b", enabled=False, opted_out=True), server_row("srv-c")],
                       plan_ids=["srv-a", "srv-c"], public_set="demo", demo_max=2)
        self.day(DAYS[1])
        self.assertFalse((self.private / "history" / "srv-b.jsonl").exists())
        self.assertTrue((self.private / "history" / "srv-a.jsonl").exists())


class ReentryTest(PrivateHistoryCase):
    def test_public_history_is_rebuilt_from_public_ok_days_only(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])                                      # srv-b public
        self.grades(("A", 90), ("B", 60), ("A", 70))
        self.day(DAYS[1])                                      # srv-b below A, hidden
        self.assertFalse(self.server_dir("srv-b").exists())
        self.grades(("A", 90), (None, 0), ("A", 70))
        self.day(DAYS[2])                                      # failed, not published
        self.grades(("A", 90), ("A", 85), ("A", 70))
        self.day(DAYS[3])                                      # back
        self.assertEqual([h["d"] for h in self.history("srv-b")], [DAYS[0], DAYS[3]])
        for line in self.history("srv-b"):
            self.assertEqual(set(line), {"d", "v", "g", "s", "t", "m", "src", "st"})
            self.assertEqual(line["st"], "ok")
        self.assertEqual(len(self.private_lines("srv-b")), 4)

    def test_a_grace_day_does_not_reach_the_public_history(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        self.grades(("A", 90), (None, 0), ("A", 70))
        self.day(DAYS[1])                                      # grace day for srv-b
        b = {l["d"]: l for l in self.private_lines("srv-b")}
        self.assertEqual((b[DAYS[1]]["st"], b[DAYS[1]]["pub"]), ("fail", True))
        self.assertEqual([h["d"] for h in self.history("srv-b")], [DAYS[0]])


class GuardTest(PrivateHistoryCase):
    def setUp(self):
        super().setUp()
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])

    def tamper(self, ident, lines):
        (self.server_dir(ident) / "history.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines), encoding="utf-8")

    def rerun(self):
        # a second run on the same day keeps today's line, so only the tampered older lines matter
        self.grades(("A", 90), ("A", 80), ("A", 70))
        return self.run_private(DAYS[1])

    def test_rejects_a_public_line_that_is_not_a_public_ok_day(self):
        extra = dict(self.history("srv-a")[0], d="2026-11-30")
        self.tamper("srv-a", [extra] + self.history("srv-a"))
        done = self.rerun()
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("not published", done.all_output)

    def test_rejects_a_changed_grade(self):
        self.tamper("srv-a", [dict(self.history("srv-a")[0], s=1)])
        self.assertNotEqual(self.rerun().returncode, 0)

    def test_rejects_a_pub_key_in_a_public_file(self):
        self.tamper("srv-a", [dict(self.history("srv-a")[0], pub=True)])
        self.assertNotEqual(self.rerun().returncode, 0)

    def test_without_the_private_store_it_rejects_low_grades_and_failures(self):
        original = self.history("srv-a")[0]
        for bad in ({"g": "B"}, {"st": "fail", "g": None}):
            with self.subTest(bad=bad):
                self.tamper("srv-a", [dict(original, **bad)])
                self.grades(("A", 90), ("A", 80), ("A", 70))
                self.assertNotEqual(self.run_aggregate(DAYS[1]).returncode, 0)

    def test_rejects_extra_keys_and_non_objects_in_a_public_history(self):
        good = self.history("srv-a")[0]
        for label, text in (("extra key", json.dumps(dict(good, note="x")) + "\n"), ("a list", "[1]\n"),
                            ("broken", "{broken\n"), ("missing key", json.dumps({k: v for k, v in good.items() if k != "t"}) + "\n")):
            with self.subTest(line=label):
                (self.server_dir("srv-a") / "history.jsonl").write_text(text, encoding="utf-8")
                self.grades(("A", 90), ("A", 80), ("A", 70))
                self.assertNotEqual(self.run_private(DAYS[1]).returncode, 0)
                self.assertNotEqual(self.run_aggregate(DAYS[1]).returncode, 0)

    def test_a_run_that_does_not_deploy_may_hold_todays_line(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        done = self.run_private(DAYS[1], deploying=False)
        self.assertEqual(done.returncode, 0, done.all_output)

    def test_pub_key_is_rejected_without_the_private_store_too(self):
        self.tamper("srv-a", [dict(self.history("srv-a")[0], pub=True)])
        self.assertNotEqual(self.run_aggregate(DAYS[1]).returncode, 0)


class PathAndLeakTest(PrivateHistoryCase):
    def test_private_directory_inside_data_or_site_is_refused(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        for inside in (self.data / "private", self.data / "data" / "servers", self.site / "x", self.site, self.data, self.root):
            with self.subTest(path=str(inside.relative_to(self.root))):
                done = self.run_aggregate(DAYS[0], extra=("--private-history", str(inside)))
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("--private-history", done.all_output)

    def test_the_output_names_no_private_only_date_or_grade(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        out = self.day(DAYS[0]).all_output
        self.grades(("A", 90), ("B", 61), ("A", 70))
        out += self.day(DAYS[1]).all_output
        self.grades(("A", 90), (None, 0), ("A", 70))
        out += self.day(DAYS[2]).all_output
        for needle in ("srv-", "B", "61", "fail"):
            self.assertNotIn(needle, out.replace("Leaderboard run (counts only)", "").replace("aggregate done", "")
                             .replace("failed", "").replace("graded", "").replace("requires-login", "")
                             .replace("kept", "").replace("paused", ""), needle)

    def test_private_only_data_never_reaches_the_site_or_data(self):
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[0])
        self.grades(("A", 90), ("B", 61), ("A", 70))
        self.day(DAYS[1])
        self.grades(("A", 90), (None, 0), ("A", 70))
        self.day(DAYS[2])
        self.grades(("A", 90), ("A", 80), ("A", 70))
        self.day(DAYS[3])
        private_only = ('"g":"B"', '"st":"fail"', '"pub"', "srv-c")
        scanned = 0
        for base in (self.data, self.site):
            for path in base.rglob("*"):
                if path.is_file() and path.suffix in {".json", ".jsonl", ".html", ".md", ".txt", ".xml"}:
                    scanned += 1
                    text = path.read_text(encoding="utf-8", errors="replace")
                    for needle in private_only + ((DAYS[1], DAYS[2]) if "srv-b" in str(path) else ()):
                        self.assertNotIn(needle, text, f"{needle} in {path}")
        self.assertGreater(scanned, 5)
        self.assertEqual([h["d"] for h in self.history("srv-b")], [DAYS[0], DAYS[3]])
        self.assertFalse(self.server_dir("srv-c").exists())


class PushPrivateHistoryTest(unittest.TestCase):
    SCRIPT = support.SCRIPTS / "push_private_history.sh"

    def setUp(self):
        import tempfile
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        shim = self.root / "shim"
        shim.mkdir()
        (shim / "base64").write_text("#!/bin/sh\nexec /usr/bin/base64 | tr -d '\\n'\n", encoding="utf-8")
        (shim / "base64").chmod(0o755)
        self.env = dict(os.environ, PATH=f"{shim}{os.pathsep}{os.environ['PATH']}", HISTORY_TOKEN=SECRET,
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
        self.git(["init", "--bare", "--quiet", "-b", "main", str(self.remote)])

    def git(self, args, cwd=None):
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def checkout(self) -> Path:
        path = self.root / "checkout"
        shutil.rmtree(path, ignore_errors=True)
        if self.git(["ls-remote", "--heads", str(self.remote), "leaderboard-history"]):
            self.git(["clone", "--quiet", "-b", "leaderboard-history", str(self.remote), str(path)])
        else:
            self.git(["init", "--quiet", "-b", "leaderboard-history", str(path)])
            self.git(["remote", "add", "origin", str(self.remote)], cwd=path)
        return path

    def push(self, path, env=None):
        return subprocess.run(["sh", str(self.SCRIPT), str(path)], capture_output=True, text=True, env=env or self.env, check=False)

    def write(self, path, text):
        file = path / "history" / "srv-a.jsonl"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")

    def test_appends_commits_and_keeps_history(self):
        path = self.checkout()
        self.write(path, '{"d":"2026-12-01"}\n')
        done = self.push(path)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        path = self.checkout()
        self.write(path, '{"d":"2026-12-01"}\n{"d":"2026-12-02"}\n')
        done = self.push(path)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        commits = self.git(["rev-list", "leaderboard-history"], cwd=self.remote).split()
        self.assertEqual(len(commits), 2)
        self.assertEqual(self.git(["ls-tree", "-r", "--name-only", "leaderboard-history"], cwd=self.remote), "history/srv-a.jsonl")
        self.assertNotIn(SECRET, done.stdout + done.stderr)
        self.assertNotIn("2026-12", done.stdout + done.stderr)

    def test_unchanged_history_pushes_nothing(self):
        path = self.checkout()
        self.write(path, '{"d":"2026-12-01"}\n')
        self.assertEqual(self.push(path).returncode, 0)
        path = self.checkout()
        self.assertEqual(self.push(path).returncode, 0)
        self.assertEqual(len(self.git(["rev-list", "leaderboard-history"], cwd=self.remote).split()), 1)

    def test_refuses_without_a_token(self):
        path = self.checkout()
        self.write(path, '{"d":"2026-12-01"}\n')
        env = {k: v for k, v in self.env.items() if k != "HISTORY_TOKEN"}
        done = self.push(path, env)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.git(["ls-remote", "--heads", str(self.remote)]), "")
        env["HISTORY_TOKEN"] = ""
        self.assertNotEqual(self.push(path, env).returncode, 0)


if __name__ == "__main__":
    unittest.main()
