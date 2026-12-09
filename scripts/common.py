"""Shared helpers for the leaderboard scripts. Python 3 standard library plus PyYAML."""

from __future__ import annotations

import json
import re
from pathlib import Path

REPO_URL = "https://github.com/mcpgrader/leaderboard"
USER_AGENT = f"mcpgrader-leaderboard (+{REPO_URL})"
ANONYMOUS_PLACEHOLDER = "mcpgrader-no-credentials"

GRADE_LETTERS = "ABCDF"
DEFAULT_MIN_PUBLIC_GRADE = "D"

ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NPM_RE = re.compile(r"^(@[a-z0-9][a-z0-9._~-]*/)?[a-z0-9][a-z0-9._~-]*$")
PYPI_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
DOCKER_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]*(:[A-Za-z0-9._-]+)?$")
VERSION_RE = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+!_-]{0,63}$")
ENV_RE = re.compile(r"^[A-Z][A-Z0-9_]*$")
BIN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SHA256_RE = re.compile(r"^[0-9A-Fa-f]{64}$")
IMAGES_FILE = Path(__file__).resolve().parent / "images.json"
# Hosts a CLI `release.url` may use besides github.com release downloads (github.com is checked by path
# in validate.py). Official vendor download hosts only; a new one is added by a reviewed pull request.
RELEASE_HOSTS = frozenset({"dl.k8s.io", "static.rust-lang.org", "download.docker.com", "get.helm.sh"})
# `env` in servers.yaml: fixed, non-secret settings for a graded stdio server or a CLI. Only the exact names and
# values below are allowed. A denylist cannot keep up with variables that change what code runs or where
# traffic goes (loaders, interpreters, git config, proxies, CA bundles, package indexes), so a new
# variable is added here by a reviewed pull request, with the reason in a comment.
ENV_ALLOWED: dict[str, frozenset[str]] = {
    # GitPython raises ImportError at import when no git executable exists; "quiet" only silences that.
    "GIT_PYTHON_REFRESH": frozenset({"quiet"}),
    # The GitHub CLI checks for a newer release on start, which is a network call and extra output.
    "GH_NO_UPDATE_NOTIFIER": frozenset({"1"}),
    # Many CLIs send usage telemetry unless this console-do-not-track convention is set.
    "DO_NOT_TRACK": frozenset({"1"}),
    # npm-based CLIs (update-notifier) print an update banner and check the registry unless it is set.
    "NO_UPDATE_NOTIFIER": frozenset({"1"}),
    # HashiCorp CLIs (Terraform and others) check for updates and announcements unless it is set.
    "CHECKPOINT_DISABLE": frozenset({"1"}),
    # The Docker CLI prints hint lines after commands, which would change the output being graded.
    "DOCKER_CLI_HINTS": frozenset({"false"}),
    # deno's startup update check.
    "DENO_NO_UPDATE_CHECK": frozenset({"1"}),
}


def env_name_problem(name: str) -> str | None:
    """Why `name` cannot be set through `env`, or None."""
    if name not in ENV_ALLOWED:
        return "not in ENV_ALLOWED in scripts/common.py (add it there by pull request, with a reason)"
    return None


def env_value_problem(name: str, value) -> str | None:
    """Why `value` cannot be given to `name` through `env`, or None. Call after env_name_problem."""
    allowed = ENV_ALLOWED.get(name, frozenset())
    if not isinstance(value, str) or value not in allowed:
        return f"allowed values: {', '.join(sorted(allowed)) or 'none'}"
    return None


def image_keys() -> frozenset[str]:
    """The keys of scripts/images.json: the digest-pinned images a CLI row may name in `image`."""
    with open(IMAGES_FILE, encoding="utf-8") as handle:
        return frozenset(json.load(handle))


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


def min_public_grade(path: str | Path) -> str:
    """`min_public_grade` from servers.yaml: the lowest grade letter that may be published (default D)."""
    doc = load_yaml(path)
    value = doc.get("min_public_grade", DEFAULT_MIN_PUBLIC_GRADE) if isinstance(doc, dict) else DEFAULT_MIN_PUBLIC_GRADE
    if not isinstance(value, str) or value not in tuple(GRADE_LETTERS):
        raise ValueError(f"{path}: min_public_grade must be one of {', '.join(GRADE_LETTERS)}")
    return value


def cli_public(path: str | Path) -> bool:
    """`cli_public` from servers.yaml: whether CLI rows may be published (default false)."""
    doc = load_yaml(path)
    value = doc.get("cli_public", False) if isinstance(doc, dict) else False
    if not isinstance(value, bool):
        raise ValueError(f"{path}: cli_public must be true or false")
    return value


def row_kind(entry: dict) -> str:
    """`mcp` or `cli`: what a servers.yaml row is (default `mcp`). Not the launch kind, see `launch_kind`."""
    return entry.get("kind", "mcp")


def cli_command(entry: dict) -> list[str]:
    """The command a CLI row is graded and reproduced with: the executable name, then the row's fixed `args`.

    The name is `bin`, else the package name (npm without its scope, PyPI) or the file name of a release's
    `bin_path`. An `image` row with no `bin` is named by `args` alone (for example `python3 -m pip`)."""
    kind = launch_kind(entry)
    value = entry["launch"][kind]
    if kind == "npm":
        name = entry.get("bin") or value.split("/")[-1]
    elif kind == "pypi":
        name = entry.get("bin") or value
    elif kind == "release":
        name = value["bin_path"].rsplit("/", 1)[-1]
    else:
        name = entry.get("bin") or ""
    return ([name] if name else []) + list(entry.get("args", []))


PUBLIC_SETS = ("demo", "full")
DEFAULT_DEMO_MAX = 10
DEFAULT_DEMO_MIN_GRADE = "A"
DEFAULT_GRACE_DAYS = 0
MAX_GRACE_DAYS = 14


def public_set_config(path: str | Path) -> dict:
    """The publishing mode from servers.yaml: `mode` (demo or full), `max`, `min_grade`, `grace_days` and `exclude` (id to reason).

    Raises ValueError with the path as a prefix when a value is invalid. Without `public_set` the mode is full.
    """
    doc = load_yaml(path)
    doc = doc if isinstance(doc, dict) else {}
    mode = doc.get("public_set", "full")
    if mode not in PUBLIC_SETS:
        raise ValueError(f"{path}: public_set must be one of {', '.join(PUBLIC_SETS)}")
    cap = doc.get("demo_max", DEFAULT_DEMO_MAX)
    if isinstance(cap, bool) or not isinstance(cap, int) or cap < 1:
        raise ValueError(f"{path}: demo_max must be a whole number of at least 1")
    grade = doc.get("demo_min_grade", DEFAULT_DEMO_MIN_GRADE)
    if not isinstance(grade, str) or grade not in tuple(GRADE_LETTERS):
        raise ValueError(f"{path}: demo_min_grade must be one of {', '.join(GRADE_LETTERS)}")
    grace = doc.get("grace_days", DEFAULT_GRACE_DAYS)
    if isinstance(grace, bool) or not isinstance(grace, int) or not 0 <= grace <= MAX_GRACE_DAYS:
        raise ValueError(f"{path}: grace_days must be a whole number from 0 to {MAX_GRACE_DAYS}")
    exclude = doc.get("demo_exclude") or {}
    if not isinstance(exclude, dict):
        raise ValueError(f"{path}: demo_exclude must be a mapping of id to reason")
    for ident, reason in exclude.items():
        if not isinstance(ident, str) or not ID_RE.match(ident):
            raise ValueError(f"{path}: demo_exclude has an invalid id {ident!r}")
        if not isinstance(reason, str) or not reason.strip():
            raise ValueError(f"{path}: demo_exclude.{ident} needs a reason")
    return {"mode": mode, "max": cap, "min_grade": grade, "grace_days": grace, "exclude": dict(exclude)}


def is_public_grade(grade, minimum: str) -> bool:
    """True when `grade` (a letter, optionally with a sign) is at or above `minimum`. Anything unreadable is not public."""
    letter = grade.strip()[:1].upper() if isinstance(grade, str) else ""
    return letter != "" and letter in GRADE_LETTERS and GRADE_LETTERS.index(letter) <= GRADE_LETTERS.index(minimum)


def is_enabled(entry: dict) -> bool:
    return entry.get("enabled", True) is True and entry.get("opted_out", False) is not True


def launch_kind(entry: dict) -> str:
    """`npm`, `pypi`, `docker` or `url`: the one key of `launch`."""
    return next(iter(entry["launch"]))
