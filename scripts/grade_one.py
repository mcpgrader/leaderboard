#!/usr/bin/env python3
"""Install and grade one server from a plan entry. Used by daily.yml and ci.yml, and runnable locally.

    python3 scripts/grade_one.py --entry entry.json --out grade-out --mcpgrader /path/to/mcpgrader

--isolation docker (the default) follows docs/ops.md: the package is installed by npm or pip
in a container with the network on and install scripts and source builds off, then mcpgrader
grades it in a second container with no network (unless the entry sets `network`), a
read-only root, no capabilities and no Docker socket. --isolation none runs the same steps
on this machine, for local runs without Docker.

Writes snapshot.json and error.txt from what `mcpgrader batch` wrote, and an index.json that
holds only error kinds, into --out. Reports and grades are never copied: artifacts of a public
repository are downloadable, and aggregate regrades from the snapshot. A server that cannot
be installed or probed leaves an error.txt there. The exit code is 0 unless this script itself failed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import stage

HERE = Path(__file__).resolve().parent
INSTALL_TIMEOUT = 300
GRADE_TIMEOUT = 300
ERROR_CHARS = 400
LIMITS = ["--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "512", "--memory", "2g", "--cpus", "2"]


def clean_text(text: str, limit: int = ERROR_CHARS) -> str:
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text).strip()
    return text[-limit:] if len(text) > limit else text


def prepare_examples(root: Path) -> None:
    """The files the reference filesystem and git servers, and the Kubernetes server, are pointed at."""
    (root / "fs").mkdir(parents=True, exist_ok=True)
    (root / "fs" / "hello.txt").write_text("hello\n", encoding="utf-8")
    # A dummy cluster and no credentials: enough for kubernetes-mcp-server to start and list its tools.
    (root / "kubeconfig").write_text(
        "apiVersion: v1\nkind: Config\n"
        "clusters:\n- name: example\n  cluster:\n    server: https://127.0.0.1:6443\n"
        "contexts:\n- name: example\n  context:\n    cluster: example\n    user: example\n"
        "current-context: example\n"
        "users:\n- name: example\n  user: {}\n",
        encoding="utf-8",
    )
    (root / "k8s.toml").write_text('kubeconfig = "/tmp/example/kubeconfig"\n', encoding="utf-8")
    repo = root / "repo"
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        (repo / "README.md").write_text("# example\n", encoding="utf-8")
        git = ["git", "-C", str(repo), "-c", "user.name=leaderboard", "-c", "user.email=leaderboard@example.invalid"]
        subprocess.run(git + ["init", "-q", "-b", "main"], check=True)
        subprocess.run(git + ["add", "."], check=True)
        subprocess.run(git + ["commit", "-q", "-m", "initial"], check=True)


class Runner:
    def __init__(self, isolation: str, images: dict, mcpgrader: Path, python: str, examples: Path) -> None:
        self.isolation = isolation
        self.images = images
        self.mcpgrader = mcpgrader
        self.python = python
        self.examples = examples
        self.uid = f"{os.getuid()}:{os.getgid()}"

    def run(self, cmd: list[str], timeout: int, name: str | None = None, env: dict | None = None):
        """Run a command. Returns (exit code, output tail); 124 on a timeout."""
        try:
            done = subprocess.run(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                timeout=timeout, env=env, check=False,
            )
            return done.returncode, clean_text(done.stdout.decode("utf-8", "replace"))
        except subprocess.TimeoutExpired:
            if name:
                subprocess.run(["docker", "rm", "-f", name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            return 124, f"timed out after {timeout} s"
        except OSError as error:
            return 127, f"cannot run {cmd[0]}: {error.strerror}"

    def install(self, entry: dict, pkg: Path):
        spec = f"{entry['package']}@{entry['version']}" if entry["kind"] == "npm" else f"{entry['package']}=={entry['version']}"
        scripts = entry["install_scripts"]
        if entry["kind"] == "npm":
            tool = ["npm", "install"] + ([] if scripts else ["--ignore-scripts"]) + ["--no-audit", "--no-fund", "--prefix"]
            tool_args = lambda target: tool + [target, spec]
            image = self.images["node"]
        else:
            tool = [self.python if self.isolation == "none" else "python", "-m", "pip", "install", "--no-input",
                    "--disable-pip-version-check", "--no-cache-dir"] + ([] if scripts else ["--only-binary=:all:"]) + ["--target"]
            tool_args = lambda target: tool + [target, spec]
            image = self.images["python"]
        if self.isolation == "none":
            return self.run(tool_args(str(pkg)), INSTALL_TIMEOUT)
        name = f"lb-install-{entry['id']}-{uuid.uuid4().hex[:8]}"
        cmd = ["docker", "run", "--rm", "--name", name, "--user", self.uid, "--tmpfs", "/tmp", "-e", "HOME=/tmp",
               *LIMITS, "-v", f"{pkg}:/pkg", image] + tool_args("/pkg")
        return self.run(cmd, INSTALL_TIMEOUT, name)

    def grade(self, entry: dict, pkg: Path | None, cfg: Path, out: Path):
        batch = ["--no-interactive", "batch"]
        if self.isolation == "none":
            return self.run([str(self.mcpgrader)] + batch + [str(cfg / "one.toml"), "--out", str(out)], GRADE_TIMEOUT)
        name = f"lb-grade-{entry['id']}-{uuid.uuid4().hex[:8]}"
        network = "bridge" if entry["kind"] == "remote" or entry["network"] else "none"
        image = self.images["node"] if entry["kind"] == "npm" else self.images["python"]
        cmd = ["docker", "run", "--rm", "--name", name, "--network", network, "--user", self.uid, "--read-only",
               "--tmpfs", "/tmp", *LIMITS, "-e", "HOME=/tmp",
               "-v", f"{self.mcpgrader.parent}:/opt/mcpgrader:ro", "-v", f"{cfg}:/cfg:ro", "-v", f"{out}:/out"]
        if pkg is not None:
            cmd += ["-v", f"{pkg}:/pkg:ro"]
        if self.examples.is_dir():
            cmd += ["-v", f"{self.examples}:/tmp/example:ro"]
        cmd += [image, "/opt/mcpgrader/mcpgrader"] + batch + ["/cfg/one.toml", "--out", "/out"]
        return self.run(cmd, GRADE_TIMEOUT, name)


def write_error(out: Path, message: str) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "error.txt").write_text(clean_text(message) + "\n", encoding="utf-8")


def copy_results(produced: Path, ident: str, out: Path) -> None:
    """Keep only what aggregate needs: the snapshot, error.txt and the error kinds. No report, no grade."""
    out.mkdir(parents=True, exist_ok=True)
    source = produced / ident
    for name in ("snapshot.json", "error.txt"):
        item = source / name
        if item.is_file() and not item.is_symlink():
            shutil.copyfile(item, out / name)
    index = produced / "index.json"
    if index.is_file() and not index.is_symlink():
        try:
            rows = json.loads(index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rows = []
        kinds = [
            {"errorKind": row["errorKind"]}
            for row in (rows if isinstance(rows, list) else [])
            if isinstance(row, dict) and isinstance(row.get("errorKind"), str)
        ]
        (out / "index.json").write_text(json.dumps(kinds) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--entry", required=True, help="JSON file with one plan entry")
    parser.add_argument("--out", required=True, help="directory for the result files")
    parser.add_argument("--mcpgrader", required=True, help="path of the mcpgrader binary")
    parser.add_argument("--isolation", choices=["docker", "none"], default="docker")
    parser.add_argument("--work", help="scratch directory (default: a new temporary one)")
    parser.add_argument("--examples", default="/tmp/example", help="fixture directory for the reference servers")
    parser.add_argument("--python", default=os.environ.get("PYTHON", "python3"), help="interpreter for PyPI servers with --isolation none")
    args = parser.parse_args()

    entry = json.loads(Path(args.entry).read_text(encoding="utf-8"))
    out = Path(args.out).resolve()
    shutil.rmtree(out, ignore_errors=True)
    try:
        stage.check_entry(entry)
    except stage.StageError as error:
        write_error(out, f"invalid plan entry: {error}")
        return 0
    entry.setdefault("network", False)
    entry.setdefault("install_scripts", False)
    images = json.loads((HERE / "images.json").read_text(encoding="utf-8"))
    examples = Path(args.examples)
    prepare_examples(examples)
    runner = Runner(args.isolation, images, Path(args.mcpgrader).resolve(), args.python, examples)

    work = Path(args.work or tempfile.mkdtemp(prefix=f"lb-{entry['id']}-"))
    pkg, cfg, produced = work / "pkg", work / "cfg", work / "out"
    for directory in (pkg, cfg, produced):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
        directory.chmod(0o777)

    if entry["kind"] != "remote":
        code, tail = runner.install(entry, pkg)
        if code != 0:
            write_error(out, f"install failed (exit {code}): {tail}")
            print(f"{entry['id']}: install failed")
            return 0
    try:
        runtime_pkg = str(pkg) if args.isolation == "none" else "/pkg"
        python = runner.python if args.isolation == "none" else "python"
        text = stage.build_config(entry, pkg, runtime_pkg, python)
    except stage.StageError as error:
        write_error(out, f"cannot run the package: {error}")
        print(f"{entry['id']}: cannot run the package")
        return 0
    (cfg / "one.toml").write_text(text, encoding="utf-8")

    code, tail = runner.grade(entry, pkg if entry["kind"] != "remote" else None, cfg, produced)
    if code not in (0, 2):
        write_error(out, f"grading failed (exit {code}): {tail}")
        print(f"{entry['id']}: grading failed (exit {code})")
        return 0
    copy_results(produced, entry["id"], out)
    print(f"{entry['id']}: probed (exit {code})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
