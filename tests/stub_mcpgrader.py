#!/usr/bin/env python3
"""A stand-in for the mcpgrader binary, for tests/test_min_public_grade.py.

Handles `--version`, `batch --regrade <dir>` and `site <dir> --out <out>` (with the optional `--notice <text>`
and repeatable `--page <slug>=<file>`, written to <out>/stub-args.json). The grade of a server is the `grade`
field of its snapshot.json and its score the `score` field (default 50). The snapshot's optional `tools`
(a list of {"hash": ...}) and `server_version` (default 1.0.0) are copied into report.json. The full command
line of `site` is also recorded as `argv` in <out>/stub-args.json. The env var `STUB_REGRADE` ("id=B,id2=C") overrides the grade `batch --regrade` returns for those ids. A snapshot with `stub_exit` makes
`batch --regrade` exit with that code, as the real binary does for a snapshot it cannot read. A snapshot's optional
`findings` are copied into report.json, and a server page of `site` shows the id, tool and message of each finding of
report.json, as the real site does. `STUB_SITE_LEAK` is written to <out>/leak.html, to test the guard.

A snapshot with `"kind": "cli"` is graded as a CLI (0.4.1 contract): report.json gets `kind: cli`, rubric `cli-v0`,
`cli.name`, `cli.version` (the snapshot's `cli_version`, default null), `commands` (the snapshot's), and `metrics.rootHelpTokens`
from the snapshot's `tokens`; the index row has `kind: cli` and a stdio target holding the snapshot's `command`. A CLI snapshot with
`stub_refuse` is refused: a failed row with `grade: null`, `errorKind: invalid_snapshot`, exit 2 at the end. MCP rows have `kind: mcp`.
`cli snapshot --out FILE -- <command>` writes a minimal CLI snapshot and records its argv next to it.
"""

import json
import os
import sys
from pathlib import Path

args = [a for a in sys.argv[1:] if a != "--no-interactive"]


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


if args[:1] == ["--version"]:
    print("mcpgrader 9.9.9")
elif args[:2] == ["cli", "snapshot"]:
    out = Path(args[args.index("--out") + 1])
    command = args[args.index("--") + 1:]
    write(out, json.dumps({"kind": "cli", "snapshotVersion": "1", "command": command, "grade": "A"}))
    write(out.with_name("stub-cli-argv.json"), json.dumps(args))
elif args[:2] == ["batch", "--regrade"]:
    root = Path(args[2])
    rows = []
    exit_code = 0
    for child in sorted(root.iterdir()):
        snapshot = child / "snapshot.json"
        if not snapshot.is_file():
            continue
        stored = json.loads(snapshot.read_text(encoding="utf-8"))
        if stored.get("stub_exit"):
            sys.exit(stored["stub_exit"])
        if stored.get("kind") == "cli" and stored.get("stub_refuse"):
            rows.append({"name": child.name, "kind": "cli", "grade": None, "error": "snapshot refused", "errorKind": "invalid_snapshot"})
            exit_code = 2
            continue
        grade, score = stored["grade"], stored.get("score", 50)
        grade = dict(a.split("=", 1) for a in os.environ.get("STUB_REGRADE", "").split(",") if "=" in a).get(child.name, grade)
        report = {"grade": grade, "score": score, "version": "9.9.9", "tools": stored.get("tools", []), "server": {"version": stored.get("server_version", "1.0.0")}, "rubric": 1}
        # Optional tie-break inputs, copied from the fixture snapshot when present.
        for key in ("scoreExact", "findings", "metrics"):
            if key in stored:
                report[key] = stored[key]
        row = {"name": child.name, "kind": "mcp", "grade": grade, "score": score, "target": {"type": "http", "url": "https://example.invalid"}}
        if stored.get("kind") == "cli":
            command = stored.get("command", [child.name])
            report.update({
                "kind": "cli", "rubric": "cli-v0", "cli": {"name": command[0], "version": stored.get("cli_version")},
                "commands": stored.get("commands", []),
            })
            report.pop("tools"), report.pop("server")
            report["metrics"] = stored.get("metrics") or ({"rootHelpTokens": {"o200k_base": stored["tokens"]}} if "tokens" in stored else {})
            row.update(kind="cli", target={"type": "stdio", "command": command})
        write(child / "report.json", json.dumps(report))
        write(child / "report.md", f"# {child.name}\n")
        rows.append(row)
    write(root / "index.json", json.dumps(rows))
    sys.exit(exit_code)
elif args[:1] == ["site"]:
    source, out = Path(args[1]), Path(args[args.index("--out") + 1])
    rows = json.loads((source / "index.json").read_text(encoding="utf-8"))
    write(out / "index.html", "<html>" + "".join(f"<tr>{r['name']}</tr>" for r in rows) + "</html>")
    for row in rows:
        # Like the real site, a server page shows the message and tool of each finding of its report.json.
        report = source / row["name"] / "report.json"
        findings = json.loads(report.read_text(encoding="utf-8")).get("findings") or [] if report.is_file() else []
        shown = "".join(f"<li>{f.get('id')} {f.get('tool') or ''} {f.get('message') or ''}</li>" for f in findings)
        write(out / "servers" / f"{row['name']}.html", f"<html>{row['name']}{shown}</html>")
        (out / "og").mkdir(parents=True, exist_ok=True)
        (out / "og" / f"{row['name']}.png").write_bytes(b"\x89PNG")
    if os.environ.get("STUB_SITE_LEAK"):
        write(out / "leak.html", os.environ["STUB_SITE_LEAK"])
    if os.environ.get("STUB_EXTRA_PAGE"):
        write(out / "servers" / f"{os.environ['STUB_EXTRA_PAGE']}.html", "<html></html>")
    write(out / "data" / "index.json", json.dumps(rows))
    notice = args[args.index("--notice") + 1] if "--notice" in args else None
    pages = [args[i + 1] for i, a in enumerate(args) if a == "--page"]
    write(out / "stub-args.json", json.dumps({"notice": notice, "pages": pages, "argv": args, "hide_distribution": "--hide-distribution" in args, "card_date": os.environ.get("MCPGRADER_CARD_DATE")}))
else:
    sys.exit(1)
