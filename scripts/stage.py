#!/usr/bin/env python3
"""Write the one-server batch TOML for a plan entry (an MCP server), or work out how a CLI is run.

    python3 scripts/stage.py --entry entry.json --pkg-dir DIR --out one.toml

A CLI (`subject: cli`) has no TOML: `cli_launch` gives the command, the PATH and the extra environment that
grade_one.py passes to `mcpgrader cli snapshot`.

A stdio server runs from the pre-installed package in --pkg-dir (see grade_one.py), not
through npx or uvx, so nothing is downloaded while it is graded. A remote gets an
identifying User-Agent, set with the batch entry's `user_agent` (mcpgrader 0.3.0 and later), which
is not treated as a credential.
"""

from __future__ import annotations

import argparse
import configparser
import json
import os
import re
import sys
from pathlib import Path

from common import (
    ANONYMOUS_PLACEHOLDER, BIN_RE, ENV_RE, ID_RE, NPM_RE, PYPI_RE, SHA256_RE, USER_AGENT, VERSION_RE,
    env_name_problem, env_value_problem, image_keys,
)

PROBE_TIMEOUT = 90
ENTRY_POINT_RE = re.compile(r"^([A-Za-z_][\w.]*):([A-Za-z_][\w.]*)\s*(\[.*\])?$")
PATH_PART_RE = re.compile(r"^[^\x00-\x1f]+$")
RELEASE_ARCHIVES = ("tar.gz", "tar.xz", "zip", "raw")
SYSTEM_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"


class StageError(Exception):
    """The package cannot be run. The message is safe to show."""


def safe_relative_path(value) -> bool:
    """A relative path with no empty part, `.`, `..`, backslash or control character."""
    if not (isinstance(value, str) and PATH_PART_RE.match(value)) or value.startswith("/") or "\\" in value:
        return False
    return all(part not in ("", ".", "..") for part in value.split("/"))


def check_entry(entry: dict) -> None:
    """Re-check a plan entry. The plan is trusted, but the shell commands built from it are not."""
    if not (isinstance(entry.get("id"), str) and ID_RE.match(entry["id"])):
        raise StageError("invalid id")
    subject = entry.get("subject", "mcp")
    if subject not in {"mcp", "cli"}:
        raise StageError("invalid subject")
    kinds = {"npm", "pypi", "remote"} if subject == "mcp" else {"npm", "pypi", "release", "image"}
    if entry.get("kind") not in kinds:
        raise StageError("invalid kind")
    if entry["kind"] == "remote":
        if not (isinstance(entry.get("url"), str) and entry["url"].startswith("https://")):
            raise StageError("invalid url")
        return
    if entry["kind"] in {"npm", "pypi"}:
        pattern = NPM_RE if entry["kind"] == "npm" else PYPI_RE
        if not (isinstance(entry.get("package"), str) and pattern.match(entry["package"])):
            raise StageError("invalid package name")
    if entry["kind"] != "image" and not (isinstance(entry.get("version"), str) and VERSION_RE.match(entry["version"])):
        raise StageError("invalid version")
    if entry["kind"] == "release":
        if not (isinstance(entry.get("url"), str) and entry["url"].startswith("https://")):
            raise StageError("invalid url")
        if not (isinstance(entry.get("sha256"), str) and SHA256_RE.match(entry["sha256"])):
            raise StageError("invalid sha256")
        if entry.get("archive") not in RELEASE_ARCHIVES:
            raise StageError("invalid archive")
        if not safe_relative_path(entry.get("bin_path")):
            raise StageError("invalid bin_path")
    if entry["kind"] == "image" and entry.get("image") not in image_keys():
        raise StageError("invalid image")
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
    return npm_bin(entry, host_pkg)[1]


def npm_bin(entry: dict, host_pkg: Path) -> tuple[str, str]:
    """(executable name, its path relative to the package directory) of an installed npm package."""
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
    return name, f"node_modules/{package}/{target.relative_to((root / package).resolve()).as_posix()}"


def py_dist_info(entry: dict, host_pkg: Path) -> Path:
    """The installed package's .dist-info directory, after checking it holds the pinned version."""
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
    return dist_infos[0]


def py_data_script(entry: dict, host_pkg: Path, name: str) -> bool:
    """Whether the pinned package itself installed `bin/<name>` as a wheel data script (uv and ruff ship their
    binary this way, with no console script). The file must be listed in the package's RECORD."""
    dist_info = py_dist_info(entry, host_pkg)
    try:
        record = (dist_info / "RECORD").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    listed = {line.split(",", 1)[0] for line in record.splitlines()}
    target = host_pkg / "bin" / name
    # RECORD paths are relative to site-packages, so a data script reads `../../bin/<name>`; `pip --target` puts it
    # in `<target>/bin/<name>`.
    recorded = f"bin/{name}" in listed or f"../../bin/{name}" in listed
    return recorded and target.is_file() and not target.is_symlink()


def py_entry_point(entry: dict, host_pkg: Path) -> tuple[str, str, str]:
    """(script name, module, attribute) of the package's console script."""
    dist_infos = [py_dist_info(entry, host_pkg)]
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


def cli_launch(entry: dict, host_pkg: Path, runtime_pkg: str) -> dict:
    """How a CLI is run: `command` (the executable name, then the fixed args, as pinned in the plan), `path` (PATH for
    the tool) and `env` (settings for the tool: the allowed `env` of the row, and PYTHONPATH for a PyPI package).
    `runtime_pkg` is where the package is when the tool runs."""
    check_entry(entry)
    command = entry.get("command")
    if entry.get("subject") != "cli":
        raise StageError("not a CLI entry")
    if not (isinstance(command, list) and command and all(isinstance(c, str) for c in command)):
        raise StageError("invalid command")
    name, kind = command[0], entry["kind"]
    env = dict(entry.get("env", {}))
    if kind != "image" and not BIN_RE.match(name):
        raise StageError("invalid command")
    if kind == "npm":
        npm_bin(dict(entry, bin=name), host_pkg)
        if not os.path.lexists(host_pkg / "node_modules" / ".bin" / name):
            raise StageError("the installed package has no executable in node_modules/.bin")
    elif kind == "pypi":
        # A console script, or a binary the wheel installs as a data script (uv, ruff).
        if not py_data_script(entry, host_pkg, name):
            py_entry_point(dict(entry, bin=name), host_pkg)
        if not (host_pkg / "bin" / name).is_file():
            raise StageError("the installed package has no executable in bin")
        env["PYTHONPATH"] = runtime_pkg
        env["PYTHONDONTWRITEBYTECODE"] = "1"
    elif kind == "release" and not (host_pkg / "bin" / name).is_file():
        raise StageError("the release has no executable at bin_path")
    path = ":".join([f"{runtime_pkg}/bin", f"{runtime_pkg}/node_modules/.bin", SYSTEM_PATH])
    return {"command": command, "path": path, "env": env}


def build_config(entry: dict, host_pkg: Path, runtime_pkg: str, python: str = "python3") -> str:
    """The batch TOML text. `runtime_pkg` is where the package is when the server runs."""
    check_entry(entry)
    if entry.get("subject", "mcp") != "mcp":
        raise StageError("a CLI has no batch config")
    lines = ["[[server]]", f"name = {toml_str(entry['id'])}"]
    if entry["kind"] == "remote":
        lines.append(f"url = {toml_str(entry['url'])}")
        lines.append(f"user_agent = {toml_str(USER_AGENT)}")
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
