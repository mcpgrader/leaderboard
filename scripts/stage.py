#!/usr/bin/env python3
"""Write the one-server batch TOML for a plan entry.

    python3 scripts/stage.py --entry entry.json --pkg-dir DIR --out one.toml

A stdio server runs from the pre-installed package in --pkg-dir (see grade_one.py), not
through npx or uvx, so nothing is downloaded while it is graded. A remote gets an
identifying User-Agent header.

TODO(mcpgrader): drop the User-Agent header once mcpgrader sends its own default
User-Agent and has a --user-agent flag. A header counts as a credential today, so a 401
reads "the server rejected the credentials that were sent".
"""

from __future__ import annotations

import argparse
import configparser
import json
import re
import sys
from pathlib import Path

from common import (
    ANONYMOUS_PLACEHOLDER, BIN_RE, ENV_RE, ID_RE, NPM_RE, PYPI_RE, USER_AGENT, VERSION_RE,
    env_name_problem, env_value_problem,
)

PROBE_TIMEOUT = 90
ENTRY_POINT_RE = re.compile(r"^([A-Za-z_][\w.]*):([A-Za-z_][\w.]*)\s*(\[.*\])?$")
PATH_PART_RE = re.compile(r"^[^\x00-\x1f]+$")


class StageError(Exception):
    """The package cannot be run. The message is safe to show."""


def check_entry(entry: dict) -> None:
    """Re-check a plan entry. The plan is trusted, but the shell commands built from it are not."""
    if not (isinstance(entry.get("id"), str) and ID_RE.match(entry["id"])):
        raise StageError("invalid id")
    if entry.get("kind") not in {"npm", "pypi", "remote"}:
        raise StageError("invalid kind")
    if entry["kind"] == "remote":
        if not (isinstance(entry.get("url"), str) and entry["url"].startswith("https://")):
            raise StageError("invalid url")
        return
    pattern = NPM_RE if entry["kind"] == "npm" else PYPI_RE
    if not (isinstance(entry.get("package"), str) and pattern.match(entry["package"])):
        raise StageError("invalid package name")
    if not (isinstance(entry.get("version"), str) and VERSION_RE.match(entry["version"])):
        raise StageError("invalid version")
    args = entry.get("args", [])
    if not (isinstance(args, list) and all(isinstance(a, str) for a in args)):
        raise StageError("invalid args")
    if entry.get("bin") and not BIN_RE.match(entry["bin"]):
        raise StageError("invalid bin")
    if not all(isinstance(n, str) and ENV_RE.match(n) for n in entry.get("anonymous_env", [])):
        raise StageError("invalid anonymous_env")
    fixed = entry.get("env", {})
    if not (
        isinstance(fixed, dict)
        and all(
            isinstance(k, str) and env_name_problem(k) is None and env_value_problem(k, v) is None
            for k, v in fixed.items()
        )
    ):
        raise StageError("invalid env")


def pick(names: list[str], wanted: str, fallback: str, what: str) -> str:
    if wanted:
        if wanted not in names:
            raise StageError(f"`bin: {wanted}` is not one of the {what}: {', '.join(sorted(names)) or 'none'}")
        return wanted
    if len(names) == 1:
        return names[0]
    if fallback in names:
        return fallback
    raise StageError(f"the package has {len(names)} {what}; set `bin` in servers.yaml")


def npm_script(entry: dict, host_pkg: Path) -> str:
    """Path of the package's executable, relative to the package directory."""
    package = entry["package"]
    root = host_pkg / "node_modules"
    info_path = root / package / "package.json"
    try:
        info = json.loads(info_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise StageError(f"cannot read the installed package.json: {type(error).__name__}")
    if info.get("version") != entry["version"]:
        raise StageError("the installed version is not the pinned version")
    lock = root / ".package-lock.json"
    if entry.get("integrity") and lock.is_file():
        try:
            packages = json.loads(lock.read_text(encoding="utf-8")).get("packages", {})
        except ValueError:
            packages = {}
        recorded = packages.get(f"node_modules/{package}", {}).get("integrity")
        if recorded and recorded != entry["integrity"]:
            raise StageError("the installed package does not match the pinned npm integrity")
    bins = info.get("bin")
    unscoped = package.split("/")[-1]
    if isinstance(bins, str):
        bins = {unscoped: bins}
    if not isinstance(bins, dict) or not bins:
        raise StageError("the package has no executable (`bin` in package.json)")
    name = pick(sorted(bins), entry.get("bin", ""), unscoped, "executables")
    relative = bins[name]
    if not isinstance(relative, str) or not PATH_PART_RE.match(relative):
        raise StageError("invalid executable path in package.json")
    target = (root / package / relative).resolve()
    if not target.is_relative_to((root / package).resolve()) or not target.is_file():
        raise StageError("the executable is outside the package or missing")
    return f"node_modules/{package}/{target.relative_to((root / package).resolve()).as_posix()}"


def py_entry_point(entry: dict, host_pkg: Path) -> tuple[str, str, str]:
    """(script name, module, attribute) of the package's console script."""
    wanted = re.sub(r"[-_.]+", "_", entry["package"]).lower()
    dist_infos = [
        d for d in host_pkg.glob("*.dist-info")
        if d.name[: -len(".dist-info")].split("-", 1)[0].replace("-", "_").lower() == wanted
    ]
    if len(dist_infos) != 1:
        raise StageError("cannot find the installed package metadata")
    metadata = (dist_infos[0] / "METADATA").read_text(encoding="utf-8", errors="replace")
    match = re.search(r"^Version:\s*(\S+)", metadata, re.M)
    if not match or match.group(1) != entry["version"]:
        raise StageError("the installed version is not the pinned version")
    parser = configparser.RawConfigParser(delimiters=("=",), strict=False)
    parser.optionxform = str
    try:
        parser.read_string((dist_infos[0] / "entry_points.txt").read_text(encoding="utf-8"))
    except (OSError, configparser.Error):
        raise StageError("the package has no console scripts")
    scripts = dict(parser.items("console_scripts")) if parser.has_section("console_scripts") else {}
    if not scripts:
        raise StageError("the package has no console scripts")
    name = pick(sorted(scripts), entry.get("bin", ""), entry["package"], "console scripts")
    found = ENTRY_POINT_RE.match(scripts[name].strip())
    if not found:
        raise StageError("unsupported console script entry point")
    return name, found.group(1), found.group(2)


def toml_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def toml_table(items: dict[str, str]) -> str:
    return "{ " + ", ".join(f"{toml_str(k)} = {toml_str(v)}" for k, v in items.items()) + " }"


def build_config(entry: dict, host_pkg: Path, runtime_pkg: str, python: str = "python3") -> str:
    """The batch TOML text. `runtime_pkg` is where the package is when the server runs."""
    check_entry(entry)
    lines = ["[[server]]", f"name = {toml_str(entry['id'])}"]
    if entry["kind"] == "remote":
        lines.append(f"url = {toml_str(entry['url'])}")
        lines.append(f"headers = {toml_table({'User-Agent': USER_AGENT})}")
    else:
        env = {name: ANONYMOUS_PLACEHOLDER for name in entry.get("anonymous_env", [])}
        env.update(entry.get("env", {}))
        if entry["kind"] == "npm":
            command = ["node", f"{runtime_pkg}/{npm_script(entry, host_pkg)}"]
        else:
            name, module, attr = py_entry_point(entry, host_pkg)
            code = (
                "import sys, importlib\n"
                f"obj = importlib.import_module({module!r})\n"
                f"for part in {attr!r}.split('.'):\n"
                "    obj = getattr(obj, part)\n"
                f"sys.argv[0] = {name!r}\n"
                "sys.exit(obj())\n"
            )
            command = [python, "-c", code]
            env["PYTHONPATH"] = runtime_pkg
            env["PYTHONDONTWRITEBYTECODE"] = "1"
        command += entry.get("args", [])
        lines.append("command = [" + ", ".join(toml_str(part) for part in command) + "]")
        if env:
            lines.append(f"env = {toml_table(env)}")
    lines.append(f"timeout = {PROBE_TIMEOUT}")
    lines.append("args = { no_warmup = true }")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entry", required=True, help="JSON file with one plan entry")
    parser.add_argument("--pkg-dir", required=True, help="where the package was installed, on this machine")
    parser.add_argument("--runtime-pkg-dir", help="where the package is when the server runs (default: --pkg-dir)")
    parser.add_argument("--python", default="python3")
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    entry = json.loads(Path(args.entry).read_text(encoding="utf-8"))
    try:
        text = build_config(entry, Path(args.pkg_dir), args.runtime_pkg_dir or args.pkg_dir, args.python)
    except StageError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    Path(args.out).write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
