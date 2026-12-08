"""Guard: no artifact with real third-party data may stay downloadable after a workflow run.

- ci.yml grades real canary servers, so it must upload no artifact at all.
- daily.yml grades real servers. Every job that uploads an artifact must be awaited by a `cleanup`
  job that runs `if: always()`, has `actions: write`, and deletes the run's artifacts.
"""

from __future__ import annotations

import unittest
from pathlib import Path

import yaml

WORKFLOWS = Path(__file__).resolve().parent.parent / ".github" / "workflows"
UPLOADS = ("actions/upload-artifact@", "actions/upload-pages-artifact@")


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
        self.assertIn("push --force origin publish:data", pushes[0]["run"])
        self.assertNotIn("--amend", pushes[0]["run"])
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


if __name__ == "__main__":
    unittest.main()
