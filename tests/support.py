"""Shared helpers for the test suite: valid servers.yaml rows, and a harness that runs aggregate.py
against the stub mcpgrader (tests/stub_mcpgrader.py). Not a test module."""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SCRIPTS = REPO / "scripts"
STUB = HERE / "stub_mcpgrader.py"

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))


def server_row(ident: str, mode: str = "graded", **overrides) -> dict:
    """A valid servers.yaml row (a remote server). `mode: requires-login` gives it oauth."""
    row = {
        "id": ident, "name": ident.replace("-", " ").title(), "maintainer": "Test", "official": False,
        "category": "test", "homepage": "https://example.invalid",
        "transport": "remote", "launch": {"url": f"https://example.invalid/{ident}"}, "args": [],
        "auth": "none" if mode == "graded" else "oauth", "mode": mode, "enabled": True,
        "popularity": {"score": 1.0, "evidence": "test"},
    }
    row.update(copy.deepcopy(overrides))
    return row


def cli_row(ident: str, **overrides) -> dict:
    """A valid servers.yaml row for a CLI (an npm package whose executable is named after the id)."""
    row = server_row(ident, kind="cli", launch={"npm": ident}, bin=ident)
    del row["transport"]
    row.update(copy.deepcopy(overrides))
    return row


def dump_servers(rows: list, **top) -> str:
    """servers.yaml text: the top-level settings in `top`, then the rows."""
    return yaml.safe_dump({**top, "servers": rows}, sort_keys=False)


def plan_entry(ident: str, **overrides) -> dict:
    entry = {
        "id": ident, "subject": "mcp", "kind": "remote", "package": "", "version": "", "integrity": "",
        "url": f"https://example.invalid/{ident}", "bin": "", "args": [], "network": False,
        "install_scripts": False, "anonymous_env": [], "env": {},
    }
    entry.update(overrides)
    return entry


def cli_plan_entry(ident: str, **overrides) -> dict:
    """The plan entry of `cli_row(ident)`."""
    return plan_entry(ident, subject="cli", kind="npm", package=ident, version="1.2.3", url="", bin=ident,
                      command=[ident], **overrides)


class AggregateCase(unittest.TestCase):
    """Runs scripts/aggregate.py as a subprocess in a temp directory with the stub mcpgrader."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.data, self.site, self.artifacts = self.root / "data", self.root / "site", self.root / "artifacts"
        self.data.mkdir()
        self.servers_file = self.root / "servers.yaml"
        self.plan_file = self.root / "plan.json"

    # setup
    def configure(self, rows: list, plan_ids=None, **top) -> None:
        """Write servers.yaml. The plan lists every enabled graded row unless `plan_ids` says otherwise."""
        self.servers_file.write_text(dump_servers(rows, **top), encoding="utf-8")
        if plan_ids is None:
            plan_ids = [r["id"] for r in rows if r.get("mode") == "graded"]
        self.set_plan(plan_ids)

    def set_plan(self, ids, unresolved=(), **entry_overrides) -> None:
        kinds = {r["id"]: r.get("kind", "mcp") for r in yaml.safe_load(self.servers_file.read_text(encoding="utf-8"))["servers"]}
        self.plan_file.write_text(json.dumps({
            "entries": [(cli_plan_entry if kinds.get(i) == "cli" else plan_entry)(i, **entry_overrides) for i in ids],
            "unresolved": [{"id": i, "reason": "could not pin a version"} for i in unresolved],
        }), encoding="utf-8")

    def grade(self, ident: str, grade: str, score: int = 50, **snapshot) -> None:
        directory = self.artifacts / f"grade-{ident}"
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "snapshot.json").write_text(
            json.dumps({"grade": grade, "score": score, **snapshot}), encoding="utf-8")

    def grade_cli(self, ident: str, grade: str, score: int = 50, **snapshot) -> None:
        """A CLI snapshot, as `mcpgrader cli snapshot` writes it (the stub reads `grade` and `score` from it)."""
        self.grade(ident, grade, score, **{"kind": "cli", "snapshotVersion": "1", "command": [ident], "name": ident,
                                           "cli_version": "1.2.3", "tokens": 100, **snapshot})

    def remove_artifact(self, ident: str) -> None:
        directory = self.artifacts / f"grade-{ident}"
        for item in directory.iterdir():
            item.unlink()
        directory.rmdir()

    # running
    def run_aggregate(self, date: str = "2026-12-09", extra=(), env=None, cwd=None, site=None):
        summary = self.root / "summary.md"
        summary.unlink(missing_ok=True)
        done = subprocess.run(
            [sys.executable, str(SCRIPTS / "aggregate.py"), "--servers", str(self.servers_file),
             "--plan", str(self.plan_file), "--artifacts", str(self.artifacts),
             "--data", str(self.data), "--mcpgrader", str(STUB), "--site", str(site or self.site),
             "--date", date, *extra],
            capture_output=True, text=True, check=False, cwd=cwd,
            env=dict(os.environ, GITHUB_STEP_SUMMARY=str(summary), **(env or {})),
        )
        done.all_output = done.stdout + done.stderr + (summary.read_text(encoding="utf-8") if summary.is_file() else "")
        return done

    def aggregate(self, date: str = "2026-12-09", extra=(), env=None) -> str:
        """Run and require success. Returns stdout, stderr and the job summary."""
        done = self.run_aggregate(date, extra, env)
        self.assertEqual(done.returncode, 0, done.all_output)
        return done.all_output

    # reading results
    def server_dir(self, ident: str) -> Path:
        return self.data / "data" / "servers" / ident

    def state(self, ident: str) -> dict:
        return json.loads((self.server_dir(ident) / "state.json").read_text(encoding="utf-8"))

    def history(self, ident: str) -> list[dict]:
        text = (self.server_dir(ident) / "history.jsonl").read_text(encoding="utf-8")
        return [json.loads(line) for line in text.splitlines()]

    def site_rows(self) -> list[dict]:
        return json.loads((self.site / "data" / "index.json").read_text(encoding="utf-8"))

    def site_names(self) -> list[str]:
        return sorted(r["name"] for r in self.site_rows())

    def site_args(self) -> dict:
        return json.loads((self.site / "stub-args.json").read_text(encoding="utf-8"))
