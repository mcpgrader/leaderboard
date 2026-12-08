#!/usr/bin/env python3
"""A stand-in for the mcpgrader binary, for tests/test_min_public_grade.py.

Handles `--version`, `batch --regrade <dir>` and `site <dir> --out <out>` (with the optional `--notice <text>`
and repeatable `--page <slug>=<file>`, written to <out>/stub-args.json). The grade of a server is the `grade`
field of its snapshot.json and its score the `score` field (default 50). The snapshot's optional `tools`
(a list of {"hash": ...}) and `server_version` (default 1.0.0) are copied into report.json. The full command
line of `site` is also recorded as `argv` in <out>/stub-args.json. The env var `STUB_REGRADE` ("id=B,id2=C") overrides the grade `batch --regrade` returns for those ids. A snapshot with `stub_exit` makes
`batch --regrade` exit with that code, as the real binary does for a snapshot it cannot read.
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
elif args[:2] == ["batch", "--regrade"]:
    root = Path(args[2])
    rows = []
    for child in sorted(root.iterdir()):
        snapshot = child / "snapshot.json"
        if not snapshot.is_file():
            continue
        stored = json.loads(snapshot.read_text(encoding="utf-8"))
        if stored.get("stub_exit"):
            sys.exit(stored["stub_exit"])
        grade, score = stored["grade"], stored.get("score", 50)
        grade = dict(a.split("=", 1) for a in os.environ.get("STUB_REGRADE", "").split(",") if "=" in a).get(child.name, grade)
        report = {"grade": grade, "score": score, "version": "9.9.9", "tools": stored.get("tools", []), "server": {"version": stored.get("server_version", "1.0.0")}, "rubric": 1}
        # Optional tie-break inputs, copied from the fixture snapshot when present.
        for key in ("scoreExact", "findings", "metrics"):
            if key in stored:
                report[key] = stored[key]
        write(child / "report.json", json.dumps(report))
        write(child / "report.md", f"# {child.name}\n")
        rows.append({"name": child.name, "grade": grade, "score": score, "target": {"type": "http", "url": "https://example.invalid"}})
    write(root / "index.json", json.dumps(rows))
elif args[:1] == ["site"]:
    source, out = Path(args[1]), Path(args[args.index("--out") + 1])
    rows = json.loads((source / "index.json").read_text(encoding="utf-8"))
    write(out / "index.html", "<html>" + "".join(f"<tr>{r['name']}</tr>" for r in rows) + "</html>")
    for row in rows:
        write(out / "servers" / f"{row['name']}.html", f"<html>{row['name']}</html>")
        (out / "og").mkdir(parents=True, exist_ok=True)
        (out / "og" / f"{row['name']}.png").write_bytes(b"\x89PNG")
    if os.environ.get("STUB_EXTRA_PAGE"):
        write(out / "servers" / f"{os.environ['STUB_EXTRA_PAGE']}.html", "<html></html>")
    write(out / "data" / "index.json", json.dumps(rows))
    notice = args[args.index("--notice") + 1] if "--notice" in args else None
    pages = [args[i + 1] for i, a in enumerate(args) if a == "--page"]
    write(out / "stub-args.json", json.dumps({"notice": notice, "pages": pages, "argv": args, "hide_distribution": "--hide-distribution" in args}))
else:
    sys.exit(1)
