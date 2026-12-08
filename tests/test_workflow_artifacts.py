"""Guard: no artifact with real third-party data may stay downloadable after a workflow run.

- ci.yml grades real canary servers, so it must upload no artifact at all.
- daily.yml grades real servers. Every job that uploads an artifact must be awaited by a `cleanup`
  job that runs `if: always()`, has `actions: write`, and deletes the run's artifacts.

It also guards publishing: every push to the data branch, Pages upload and deploy needs the PUBLISH_ENABLED
repository variable, a manual one needs an empty `ids` input, the schedule is fixed, and every action is
pinned to a commit SHA.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
UPLOADS = ("actions/upload-artifact@", "actions/upload-pages-artifact@")
PUBLISH_ACTIONS = ("actions/upload-pages-artifact@", "actions/deploy-pages@", "actions/configure-pages@")
PUSH_SCRIPT = "scripts/push_data.sh"


def load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def uploading_jobs(workflow: dict) -> set[str]:
    return {
        name for name, job in workflow["jobs"].items()
        if any(str(step.get("uses", "")).startswith(UPLOADS) for step in job.get("steps", []))
    }


class WorkflowArtifacts(unittest.TestCase):
    def test_every_workflow_is_covered(self):
        known = {"ci.yml", "daily.yml"}
        found = {p.name for p in WORKFLOWS.glob("*.yml")} | {p.name for p in WORKFLOWS.glob("*.yaml")}
        for name in sorted(found - known):
            with self.subTest(workflow=name):
                self.assertFalse(uploading_jobs(load(name)), f"{name} uploads artifacts; add it to this guard")

    def test_ci_uploads_nothing(self):
        self.assertEqual(uploading_jobs(load("ci.yml")), set())

    def test_daily_artifacts_are_deleted_when_the_run_ends(self):
        workflow = load("daily.yml")
        cleanup = workflow["jobs"].get("cleanup")
        self.assertIsNotNone(cleanup, "daily.yml needs a cleanup job")
        self.assertEqual(str(cleanup.get("if", "")).strip(), "always()")
        self.assertEqual(cleanup.get("permissions"), {"actions": "write"})
        needs = cleanup.get("needs", [])
        needs = [needs] if isinstance(needs, str) else needs
        self.assertLessEqual(uploading_jobs(workflow), set(needs), "cleanup must wait for every uploading job")
        script = "\n".join(str(step.get("run", "")) for step in cleanup.get("steps", []))
        self.assertIn("-X DELETE", script)
        self.assertIn("exit 1", script, "cleanup must fail when artifacts are left")

    def test_scheduled_run_is_gated_by_publish_enabled(self):
        workflow = load("daily.yml")
        triggers = workflow.get("on", workflow.get(True))
        self.assertEqual(triggers["schedule"], [{"cron": "0 6 * * *"}])
        aggregate = workflow["jobs"]["aggregate"]["steps"]
        pushes = [s for s in aggregate if "orphan" in str(s.get("name", ""))]
        self.assertEqual(len(pushes), 1)
        self.assertEqual(pushes[0]["run"].strip(), f"sh {PUSH_SCRIPT} data-branch")
        script = (REPO / PUSH_SCRIPT).read_text(encoding="utf-8")
        self.assertIn("push --force origin publish:data", script)
        self.assertNotIn("--amend", script)
        conditions = {
            "push": str(pushes[0].get("if", "")),
            "pages artifact": " ".join(str(s.get("if", "")) for s in aggregate if str(s.get("uses", "")).startswith("actions/upload-pages-artifact@")),
            "deploy": str(workflow["jobs"]["deploy"].get("if", "")),
        }
        for what, condition in conditions.items():
            with self.subTest(step=what):
                self.assertIn("vars.PUBLISH_ENABLED == 'true'", condition)
                self.assertIn("github.event_name == 'schedule'", condition)
        self.assertIn("inputs.push_data == true", conditions["push"])
        for what, flag in (("push", "push_data"), ("pages artifact", "publish"), ("deploy", "publish")):
            self.assertIn(f"(inputs.{flag} == true && inputs.ids == '')", conditions[what], "a partial run must not push or deploy")
        for what in ("pages artifact", "deploy"):
            self.assertIn("inputs.publish == true", conditions[what])
            self.assertIn("&& vars.PUBLISH_ENABLED == 'true'", conditions[what], "a manual publish also needs PUBLISH_ENABLED")

    def test_no_site_or_plan_artifact(self):
        for name in ("daily.yml", "ci.yml"):
            text = (WORKFLOWS / name).read_text(encoding="utf-8")
            for artifact in ("name: site", "name: plan", "name: dry-run-site"):
                with self.subTest(workflow=name, artifact=artifact):
                    self.assertNotIn(artifact, text)


# --- publishing guards ---------------------------------------------------------------------------------

def all_steps(workflow: dict):
    """(job name, job, step) for every step of every job."""
    for name, job in workflow["jobs"].items():
        for step in job.get("steps", []):
            yield name, job, step


def publishing_steps(workflow: dict):
    """(label, job, condition) for each step that pushes data, uploads the Pages artifact or deploys.

    The condition is the job's `if` and the step's `if`, both of which must hold."""
    found = []
    for name, job, step in all_steps(workflow):
        uses, run = str(step.get("uses", "")), str(step.get("run", ""))
        if uses.startswith(PUBLISH_ACTIONS) or PUSH_SCRIPT in run or re.search(r"\bgit\b[^\n]*\bpush\b", run):
            found.append((f"{name}: {step.get('name') or uses or run.strip()[:40]}", job, step))
    return found


def holds(condition: str, event: str, inputs: dict, publish_enabled: str) -> bool:
    """Evaluate a GitHub Actions `if` made of ==, &&, || and parentheses over the three contexts used here."""
    class Context:
        def __init__(self, values):
            self.values = values

        def __getattr__(self, name):
            return self.values.get(name, "")   # a missing input is null, which compares equal to ''

    text = condition.replace("${{", "").replace("}}", "").strip()
    text = re.sub(r"github\.event_name", "event_name", text)
    text = text.replace("&&", " and ").replace("||", " or ")
    text = re.sub(r"(?<!')\btrue\b(?!')", "True", text)
    text = re.sub(r"(?<!')\bfalse\b(?!')", "False", text)
    context = {"__builtins__": {}, "event_name": event, "inputs": Context(inputs), "vars": Context({"PUBLISH_ENABLED": publish_enabled})}
    unknown = set(re.findall(r"[A-Za-z_][\w.]*", re.sub(r"'[^']*'", "", text))) - {
        "and", "or", "True", "False", "event_name", "inputs.ids", "inputs.publish", "inputs.push_data", "vars.PUBLISH_ENABLED"}
    assert not unknown, f"the test cannot evaluate {sorted(unknown)} in {condition!r}"
    return bool(eval(text, context))   # noqa: S307 - our own workflow text, no builtins


class PublishGuards(unittest.TestCase):
    def conditions(self):
        """(label, [job if, step if]) for the publishing steps of daily.yml."""
        # A job-level `if` such as the aggregate job's `always() && ...` is about running, not publishing: only
        # a job condition that itself mentions PUBLISH_ENABLED (the deploy job) counts.
        found = []
        for label, job, step in publishing_steps(load("daily.yml")):
            job_if = str(job.get("if", ""))
            found.append((label, [job_if if "PUBLISH_ENABLED" in job_if else "", str(step.get("if", ""))]))
        self.assertGreaterEqual(len(found), 3, f"expected a push, a Pages upload and a deploy, found: {[f[0] for f in found]}")
        return found

    def allowed(self, label_conditions, event, inputs, publish_enabled="true"):
        return all(holds(c, event, inputs, publish_enabled) for c in label_conditions if c.strip())

    def test_the_three_publishing_steps_are_found(self):
        labels = " | ".join(label for label, _ in self.conditions())
        for needle in ("orphan", "upload-pages-artifact", "deploy-pages"):
            self.assertIn(needle, labels)

    def test_ci_publishes_nothing(self):
        self.assertEqual(publishing_steps(load("ci.yml")), [])

    def test_every_publishing_step_mentions_publish_enabled(self):
        for label, conditions in self.conditions():
            with self.subTest(step=label):
                self.assertIn("vars.PUBLISH_ENABLED == 'true'", " ".join(conditions))

    def test_nothing_publishes_while_publish_enabled_is_off_or_unset(self):
        events = [("schedule", {}), ("workflow_dispatch", {"publish": True, "push_data": True, "ids": ""})]
        for label, conditions in self.conditions():
            for event, inputs in events:
                for value in ("false", "", "True", "1", "yes"):
                    with self.subTest(step=label, event=event, PUBLISH_ENABLED=value):
                        self.assertFalse(self.allowed(conditions, event, inputs, value))

    def test_a_scheduled_run_publishes_when_enabled(self):
        for label, conditions in self.conditions():
            with self.subTest(step=label):
                self.assertTrue(self.allowed(conditions, "schedule", {}))

    def test_a_manual_run_publishes_only_when_asked_and_enabled_and_without_ids(self):
        for label, conditions in self.conditions():
            flag = "push_data" if "orphan" in label else "publish"
            with self.subTest(step=label):
                self.assertTrue(self.allowed(conditions, "workflow_dispatch", {flag: True, "ids": ""}))
                self.assertFalse(self.allowed(conditions, "workflow_dispatch", {flag: True, "ids": "some-server"}), "a partial run must not publish")
                self.assertFalse(self.allowed(conditions, "workflow_dispatch", {flag: False, "ids": ""}), "publishing must be asked for")
                self.assertFalse(self.allowed(conditions, "workflow_dispatch", {"ids": ""}))
                self.assertFalse(self.allowed(conditions, "push", {}), "no other event publishes (inputs exist only on workflow_dispatch)")
                self.assertFalse(self.allowed(conditions, "pull_request", {}))

    def test_each_manual_flag_publishes_only_its_own_step(self):
        for label, conditions in self.conditions():
            other = "publish" if "orphan" in label else "push_data"
            with self.subTest(step=label):
                self.assertFalse(self.allowed(conditions, "workflow_dispatch", {other: True, "ids": ""}))

    def test_every_manual_branch_of_a_condition_requires_empty_ids(self):
        for label, conditions in self.conditions():
            text = " ".join(conditions)
            with self.subTest(step=label):
                for branch in re.findall(r"inputs\.\w+ == true[^()]*", text):
                    self.assertIn("inputs.ids == ''", branch, f"manual branch without the ids check: {branch}")

    def test_the_push_step_has_only_the_token(self):
        (step,) = [s for _, _, s in publishing_steps(load("daily.yml")) if PUSH_SCRIPT in str(s.get("run", ""))]
        self.assertEqual(step["env"], {"GITHUB_TOKEN": "${{ github.token }}"})

    def test_only_the_aggregate_job_can_write_contents(self):
        workflow = load("daily.yml")
        self.assertEqual(workflow["permissions"], {})
        writers = [n for n, j in workflow["jobs"].items() if (j.get("permissions") or {}).get("contents") == "write"]
        self.assertEqual(writers, ["aggregate"])
        self.assertEqual(workflow["jobs"]["deploy"]["permissions"], {"pages": "write", "id-token": "write"})
        for name in ("plan", "grade"):
            self.assertEqual(workflow["jobs"][name]["permissions"], {"contents": "read"}, f"{name} runs third-party code")

    def test_schedule_is_daily_at_0600_utc_and_nothing_else_triggers_the_workflow(self):
        workflow = load("daily.yml")
        triggers = workflow.get("on", workflow.get(True))
        self.assertEqual(triggers["schedule"], [{"cron": "0 6 * * *"}])
        self.assertEqual(sorted(triggers), ["schedule", "workflow_dispatch"])
        self.assertEqual(sorted(triggers["workflow_dispatch"]["inputs"]), ["ids", "publish", "push_data"])
        for name in ("publish", "push_data"):
            self.assertIs(triggers["workflow_dispatch"]["inputs"][name]["default"], False, f"{name} must be off by default")

    def test_ci_has_no_schedule_and_never_runs_with_secrets_triggers(self):
        triggers = load("ci.yml").get("on", load("ci.yml").get(True))
        self.assertNotIn("schedule", triggers)
        self.assertNotIn("pull_request_target", triggers)
        self.assertNotIn("workflow_run", triggers)


class PrivateHistoryWorkflow(unittest.TestCase):
    """The private grade history: token-guarded steps, never an artifact, never in ci.yml, never on a partial run."""

    def steps(self):
        return load("daily.yml")["jobs"]["aggregate"]["steps"]

    def test_only_the_private_steps_get_the_token_and_ci_never_does(self):
        job = load("daily.yml")["jobs"]["aggregate"]
        # The job only knows whether the secret is set; the token itself is not in the job env.
        self.assertEqual(job["env"], {"HAS_HISTORY_TOKEN": "${{ secrets.LEADERBOARD_HISTORY_TOKEN != '' }}"})
        self.assertNotIn("LEADERBOARD_HISTORY_TOKEN", (WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
        with_token = [s.get("name") or s.get("uses") for s in self.steps() if "secrets.LEADERBOARD_HISTORY_TOKEN" in str(s)]
        self.assertEqual(len(with_token), 3, with_token)
        aggregate = [s for s in self.steps() if s.get("name") == "Aggregate"]
        self.assertNotIn("LEADERBOARD_HISTORY_TOKEN", str(aggregate))

    def test_every_private_step_needs_the_token(self):
        private = [s for s in self.steps() if "private-history" in str(s) or "HISTORY_TOKEN" in str(s.get("run", ""))
                   or str(s.get("id", "")) == "history"]
        self.assertGreaterEqual(len(private), 5)
        for step in private:
            with self.subTest(step=step.get("name") or step.get("uses")):
                if step.get("name") == "Aggregate":
                    self.assertIn("[ -d private-history ]", step["run"])
                    continue
                condition = str(step.get("if", ""))
                self.assertTrue("env.HAS_HISTORY_TOKEN" in condition or "steps.history.outputs." in condition, condition)
        checkout = [s for s in self.steps() if str(s.get("with", {}).get("path", "")) == "private-history"]
        self.assertEqual(len(checkout), 1)
        self.assertIs(checkout[0]["with"]["persist-credentials"], False)
        self.assertEqual(checkout[0]["with"]["ref"], "leaderboard-history")
        self.assertTrue(checkout[0]["with"]["repository"].endswith("/mcpgrader-dev"))
        warn = [s for s in self.steps() if "private history skipped: LEADERBOARD_HISTORY_TOKEN is not set" in str(s.get("run", ""))]
        self.assertEqual([str(s["if"]) for s in warn], ["env.HAS_HISTORY_TOKEN != 'true'"])

    def test_the_aggregate_job_runs_in_the_private_history_environment(self):
        job = load("daily.yml")["jobs"]["aggregate"]
        self.assertEqual(job["environment"], "private-history", "a bare name: no url")
        for name, other in load("daily.yml")["jobs"].items():
            if name != "aggregate":
                self.assertNotIn("private-history", str(other.get("environment", "")), name)

    def test_the_private_repository_is_checked_out_just_before_aggregate(self):
        steps = self.steps()
        names = [str(s.get("name") or s.get("uses")) for s in steps]
        checkout = [i for i, s in enumerate(steps) if str(s.get("with", {}).get("path", "")) == "private-history"][0]
        install = names.index("Install PyYAML and mcpgrader")
        aggregate = names.index("Aggregate")
        self.assertGreater(checkout, install)
        self.assertLess(checkout, aggregate)
        between = [n for n in names[checkout:aggregate]]
        self.assertEqual(len(between), 3, between)

    def test_the_branch_lookup_masks_the_credential_and_only_exit_code_2_means_missing(self):
        (step,) = [s for s in self.steps() if s.get("id") == "history"]
        run = step["run"]
        self.assertLess(run.index("::add-mask::$auth"), run.index("ls-remote"))
        self.assertIn("2) echo \"exists=false\"; echo \"available=true\"", run)
        self.assertIn("*) echo \"exists=false\"; echo \"available=false\"", run)
        self.assertIn("::warning::private history skipped", run)
        init = [s for s in self.steps() if s.get("name") == "Start the private history branch"][0]
        self.assertIn("steps.history.outputs.available == 'true'", init["if"])
        script = (REPO / "scripts" / "push_private_history.sh").read_text(encoding="utf-8")
        self.assertIn("::add-mask::$auth", script)
        self.assertIn('GITHUB_ACTIONS', script)

    def test_aggregate_is_told_whether_the_run_is_published(self):
        (step,) = [s for s in self.steps() if s.get("name") == "Aggregate"]
        self.assertIn('[ "$DEPLOYING" = true ]', step["run"])
        self.assertIn('--deploying', step["run"])
        expression = step["env"]["DEPLOYING"].replace("${{", "").replace("}}", "").strip()
        for event, inputs, expected in (
            ("schedule", {}, True),
            ("workflow_dispatch", {"publish": True, "ids": ""}, True),
            ("workflow_dispatch", {"push_data": True, "ids": ""}, True),
            ("workflow_dispatch", {"publish": True, "push_data": True, "ids": "x"}, False),
            ("workflow_dispatch", {"ids": ""}, False),
            ("push", {}, False),
        ):
            with self.subTest(event=event, inputs=inputs):
                self.assertIs(holds(expression, event, inputs, "true"), expected)
                self.assertFalse(holds(expression, event, inputs, "false"), "nothing is public while PUBLISH_ENABLED is off")

    def test_no_artifact_includes_the_private_history(self):
        for name in ("daily.yml", "ci.yml"):
            for job, _, step in all_steps(load(name)):
                if str(step.get("uses", "")).startswith(UPLOADS):
                    self.assertNotIn("private-history", str(step.get("with", {})), f"{name}: {job}")

    def test_the_private_push_runs_only_on_full_scheduled_or_asked_runs(self):
        (step,) = [s for s in self.steps() if "push_private_history.sh" in str(s.get("run", ""))]
        self.assertEqual(step["run"].strip(), "sh scripts/push_private_history.sh private-history")
        condition = str(step["if"])
        self.assertIn("steps.history.outputs.available == 'true'", condition)
        self.assertIs(step.get("continue-on-error"), True)
        self.assertNotIn("PUBLISH_ENABLED", condition)
        rest = condition.replace("steps.history.outputs.available == 'true' && ", "")
        for event, inputs, expected in (
            ("schedule", {}, True),
            ("workflow_dispatch", {"push_data": True, "ids": ""}, True),
            ("workflow_dispatch", {"push_data": True, "ids": "some-server"}, False),
            ("workflow_dispatch", {"push_data": False, "ids": ""}, False),
            ("workflow_dispatch", {"publish": True, "ids": ""}, False),
            ("push", {}, False),
        ):
            with self.subTest(event=event, inputs=inputs):
                self.assertIs(holds(rest, event, inputs, "false"), expected)

    def test_the_push_script_uses_the_token_and_never_forces(self):
        script = (REPO / "scripts" / "push_private_history.sh").read_text(encoding="utf-8")
        self.assertIn("HISTORY_TOKEN:?", script)
        self.assertIn("http.extraheader", script)
        self.assertNotIn("--force", script)
        self.assertNotIn("--orphan", script)


class ActionPinning(unittest.TestCase):
    PINNED = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_./-]+@[0-9a-f]{40}$")

    def uses(self):
        for path in sorted(WORKFLOWS.glob("*.y*ml")):
            workflow = yaml.safe_load(path.read_text(encoding="utf-8"))
            for name, job in workflow["jobs"].items():
                if "uses" in job:
                    yield path.name, name, str(job["uses"])
                for step in job.get("steps", []):
                    if "uses" in step:
                        yield path.name, name, str(step["uses"])

    def test_every_third_party_action_is_pinned_to_a_full_commit_sha(self):
        found = list(self.uses())
        self.assertGreaterEqual(len(found), 5, "the scan found almost no actions: is the test looking in the right place?")
        for workflow, job, ref in found:
            if ref.startswith("./"):
                continue
            with self.subTest(workflow=workflow, job=job, action=ref):
                self.assertRegex(ref, self.PINNED, "pin to a 40-character commit SHA, not a tag or branch")

    def test_container_actions_are_pinned_by_digest(self):
        for workflow, job, ref in self.uses():
            if ref.startswith("docker://"):
                with self.subTest(workflow=workflow, job=job, action=ref):
                    self.assertRegex(ref, r"@sha256:[0-9a-f]{64}$")

    def test_sha_comment_names_a_version(self):
        for path in sorted(WORKFLOWS.glob("*.y*ml")):
            for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if re.search(r"uses:\s*\S+@[0-9a-f]{40}", line):
                    with self.subTest(file=path.name, line=number):
                        self.assertRegex(line, r"#\s*v\d", "keep the version in a comment so the pin can be reviewed")


class CiLinkCheck(unittest.TestCase):
    def test_dry_run_checks_the_built_sites_links_after_building_it(self):
        steps = load("ci.yml")["jobs"]["dry-run"]["steps"]
        runs = [str(s.get("run", "")) for s in steps]
        build = [i for i, r in enumerate(runs) if "scripts/aggregate.py" in r]
        check = [i for i, r in enumerate(runs) if "scripts/check_site_links.py" in r]
        self.assertEqual(len(build), 1)
        self.assertEqual(len(check), 1, "the dry-run job must run scripts/check_site_links.py once")
        self.assertGreater(check[0], build[0], "the link check must come after the site is built")
        self.assertIn('--base-url "$BASE_URL"', runs[check[0]], "check with the base URL the site was built for")
        self.assertIn('"$RUNNER_TEMP/site"', runs[check[0]])
        self.assertEqual(steps[check[0]]["env"]["BASE_URL"], steps[build[0]]["env"]["BASE_URL"])


if __name__ == "__main__":
    unittest.main()
