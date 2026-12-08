"""Shared helpers for the leaderboard scripts. Python 3 standard library plus PyYAML."""

from __future__ import annotations

import re
from pathlib import Path

REPO_URL = "https://github.com/mcpgrader/leaderboard"
USER_AGENT = f"mcpgrader-leaderboard (+{REPO_URL})"
ANONYMOUS_PLACEHOLDER = "mcpgrader-no-credentials"

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NPM_RE = re.compile(r"^(@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*$")
PYPI_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
DOCKER_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*(:[A-Za-z0-9._-]+)?$")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+!_-]{0,63}$")
ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
BIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
# `env` in servers.yaml: fixed, non-secret settings for a graded stdio server. Short plain values only,
# and nothing that changes what code runs (PATH, loader, interpreter or Node options).
ENV_VALUE_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,64}$")
ENV_RESERVED_PREFIXES = ("LD_", "DYLD_", "NODE_", "PYTHON")
ENV_RESERVED = {"PATH", "HOME", "BASH_ENV", "ENV", "SHELL", "IFS", "TMPDIR"}


def env_name_problem(name: str) -> str | None:
    """Why `name` cannot be set through `env`, or None."""
    if not ENV_RE.match(name):
        return "names use A-Z, 0-9 and _"
    if name in ENV_RESERVED or name.startswith(ENV_RESERVED_PREFIXES):
        return "this variable changes how code is loaded or run"
    return None


def load_yaml(path: str | Path):
    """Parse a YAML file with PyYAML's safe loader, rejecting duplicate mapping keys.

    PyYAML is imported here so the grading jobs, which need only the standard library, can
    import this module.
    """
    import yaml

    class UniqueKeyLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            seen = set()
            for key_node, _ in node.value:
                key = self.construct_object(key_node, deep=deep)
                if key in seen:
                    raise yaml.constructor.ConstructorError(
                        None, None, f"duplicate key {key!r}", key_node.start_mark
                    )
                seen.add(key)
            return super().construct_mapping(node, deep=deep)

    with open(path, encoding="utf-8") as handle:
        return yaml.load(handle, Loader=UniqueKeyLoader)


def load_servers(path: str | Path) -> list[dict]:
    doc = load_yaml(path)
    if not isinstance(doc, dict) or not isinstance(doc.get("servers"), list):
        raise ValueError(f"{path}: expected a top-level `servers:` list")
    return doc["servers"]


def is_enabled(entry: dict) -> bool:
    return entry.get("enabled", True) is True and entry.get("opted_out", False) is not True


def launch_kind(entry: dict) -> str:
    """`npm`, `pypi`, `docker` or `url`: the one key of `launch`."""
    return next(iter(entry["launch"]))
