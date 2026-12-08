"""aggregate.py end to end with a stub mcpgrader: servers graded below the minimum must leave no trace."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
AGGREGATE = HERE.parent / "scripts" / "aggregate.py"
STUB = HERE / "stub_mcpgrader.py"
GOOD, BAD = "alpha-good", "zulu-hidden"

SERVERS_YAML = """\
min_public_grade: D
servers:
""" + "".join(f"""- id: {ident}
  name: {ident.title()}
  maintainer: Test
  official: false
  category: test
  homepage: https://example.invalid
  transport: remote
  launch:
    url: https://example.invalid/{ident}
  args: []
  auth: none
  mode: graded
  enabled: true
  popularity: {{score: 1.0, evidence: test}}
""" for ident in (GOOD, BAD))


def plan_entry(ident):
    return {
        "id": ident, "kind": "remote", "package": "", "version": "", "integrity": "",
        "url": f"https://example.invalid/{ident}", "bin": "", "args": [], "network": False,
        "install_scripts": False, "anonymous_env": [], "env": {},
    }


class MinPublicGradeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data, self.site, self.artifacts = self.root / "data", self.root / "site", self.root / "artifacts"
        self.data.mkdir()
        (self.root / "servers.yaml").write_text(SERVERS_YAML, encoding="utf-8")
        (self.root / "plan.json").write_text(
            json.dumps({"entries": [plan_entry(GOOD), plan_entry(BAD)], "unresolved": []}), encoding="utf-8")

    def artifact(self, ident, grade):
        directory = self.artifacts / f"grade-{ident}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "snapshot.json").write_text(json.dumps({"grade": grade, "stderrTail": "x"}), encoding="utf-8")

    def aggregate(self, date="2026-12-09"):
        summary = self.root / "summary.md"
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(summary))
        done = subprocess.run(
            [sys.executable, str(AGGREGATE), "--servers", str(self.root / "servers.yaml"),
             "--plan", str(self.root / "plan.json"), "--artifacts", str(self.artifacts),
             "--data", str(self.data), "--mcpgrader", str(STUB), "--site", str(self.site), "--date", date],
            capture_output=True, text=True, env=env, check=False,
        )
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done.stdout + done.stderr + (summary.read_text(encoding="utf-8") if summary.is_file() else "")

    def files(self):
        for base in (self.data, self.site):
            for path in base.rglob("*"):
                if path.is_file():
                    yield path

    def assert_absent(self, ident):
        for path in self.files():
            self.assertNotIn(ident, str(path.relative_to(self.root)))
            self.assertNotIn(ident.encode(), path.read_bytes(), str(path))

    def test_graded_below_minimum_is_hidden(self):
        self.artifact(GOOD, "B")
        self.artifact(BAD, "F")
        output = self.aggregate()
        self.assert_absent(BAD)
        self.assertNotIn(BAD, output)
        self.assertIn("- graded: 1", output)
        self.assertIn("- failed: 0", output)
        self.assertIn("- not probed: 0", output)
        self.assertNotIn("hidden", output)
        self.assertTrue((self.data / "data" / "servers" / GOOD / "history.jsonl").is_file())
        self.assertTrue((self.site / "servers" / f"{GOOD}.html").is_file())
        self.assertTrue((self.site / "og" / f"{GOOD}.png").is_file())
        rows = json.loads((self.site / "data" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([r["name"] for r in rows], [GOOD])
        index = json.loads((self.data / "data" / "servers" / "index.json").read_text(encoding="utf-8"))
        self.assertEqual([r["name"] for r in index], [GOOD])

    def test_public_server_that_drops_to_f_is_removed(self):
        self.artifact(GOOD, "B")
        self.artifact(BAD, "C")
        self.aggregate("2026-12-08")
        stored = self.data / "data" / "servers" / BAD
        self.assertTrue((stored / "history.jsonl").is_file())
        self.assertTrue((self.site / "servers" / f"{BAD}.html").is_file())

        self.artifact(BAD, "F")
        output = self.aggregate("2026-12-09")
        self.assertFalse(stored.exists())
        self.assert_absent(BAD)
        self.assertNotIn(BAD, output)
        self.assertIn("- graded: 1", output)

    def test_stored_snapshot_that_regrades_to_f_is_removed(self):
        self.artifact(GOOD, "B")
        self.artifact(BAD, "C")
        self.aggregate("2026-12-08")
        stored = self.data / "data" / "servers" / BAD
        (stored / "snapshot.json").write_text(json.dumps({"grade": "F"}), encoding="utf-8")
        artifact_dir = self.artifacts / f"grade-{BAD}"
        for item in artifact_dir.iterdir():
            item.unlink()
        artifact_dir.rmdir()

        output = self.aggregate("2026-12-09")
        self.assertFalse(stored.exists())
        self.assert_absent(BAD)
        self.assertNotIn(BAD, output)
        self.assertNotIn("- kept: 1", output)
        self.assertNotIn("- failed: 1", output)


if __name__ == "__main__":
    unittest.main()
