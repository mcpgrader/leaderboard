#!/usr/bin/env python3
"""Turn servers.yaml into the grading plan: one entry per server with a pinned version.

    python3 scripts/plan.py --out plan.json                       # every graded, enabled server
    python3 scripts/plan.py --ids ref-time,ref-memory --out plan.json
    python3 scripts/plan.py --ids ref-time --changed-from base.yaml --max-changed 5 --out plan.json

Only entries with `enabled: true`, `mode: graded` and an npm, PyPI, URL, release or image launch are
planned. npm and PyPI versions are resolved from the registries now, so every probe of
a run uses the same version. A CLI row (`kind: cli`) is planned like any other row, whether or not
`cli_public` is true: grading is private, and aggregate.py never publishes a CLI while `cli_public` is false.
Every entry has a `subject` (`mcp` or `cli`); `kind` stays the launch type. A `release` entry carries the
version, url, sha256, archive and bin_path pinned in servers.yaml (no lookup, never "latest"). An `image`
entry names a digest-pinned image of scripts/images.json and has no version: it is detected later. In `public_set: demo` mode the ids in `demo_exclude` are never planned,
so they are never probed. plan.json has `entries` (the matrix) and `unresolved`
(id and reason, for entries whose version could not be pinned).
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request

from common import (
    ID_RE,
    NPM_RE,
    PYPI_RE,
    USER_AGENT,
    VERSION_RE,
    cli_command,
    cli_public,
    is_enabled,
    launch_kind,
    load_servers,
    public_set_config,
    row_kind,
)

MAX_RESPONSE = 8 * 1024 * 1024


def fetch_json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read(MAX_RESPONSE + 1)
    if len(body) > MAX_RESPONSE:
        raise ValueError("registry response too large")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("registry response is not a JSON object")
    return data


def resolve_npm(package: str) -> dict:
    data = fetch_json("https://registry.npmjs.org/" + urllib.parse.quote(package, safe="@") + "/latest")
    if data.get("deprecated"):
        raise ValueError("the package is deprecated on npm")
    version = data.get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise ValueError("npm returned no usable version")
    integrity = (data.get("dist") or {}).get("integrity")
    return {"version": version, "integrity": integrity if isinstance(integrity, str) else ""}


def resolve_pypi(package: str) -> dict:
    data = fetch_json("https://pypi.org/pypi/" + urllib.parse.quote(package) + "/json")
    version = (data.get("info") or {}).get("version")
    if not isinstance(version, str) or not VERSION_RE.match(version):
        raise ValueError("PyPI returned no usable version")
    wheels = [
        f for f in data.get("urls", [])
        if f.get("packagetype") == "bdist_wheel" and not f.get("yanked")
    ]
    if not wheels:
        raise ValueError("the latest release has no wheel (source builds are off)")
    digest = (wheels[0].get("digests") or {}).get("sha256", "")
    return {"version": version, "integrity": f"sha256:{digest}" if digest else ""}


def plan_entry(entry: dict) -> dict:
    kind = launch_kind(entry)
    base = {
        "id": entry["id"],
        "subject": row_kind(entry),
        "kind": {"npm": "npm", "pypi": "pypi", "url": "remote", "release": "release", "image": "image"}[kind],
        "package": "",
        "version": "",
        "integrity": "",
        "url": "",
        "bin": entry.get("bin", ""),
        "args": list(entry.get("args", [])),
        "network": entry.get("network", False) is True,
        "install_scripts": entry.get("install_scripts", False) is True,
        "anonymous_env": list(entry.get("anonymous_env", [])),
        "env": dict(entry.get("env", {})),
    }
    if base["subject"] == "cli":
        base["command"] = cli_command(entry)
    if kind == "url":
        base["url"] = entry["launch"]["url"]
        return base
    if kind == "release":
        release = entry["launch"]["release"]
        base.update(
            version=release["version"], url=release["url"], integrity=f"sha256:{release['sha256'].lower()}",
            sha256=release["sha256"].lower(), archive=release["archive"], bin_path=release["bin_path"],
        )
        return base
    if kind == "image":
        base["image"] = entry["launch"]["image"]
        return base
    package = entry["launch"][kind]
    if kind == "npm":
        if not NPM_RE.match(package):
            raise ValueError("invalid npm package name")
        base.update(resolve_npm(package))
    else:
        if not PYPI_RE.match(package):
            raise ValueError("invalid PyPI project name")
        base.update(resolve_pypi(package))
    base["package"] = package
    return base


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--servers", default="servers.yaml")
    parser.add_argument("--out", required=True)
    parser.add_argument("--ids", default="", help="comma list of ids (default: every graded entry)")
    parser.add_argument("--changed-from", help="also plan entries that are new or different in --servers compared with this file")
    parser.add_argument("--max-changed", type=int, default=5, help="most changed entries to add")
    args = parser.parse_args()

    entries = load_servers(args.servers)
    by_id = {e["id"]: e for e in entries}
    wanted = [i for i in (part.strip() for part in args.ids.split(",")) if i]
    for ident in wanted:
        if not ID_RE.match(ident) or ident not in by_id:
            print(f"error: unknown id `{ident}`", file=sys.stderr)
            return 1
    if args.changed_from:
        base = {e["id"]: e for e in load_servers(args.changed_from)}
        changed = [e["id"] for e in entries if base.get(e["id"]) != e]
        wanted += [i for i in changed if i not in wanted][: args.max_changed]
    elif not wanted:
        wanted = [e["id"] for e in entries]

    config = public_set_config(args.servers)
    skipped = set(config["exclude"]) if config["mode"] == "demo" else set()
    plan_cli = cli_public(args.servers)
    plan = {"entries": [], "unresolved": []}
    seen = set()
    for ident in wanted:
        if ident in seen:
            continue
        seen.add(ident)
        entry = by_id[ident]
        if row_kind(entry) == "cli" and not plan_cli:
            continue
        if ident in skipped or not is_enabled(entry) or entry.get("mode") != "graded" or launch_kind(entry) == "docker":
            continue
        try:
            plan["entries"].append(plan_entry(entry))
        except (ValueError, TypeError, AttributeError, urllib.error.URLError, OSError) as error:
            reason = str(error).replace("\n", " ")[:200]
            plan["unresolved"].append({"id": ident, "reason": f"could not pin a version: {reason}"})

    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump(plan, handle, indent=1, sort_keys=True)
        handle.write("\n")
    print(f"planned {len(plan['entries'])} server(s), {len(plan['unresolved'])} unresolved")
    for item in plan["unresolved"]:
        print(f"  {item['id']}: {item['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
