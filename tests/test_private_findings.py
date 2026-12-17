"""Private security findings (scripts/private_findings.py and aggregate.py): the published report keeps only the rule id,
severity and count of a SEC006, SEC010 or SEC011 finding, and a server that gains one is embargoed for 90 days."""

import datetime
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

import support
from support import AggregateCase, server_row

import private_findings
from private_findings import (
    EMBARGO_DAYS, PRIVATE_MESSAGE, PRIVATE_RULES, has_more, leaks, private_counts, redact_markdown, redact_report,
    secrets_of,
)

EXPR = {
    "id": "SEC006", "severity": "warn", "category": "security", "tool": "run_report",
    "message": "Free-text expression parameter `expr` is passed on unchecked",
    "fix": "Limit `expr` to a fixed set of report names.",
    "specUrl": None, "jsonPointer": "/tools/0/inputSchema/properties/expr", "affectedToolNames": ["run_report"],
}
SHELL = dict(EXPR, tool="run_shell", message="Unconstrained shell parameter `cmd` accepts any string",
             jsonPointer="/tools/1/inputSchema/properties/cmd", affectedToolNames=["run_shell"])
HEADER = {
    "id": "SEC011", "severity": "info", "category": "security", "tool": "call_api",
    "message": "Parameter `api_token` looks like a secret but `x-mcp-header` copies it into an HTTP header",
    "fix": "Remove `x-mcp-header` from the parameter.", "specUrl": None,
    "jsonPointer": "/tools/2/inputSchema/properties/api_token/x-mcp-header",
}
PUBLIC = {
    "id": "SEC007", "severity": "info", "category": "security", "tool": "drop_table",
    "message": "Destructive-sounding tool `drop_table` has no destructiveHint", "fix": "Add annotations",
    "specUrl": None, "jsonPointer": "/tools/3",
}
QUALITY = {
    "id": "QUAL013", "severity": "info", "category": "quality", "tool": None,
    "message": "3 tools do not say what they return", "fix": "Say what it returns", "specUrl": None,
    "jsonPointer": "/tools", "deduction": 10, "affectedTools": ["a", "b", "c"],
}

EXAMPLE_REPORT_MD = """## mcpgrader: grade A (94/100)

| Category | Score | Findings |
|---|---|---|
| Security | 88 | 1 finding: 1 warn |

### Top findings

| Severity | Id | Tool | Message | Fix |
|---|---|---|---|---|
| warn | SEC006 | run\\_report | Free-text expression parameter `expr` is passed on unchecked | Limit `expr` to a fixed set of report names. |
| info | QUAL013 | × 3 tools | 3 tools do not say what they return | Say what it returns |

**Affected tools**

- SEC006 (1 tool): run\\_report
- QUAL013 (3 tools): a, b, c
"""


def day(offset: int) -> str:
    return (datetime.date(2026, 12, 1) + datetime.timedelta(days=offset)).isoformat()


class RedactionTest(unittest.TestCase):
    def report(self, *findings, **extra):
        return {"grade": "A", "score": 92, "scoreExact": 91.6, "findings": list(findings), **extra}

    def test_private_findings_keep_only_rule_severity_and_count(self):
        report = self.report(EXPR, SHELL, HEADER, PUBLIC, QUALITY)
        redacted = redact_report(report)
        self.assertEqual(private_counts(redacted), {"SEC006": 2, "SEC011": 1})
        self.assertEqual([f["id"] for f in redacted["findings"]], ["SEC006", "SEC006", "SEC011", "SEC007", "QUAL013"])
        for finding in redacted["findings"][:3]:
            self.assertEqual(finding["message"], PRIVATE_MESSAGE)
            for key in ("tool", "fix", "specUrl", "jsonPointer"):
                self.assertIsNone(finding[key], key)
            self.assertNotIn("affectedToolNames", finding)
            self.assertEqual(set(finding), {"id", "severity", "category", "tool", "message", "fix", "specUrl", "jsonPointer"})
        self.assertEqual([f["severity"] for f in redacted["findings"][:3]], ["warn", "warn", "info"])
        self.assertEqual(redacted["findings"][3:], [PUBLIC, QUALITY], "other findings keep their detail")
        self.assertEqual((redacted["grade"], redacted["score"], redacted["scoreExact"]), ("A", 92, 91.6))
        text = json.dumps(redacted)
        for secret in ("run_report", "run_shell", "api_token", "properties/expr", "fixed set of report"):
            self.assertNotIn(secret, text)
        self.assertEqual(report["findings"][0], EXPR, "the input is not changed")

    def test_redacting_twice_changes_nothing_and_a_clean_report_is_untouched(self):
        once = redact_report(self.report(EXPR, QUALITY))
        self.assertEqual(redact_report(once), once)
        clean = self.report(PUBLIC, QUALITY)
        self.assertIs(redact_report(clean), clean)

    def test_quoting_lists_drop_items_that_mention_a_private_finding(self):
        report = self.report(EXPR, QUALITY, whyNotA=["Security: SEC006 on run_report", "Quality: 3 tools lack returns"],
                             caps=[{"rule": "SEC006", "reason": "expr"}], whyNotAParts=[[{"text": "run_report"}]])
        redacted = redact_report(report)
        self.assertEqual(redacted["whyNotA"], ["Quality: 3 tools lack returns"])
        self.assertEqual(redacted["caps"], [])
        self.assertEqual(redacted["whyNotAParts"], [])

    def test_markdown_rows_are_reduced_and_other_mentions_dropped(self):
        text = redact_markdown(EXAMPLE_REPORT_MD, self.report(EXPR, QUALITY))
        self.assertIn(f"| warn | SEC006 |  | {PRIVATE_MESSAGE} |  |", text)
        self.assertIn("| info | QUAL013 | × 3 tools |", text)
        self.assertIn("- QUAL013 (3 tools): a, b, c", text)
        self.assertNotIn("run\\_report", text)
        self.assertNotIn("fixed set of report", text)
        self.assertFalse(leaks(text, secrets_of(self.report(EXPR))))
        self.assertEqual(redact_markdown(EXAMPLE_REPORT_MD, self.report(QUALITY)), EXAMPLE_REPORT_MD)

    def test_leaks_finds_a_message_in_markdown_or_html(self):
        secrets = secrets_of(self.report(EXPR, PUBLIC))
        self.assertEqual(secrets, [EXPR["message"]], "only private messages are searched for")
        self.assertTrue(leaks(EXAMPLE_REPORT_MD, secrets))
        self.assertTrue(leaks("<li>Free-text expression parameter <code>expr</code> is passed on&#32;unchecked</li>", secrets))
        self.assertFalse(leaks("<li>run_report</li><li>expr</li>", secrets), "a tool or parameter name alone is public")
        self.assertEqual(secrets_of(redact_report(self.report(EXPR))), [])

    def test_counts_compare_per_rule(self):
        self.assertTrue(has_more({"SEC006": 1}, {}))
        self.assertTrue(has_more({"SEC006": 2}, {"SEC006": 1}))
        self.assertTrue(has_more({"SEC010": 1}, {"SEC006": 3}))
        self.assertFalse(has_more({"SEC006": 1}, {"SEC006": 1, "SEC011": 1}))
        self.assertFalse(has_more({}, {}))
        self.assertEqual(private_counts({"findings": "not a list"}), {})

    def test_the_rule_list_is_the_agreed_one_and_the_policy_names_it(self):
        self.assertEqual(PRIVATE_RULES, frozenset({"SEC006", "SEC010", "SEC011"}))
        self.assertEqual(EMBARGO_DAYS, 90)
        for path in (support.REPO / "POLICY.md", support.REPO / "docs" / "site" / "methodology.md",
                     support.REPO / "docs" / "site" / "notice-process.md"):
            text = path.read_text(encoding="utf-8")
            for rule in PRIVATE_RULES:
                self.assertIn(rule, text, f"{path.name} must name {rule}")
            self.assertIn("90 days", text, path.name)


class EmbargoCase(AggregateCase):
    def setUp(self):
        super().setUp()
        self.private = self.root / "private-history"
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", demo_max=10, grace_days=1)

    def run_day(self, date, private=True, **kwargs):
        extra = ("--private-history", str(self.private), "--deploying") if private else ("--deploying",)
        done = self.run_aggregate(date, extra=extra, **kwargs)
        self.assertEqual(done.returncode, 0, done.all_output)
        self.assertNotIn("srv-a", done.all_output, "no id is printed")
        return done

    def record(self, ident="srv-a"):
        path = self.private / "embargo" / f"{ident}.json"
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None

    def private_lines(self, ident="srv-a"):
        path = self.private / "history" / f"{ident}.jsonl"
        return {l["d"]: l for l in map(json.loads, path.read_text(encoding="utf-8").splitlines())}

    def report(self, ident="srv-a"):
        return json.loads((self.server_dir(ident) / "report.json").read_text(encoding="utf-8"))

    def page(self, ident="srv-a"):
        return (self.site / "servers" / f"{ident}.html").read_text(encoding="utf-8")

    def published_text(self):
        """Everything committed to `data` or written to the site, but the stored snapshots: the stub copies a
        snapshot's findings into its report, so its fixture snapshots hold them, while a real snapshot is only the
        server's public tool list."""
        texts = []
        for base in (self.data, self.site):
            for path in base.rglob("*"):
                if path.is_file() and ".git" not in path.parts and path.name != "snapshot.json":
                    texts.append(path.read_text(encoding="utf-8", errors="replace"))
        return "\n".join(texts)

    def seed_published_finding(self, *findings):
        """The stored state of a server that was published with these findings before this change
        (an existing published finding): a clean first run, then its stored snapshot and report are given the findings, unredacted."""
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        for name in ("snapshot.json", "report.json"):
            path = self.server_dir("srv-a") / name
            data = json.loads(path.read_text(encoding="utf-8"))
            path.write_text(json.dumps(dict(data, findings=list(findings))), encoding="utf-8")


class RedactedPublishingTest(EmbargoCase):
    def test_an_already_published_finding_stays_published_with_its_detail_redacted(self):
        self.seed_published_finding(EXPR, QUALITY)
        self.grade("srv-a", "A", 90, findings=[EXPR, QUALITY])
        self.run_day(day(1))
        self.assertIn("srv-a", self.site_names())
        report = self.report()
        self.assertEqual(private_counts(report), {"SEC006": 1})
        self.assertEqual(report["findings"][0]["message"], PRIVATE_MESSAGE)
        self.assertEqual(report["findings"][1], QUALITY)
        self.assertEqual((report["grade"], report["score"]), ("A", 90), "grade and score as computed")
        self.assertEqual(self.state("srv-a")["last_checked"], day(1))
        self.assertIn(f"SEC006  {PRIVATE_MESSAGE}", self.page())
        published = self.published_text()
        self.assertNotIn(EXPR["message"], published)
        self.assertNotIn("run_report", published)
        record = self.record()
        self.assertEqual((record["state"], record["released_counts"]), ("released", {"SEC006": 1}),
                         "nothing new, so no embargo; the published count is remembered")
        self.assertNotIn("findings", record)
        self.assertTrue(self.private_lines()[day(1)]["pub"])

    def test_public_security_findings_keep_their_detail(self):
        self.grade("srv-a", "A", 90, findings=[PUBLIC])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.assertEqual(self.report()["findings"], [PUBLIC])
        self.assertIn(PUBLIC["message"], self.page())
        self.assertFalse((self.private / "embargo").exists())

    def test_the_guard_fails_when_a_private_message_reaches_the_site(self):
        self.seed_published_finding(EXPR)
        self.grade("srv-a", "A", 90, findings=[EXPR])
        done = self.run_aggregate(day(1), extra=("--private-history", str(self.private)),
                                  env={"STUB_SITE_LEAK": "<p>Free-text expression parameter <code>expr</code> is passed on unchecked</p>"})
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("detail of a private security finding", done.all_output)
        self.assertNotIn("srv-a", done.all_output)


class EmbargoTest(EmbargoCase):
    def test_a_new_server_with_a_private_finding_is_not_published_and_is_recorded(self):
        self.grade("srv-a", "A", 95, findings=[EXPR, HEADER])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertFalse(self.server_dir("srv-a").exists())
        record = self.record()
        self.assertEqual((record["since"], record["until"], record["last_seen"]), (day(0), day(90), day(0)))
        self.assertEqual(record["counts"], {"SEC006": 1, "SEC011": 1})
        self.assertEqual(record["published_counts"], {})
        self.assertEqual(record["findings"], [EXPR, HEADER], "the private record has the full detail")
        self.assertFalse(self.private_lines()[day(0)]["pub"])
        self.assertNotIn("run_report", self.published_text())

    def test_a_published_server_that_gains_one_keeps_its_last_published_state(self):
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        before = {n: (self.server_dir("srv-a") / n).read_bytes() for n in ("snapshot.json", "report.json", "state.json", "history.jsonl")}
        self.grade("srv-a", "A", 93, findings=[EXPR], tools=[{"hash": "new"}])
        self.run_day(day(1))
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        for name, data in before.items():
            self.assertEqual((self.server_dir("srv-a") / name).read_bytes(), data, name)
        self.assertEqual(self.record()["since"], day(1))
        self.assertEqual(self.record()["published_counts"], {})
        self.assertFalse(self.private_lines()[day(1)]["pub"], "the embargoed day is not a published day")
        self.assertNotIn(EXPR["message"], self.published_text())
        # Still there the next day, with the same window.
        self.run_day(day(2))
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        self.assertEqual(self.state("srv-a")["last_checked"], day(0))
        self.assertEqual((self.record()["since"], self.record()["last_seen"]), (day(1), day(2)))

    def test_more_findings_of_a_published_rule_is_new(self):
        self.seed_published_finding(EXPR)
        self.grade("srv-a", "A", 90, findings=[EXPR, SHELL])
        self.run_day(day(1))
        self.assertIn("srv-a", self.site_names())
        self.assertEqual(private_counts(self.report()), {"SEC006": 1}, "the last published state is kept")
        self.assertEqual(self.record()["counts"], {"SEC006": 2})
        self.assertEqual(self.record()["published_counts"], {"SEC006": 1})
        self.assertNotIn("run_shell", self.published_text())

    def test_a_regrade_without_the_finding_clears_the_embargo(self):
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.grade("srv-a", "A", 93, findings=[EXPR])
        self.run_day(day(1))
        self.assertIsNotNone(self.record())
        self.grade("srv-a", "A", 94)
        self.run_day(day(2))
        self.assertIsNone(self.record())
        self.assertEqual((self.state("srv-a")["last_checked"], self.state("srv-a")["score"]), (day(2), 94))
        self.assertTrue(self.private_lines()[day(2)]["pub"])

    def test_after_90_days_the_finding_is_published_redacted(self):
        self.grade("srv-a", "A", 95, findings=[EXPR])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.run_day(day(EMBARGO_DAYS - 1))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertEqual(self.record()["since"], day(0))
        self.run_day(day(EMBARGO_DAYS))
        self.assertEqual(self.site_names(), ["srv-a", "srv-b"])
        released = {"id": "srv-a", "state": "released", "released": day(EMBARGO_DAYS), "released_counts": {"SEC006": 1}}
        self.assertEqual(self.record(), released, "only the released counts are kept, not the findings")
        report = self.report()
        self.assertEqual((report["grade"], report["score"]), ("A", 95))
        self.assertEqual(report["findings"][0]["message"], PRIVATE_MESSAGE)
        self.assertNotIn(EXPR["message"], self.published_text())
        # From now on it is the published state: the next day is not new.
        self.run_day(day(EMBARGO_DAYS + 1))
        self.assertIn("srv-a", self.site_names())
        self.assertEqual(self.record(), released)

    def test_a_window_that_ends_outside_the_published_set_is_not_started_again(self):
        # demo_max 1: srv-b ranks first, so srv-a is outside the set on the day its window ends.
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", demo_max=1, grace_days=1)
        self.grade("srv-a", "A", 95, findings=[EXPR])
        self.grade("srv-b", "A", 99)
        self.run_day(day(0))
        self.run_day(day(EMBARGO_DAYS))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertFalse(self.server_dir("srv-a").exists(), "outside the set, so nothing is stored for it")
        self.assertEqual(self.record()["state"], "released")
        # The next day srv-b drops below A, so srv-a is in the set: it is published at once, not held again.
        self.grade("srv-b", "B", 80)
        self.run_day(day(EMBARGO_DAYS + 1))
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.state("srv-a")["last_checked"], day(EMBARGO_DAYS + 1))
        self.assertEqual(private_counts(self.report()), {"SEC006": 1})
        self.assertEqual(self.record()["released_counts"], {"SEC006": 1})
        self.assertTrue(self.private_lines()[day(EMBARGO_DAYS + 1)]["pub"])
        self.assertNotIn(EXPR["message"], self.published_text())

    def test_after_the_window_a_new_finding_or_one_that_comes_back_is_held_again(self):
        self.grade("srv-a", "A", 95, findings=[EXPR])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.run_day(day(EMBARGO_DAYS))
        self.assertIn("srv-a", self.site_names())
        # One more of the same rule: a new window, which remembers what was released. (The stub keeps a stored
        # snapshot unless the tools hash changes, so each change of findings comes with new tools, as it would.)
        self.grade("srv-a", "A", 95, findings=[EXPR, SHELL], tools=[{"hash": "two"}])
        self.run_day(day(EMBARGO_DAYS + 1))
        record = self.record()
        self.assertEqual((record["state"], record["since"]), ("embargo", day(EMBARGO_DAYS + 1)))
        self.assertEqual((record["released_counts"], record["counts"]), ({"SEC006": 1}, {"SEC006": 2}))
        self.assertEqual(private_counts(self.report()), {"SEC006": 1}, "the last published state is kept")
        # Fixed: the window closes and, with nothing left, so does the record.
        self.grade("srv-a", "A", 96, tools=[{"hash": "fixed"}])
        self.run_day(day(EMBARGO_DAYS + 2))
        self.assertIsNone(self.record())
        self.assertEqual(private_counts(self.report()), {})
        # The finding comes back: it was fixed and is new again.
        self.grade("srv-a", "A", 95, findings=[EXPR], tools=[{"hash": "back"}])
        self.run_day(day(EMBARGO_DAYS + 3))
        self.assertEqual(self.record()["since"], day(EMBARGO_DAYS + 3))
        self.assertEqual(self.state("srv-a")["last_checked"], day(EMBARGO_DAYS + 2))

    def test_without_the_private_store_the_embargo_does_not_lift(self):
        self.grade("srv-a", "A", 95, findings=[EXPR])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0), private=False)
        self.run_day(day(EMBARGO_DAYS + 30), private=False)
        self.assertEqual(self.site_names(), ["srv-b"])

    def test_a_rule_change_that_finds_one_in_a_kept_state_hides_the_server(self):
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        # Today's probe of srv-a fails (grace), and the regrade of its stored snapshot now finds SEC006.
        self.remove_artifact("srv-a")
        path = self.server_dir("srv-a") / "snapshot.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), findings=[EXPR])), encoding="utf-8")
        self.run_day(day(1))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertFalse(self.server_dir("srv-a").exists())
        self.assertEqual(self.record()["since"], day(1))
        self.assertNotIn(EXPR["message"], self.published_text())

    def test_a_rule_change_that_finds_one_in_a_probed_server_hides_it(self):
        # A new mcpgrader finds SEC006 both in today's probe and in the stored (published) snapshot.
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.grade("srv-a", "A", 90, findings=[EXPR])
        path = self.server_dir("srv-a") / "snapshot.json"
        path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), findings=[EXPR])), encoding="utf-8")
        self.run_day(day(1))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertFalse(self.server_dir("srv-a").exists())
        self.assertEqual((self.record()["state"], self.record()["since"]), ("embargo", day(1)))
        self.assertNotIn("SEC006", json.dumps(self.site_rows()))

    def test_a_published_finding_is_not_held_after_the_server_drops_out_and_returns(self):
        self.seed_published_finding(EXPR)
        self.grade("srv-a", "A", 90, findings=[EXPR])
        self.run_day(day(1))                                  # published, redacted, count remembered
        # demo_max 1 and a better srv-b: srv-a leaves the published set and its directory is removed.
        self.configure([server_row("srv-a"), server_row("srv-b")], public_set="demo", demo_max=1, grace_days=1)
        self.grade("srv-b", "A", 99, tools=[{"hash": "better"}])
        self.run_day(day(2))
        self.assertEqual(self.site_names(), ["srv-b"])
        self.assertFalse(self.server_dir("srv-a").exists())
        # srv-b drops below A: srv-a is back at once, not held for 90 days.
        self.grade("srv-b", "B", 80)
        self.run_day(day(3))
        self.assertEqual(self.site_names(), ["srv-a"])
        self.assertEqual(self.state("srv-a")["last_checked"], day(3))
        self.assertEqual(self.record()["state"], "released")

    def test_a_run_that_is_not_published_remembers_nothing(self):
        self.seed_published_finding(EXPR)
        self.grade("srv-a", "A", 90, findings=[EXPR])
        done = self.run_aggregate(day(1), extra=("--private-history", str(self.private)))
        self.assertEqual(done.returncode, 0, done.all_output)
        self.assertIsNone(self.record())

    def test_a_failed_probe_keeps_the_embargo_record(self):
        self.grade("srv-a", "A", 90)
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.grade("srv-a", "A", 93, findings=[EXPR])
        self.run_day(day(1))
        self.remove_artifact("srv-a")
        self.run_day(day(1))
        self.assertEqual(self.record()["since"], day(1))

    def test_an_opted_out_server_loses_its_record(self):
        self.grade("srv-a", "A", 95, findings=[EXPR])
        self.grade("srv-b", "A", 80)
        self.run_day(day(0))
        self.assertIsNotNone(self.record())
        self.configure([server_row("srv-a", enabled=False, opted_out=True), server_row("srv-b")],
                       public_set="demo", demo_max=10, grace_days=1)
        self.run_day(day(1))
        self.assertIsNone(self.record())


class PushEmbargoTest(unittest.TestCase):
    """scripts/push_private_history.sh also commits embargo/, and the removal of its last record."""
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
        self.env = dict(os.environ, PATH=f"{shim}{os.pathsep}{os.environ['PATH']}", HISTORY_TOKEN="tok",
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

    def push(self, path):
        done = subprocess.run(["sh", str(self.SCRIPT), str(path)], capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertNotIn("srv-a", done.stdout + done.stderr)

    def tree(self):
        return self.git(["ls-tree", "-r", "--name-only", "leaderboard-history"], cwd=self.remote).splitlines()

    def test_embargo_records_are_committed_and_their_removal_too(self):
        path = self.checkout()
        (path / "history").mkdir()
        (path / "history" / "srv-a.jsonl").write_text('{"d":"2026-12-01"}\n', encoding="utf-8")
        self.push(path)                                       # no embargo/ at all
        self.assertEqual(self.tree(), ["history/srv-a.jsonl"])
        path = self.checkout()
        (path / "embargo").mkdir()
        (path / "embargo" / "srv-a.json").write_text('{"since":"2026-12-02"}\n', encoding="utf-8")
        self.push(path)
        self.assertEqual(self.tree(), ["embargo/srv-a.json", "history/srv-a.jsonl"])
        path = self.checkout()
        shutil.rmtree(path / "embargo")                       # the last record was cleared
        self.push(path)
        self.assertEqual(self.tree(), ["history/srv-a.jsonl"])


if __name__ == "__main__":
    unittest.main()
