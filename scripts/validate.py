#!/usr/bin/env python3
"""Validate servers.yaml against the schema in docs/schema.md.

    python3 scripts/validate.py [servers.yaml] [--base BASE_SERVERS_YAML]

With --base (the file on the pull request's base branch) it also checks that an
opted-out entry is not re-added and lists changes to `network` and `install_scripts`
in the job summary. Exits 1 and lists every problem when the file is invalid.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from urllib.parse import urlsplit

from common import (
    BIN_RE,
    DOCKER_RE,
    ENV_RE,
    env_value_problem,
    ID_RE,
    NPM_RE,
    PYPI_RE,
    RELEASE_HOSTS,
    SHA256_RE,
    VERSION_RE,
    cli_public,
    env_name_problem,
    image_keys,
    load_servers,
    min_public_grade,
    public_set_config,
    row_kind,
)

ENTRY_FIELDS = {
    "id", "name", "vendor", "maintainer", "official", "category", "homepage", "repo",
    "transport", "launch", "args", "auth", "auth_env", "mode", "enabled", "opted_out",
    "paused_reason", "bin", "network", "install_scripts", "anonymous_env", "env", "variants",
    "popularity", "kind",
}
REQUIRED = {
    "id", "name", "maintainer", "official", "category", "homepage", "transport",
    "launch", "args", "auth", "mode", "popularity",
}
VARIANT_FIELDS = {"id", "name", "transport", "launch", "args", "auth", "auth_env"}
VARIANT_REQUIRED = {"id", "transport", "launch", "args", "auth"}
POPULARITY_FIELDS = {
    "npm_weekly", "pypi_weekly", "github_stars", "score", "evidence", "registry",
}
TRANSPORTS = {"stdio", "remote"}
AUTHS = {"none", "api-key", "oauth"}
MODES = {"graded", "requires-login"}
LAUNCH_KEYS = {"npm", "pypi", "docker", "url"}
KINDS = ("mcp", "cli")
CLI_LAUNCH_KEYS = ("npm", "pypi", "release", "image")
RELEASE_FIELDS = {"version", "url", "sha256", "archive", "bin_path"}
RELEASE_ARCHIVES = ("tar.gz", "tar.xz", "zip", "raw")

SECRET_PATTERNS = [
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\."),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"://[^/\s@]*:[^/\s@]*@"),
]
TOKENISH = re.compile(r"^[A-Za-z0-9+/_=-]{32,}$")


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def add(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")


def is_str(value, limit: int = 500) -> bool:
    return isinstance(value, str) and 0 < len(value) <= limit and value == value.strip()


def walk_strings(value, path: str):
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from walk_strings(item, f"{path}[{index}]")
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from walk_strings(item, f"{path}.{key}")


def https_url(value, allow_query: bool = False) -> str | None:
    """None when `value` is an acceptable https URL, else the reason."""
    if not isinstance(value, str):
        return "must be a string"
    try:
        parts = urlsplit(value)
    except ValueError:
        return "is not a URL"
    if parts.scheme != "https" or not parts.hostname:
        return "must be an https URL"
    if parts.username is not None or parts.password is not None:
        return "must not contain userinfo"
    if not allow_query and (parts.query or parts.fragment):
        return "must not contain a query string or fragment"
    return None


def check_launch(where: str, transport, launch, report: Report) -> str | None:
    """Check `launch` and its match with `transport`. Returns the launch kind."""
    if not isinstance(launch, dict) or len(launch) != 1:
        report.add(where, "launch must have exactly one key (npm, pypi, docker or url)")
        return None
    kind, value = next(iter(launch.items()))
    if kind not in LAUNCH_KEYS:
        report.add(where, f"launch key `{kind}` is not one of npm, pypi, docker, url")
        return None
    if not is_str(value, 300):
        report.add(where, f"launch.{kind} must be a non-empty string")
        return kind
    if kind == "npm" and not NPM_RE.match(value):
        report.add(where, f"launch.npm `{value}` is not a valid npm package name")
    elif kind == "pypi" and not PYPI_RE.match(value):
        report.add(where, f"launch.pypi `{value}` is not a valid PyPI project name")
    elif kind == "docker" and not DOCKER_RE.match(value):
        report.add(where, f"launch.docker `{value}` is not a valid image name")
    elif kind == "url":
        problem = https_url(value)
        if problem:
            report.add(where, f"launch.url {problem}")
    if transport == "remote" and kind != "url":
        report.add(where, "a remote server must launch with `url`")
    if transport == "stdio" and kind == "url":
        report.add(where, "a stdio server must launch with npm, pypi or docker")
    return kind


def release_url_problem(value) -> str | None:
    """None when `value` is an https GitHub release download or an allowlisted official host, else the reason."""
    problem = https_url(value)
    if problem:
        return problem
    parts = urlsplit(value)
    try:
        port = parts.port
    except ValueError:
        port = -1
    if port is not None:
        return "must not name a port"
    segments = parts.path.split("/")[1:]
    if any(part in ("", ".", "..") for part in segments):
        return "must not have empty or dot path segments"
    if parts.hostname == "github.com":
        if len(segments) < 6 or segments[2:4] != ["releases", "download"]:
            return "on github.com must be /<owner>/<repo>/releases/download/<tag>/<file>"
    elif parts.hostname not in RELEASE_HOSTS:
        return f"host must be github.com or one of {', '.join(sorted(RELEASE_HOSTS))}"
    return None


def check_release(where: str, release, report: Report) -> None:
    if not isinstance(release, dict):
        report.add(where, "launch.release must be a mapping")
        return
    for key in sorted(set(release) - RELEASE_FIELDS):
        report.add(where, f"unknown launch.release field `{key}`")
    for key in sorted(RELEASE_FIELDS - set(release)):
        report.add(where, f"launch.release is missing `{key}`")
    if "version" in release and not (isinstance(release["version"], str) and VERSION_RE.match(release["version"])):
        report.add(where, "launch.release.version is not a valid version")
    if "url" in release:
        problem = release_url_problem(release["url"])
        if problem:
            report.add(where, f"launch.release.url {problem}")
    if "sha256" in release and not (isinstance(release["sha256"], str) and SHA256_RE.match(release["sha256"])):
        report.add(where, "launch.release.sha256 must be 64 hex characters")
    if "archive" in release and release["archive"] not in RELEASE_ARCHIVES:
        report.add(where, f"launch.release.archive must be one of {', '.join(RELEASE_ARCHIVES)}")
    if "bin_path" in release:
        path = release["bin_path"]
        if not (is_str(path, 200) and not any(ord(c) < 32 or c == "\\" for c in path)
                and not path.startswith("/") and all(part not in ("", ".", "..") for part in path.split("/"))):
            report.add(where, "launch.release.bin_path must be a relative path with no `..`, no leading `/` and no empty parts")


def check_cli_launch(where: str, launch, report: Report) -> str | None:
    """Check the `launch` of a CLI row. Returns the launch kind."""
    if not isinstance(launch, dict) or len(launch) != 1:
        report.add(where, "launch must have exactly one key (npm, pypi, release or image)")
        return None
    kind, value = next(iter(launch.items()))
    if kind not in CLI_LAUNCH_KEYS:
        report.add(where, f"launch key `{kind}` is not one of npm, pypi, release, image for a CLI")
    elif kind == "release":
        check_release(where, value, report)
    elif not is_str(value, 300):
        report.add(where, f"launch.{kind} must be a non-empty string")
    elif kind == "npm" and not NPM_RE.match(value):
        report.add(where, f"launch.npm `{value}` is not a valid npm package name")
    elif kind == "pypi" and not PYPI_RE.match(value):
        report.add(where, f"launch.pypi `{value}` is not a valid PyPI project name")
    elif kind == "image" and value not in image_keys():
        report.add(where, f"launch.image `{value}` is not a key in scripts/images.json")
    return kind


def check_args(where: str, args, transport, report: Report) -> None:
    if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
        report.add(where, "args must be a list of strings")
        return
    if transport == "remote" and args:
        report.add(where, "a remote server takes no args")
    for index, arg in enumerate(args):
        if any(ord(c) < 32 for c in arg) or len(arg) > 300:
            report.add(where, f"args[{index}] has control characters or is too long")


def check_auth_env(where: str, auth_env, auth, report: Report) -> None:
    if auth_env is None:
        return
    if not isinstance(auth_env, list) or not all(isinstance(n, str) and ENV_RE.match(n) for n in auth_env):
        report.add(where, "auth_env must be a list of environment variable names (A-Z, 0-9, _)")
    elif auth == "none" and auth_env:
        report.add(where, "auth_env must be empty when auth is none")


def check_variant(where: str, variant, report: Report) -> None:
    if not isinstance(variant, dict):
        report.add(where, "must be a mapping")
        return
    for key in sorted(set(variant) - VARIANT_FIELDS):
        report.add(where, f"unknown variant field `{key}`")
    for key in sorted(VARIANT_REQUIRED - set(variant)):
        report.add(where, f"missing required field `{key}`")
    if "id" in variant and not (isinstance(variant["id"], str) and ID_RE.match(variant["id"])):
        report.add(where, "id must match a-z0-9 with single dashes")
    if "name" in variant and not is_str(variant["name"], 120):
        report.add(where, "name must be a non-empty string")
    transport = variant.get("transport")
    if transport not in TRANSPORTS:
        report.add(where, "transport must be stdio or remote")
    if variant.get("auth") not in AUTHS:
        report.add(where, "auth must be none, api-key or oauth")
    if "launch" in variant:
        check_launch(where, transport, variant["launch"], report)
    if "args" in variant:
        check_args(where, variant["args"], transport, report)
    check_auth_env(where, variant.get("auth_env"), variant.get("auth"), report)


def check_entry(index: int, entry, report: Report) -> None:
    if not isinstance(entry, dict):
        report.add(f"servers[{index}]", "must be a mapping")
        return
    ident = entry.get("id") if isinstance(entry.get("id"), str) else None
    where = ident or f"servers[{index}]"
    for key in sorted(set(entry) - ENTRY_FIELDS):
        hint = " (state lives on the data branch)" if key in {
            "last_checked", "last_changed", "detected_version"
        } else ""
        report.add(where, f"unknown field `{key}`{hint}")
    row = row_kind(entry)
    if "kind" in entry and row not in KINDS:
        report.add(where, "kind must be mcp or cli")
    cli = row == "cli"
    for key in sorted((REQUIRED - {"transport"} if cli else REQUIRED) - set(entry)):
        report.add(where, f"missing required field `{key}`")

    if "id" in entry and not (ident and ID_RE.match(ident) and len(ident) <= 60):
        report.add(where, "id must match a-z0-9 with single dashes, at most 60 characters")
    for key in ("name", "maintainer", "category"):
        if key in entry and not is_str(entry[key], 120):
            report.add(where, f"{key} must be a non-empty string")
    if isinstance(entry.get("category"), str) and not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", entry["category"]):
        report.add(where, "category must be a lowercase slug")
    if "official" in entry and not isinstance(entry["official"], bool):
        report.add(where, "official must be true or false")
    if "homepage" in entry:
        problem = https_url(entry["homepage"], allow_query=True)
        if problem:
            report.add(where, f"homepage {problem}")
    if entry.get("repo") is not None:
        problem = https_url(entry["repo"])
        if problem:
            report.add(where, f"repo {problem}")
    if "vendor" in entry and not (isinstance(entry["vendor"], str) and ID_RE.match(entry["vendor"])):
        report.add(where, "vendor must be a lowercase slug")

    transport = entry.get("transport")
    if cli:
        if "transport" in entry:
            report.add(where, "a CLI has no transport")
    elif "transport" in entry and transport not in TRANSPORTS:
        report.add(where, "transport must be stdio or remote")
    auth = entry.get("auth")
    if "auth" in entry and auth not in AUTHS:
        report.add(where, "auth must be none, api-key or oauth")
    if cli and "auth" in entry and auth != "none":
        report.add(where, "a CLI has auth none")
    if cli:
        kind = check_cli_launch(where, entry["launch"], report) if "launch" in entry else None
    else:
        kind = check_launch(where, transport, entry["launch"], report) if "launch" in entry else None
    if "args" in entry:
        check_args(where, entry["args"], transport, report)
    check_auth_env(where, entry.get("auth_env"), auth, report)

    mode = entry.get("mode")
    if "mode" in entry and mode not in MODES:
        report.add(where, "mode must be graded or requires-login")
    if auth == "oauth" and mode == "graded":
        report.add(where, "an oauth server cannot be graded: use mode requires-login")
    if auth == "none" and mode == "requires-login":
        report.add(where, "a server with auth none is graded: use mode graded")
    if cli and "mode" in entry and mode != "graded":
        report.add(where, "a CLI is graded: use mode graded")
    if kind == "docker" and mode == "graded":
        report.add(where, "a docker server is listed, not run: use mode requires-login")

    for key in ("enabled", "opted_out", "network", "install_scripts"):
        if key in entry and not isinstance(entry[key], bool):
            report.add(where, f"{key} must be true or false")
    enabled = entry.get("enabled", True)
    if entry.get("opted_out") is True and enabled is not False:
        report.add(where, "opted_out requires enabled: false")
    if "paused_reason" in entry:
        if not is_str(entry["paused_reason"], 200):
            report.add(where, "paused_reason must be a short non-empty string")
        elif enabled is not False:
            report.add(where, "paused_reason requires enabled: false")
    elif enabled is False and entry.get("opted_out") is not True:
        report.add(where, "enabled: false needs a paused_reason")
    if "bin" in entry:
        if not (isinstance(entry["bin"], str) and BIN_RE.match(entry["bin"])):
            report.add(where, "bin must be an executable name")
        if kind not in {"npm", "pypi"}:
            report.add(where, "bin only applies to npm and pypi servers")
    for key in ("network", "install_scripts"):
        if cli:
            continue
        if entry.get(key) is True and transport != "stdio":
            report.add(where, f"{key} only applies to stdio servers")
    if cli:
        if entry.get("network") is True:
            report.add(where, "a CLI is graded offline: network cannot be true")
        for key in ("install_scripts", "anonymous_env", "variants"):
            if key in entry:
                report.add(where, f"a CLI has no `{key}`")
    elif "anonymous_env" in entry:
        names = entry["anonymous_env"]
        if not (isinstance(names, list) and all(isinstance(n, str) and ENV_RE.match(n) for n in names)):
            report.add(where, "anonymous_env must be a list of environment variable names")
        if mode != "graded" or auth == "none":
            report.add(where, "anonymous_env only applies to graded servers that need credentials (auth api-key)")

    if "env" in entry:
        fixed = entry["env"]
        if not isinstance(fixed, dict) or not fixed:
            report.add(where, "env must be a non-empty mapping of allowed variable names to allowed values")
        else:
            for name, value in fixed.items():
                problem = env_name_problem(name) if isinstance(name, str) else "names are strings"
                if problem:
                    report.add(where, f"env name `{name}`: {problem}")
                elif problem := env_value_problem(name, value):
                    report.add(where, f"env `{name}`: {problem}")
        if (not cli and transport != "stdio") or mode != "graded":
            report.add(where, "env only applies to graded stdio servers and CLIs")

    popularity = entry.get("popularity")
    if "popularity" in entry:
        if not isinstance(popularity, dict):
            report.add(where, "popularity must be a mapping")
        else:
            for key in sorted(set(popularity) - POPULARITY_FIELDS):
                report.add(where, f"unknown popularity field `{key}`")
            score = popularity.get("score")
            if isinstance(score, bool) or not isinstance(score, (int, float)):
                report.add(where, "popularity.score must be a number")
            if not is_str(popularity.get("evidence"), 2000):
                report.add(where, "popularity.evidence must be a non-empty string")

    variants = entry.get("variants")
    if variants is not None and not cli:
        if not isinstance(variants, list) or not variants:
            report.add(where, "variants must be a non-empty list")
        else:
            seen = set()
            for position, variant in enumerate(variants):
                label = f"{where} variants[{position}]"
                check_variant(label, variant, report)
                vid = variant.get("id") if isinstance(variant, dict) else None
                if vid in seen:
                    report.add(label, f"duplicate variant id `{vid}`")
                seen.add(vid)

    for path, text in walk_strings(entry, where):
        for pattern in SECRET_PATTERNS:
            if pattern.search(text):
                report.add(path, "looks like a secret or credential, remove it")
                break
        else:
            in_launch = ".launch" in path or ".args" in path
            if in_launch and TOKENISH.match(text) and not NPM_RE.match(text):
                report.add(path, "looks like a secret or credential, remove it")


def targets(entry: dict):
    """Every launch target of a row: the row itself and its variants. Malformed ones are left to check_entry to report."""
    variants = entry.get("variants")
    for item in [entry, *(variants if isinstance(variants, list) else [])]:
        if isinstance(item, dict) and isinstance(item.get("launch"), dict):
            yield item["launch"]


def target_key(launch: dict) -> tuple:
    """A hashable form of a launch mapping (release values are mappings themselves)."""
    return tuple((key, json.dumps(value, sort_keys=True)) for key, value in launch.items())


def check_unique(entries: list, report: Report) -> None:
    ids: dict[str, int] = {}
    launches: dict[tuple, str] = {}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            continue
        if entry["id"] in ids:
            report.add(entry["id"], f"duplicate id (also servers[{ids[entry['id']]}])")
        ids[entry["id"]] = index
        if not isinstance(entry.get("launch"), dict):
            continue
        for launch in targets(entry):
            if not isinstance(launch, dict) or len(launch) != 1:
                continue
            key = next(iter(launch.items()))
            if not isinstance(key[1], str) or key[0] == "image":
                continue
            key = (key[0], key[1].lower().rstrip("/"))
            if key in launches and launches[key] != entry["id"]:
                report.add(entry["id"], f"launch {key[0]} `{key[1]}` is already used by `{launches[key]}`")
            elif key in launches:
                report.add(entry["id"], f"launch {key[0]} `{key[1]}` is listed twice")
            launches[key] = entry["id"]


def check_against_base(entries: list, base: list, report: Report, summary: list[str]) -> None:
    head_by_id = {e["id"]: e for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)}
    base_by_id = {e["id"]: e for e in base if isinstance(e, dict) and isinstance(e.get("id"), str)}

    for ident, old in base_by_id.items():
        if old.get("opted_out") is not True:
            continue
        new = head_by_id.get(ident)
        if new is None or new.get("opted_out") is not True or new.get("enabled", True) is not False:
            report.add(ident, "this entry opted out and must stay as enabled: false, opted_out: true")
        old_targets = {target_key(t) for t in targets(old)}
        for other_id, other in head_by_id.items():
            if other_id == ident or other.get("opted_out") is True:
                continue
            if old_targets & {target_key(t) for t in targets(other)}:
                report.add(other_id, f"re-adds the package or URL of opted-out entry `{ident}`")
    for ident, new in head_by_id.items():
        old = base_by_id.get(ident, {})
        for key in ("network", "install_scripts"):
            if bool(new.get(key, False)) != bool(old.get(key, False)):
                summary.append(f"- `{ident}`: `{key}` changed to `{str(bool(new.get(key, False))).lower()}`. Review before merging.")
        if new.get("env", {}) != old.get("env", {}):
            summary.append(f"- `{ident}`: `env` changed to `{new.get('env', {})}`. Review before merging.")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", nargs="?", default="servers.yaml")
    parser.add_argument("--base", help="servers.yaml from the pull request's base branch")
    args = parser.parse_args()

    report = Report()
    try:
        entries = load_servers(args.file)
    except Exception as error:  # a YAML or structure error: report it once
        print(f"error: {error}", file=sys.stderr)
        return 1
    try:
        min_public_grade(args.file)
    except ValueError as error:
        report.add("min_public_grade", str(error).split(": ", 1)[-1])
    try:
        cli_public(args.file)
    except ValueError as error:
        report.add("cli_public", str(error).split(": ", 1)[-1])
    try:
        public_set = public_set_config(args.file)
        known = {e.get("id") for e in entries if isinstance(e, dict)}
        for ident in public_set["exclude"]:
            if ident not in known:
                report.add("demo_exclude", f"{ident} is not an id in servers")
    except ValueError as error:
        report.add("public_set", str(error).split(": ", 1)[-1])
    for index, entry in enumerate(entries):
        check_entry(index, entry, report)
    check_unique(entries, report)

    summary: list[str] = []
    if args.base:
        try:
            base = load_servers(args.base)
        except Exception as error:
            print(f"error: cannot read base file: {error}", file=sys.stderr)
            return 1
        check_against_base(entries, base, report, summary)

    if summary:
        text = "### Changes that need a careful review\n\n" + "\n".join(summary) + "\n"
        print(text)
        path = os.environ.get("GITHUB_STEP_SUMMARY")
        if path:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(text)

    if report.errors:
        for line in report.errors:
            print(f"error: {line}", file=sys.stderr)
        print(f"{len(report.errors)} problem(s) in {args.file}", file=sys.stderr)
        return 1
    rows = len(entries)
    variants = sum(len(e.get("variants", [])) for e in entries)
    graded = sum(1 for e in entries if e["mode"] == "graded")
    print(f"ok: {rows} rows, {variants} variants, {graded} graded, {rows - graded} requires-login")
    return 0


if __name__ == "__main__":
    sys.exit(main())
