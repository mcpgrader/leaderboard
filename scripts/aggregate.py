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

In `public_set: full` mode (the default) a server is published only while it has stored evidence of a
grade at or above `min_public_grade` (servers.yaml, default D). A server graded below it has its
directory and history removed, and a server with no stored public state gets no directory, row or
count (even when its probe fails).

In `public_set: demo` mode the published set is the graded servers whose current grade is at least
`demo_min_grade`, minus `demo_exclude`, in rank order (see `rank_key`), at most `demo_max`, and only if it was checked
in this run (`last_checked` is today). Requires-login, paused, failing and kept rows are not published. A server outside the set has its directory and history removed.

A server already in the published set whose probe fails today (or whose version cannot be resolved) stays
published with its last good report while the last good check is at most `grace_days` calendar days before
today (servers.yaml, default 0), so days without a run count too. Its row shows the date of the last good check
and a note, and nothing is added to its history. A successful check starts the window again. A server not already published gets no grace.

With --private-history DIR (a checkout of the private `leaderboard-history` branch, empty on the first run) every probed
server gets one line per day in `DIR/history/<id>.jsonl`: the public line plus `pub`, whether the server was published
that day (only with --deploying, so a run that is not published records nothing as public). It holds days outside the set,
below the minimum, failed and grace days. Lines it cannot read are kept as they are. A server that enters the published set with
no public history.jsonl has it rebuilt from the days it was published and ok. DIR must not be inside --data or --site.

Findings of the rules in PRIVATE_RULES (scripts/private_findings.py) are published with their rule id, severity and
count only: report.json and report.md in --data are redacted before the site is built, and the guard fails the run if
a private finding's message is in --data or --site. A server that has more of them than its last published report
(none, for a server that was not published) is embargoed for EMBARGO_DAYS days from the day it was first seen, or
until a check no longer finds more: it keeps its last published state, or is not published at all when it has none.
With --private-history the findings are recorded in full in `DIR/embargo/<id>.json` for the private notice to the
maintainers, and the record holds the start of the window. When the window ends the record keeps the counts that were
released, so the same findings are never held again. Without it the window cannot start, so the embargo lasts until a
check clears it.

An id outside the published set is never printed. After the site is built a guard checks --data and
--site against an allowlist of published ids and fails the run if anything else is there.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import re
import math
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from private_findings import (
    EMBARGO_DAYS, has_more, leaks, private_counts, private_findings, redact_markdown, redact_report, secrets_of,
)
from common import (
    ID_RE, REPO_URL, cli_command, cli_public, is_enabled, is_public_grade, launch_kind, load_servers, min_public_grade,
    public_set_config, row_kind,
)

ALLOWED_FILES = {"snapshot.json", "report.json", "report.md", "error.txt", "index.json"}
MAX_FILE = 5 * 1024 * 1024
MAX_TOTAL = 10 * 1024 * 1024
ERROR_CHARS = 400
KEEP_FAILING_DAYS = 7
ERROR_KINDS = {
    "auth_required", "connection_refused", "dns_failure", "tls_failure", "not_found",
    "method_not_allowed", "timeout", "process_exited", "spawn_failed", "other", "install", "invalid_snapshot",
}
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
REQUIRES_LOGIN_NOTE = "Requires login: submit a snapshot"
STATE_FILES = {"snapshot.json", "report.json", "report.md", "state.json", "history.jsonl", "error.txt"}
DATA_ROOT_FILES = {"meta.json"}
# Site files the private-finding guard does not read as text.
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".woff", ".woff2", ".ttf", ".otf", ".pdf"}
HISTORY_KEYS = ("d", "v", "g", "s", "t", "m", "src", "st")
# A CLI day also has `k: "cli"`. MCP lines have no `k`.
CLI_HISTORY_KEYS = HISTORY_KEYS + ("k",)
SITE_PAGES_DIR = Path(__file__).resolve().parent.parent / "docs" / "site"
DEMO_NOTICE = (
    "Demo: a small selection of MCP servers that currently grade A, re-checked daily. "
    "It is not a full ranking. See the methodology and disclaimer."
)
DEMO_NOTICE_CLI = (
    "Demo: a small selection of MCP servers and command-line tools that currently grade A, re-checked daily. "
    "It is not a full ranking. CLI grading is experimental. See the methodology and disclaimer."
)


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


def is_cli_report(report: dict) -> bool:
    return report.get("kind") == "cli"


def public_line(day: dict) -> dict:
    """The public keys of a stored day: `k` is kept only when the day has it (a CLI)."""
    return {k: day.get(k) for k in CLI_HISTORY_KEYS if k in HISTORY_KEYS or k in day}


def tools_hash(report: dict) -> str:
    """A content hash of what was graded: the tools of an MCP server, or the command paths and root help tokens of a CLI."""
    if is_cli_report(report):
        paths = []
        for command in report.get("commands") or []:
            path = command.get("path", command.get("name")) if isinstance(command, dict) else command
            paths.append(" ".join(str(part) for part in path) if isinstance(path, list) else str(path))
        tokens = ((report.get("metrics") or {}).get("rootHelpTokens") or {}).get("o200k_base")
        text = "\n".join(sorted(paths)) + f"\ntokens={tokens}"
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()
    hashes = sorted(str(t.get("hash", "")) for t in report.get("tools", []) if isinstance(t, dict))
    return "sha256:" + hashlib.sha256("\n".join(hashes).encode()).hexdigest()


def rules_of(report: dict) -> dict:
    if is_cli_report(report):
        return {"rubric": report.get("rubric") or "cli"}
    return {
        "rubric": report.get("rubric"), "security": report.get("securityRules"),
        "performance": report.get("performanceRules"), "migration": report.get("migrationRules"),
    }


def target_of(entry: dict, version: str = "") -> dict:
    """The server as a user would start it. `version` pins an npm or PyPI package. A CLI is its command."""
    if row_kind(entry) == "cli":
        return {"type": "stdio", "command": cli_command(entry)}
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
    if plan_entry.get("subject") == "cli":
        return shlex.join(grader + ["cli", "--"] + list(plan_entry["command"]))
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
    lines.append(dump_line(line))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def dump_line(line: dict) -> str:
    return json.dumps(line, separators=(",", ":"), sort_keys=True)


def read_json_line(text: str):
    try:
        return json.loads(text)
    except ValueError:
        return None


def _number(value, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return default
    return float(value)


VERSION_IN_TEXT_RE = re.compile(r"\bv?(\d+(?:\.\d+){1,3}(?:[-+][0-9A-Za-z.]+)?)")


DEFAULT_TITLE = "MCP server leaderboard"
DEFAULT_TITLE_CLI = "MCP server and CLI leaderboard"


def version_in(text: str) -> str:
    """The first version number in a tool's `--version` text, without escapes or prose; empty when there is none."""
    text = re.sub(r"\\x1b\[[0-9;]*m|\x1b\[[0-9;]*m", "", text)
    match = VERSION_IN_TEXT_RE.search(text)
    return match.group(1)[:64] if match else ""


def rank_key(report: dict) -> tuple:
    """The leaderboard's rank order, the same as `mcpgrader site` (0.3.3): higher unrounded score
    (`scoreExact`, else `score`), then fewer errors, warnings and info findings, then fewer tools/list
    tokens (o200k). For a CLI the tokens are those of its root help text. Smaller sorts first. Equal keys share a
    rank; popularity is never used. Ranks are per kind: an MCP server is never compared with a CLI."""
    score = _number(report.get("score"), 0.0)
    exact = _number(report.get("scoreExact"), -1.0)
    # Trust scoreExact only when it is in range and rounds (half up) to the integer score.
    if 0.0 <= exact <= 100.0 and math.floor(exact + 0.5) == score:
        score = exact
    counts = {"error": 0, "warn": 0, "info": 0}
    for finding in report.get("findings") or []:
        severity = finding.get("severity") if isinstance(finding, dict) else None
        severity = "warn" if severity == "warning" else severity
        if severity in counts:
            counts[severity] += 1
    # Tokens: tools/list for an MCP server, the root help text for a CLI (both o200k).
    measure = "rootHelpTokens" if is_cli_report(report) else "toolsListTokens"
    tokens = ((report.get("metrics") or {}).get(measure) or {}).get("o200k_base")
    return (-round(score, 4), counts["error"], counts["warn"], counts["info"], _number(tokens, float("inf")))


class Run:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.today = args.date
        self.rows = {e["id"]: e for e in load_servers(args.servers)}
        config = public_set_config(args.servers)
        self.demo = config["mode"] == "demo"
        self.demo_max = config["max"]
        self.demo_exclude = set(config["exclude"])
        self.grace_days = config["grace_days"]
        self.cli_public = cli_public(args.servers)
        self.grace: set[str] = set()
        self.minimum = config["min_grade"] if self.demo else min_public_grade(args.servers)
        self.published: set[str] | None = None
        self.kept: set[str] = set()
        self.plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        self.root = Path(args.data) / "data"
        self.servers = self.root / "servers"
        self.servers.mkdir(parents=True, exist_ok=True)
        self.work = Path(tempfile.mkdtemp(prefix="aggregate-"))
        version = subprocess.run([args.mcpgrader, "--version"], capture_output=True, text=True, check=True).stdout.split()
        self.mcpgrader_version = version[-1]
        self.counts = {"graded": 0, "failed": 0, "kept": 0, "requires-login": 0, "paused": 0}
        self.failed_rows: dict[str, dict] = {}
        self.private_dir = Path(args.private_history) if getattr(args, "private_history", None) else None
        self.deploying = bool(getattr(args, "deploying", False))
        self.pending: dict[str, dict] = {}
        self.fresh_history: set[str] = set()
        # Private findings: per server, the counts of the last published report (read before anything changes), the
        # servers under embargo this run, those whose embargo window ended today, and the messages kept back.
        self.baseline: dict[str, dict[str, int]] = {}
        self.embargoed: set[str] = set()
        self.released: set[str] = set()
        self.secrets: dict[str, list[str]] = {}

    def dir(self, ident: str) -> Path:
        return self.servers / ident

    def private_file(self, ident: str) -> Path:
        return self.private_dir / "history" / f"{ident}.jsonl"

    def load_private(self, ident: str) -> tuple[dict[str, dict], list[bytes]]:
        """The private lines of one server by date, and the lines that are not a dated JSON object (kept as they are)."""
        path = self.private_file(ident)
        lines, other = {}, []
        for raw in path.read_bytes().split(b"\n") if path.is_file() else []:
            if not raw.strip():
                continue
            try:
                line = json.loads(raw.decode("utf-8"))
            except ValueError:
                line = None
            if isinstance(line, dict) and isinstance(line.get("d"), str):
                lines[line["d"]] = line
            else:
                other.append(raw)
        return lines, other

    def read_private(self, ident: str) -> dict[str, dict]:
        return self.load_private(ident)[0]

    def store_private(self, ident: str, lines: dict[str, dict]) -> None:
        """Write the dated lines in order. Lines that were not understood stay in the file, in front."""
        path = self.private_file(ident)
        other = self.load_private(ident)[1]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"".join(raw + b"\n" for raw in other)
                         + "".join(dump_line(lines[d]) + "\n" for d in sorted(lines)).encode("utf-8"))

    def withheld(self, ident: str) -> bool:
        """True for a CLI row while `cli_public` is false: it is never published."""
        entry = self.rows.get(ident)
        return entry is not None and row_kind(entry) == "cli" and not self.cli_public

    def is_cli(self, ident: str) -> bool:
        entry = self.rows.get(ident)
        return entry is not None and row_kind(entry) == "cli"

    def is_published(self, ident: str) -> bool:
        if self.published is not None:
            return ident in self.published
        return (self.dir(ident) / "state.json").is_file()

    def qualifies(self, line: dict) -> bool:
        """True when a line may be a public one: in demo mode an ok day at or above the demo grade."""
        return not self.demo or (line.get("st") == "ok" and is_public_grade(line.get("g"), self.minimum))

    def note(self, ident: str, line: dict) -> None:
        """Remember today's line of a probed server for the private history."""
        if self.private_dir is not None:
            self.pending[ident] = line

    def seed_private_history(self) -> None:
        """First import: a server with a public history.jsonl and no private file gets its days, as published days
        only when they qualify as public lines."""
        for child in sorted(self.servers.iterdir()):
            path = child / "history.jsonl"
            if not child.is_dir() or child.is_symlink() or not ID_RE.match(child.name) or not path.is_file():
                continue
            if self.private_file(child.name).is_file():
                continue
            lines = {}
            for text in path.read_text(encoding="utf-8", errors="replace").splitlines():
                line = read_json_line(text)
                if isinstance(line, dict) and isinstance(line.get("d"), str):
                    lines[line["d"]] = public_line(line) | {"pub": self.qualifies(line)}
            if lines:
                self.store_private(child.name, lines)

    def write_private_history(self) -> None:
        """After the published set is known: store today's lines, and rebuild the public history of a server that re-entered it."""
        for ident, line in sorted(self.pending.items()):
            lines = self.read_private(ident)
            lines[line["d"]] = dict(line, pub=self.deploying and self.is_published(ident) and ident not in self.embargoed)
            self.store_private(ident, lines)
        for ident in sorted(self.fresh_history):
            if not self.is_published(ident):
                continue
            days = self.read_private(ident)
            rebuilt = [public_line(days[d]) for d in sorted(days)
                       if days[d].get("pub") is True and days[d].get("st") == "ok"]
            (self.dir(ident) / "history.jsonl").write_text("".join(dump_line(l) + "\n" for l in rebuilt), encoding="utf-8")

    def state(self, ident: str) -> dict:
        data = read_json(self.dir(ident) / "state.json", {})
        return data if isinstance(data, dict) else {}

    def public_state(self, ident: str) -> bool:
        """True when the stored state records a grade at or above the minimum."""
        grade = self.state(ident).get("grade")
        return grade is not None and is_public_grade(grade, self.minimum)

    def hide(self, ident: str) -> None:
        """Forget a server outside the published set: no files, no history, no row."""
        self.failed_rows.pop(ident, None)
        self.kept.discard(ident)
        shutil.rmtree(self.dir(ident), ignore_errors=True)

    def demo_set(self) -> set[str]:
        """Demo mode, per kind (MCP servers and CLIs): the best graded rows at or above the minimum, at most
        `demo_max` of each kind, in the leaderboard's rank order (`rank_key`). Rows tied on every rank signal with the
        last one of their kind share its rank, so they are all included, even past `demo_max`. The published set is
        the union. A CLI is never in it while `cli_public` is false."""
        candidates: dict[str, list] = {"mcp": [], "cli": []}
        for child in sorted(self.servers.iterdir()) if self.servers.is_dir() else []:
            entry = self.rows.get(child.name)
            if not child.is_dir() or entry is None or not is_enabled(entry) or entry.get("mode") != "graded":
                continue
            state = self.state(child.name)
            if child.name in self.demo_exclude or self.withheld(child.name) or state.get("status") != "graded":
                continue
            if state.get("last_checked") != self.today and child.name not in self.grace | self.embargoed:
                continue
            report = read_json(child / "report.json")
            if not isinstance(report, dict) or not is_public_grade(report.get("grade"), self.minimum):
                continue
            kind = row_kind(entry)
            if report.get("kind", "mcp") != kind:
                continue
            candidates[kind].append((rank_key(report), child.name))
        chosen = []
        for ranked in candidates.values():
            ranked.sort()
            top = ranked[: self.demo_max]
            if top:
                top += [c for c in ranked[self.demo_max:] if c[0] == top[-1][0]]
            chosen += top
        return {ident for _, ident in chosen}

    def hide_unpublished(self) -> None:
        """Remove every stored server outside the published set.

        Full mode: those whose report or state grades below the minimum. Demo mode: everything not in the demo set.
        """
        if self.demo:
            self.published = self.demo_set()
        for child in sorted(self.servers.iterdir()) if self.servers.is_dir() else []:
            if not child.is_dir():
                continue
            if self.withheld(child.name):
                self.hide(child.name)
                continue
            if self.published is not None:
                if child.name not in self.published:
                    self.hide(child.name)
                continue
            for name in ("report.json", "state.json"):
                data = read_json(child / name)
                if isinstance(data, dict) and data.get("grade") is not None and not is_public_grade(data["grade"], self.minimum):
                    self.hide(child.name)
                    break

    def prune(self) -> None:
        """Remove stored data of entries that opted out or left the list."""
        for child in sorted(self.servers.iterdir()) if self.servers.is_dir() else []:
            if not child.is_dir():
                continue
            row = self.rows.get(child.name)
            if row is None or row.get("opted_out") is True:
                shutil.rmtree(child)
        history = self.private_dir / "history" if self.private_dir else None
        for path in sorted(history.glob("*.jsonl")) if history and history.is_dir() else []:
            row = self.rows.get(path.stem)
            if ID_RE.match(path.stem) and (row is None or row.get("opted_out") is True):
                path.unlink()
        embargo = self.private_dir / "embargo" if self.private_dir else None
        for path in sorted(embargo.glob("*.json")) if embargo and embargo.is_dir() else []:
            row = self.rows.get(path.stem)
            if ID_RE.match(path.stem) and (row is None or row.get("opted_out") is True):
                path.unlink()

    def gradable(self, ident) -> bool:
        """Only ids that servers.yaml lists as enabled and graded are taken from the plan. A CLI withheld by
        `cli_public: false` is graded too: it is recorded in the private history and never stored or published."""
        entry = self.rows.get(ident) if isinstance(ident, str) and ID_RE.match(ident) else None
        return entry is not None and is_enabled(entry) and entry.get("mode") == "graded"

    def process(self, plan_entry: dict) -> None:
        ident = plan_entry["id"]
        subject = plan_entry.get("subject", "mcp")
        artifact = read_artifact(Path(self.args.artifacts) / f"grade-{ident}")
        if "snapshot" not in artifact:
            self.fail(ident, artifact["error"], artifact.get("kind"))
            return
        snapshot = artifact["snapshot"]
        if subject != row_kind(self.rows[ident]) or snapshot.get("kind", "mcp") != subject:
            self.fail(ident, f"the snapshot is not a {subject} snapshot", None)
            return
        if subject == "cli":
            # The artifact is untrusted: the command and name that are graded and shown come from the plan.
            for key, value in (("command", plan_entry["command"]), ("name", plan_entry["command"][0])):
                if key in snapshot:
                    snapshot[key] = value
        staged = self.work / ident
        shutil.rmtree(staged, ignore_errors=True)
        (staged / ident).mkdir(parents=True)
        write_json(staged / ident / "snapshot.json", snapshot, indent=2)
        if not regrade(self.args.mcpgrader, staged):
            self.fail(ident, "the snapshot could not be loaded by mcpgrader", None)
            return
        refused = [
            row for row in read_json(staged / "index.json", []) if isinstance(row, dict) and row.get("errorKind") == "invalid_snapshot"
        ] if subject == "cli" else []
        if refused:
            self.fail(ident, "mcpgrader refused the snapshot", "invalid_snapshot")
            return
        report = read_json(staged / ident / "report.json")
        if not isinstance(report, dict) or not isinstance(report.get("grade"), str):
            self.fail(ident, "the snapshot could not be graded", None)
            return
        if report.get("kind", "mcp") != subject:
            self.fail(ident, f"the snapshot is not a {subject} snapshot", None)
            return
        if ident in self.demo_exclude or self.withheld(ident) or not is_public_grade(report["grade"], self.minimum):
            self.note(ident, self.ok_line(plan_entry, report, "probe"))
            self.hide(ident)
            return
        if self.under_embargo(ident, report, plan_entry):
            self.note(ident, self.ok_line(plan_entry, report, "probe"))
            if not self.keep_published(ident):
                self.hide(ident)
            return
        self.succeed(plan_entry, report, staged / ident / "snapshot.json")

    def embargo_file(self, ident: str) -> Path:
        return self.private_dir / "embargo" / f"{ident}.json"

    def under_embargo(self, ident: str, report: dict, plan_entry: dict | None = None) -> bool:
        """True when `report` has more findings of a private rule than were published for the server, and the embargo
        window, which starts the first day this is seen, is not over.

        What was published is the larger of the last published report (none when it was not published) and the counts
        whose window already ended (`released_counts` in the record), so findings that waited their 90 days are never
        held again, even when the server was outside the published set the day the window ended.

        While it is true the private record `embargo/<id>.json` holds the full private findings, for the notice to
        the maintainers. When a check no longer finds more, the open window is closed. At the end of the window the
        findings are published, redacted like any other, and the record keeps only their counts as `released_counts`.
        A check that finds fewer lowers those counts, so a finding that comes back later is new again."""
        counts = private_counts(report)
        record = self.embargo_record(ident)
        released = self.released_counts(record)
        published = self.published_counts(ident)
        if not has_more(counts, published):
            self.settle_embargo(ident, record, {rule: min(n, counts.get(rule, 0)) for rule, n in released.items()})
            return False
        since = record.get("since") if record.get("state", "embargo") == "embargo" else None
        try:
            elapsed = days_between(since, self.today)
        except (TypeError, ValueError):
            since, elapsed = self.today, 0
        if elapsed < 0:
            since, elapsed = self.today, 0
        if elapsed >= EMBARGO_DAYS:
            for rule, n in counts.items():
                released[rule] = max(released.get(rule, 0), n)
            self.settle_embargo(ident, dict(record, released=self.today), released)
            self.released.add(ident)
            return False
        self.embargoed.add(ident)
        if self.private_dir is not None:
            until = datetime.date.fromisoformat(since) + datetime.timedelta(days=EMBARGO_DAYS)
            write_json(self.embargo_file(ident), {
                "id": ident, "state": "embargo", "since": since, "until": until.isoformat(), "last_seen": self.today,
                "version": self.detected_version(plan_entry, report)[0] if plan_entry
                else self.state(ident).get("detected_version"),
                "mcpgrader": str(report.get("version")), "grade": report.get("grade"), "score": report.get("score"),
                "published_counts": published, "counts": counts,
                "released": record.get("released"), "released_counts": released,
                "findings": private_findings(report),
            })
        return True

    def embargo_record(self, ident: str) -> dict:
        record = read_json(self.embargo_file(ident), {}) if self.private_dir else {}
        return record if isinstance(record, dict) else {}

    @staticmethod
    def released_counts(record: dict) -> dict[str, int]:
        counts = record.get("released_counts")
        return {
            rule: n for rule, n in counts.items() if isinstance(n, int) and not isinstance(n, bool) and n > 0
        } if isinstance(counts, dict) else {}

    def published_counts(self, ident: str) -> dict[str, int]:
        """What is already public for a server, per private rule: the larger of its last published report and the
        record's `released_counts` (counts that were published before, or waited out their window)."""
        published = dict(self.baseline.get(ident, {}))
        for rule, n in self.released_counts(self.embargo_record(ident)).items():
            published[rule] = max(published.get(rule, 0), n)
        return published

    def remember_published(self) -> None:
        """A deployed run: add the private counts of every published report to its record's `released_counts`, so a
        server that leaves the published set (rank churn) and comes back is not held again for findings that were
        already public. Only with the private store, and only for a run whose output is published."""
        if self.private_dir is None or not self.deploying:
            return
        for child in sorted(self.servers.iterdir()):
            counts = private_counts(read_json(child / "report.json", {})) if child.is_dir() else {}
            if not counts:
                continue
            record = self.embargo_record(child.name)
            released = self.released_counts(record)
            merged = dict(released)
            for rule, n in counts.items():
                merged[rule] = max(merged.get(rule, 0), n)
            if merged == released:
                continue
            if record.get("state", "embargo") == "embargo" and record.get("since"):
                write_json(self.embargo_file(child.name), dict(record, released_counts=merged))
            else:
                self.settle_embargo(child.name, record, merged)

    def settle_embargo(self, ident: str, record: dict, released: dict[str, int]) -> None:
        """No open window: keep only the counts that already waited their window (`state: released`, no findings),
        or no record at all when there are none."""
        if self.private_dir is None:
            return
        released = {rule: n for rule, n in released.items() if n > 0}
        if not released:
            self.embargo_file(ident).unlink(missing_ok=True)
            return
        settled = {"id": ident, "state": "released", "released": record.get("released"), "released_counts": released}
        if record != settled:
            write_json(self.embargo_file(ident), settled)

    def keep_published(self, ident: str) -> bool:
        """Leave a server under embargo exactly as it was last published: same snapshot, report, state and history.
        False when there is no such state to keep (it was not published)."""
        directory = self.dir(ident)
        return (
            ident not in self.demo_exclude and self.public_state(ident) and self.state(ident).get("status") == "graded"
            and (directory / "snapshot.json").is_file() and (directory / "report.json").is_file()
        )

    def embargo_regraded(self) -> None:
        """After the stored snapshots are regraded: a server that was not checked today (grace, embargo) or a rule
        change can show more private findings than were published, also in the state kept for a server that went
        under embargo today. That state cannot be kept (the regrade is of it), so the server is not published. A
        server whose window ended today is left alone."""
        for child in sorted(self.servers.iterdir()):
            ident = child.name
            if not child.is_dir() or ident in self.released:
                continue
            report = read_json(child / "report.json")
            # Only a gain is acted on here: a server kept in grace must not clear the record of an embargo.
            if not isinstance(report, dict) or not has_more(private_counts(report), self.published_counts(ident)):
                continue
            # A server already under embargo today has its record, written from today's probe.
            if ident in self.embargoed or self.under_embargo(ident, report):
                self.hide(ident)

    def redact(self) -> None:
        """Reduce every private finding in the stored reports to its rule id, severity and count. The messages are
        kept in memory for the guard."""
        for child in sorted(self.servers.iterdir()):
            report = read_json(child / "report.json") if child.is_dir() else None
            if not isinstance(report, dict) or not private_findings(report):
                continue
            self.secrets[child.name] = secrets_of(report)
            write_json(child / "report.json", redact_report(report))
            markdown = child / "report.md"
            if markdown.is_file():
                text = redact_markdown(markdown.read_text(encoding="utf-8", errors="replace"), report)
                if leaks(text, self.secrets[child.name]):
                    markdown.unlink()
                else:
                    markdown.write_text(text, encoding="utf-8")

    def detected_version(self, plan_entry: dict, report: dict) -> tuple[str, str]:
        """(detected version, the version the tool reports). An MCP server: the pinned version, else `serverInfo.version`.
        A CLI: the pinned version, else the first version number in what `--version` printed (`cli.version`, which is
        free text such as "yq (https://...) version v4.54.3"), else empty."""
        if is_cli_report(report):
            reported = clean_text(str((report.get("cli") or {}).get("version") or ""), 64)
            return plan_entry["version"] or version_in(reported), reported
        reported = clean_text(str((report.get("server") or {}).get("version") or ""), 64)
        return plan_entry["version"] or reported, reported

    def ok_line(self, plan_entry: dict, report: dict, src: str) -> dict:
        line = {
            "d": self.today, "v": self.detected_version(plan_entry, report)[0], "g": report["grade"], "s": report["score"],
            "t": tools_hash(report)[7:15], "m": str(report.get("version")), "src": src, "st": "ok",
        }
        return line | {"k": "cli"} if is_cli_report(report) else line

    def succeed(self, plan_entry: dict, report: dict, snapshot_path: Path) -> None:
        ident = plan_entry["id"]
        previous = self.state(ident)
        detected, server_version = self.detected_version(plan_entry, report)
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
        if is_cli_report(report):
            state["kind"] = "cli"
        write_json(directory / "state.json", state)
        line = self.ok_line(plan_entry, report, "regrade" if rules_changed and previous else "probe")
        if not (directory / "history.jsonl").is_file():
            self.fresh_history.add(ident)
        append_history(directory / "history.jsonl", line)
        self.note(ident, line)

    def in_grace_window(self, state: dict) -> bool:
        """True when the last good check is not in the future and at most `grace_days` calendar days before today."""
        try:
            days = days_between(state.get("last_success"), self.today)
        except (TypeError, ValueError):
            return False
        return 0 <= days <= self.grace_days

    def keep_in_grace(self, ident: str) -> bool:
        """Demo mode: keep a published server whose probe failed while its last good check is within `grace_days` days.

        The stored report and last good date stay as they are, no error file or history line is written.
        A server that already succeeded today keeps that result, with no failure state.
        """
        directory = self.dir(ident)
        previous = self.state(ident)
        if (
            ident in self.demo_exclude or previous.get("status") != "graded" or not self.public_state(ident)
            or not (directory / "snapshot.json").is_file() or not (directory / "report.json").is_file()
            or not self.in_grace_window(previous)
        ):
            return False
        if previous.get("last_success") == self.today and previous.get("last_checked") == self.today:
            return True
        (directory / "error.txt").unlink(missing_ok=True)
        write_json(directory / "state.json", dict(previous, failing_since=previous.get("failing_since") or self.today))
        self.grace.add(ident)
        self.kept.add(ident)
        return True

    def fail(self, ident: str, reason: str, kind: str | None) -> None:
        previous = self.state(ident)
        failed_line = {
            "d": self.today, "v": previous.get("detected_version"), "g": None, "s": None,
            "t": (previous.get("tools_hash") or "")[7:15] or None, "m": self.mcpgrader_version,
            "src": "probe", "st": "fail",
        }
        if self.is_cli(ident):
            failed_line["k"] = "cli"
        self.note(ident, failed_line)
        if self.withheld(ident):
            self.hide(ident)
            return
        if self.demo:
            if not self.keep_in_grace(ident):
                self.hide(ident)
            return
        if not self.public_state(ident):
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
        append_history(directory / "history.jsonl", failed_line)
        if keep:
            self.kept.add(ident)

    def synthetic_row(self, ident: str, **fields) -> dict:
        entry = self.rows[ident]
        row = {
            "name": ident, "target": target_of(entry), "grade": None, "score": None, "scores": None,
            "era": None, "migration": None, "toolsCount": None, "tokens": None,
        }
        if row_kind(entry) == "cli":
            row["kind"] = "cli"
        row.update(fields)
        return row

    def decorate(self, row: dict) -> dict:
        """Optional fields for a site that can show them (see the TODOs in README.md)."""
        entry = self.rows.get(row["name"])
        if entry is None:
            return row
        state = self.state(row["name"])
        row["displayName"] = entry["name"]
        if row_kind(entry) == "cli":
            row["kind"] = "cli"
            row["target"] = target_of(entry)
        elif row.get("grade") is not None and state.get("pinned", {}).get("kind") in {"npm", "pypi"}:
            row["target"] = target_of(entry, state["pinned"]["version"])
        # The site shows `vendor` as a name: use the maintainer's display name. The `vendor` field in
        # servers.yaml is only a slug that groups rows of one vendor.
        maintainer = clean_text(str(entry.get("maintainer") or ""), 80).strip()
        if maintainer:
            row["vendor"] = maintainer
        if entry.get("category"):
            row["category"] = entry["category"]
        if isinstance(entry.get("official"), bool):
            row["official"] = entry["official"]
        if row["name"] in self.grace and state.get("last_checked"):
            good = datetime.date.fromisoformat(state["last_checked"])
            row["note"] = (
                "The latest check didn't complete. "
                f"Showing the last good result from {good.day} {MONTHS[good.month - 1]} {good.year}."
            )
        for key, field in (("lastChecked", "last_checked"), ("lastChanged", "last_changed"),
                           ("detectedVersion", "detected_version"), ("source", "source"),
                           ("reproduce", "reproduce")):
            if state.get(field):
                row[key] = state[field]
        return row

    def build_index(self) -> list[dict]:
        if any((d / "snapshot.json").is_file() for d in self.servers.iterdir() if d.is_dir()):
            if not regrade(self.args.mcpgrader, self.servers):
                raise SystemExit("error: regrading the stored snapshots failed")
        self.embargo_regraded()
        self.hide_unpublished()
        old = read_json(self.servers / "index.json", [])
        graded = [
            r for r in (old if isinstance(old, list) else [])
            if isinstance(r, dict) and r.get("grade") is not None
            and isinstance(r.get("name"), str) and ID_RE.match(r["name"])
            and (self.servers / r["name"] / "snapshot.json").is_file()
        ]
        for row in graded:
            if not is_public_grade(row["grade"], self.minimum) or (self.published is not None and row["name"] not in self.published):
                self.hide(row["name"])
        rows = []
        for row in graded:
            if not (self.servers / row["name"] / "snapshot.json").is_file():
                continue
            entry = self.rows.get(row.get("name"))
            if entry is None or not is_enabled(entry) or entry.get("mode") != "graded":
                continue
            rows.append(self.decorate(row))
        extra = []
        for ident, entry in sorted(self.rows.items()):
            if self.demo or entry.get("opted_out") is True:
                continue
            if not is_enabled(entry):
                if not self.public_state(ident):
                    continue
                state = self.state(ident)
                note = f"Paused: {entry.get('paused_reason', 'no reason given').rstrip('.')}."
                if state.get("last_success"):
                    note += f" Last good check {state['last_success']}."
                extra.append(self.synthetic_row(ident, note=note))
                self.counts["paused"] += 1
            elif entry.get("mode") == "requires-login":
                extra.append(self.synthetic_row(ident, note=REQUIRES_LOGIN_NOTE, mode="requires-login"))
                self.counts["requires-login"] += 1
            elif ident in self.failed_rows and self.public_state(ident):
                failure = self.failed_rows[ident]
                row = self.synthetic_row(ident, error=f"Not graded, failing since {failure['since']}: {failure['reason']}")
                if failure["kind"]:
                    row["errorKind"] = failure["kind"]
                extra.append(row)
                self.counts["failed"] += 1
        self.counts["kept"] = sum(1 for r in rows if r["name"] in self.kept)
        self.counts["graded"] = len(rows) - self.counts["kept"]
        return rows + [self.decorate(r) for r in extra]

    def write_meta(self, probed: list[dict]) -> None:
        reports = [read_json(self.dir(p["id"]) / "report.json") for p in probed]
        reports = [r for r in reports if isinstance(r, dict)]
        sample = next((r for r in reports if not is_cli_report(r)), reports[0] if reports else {})
        write_json(self.root / "meta.json", {
            "date": self.today, "run": self.args.run_id, "mcpgrader": self.mcpgrader_version,
            "rules": rules_of(sample) if sample else read_json(self.root / "meta.json", {}).get("rules"),
            "counts": self.counts,
        })

    def site(self) -> None:
        a = self.args
        self.check_site_path()
        shutil.rmtree(a.site, ignore_errors=True)
        title = a.title
        if self.demo and title == DEFAULT_TITLE and any(self.is_cli(ident) for ident in self.published or ()):
            title = DEFAULT_TITLE_CLI
        cmd = [a.mcpgrader, "--no-interactive", "site", str(self.servers), "--out", a.site,
               "--title", title, "--date", self.today]
        if a.base_url:
            cmd += ["--base-url", a.base_url]
        if a.issues_url:
            cmd += ["--issues-url", a.issues_url]
        if a.policy_url:
            cmd += ["--policy-url", a.policy_url]
        if a.site_url:
            cmd += ["--site-url", a.site_url]
        if self.demo:
            published_cli = any(self.is_cli(ident) for ident in self.published or ())
            cmd += ["--notice", DEMO_NOTICE_CLI if published_cli else DEMO_NOTICE, "--hide-distribution"]
        for page in sorted((SITE_PAGES_DIR).glob("*.md")):
            cmd += ["--page", f"{page.stem}={page}"]
        # Social cards (og/<id>.png, mcpgrader 0.4.5 and later) carry a date. Pin it to the run date, like `--date`,
        # so the same inputs draw the same images.
        env = dict(os.environ, MCPGRADER_CARD_DATE=self.today)
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)

    def guard(self, index: list[dict]) -> None:
        """Fail unless everything published or committed belongs to a server with stored public evidence. Prints no id."""
        public = set(self.published) if self.published is not None else set()
        for row in index if self.published is None else []:
            name = row.get("name")
            if row.get("grade") is not None:
                if is_public_grade(row["grade"], self.minimum):
                    public.add(name)
            elif self.rows.get(name, {}).get("mode") == "requires-login" or self.public_state(name):
                public.add(name)
        public = {ident for ident in public if not self.withheld(ident)}
        site = Path(self.args.site)
        problems = False
        for base in (self.servers / "index.json", site / "data" / "index.json"):
            rows = read_json(base, [])
            for row in rows if isinstance(rows, list) else []:
                if not isinstance(row, dict) or row.get("name") not in public:
                    problems = True
                elif row.get("grade") is not None and not is_public_grade(row["grade"], self.minimum):
                    problems = True
                elif row.get("kind", "mcp") != row_kind(self.rows.get(row["name"], {})):
                    problems = True
        for folder, suffix in ((site / "servers", ".html"), (site / "og", ".png")):
            for path in folder.iterdir() if folder.is_dir() else []:
                if path.suffix == suffix or path.is_dir():
                    if path.stem not in public:
                        problems = True
        for item in self.root.iterdir():
            if item.name != "servers" and item.name not in DATA_ROOT_FILES:
                problems = True
            elif item.name in DATA_ROOT_FILES and (item.is_symlink() or not item.is_file()):
                problems = True
        for child in self.servers.iterdir() if self.servers.is_dir() else []:
            if child.is_symlink() or not child.is_dir():
                if child.name != "index.json" or child.is_symlink():
                    problems = True
                continue
            if child.name not in public:
                problems = True
            elif self.demo and not self.stored_state_is_current_or_in_grace(child.name):
                problems = True
            for item in child.iterdir():
                if item.is_symlink() or not item.is_file() or item.name not in STATE_FILES:
                    problems = True
            for name in ("state.json", "report.json"):
                data = read_json(child / name)
                if isinstance(data, dict) and data.get("grade") is not None and not is_public_grade(data["grade"], self.minimum):
                    problems = True
            report = read_json(child / "report.json")
            if isinstance(report, dict) and child.name in self.rows and report.get("kind", "mcp") != row_kind(self.rows[child.name]):
                problems = True
            if (child / "history.jsonl").is_file() and self.history_problem(child.name):
                problems = True
        if problems:
            raise SystemExit("error: the data or the site holds output for a server that is not published")
        self.private_guard(site)

    def private_guard(self, site: Path) -> None:
        """Fail unless every private finding that is stored or published is redacted, and no published file holds the
        message of one. Prints no id."""
        problems = False
        for child in self.servers.iterdir() if self.servers.is_dir() else []:
            report = read_json(child / "report.json") if child.is_dir() else None
            if isinstance(report, dict) and report != redact_report(report):
                problems = True
        secrets = [text for texts in self.secrets.values() for text in texts]
        if secrets:
            # snapshot.json is the server's own public tool list, not grader output, so it is not searched.
            files = [p for p in self.root.rglob("*") if p.is_file() and p.name != "snapshot.json"]
            files += [p for p in site.rglob("*") if p.is_file() and p.suffix.lower() not in BINARY_SUFFIXES]
            for path in files:
                if leaks(path.read_text(encoding="utf-8", errors="replace"), secrets):
                    problems = True
        if problems:
            raise SystemExit("error: the data or the site holds the detail of a private security finding")

    def history_problem(self, ident: str) -> bool:
        """True when a public history line is not a published, ok day. No `pub` key may be public.

        In demo mode every line must be a dict with exactly the public keys, an ok day at or above the demo grade,
        and, with the private history, the same day, grade and score as a private line that was published. A run that
        does not deploy may hold today's line before it is marked published."""
        private = self.read_private(ident) if self.private_dir else None
        for text in (self.dir(ident) / "history.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
            line = read_json_line(text)
            if isinstance(line, dict) and "pub" in line:
                return True
            if isinstance(line, dict) and ("k" in line) != self.is_cli(ident):
                return True
            if not self.demo:
                continue
            allowed = CLI_HISTORY_KEYS if self.is_cli(ident) else HISTORY_KEYS
            if not isinstance(line, dict) or set(line) != set(allowed) or not isinstance(line["d"], str) or not self.qualifies(line):
                return True
            if self.is_cli(ident) and line["k"] != "cli":
                return True
            if private is None:
                continue
            day = private.get(line["d"])
            today = line["d"] == self.today and not self.deploying
            if day is None or (day.get("pub") is not True and not today) or day.get("st") != "ok" \
                    or day.get("g") != line["g"] or day.get("s") != line["s"]:
                return True
        return False

    def stored_state_is_current_or_in_grace(self, ident: str) -> bool:
        """A published server was checked today, or its stored state shows a public grade within the grace window."""
        state = self.state(ident)
        if state.get("last_checked") == self.today or ident in self.embargoed:
            return True
        return (
            state.get("status") == "graded" and self.public_state(ident)
            and self.in_grace_window(state) and ident not in self.demo_exclude
        )

    def clean_layout(self) -> None:
        """Remove leftovers of an older layout: only meta.json, servers/index.json and server dirs with known files stay."""
        def remove(path: Path) -> None:
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)

        for item in self.root.iterdir():
            if item.name != "servers" and item.name not in DATA_ROOT_FILES:
                remove(item)
        for child in self.servers.iterdir():
            if child.is_symlink() or not child.is_dir():
                if child.name != "index.json" or child.is_symlink():
                    remove(child)
                continue
            for item in child.iterdir():
                if item.is_symlink() or not item.is_file() or item.name not in STATE_FILES:
                    remove(item)

    def check_site_path(self) -> None:
        site = Path(self.args.site).resolve()
        protected = [Path.cwd(), Path(__file__).resolve().parent.parent, Path(self.args.data), self.root, self.servers]
        if any(site == p.resolve() or site in p.resolve().parents for p in protected):
            raise SystemExit("error: --site must be a directory of its own, not the working directory, the repository or the data directory")

    def check_private_path(self) -> None:
        """The private history must stay apart from everything that is published or committed to `data`."""
        private = self.private_dir.resolve()
        for name, other in (("--data", Path(self.args.data)), ("--site", Path(self.args.site))):
            other = other.resolve()
            if private == other or private in other.parents or other in private.parents:
                raise SystemExit(f"error: --private-history must be a directory of its own, apart from {name}")

    def run(self) -> None:
        self.check_site_path()
        if self.private_dir is not None:
            self.check_private_path()
        self.prune()
        for child in sorted(self.servers.iterdir()):
            if child.is_dir() and not child.is_symlink():
                self.baseline[child.name] = private_counts(read_json(child / "report.json", {}))
        if self.private_dir is not None:
            self.seed_private_history()
        probed = self.plan["entries"]
        for plan_entry in probed:
            if self.gradable(plan_entry["id"]):
                self.process(plan_entry)
        for item in self.plan["unresolved"]:
            if self.gradable(item["id"]):
                self.fail(item["id"], str(item["reason"]), None)
        index = self.build_index()
        self.redact()
        self.remember_published()
        if self.private_dir is not None:
            self.write_private_history()
        write_json(self.servers / "index.json", index, indent=2)
        self.write_meta(probed)
        self.clean_layout()
        self.site()
        self.guard(index)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--servers", default="servers.yaml")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--artifacts", required=True)
    parser.add_argument("--data", required=True, help="checkout of the data branch")
    parser.add_argument("--private-history", help="checkout of the private leaderboard-history branch (never published)")
    parser.add_argument("--deploying", action="store_true",
                        help="this run's output will be published: only then are days recorded as public in the private history")
    parser.add_argument("--mcpgrader", required=True)
    parser.add_argument("--site", required=True)
    parser.add_argument("--date", default=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d"))
    parser.add_argument("--run-id", default="local")
    parser.add_argument("--title", default=DEFAULT_TITLE)
    parser.add_argument("--base-url", default="")
    parser.add_argument("--issues-url", default=f"{REPO_URL}/issues/new")
    # Off by default: with --policy-url, mcpgrader's built-in cards promise a 7-day reply, while this
    # repository's policy (docs/site/maintainers.md, rendered with --page) promises 3 business days.
    parser.add_argument("--policy-url", default="")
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
