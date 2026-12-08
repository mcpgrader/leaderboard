#!/usr/bin/env python3
"""Turn the results of a grading run into stored state and a static site. Never runs package code.

    python3 scripts/aggregate.py --plan plan.json --artifacts artifacts --data data-checkout \\
        --mcpgrader /path/to/mcpgrader --site site --date 2026-12-09

--artifacts holds one directory per planned server, `grade-<id>`, from grade_one.py. They are
untrusted: this script uses the ids from the plan, checks every file, and takes a snapshot only
through the pinned mcpgrader (`batch --regrade`), so the grade is always computed here.

--data is a checkout of the `data` branch (an empty directory on the first run). State goes to
`<data>/data/`: servers/<id>/{snapshot.json,report.json,report.md,error.txt,state.json,history.jsonl},
servers/index.json and meta.json. The site is written to --site. Nothing is committed or pushed.
The output shows counts only, never grades or ids of failures.

A server graded below `min_public_grade` (servers.yaml, default D) is hidden: nothing is written for
it in --data (its directory and history are removed), it is left out of servers/index.json, the site
and every count, and its id is never printed. After the site is built a guard scans --data and --site
for the ids of hidden servers and fails the run if one is found.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from common import ID_RE, REPO_URL, is_enabled, is_public_grade, launch_kind, load_servers, min_public_grade

ALLOWED_FILES = {"snapshot.json", "report.json", "report.md", "error.txt", "index.json"}
MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 10 * 1024 * 1024
ERROR_CHARS = 400
KEEP_FAILING_DAYS = 7
ERROR_KINDS = {
    "auth_required", "connection_refused", "dns_failure", "tls_failure", "not_found",
    "method_not_allowed", "timeout", "process_exited", "spawn_failed", "other",
}
REQUIRES_LOGIN_NOTE = "Requires login: submit a snapshot"
TEXT_SUFFIXES = {".html", ".json", ".jsonl", ".md", ".txt", ".xml", ".svg", ".js", ".css", ".yaml", ".yml", ".toml"}
GUARD_MAX_READ = 20 * 1024 * 1024


def clean_text(text: str, limit: int = ERROR_CHARS) -> str:
    text = "".join(c for c in text if c == "\n" or c == "\t" or (ord(c) >= 32 and ord(c) != 127))
    text = " ".join(text.split())
    return text[:limit]


def read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json(path: Path, value, indent: int | None = 1) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(value, indent=indent, sort_keys=True, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")


def regrade(binary: str, directory: Path) -> bool:
    """`mcpgrader batch --regrade`. Exit 2 only means some snapshot recorded probe errors."""
    done = subprocess.run(
        [binary, "--no-interactive", "batch", "--regrade", str(directory)],
        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    return done.returncode in (0, 2)


def read_artifact(directory: Path) -> dict:
    """Check one artifact directory. Returns `snapshot` (a dict, stderrTail blanked) or `error` and `kind`."""
    if not directory.is_dir() or directory.is_symlink():
        return {"error": "the grading job uploaded no result"}
    total = 0
    names = set()
    for item in os.scandir(directory):
        info = item.stat(follow_symlinks=False)
        if not item.is_file(follow_symlinks=False) or item.name not in ALLOWED_FILES:
            return {"error": "the grading job uploaded unexpected files"}
        if info.st_size > MAX_FILE:
            return {"error": "the grading job uploaded a file that is too large"}
        total += info.st_size
        names.add(item.name)
    if total > MAX_TOTAL:
        return {"error": "the grading job uploaded too much data"}

    kind = None
    index = read_json(directory / "index.json", [])
    if isinstance(index, list):
        for row in index:
            if isinstance(row, dict) and isinstance(row.get("errorKind"), str) and row["errorKind"] in ERROR_KINDS:
                kind = row["errorKind"]
    if "snapshot.json" in names:
        snapshot = read_json(directory / "snapshot.json")
        if isinstance(snapshot, dict):
            if "stderrTail" in snapshot:
                snapshot["stderrTail"] = ""
            return {"snapshot": snapshot}
        return {"error": "the snapshot is not valid JSON", "kind": kind}
    if "error.txt" in names:
        text = (directory / "error.txt").read_text(encoding="utf-8", errors="replace")
        return {"error": clean_text(text) or "the probe failed", "kind": kind}
    return {"error": "the grading job produced no snapshot", "kind": kind}


def tools_hash(report: dict) -> str:
    hashes = sorted(str(t.get("hash", "")) for t in report.get("tools", []) if isinstance(t, dict))
    return "sha256:" + hashlib.sha256("\n".join(hashes).encode()).hexdigest()


def rules_of(report: dict) -> dict:
    return {
        "rubric": report.get("rubric"), "security": report.get("securityRules"),
        "performance": report.get("performanceRules"), "migration": report.get("migrationRules"),
    }


def target_of(entry: dict, version: str = "") -> dict:
    """The server as a user would start it. `version` pins an npm or PyPI package."""
    kind = launch_kind(entry)
    value = entry["launch"][kind]
    args = list(entry.get("args", []))
    if kind == "url":
        return {"type": "http", "url": value}
    if kind == "npm":
        return {"type": "stdio", "command": ["npx", "-y", f"{value}@{version}" if version else value] + args}
    if kind == "pypi":
        return {"type": "stdio", "command": ["uvx", f"{value}=={version}" if version else value] + args}
    return {"type": "stdio", "command": ["docker", "run", "-i", "--rm", value] + args}


def reproduce_command(entry: dict, plan_entry: dict, mcpgrader_version: str) -> str:
    grader = ["npx", "-y", f"mcpgrader@{mcpgrader_version}"]
    if plan_entry["kind"] == "remote":
        return shlex.join(grader + [plan_entry["url"]])
    args = list(plan_entry.get("args", []))
    if plan_entry["kind"] == "npm":
        server = ["npx", "-y", f"{plan_entry['package']}@{plan_entry['version']}"]
    else:
        server = ["uvx", "--from", f"{plan_entry['package']}=={plan_entry['version']}", plan_entry.get("bin") or plan_entry["package"]]
    return shlex.join(grader + ["--"] + server + args)


def days_between(earlier: str, later: str) -> int:
    return (datetime.date.fromisoformat(later) - datetime.date.fromisoformat(earlier)).days


def append_history(path: Path, line: dict) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    if lines:
        last = read_json_line(lines[-1])
        if last and last.get("d") == line["d"]:
            lines.pop()
    lines.append(json.dumps(line, separators=(",", ":"), sort_keys=True))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def read_json_line(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None


class Run:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.today = args.date
        self.rows = {e["id"]: e for e in load_servers(args.servers)}
        self.minimum = min_public_grade(args.servers)
        self.hidden: set[str] = set()
        self.outcome: dict[str, str] = {}
        self.plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        self.root = Path(args.data) / "data"
        self.servers = self.root / "servers"
        self.servers.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="aggregate-"))
        version = subprocess.run([args.mcpgrader, "--version"], capture_output=True, text=True, check=True).stdout.split()
        self.mcpgrader_version = version[-1]
        self.counts = {"graded": 0, "failed": 0, "kept": 0, "requires-login": 0, "paused": 0, "not probed": 0}
        self.failed_rows: dict[str, dict] = {}

    def dir(self, ident: str) -> Path:
        return self.servers / ident

    def state(self, ident: str) -> dict:
        data = read_json(self.dir(ident) / "state.json", {})
        return data if isinstance(data, dict) else {}

    def hide(self, ident: str) -> None:
        """Forget a server graded below the minimum: no files, no history, no count, no row."""
        self.hidden.add(ident)
        category = self.outcome.pop(ident, None)
        if category:
            self.counts[category] -= 1
        self.failed_rows.pop(ident, None)
        shutil.rmtree(self.dir(ident), ignore_errors=True)

    def hide_below_minimum(self) -> None:
        """Second safety net: remove every stored server whose report grades below the minimum."""
        for child in sorted(self.servers.iterdir()) if self.servers.is_dir() else []:
            report = read_json(child / "report.json") if child.is_dir() else None
            if isinstance(report, dict) and not is_public_grade(report.get("grade"), self.minimum):
                self.hide(child.name)

    def prune(self) -> None:
        """Remove stored data of entries that opted out or left the list."""
        for child in sorted(self.servers.iterdir()) if self.servers.is_dir() else []:
            if not child.is_dir():
                continue
            row = self.rows.get(child.name)
            if row is None or row.get("opted_out") is True:
                shutil.rmtree(child)

    def gradable(self, ident) -> bool:
        """Only ids that servers.yaml lists as enabled and graded are taken from the plan."""
        entry = self.rows.get(ident) if isinstance(ident, str) and ID_RE.match(ident) else None
        return entry is not None and is_enabled(entry) and entry.get("mode") == "graded"

    def process(self, plan_entry: dict) -> None:
        ident = plan_entry["id"]
        artifact = read_artifact(Path(self.args.artifacts) / f"grade-{ident}")
        if "snapshot" not in artifact:
            self.fail(ident, artifact["error"], artifact.get("kind"))
            return
        staged = self.work / ident
        shutil.rmtree(staged, ignore_errors=True)
        (staged / ident).mkdir(parents=True)
        write_json(staged / ident / "snapshot.json", artifact["snapshot"], indent=2)
        if not regrade(self.args.mcpgrader, staged):
            self.fail(ident, "the snapshot could not be loaded by mcpgrader", None)
            return
        report = read_json(staged / ident / "report.json")
        if not isinstance(report, dict) or not isinstance(report.get("grade"), str):
            self.fail(ident, "the snapshot could not be graded", None)
            return
        if not is_public_grade(report["grade"], self.minimum):
            self.hide(ident)
            return
        self.succeed(plan_entry, report, staged / ident / "snapshot.json")

    def succeed(self, plan_entry: dict, report: dict, snapshot_path: Path) -> None:
        ident = plan_entry["id"]
        previous = self.state(ident)
        server_version = clean_text(str((report.get("server") or {}).get("version") or ""), 64)
        detected = plan_entry["version"] or server_version
        digest = tools_hash(report)
        rules = rules_of(report)
        mcpgrader = str(report.get("version"))
        rules_changed = previous.get("mcpgrader") != mcpgrader or previous.get("rules") != rules
        material = (
            previous.get("status") != "graded"
            or previous.get("detected_version") != detected
            or previous.get("tools_hash") != digest
            or previous.get("grade") != report["grade"]
            or rules_changed
            or not (self.dir(ident) / "snapshot.json").is_file()
        )
        directory = self.dir(ident)
        directory.mkdir(parents=True, exist_ok=True)
        if material:
            shutil.copyfile(snapshot_path, directory / "snapshot.json")
        (directory / "error.txt").unlink(missing_ok=True)

        changed = previous.get("detected_version") != detected or previous.get("tools_hash") != digest
        entry = self.rows[ident]
        state = {
            "id": ident, "status": "graded",
            "source": "probe" if entry["auth"] == "none" else "anonymous",
            "last_checked": self.today,
            "last_changed": self.today if changed or not previous.get("last_changed") else previous["last_changed"],
            "detected_version": detected, "server_version": server_version,
            "pinned": {
                "kind": plan_entry["kind"], "package": plan_entry["package"] or None,
                "version": plan_entry["version"] or None, "integrity": plan_entry["integrity"] or None,
            },
            "tools_hash": digest, "grade": report["grade"], "score": report["score"],
            "mcpgrader": mcpgrader, "rules": rules,
            "last_success": self.today, "failing_since": None,
            "reproduce": reproduce_command(entry, plan_entry, mcpgrader),
        }
        write_json(directory / "state.json", state)
        append_history(directory / "history.jsonl", {
            "d": self.today, "v": detected, "g": report["grade"], "s": report["score"], "t": digest[7:15],
            "m": mcpgrader, "src": "regrade" if rules_changed and previous else "probe", "st": "ok",
        })
        self.counts["graded"] += 1
        self.outcome[ident] = "graded"

    def fail(self, ident: str, reason: str, kind: str | None) -> None:
        previous = self.state(ident)
        if previous.get("grade") is not None and not is_public_grade(previous["grade"], self.minimum):
            self.hide(ident)
            return
        directory = self.dir(ident)
        directory.mkdir(parents=True, exist_ok=True)
        last_success = previous.get("last_success")
        keep = (
            last_success is not None
            and days_between(last_success, self.today) <= KEEP_FAILING_DAYS
            and (directory / "snapshot.json").is_file()
        )
        failing_since = previous.get("failing_since") or self.today
        if not keep:
            for name in ("snapshot.json", "report.json", "report.md"):
                (directory / name).unlink(missing_ok=True)
            self.failed_rows[ident] = {"reason": reason, "kind": kind, "since": failing_since}
        (directory / "error.txt").write_text(clean_text(reason) + "\n", encoding="utf-8")
        state = dict(previous, id=ident, status="failed", last_checked=self.today, failing_since=failing_since)
        write_json(directory / "state.json", state)
        append_history(directory / "history.jsonl", {
            "d": self.today, "v": previous.get("detected_version"), "g": None, "s": None,
            "t": (previous.get("tools_hash") or "")[7:15] or None, "m": self.mcpgrader_version,
            "src": "probe", "st": "fail",
        })
        self.outcome[ident] = "kept" if keep else "failed"
        self.counts[self.outcome[ident]] += 1

    def synthetic_row(self, ident: str, **fields) -> dict:
        entry = self.rows[ident]
        row = {
            "name": ident, "target": target_of(entry), "grade": None, "score": None, "scores": None,
            "era": None, "migration": None, "toolsCount": None, "tokens": None,
        }
        row.update(fields)
        return row

    def decorate(self, row: dict) -> dict:
        """Optional fields for a site that can show them (see the TODOs in README.md)."""
        entry = self.rows.get(row["name"])
        if entry is None:
            return row
        state = self.state(row["name"])
        row["displayName"] = entry["name"]
        if row.get("grade") is not None and state.get("pinned", {}).get("kind") in {"npm", "pypi"}:
            row["target"] = target_of(entry, state["pinned"]["version"])
        if entry.get("vendor"):
            row["vendor"] = entry["vendor"]
        if entry.get("category"):
            row["category"] = entry["category"]
        if isinstance(entry.get("official"), bool):
            row["official"] = entry["official"]
        for key, field in (("lastChecked", "last_checked"), ("lastChanged", "last_changed"),
                           ("detectedVersion", "detected_version"), ("source", "source"),
                           ("reproduce", "reproduce")):
            if state.get(field):
                row[key] = state[field]
        return row

    def build_index(self) -> list[dict]:
        if any((d / "snapshot.json").is_file() for d in self.servers.iterdir() if d.is_dir()):
            regrade(self.args.mcpgrader, self.servers)
            self.hide_below_minimum()
        old = read_json(self.servers / "index.json", [])
        graded = [
            r for r in (old if isinstance(old, list) else [])
            if isinstance(r, dict) and r.get("grade") is not None
            and isinstance(r.get("name"), str) and ID_RE.match(r["name"])
            and r["name"] not in self.hidden
            and (self.servers / r["name"] / "snapshot.json").is_file()
        ]
        for row in graded:
            if not is_public_grade(row["grade"], self.minimum):
                self.hide(row["name"])
        rows = []
        for row in graded:
            if row["name"] in self.hidden:
                continue
            entry = self.rows.get(row.get("name"))
            if entry is None or not is_enabled(entry) or entry.get("mode") != "graded":
                continue
            rows.append(self.decorate(row))
        have = {r["name"] for r in rows}
        extra = []
        for ident, entry in sorted(self.rows.items()):
            if entry.get("opted_out") is True or ident in self.hidden:
                continue
            if not is_enabled(entry):
                state = self.state(ident)
                note = f"Paused: {entry.get('paused_reason', 'no reason given').rstrip('.')}."
                if state.get("last_success"):
                    note += f" Last good check {state['last_success']}."
                extra.append(self.synthetic_row(ident, note=note))
                self.counts["paused"] += 1
            elif entry.get("mode") == "requires-login":
                extra.append(self.synthetic_row(ident, note=REQUIRES_LOGIN_NOTE, mode="requires-login"))
                self.counts["requires-login"] += 1
            elif ident in self.failed_rows:
                failure = self.failed_rows[ident]
                row = self.synthetic_row(ident, error=f"Not graded, failing since {failure['since']}: {failure['reason']}")
                if failure["kind"]:
                    row["errorKind"] = failure["kind"]
                extra.append(row)
            elif ident not in have:
                self.counts["not probed"] += 1
        return rows + [self.decorate(r) for r in extra]

    def write_meta(self, probed: list[dict]) -> None:
        reports = [read_json(self.dir(p["id"]) / "report.json") for p in probed]
        reports = [r for r in reports if isinstance(r, dict)]
        sample = reports[0] if reports else {}
        write_json(self.root / "meta.json", {
            "date": self.today, "run": self.args.run_id, "mcpgrader": self.mcpgrader_version,
            "rules": rules_of(sample) if sample else read_json(self.root / "meta.json", {}).get("rules"),
            "counts": self.counts,
        })

    def site(self) -> None:
        a = self.args
        shutil.rmtree(a.site, ignore_errors=True)
        cmd = [a.mcpgrader, "--no-interactive", "site", str(self.servers), "--out", a.site,
               "--title", a.title, "--date", self.today]
        if a.base_url:
            cmd += ["--base-url", a.base_url]
        if a.issues_url:
            cmd += ["--issues-url", a.issues_url]
        if a.policy_url:
            cmd += ["--policy-url", a.policy_url]
        if a.site_url:
            cmd += ["--site-url", a.site_url]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def guard(self) -> None:
        """Fail if anything published or committed still names a hidden server. Prints no id."""
        if not self.hidden:
            return
        quoted = {f'"{i}"' for i in self.hidden} | {f"servers/{i}.html" for i in self.hidden} | {f"og/{i}.png" for i in self.hidden}
        found = False
        for base in (self.root, Path(self.args.site)):
            for path in base.rglob("*") if base.is_dir() else []:
                if any(part == i or part.startswith(i + ".") for part in path.relative_to(base).parts for i in self.hidden):
                    found = True
                elif path.is_file() and not path.is_symlink() and path.suffix.lower() in TEXT_SUFFIXES:
                    text = path.read_bytes()[:GUARD_MAX_READ].decode("utf-8", "replace")
                    found = found or any(token in text for token in quoted)
        if found:
            raise SystemExit("error: output for a server below the minimum public grade was found in the data or the site")

    def run(self) -> None:
        self.prune()
        probed = self.plan["entries"]
        for plan_entry in probed:
            if self.gradable(plan_entry["id"]):
                self.process(plan_entry)
        for item in self.plan["unresolved"]:
            if self.gradable(item["id"]):
                self.fail(item["id"], str(item["reason"]), None)
        index = self.build_index()
        write_json(self.servers / "index.json", index, indent=2)
        self.write_meta(probed)
        self.site()
        self.guard()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--servers", default="servers.yaml")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--artifacts", required=True)
    parser.add_argument("--data", required=True, help="checkout of the data branch")
    parser.add_argument("--mcpgrader", required=True)
    parser.add_argument("--site", required=True)
    parser.add_argument("--date", default=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--run-id", default="local")
    parser.add_argument("--title", default="MCP server leaderboard")
    parser.add_argument("--base-url", default="")
    parser.add_argument("--issues-url", default=f"{REPO_URL}/issues/new")
    parser.add_argument("--policy-url", default=f"{REPO_URL}/blob/main/POLICY.md")
    parser.add_argument("--site-url", default="", help="absolute URL the site is served at, for og:image")
    args = parser.parse_args()
    datetime.date.fromisoformat(args.date)

    run = Run(args)
    try:
        run.run()
    finally:
        shutil.rmtree(run.work, ignore_errors=True)
    lines = [f"- {key}: {value}" for key, value in run.counts.items()]
    print("aggregate done\n" + "\n".join(lines))
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write("### Leaderboard run (counts only)\n\n" + "\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
