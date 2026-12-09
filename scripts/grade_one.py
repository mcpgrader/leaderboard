#!/usr/bin/env python3
"""Install and grade one server from a plan entry. Used by daily.yml and ci.yml, and runnable locally.

    python3 scripts/grade_one.py --entry entry.json --out grade-out --mcpgrader /path/to/mcpgrader

--isolation docker (the default) follows docs/ops.md: the package is installed by npm or pip
in a container with the network on and install scripts and source builds off, then mcpgrader
grades it in a second container with no network (unless the entry sets `network`), a
read-only root, no capabilities and no Docker socket. --isolation none runs the same steps
on this machine, for local runs without Docker.

A CLI entry (`subject: cli`) is installed the same way for npm and PyPI. A `release` is downloaded here with urllib,
its sha256 is checked before anything is extracted, the archive is extracted safely and the one executable is copied
to <pkg>/bin; an `image` needs no install. It is then graded with `mcpgrader cli snapshot`, which writes only snapshot.json.

Writes snapshot.json and error.txt from what `mcpgrader batch` wrote, and an index.json that
holds only error kinds, into --out. Reports and grades are never copied: artifacts of a public
repository are downloadable, and aggregate regrades from the snapshot. A server that cannot
be installed or probed leaves an error.txt there. The exit code is 0 unless this script itself failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

import stage
from common import USER_AGENT

HERE = Path(__file__).resolve().parent
INSTALL_TIMEOUT = 300
GRADE_TIMEOUT = 300
ERROR_CHARS = 400
DOWNLOAD_TIMEOUT = 120
MAX_DOWNLOAD = 600 * 1024 * 1024
MAX_EXTRACTED = 2 * 1024 * 1024 * 1024
MAX_MEMBERS = 20000
CLI_IMAGES = {"npm": "node", "pypi": "python", "release": "debian"}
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


class InstallError(Exception):
    """A release cannot be installed. The message is safe to show."""


def download(url: str, target: Path, sha256: str) -> None:
    """Fetch `url` to `target` (https only, size capped) and require its sha256 to match. Nothing is extracted here."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    digest, size = hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(request, timeout=DOWNLOAD_TIMEOUT) as response, open(target, "wb") as handle:
            if not str(response.geturl()).startswith("https://"):
                raise InstallError("the download was redirected away from https")
            while chunk := response.read(1 << 20):
                size += len(chunk)
                if size > MAX_DOWNLOAD:
                    raise InstallError("the download is too large")
                digest.update(chunk)
                handle.write(chunk)
    except (urllib.error.URLError, OSError, ValueError) as error:
        raise InstallError(f"download failed: {type(error).__name__}")
    if digest.hexdigest() != sha256.lower():
        raise InstallError("sha256 mismatch: the download is not the pinned release")


def inside(root: Path, path: Path) -> bool:
    return Path(os.path.realpath(path)).is_relative_to(Path(os.path.realpath(root)))


def member_target(root: Path, name: str) -> Path | None:
    """Where an archive member goes, or None for the archive root itself (`.` or `./`). Rejects absolute names,
    `..`, backslashes and control characters."""
    name = name.rstrip("/")
    while name.startswith("./"):
        name = name[2:]
    if name in ("", "."):
        return None
    if not stage.safe_relative_path(name):
        raise InstallError("the archive has an unsafe path")
    return root / name


def check_link(root: Path, path: Path, link: str, relative_to_member: bool) -> Path:
    """The destination of a link member, which must stay inside `root`."""
    if link.startswith("/") or "\\" in link or "\x00" in link:
        raise InstallError("the archive has a link that points outside it")
    base = path.parent if relative_to_member else root
    destination = Path(os.path.normpath(base / link))
    if not destination.is_relative_to(root) or not inside(root, destination):
        raise InstallError("the archive has a link that points outside it")
    return destination


def write_member(root: Path, path: Path, source, executable: bool) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not inside(root, path.parent) or path.is_symlink():
        raise InstallError("the archive writes outside its folder")
    with open(path, "wb") as handle:
        shutil.copyfileobj(source, handle)
    path.chmod(0o755 if executable else 0o644)


def extract_tar(archive: Path, mode: str, root: Path) -> None:
    root = root.resolve()
    total = 0
    try:
        with tarfile.open(archive, mode) as tar:
            members = tar.getmembers()
            if len(members) > MAX_MEMBERS:
                raise InstallError("the archive has too many entries")
            for member in members:
                path = member_target(root, member.name)
                if path is None:
                    continue
                total += max(member.size, 0)
                if total > MAX_EXTRACTED:
                    raise InstallError("the archive is too large when extracted")
                if member.isdir():
                    path.mkdir(parents=True, exist_ok=True)
                elif member.isreg():
                    source = tar.extractfile(member)
                    if source is None:
                        raise InstallError("the archive has an unreadable file")
                    write_member(root, path, source, bool(member.mode & 0o111))
                elif member.issym():
                    destination = check_link(root, path, member.linkname, True)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    os.symlink(os.path.relpath(destination, path.parent), path)
                elif member.islnk():
                    source_path = check_link(root, path, member.linkname, False)
                    if not source_path.is_file():
                        raise InstallError("the archive has a hard link to something it does not hold")
                    with open(source_path, "rb") as source:
                        write_member(root, path, source, bool(member.mode & 0o111))
                else:
                    raise InstallError("the archive has an entry that is not a file, folder or link")
    except (tarfile.TarError, OSError, EOFError) as error:
        raise InstallError(f"cannot read the archive: {type(error).__name__}")


def extract_zip(archive: Path, root: Path) -> None:
    root = root.resolve()
    total = 0
    try:
        with zipfile.ZipFile(archive) as bundle:
            infos = bundle.infolist()
            if len(infos) > MAX_MEMBERS:
                raise InstallError("the archive has too many entries")
            for info in infos:
                path = member_target(root, info.filename)
                if path is None:
                    continue
                total += info.file_size
                if total > MAX_EXTRACTED:
                    raise InstallError("the archive is too large when extracted")
                mode = info.external_attr >> 16
                if info.is_dir():
                    path.mkdir(parents=True, exist_ok=True)
                elif stat.S_ISLNK(mode):
                    link = bundle.read(info).decode("utf-8", "replace")
                    destination = check_link(root, path, link, True)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    os.symlink(os.path.relpath(destination, path.parent), path)
                elif mode == 0 or stat.S_ISREG(mode):
                    with bundle.open(info) as source:
                        write_member(root, path, source, bool(mode & 0o111))
                else:
                    raise InstallError("the archive has an entry that is not a file, folder or link")
    except (zipfile.BadZipFile, OSError, EOFError) as error:
        raise InstallError(f"cannot read the archive: {type(error).__name__}")


def install_release(entry: dict, pkg: Path, work: Path) -> None:
    """Download the pinned release, check its sha256 first, extract it safely and put the executable at <pkg>/bin/<name>."""
    downloads, extracted = work / "download", work / "extracted"
    for directory in (downloads, extracted):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
    archive = downloads / "release"
    download(entry["url"], archive, entry["sha256"])
    kind = entry["archive"]
    if kind == "tar.gz":
        extract_tar(archive, "r:gz", extracted)
    elif kind == "tar.xz":
        extract_tar(archive, "r:xz", extracted)
    elif kind == "zip":
        extract_zip(archive, extracted)
    name = entry["bin_path"].rsplit("/", 1)[-1]
    source = archive if kind == "raw" else extracted / entry["bin_path"]
    if not stage.BIN_RE.match(name) or (kind != "raw" and not inside(extracted, source)) or not source.is_file():
        raise InstallError("the release has no executable at bin_path")
    (pkg / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, pkg / "bin" / name)
    (pkg / "bin" / name).chmod(0o755)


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

    def snapshot(self, entry: dict, pkg: Path | None, launch: dict, out: Path):
        """`mcpgrader cli snapshot` for a CLI. It writes <out>/<id>/snapshot.json and nothing else."""
        target = f"{out}/{entry['id']}/snapshot.json" if self.isolation == "none" else f"/out/{entry['id']}/snapshot.json"
        extra = [part for name, value in {"PATH": launch["path"], **launch["env"]}.items() for part in ("--env", f"{name}={value}")]
        snap = ["--no-interactive", "cli", "snapshot", *extra, "--out", target, "--", *launch["command"]]
        if self.isolation == "none":
            env = dict(os.environ, PATH=launch["path"] + ":" + os.environ.get("PATH", ""))
            return self.run([str(self.mcpgrader)] + snap, GRADE_TIMEOUT, env=env)
        name = f"lb-grade-{entry['id']}-{uuid.uuid4().hex[:8]}"
        image = self.images[entry["image"]] if entry["kind"] == "image" else self.images[CLI_IMAGES[entry["kind"]]]
        cmd = ["docker", "run", "--rm", "--name", name, "--network", "none", "--user", self.uid, "--read-only",
               "--tmpfs", "/tmp", *LIMITS, "-e", "HOME=/tmp", "-e", f"PATH={launch['path']}",
               "-v", f"{self.mcpgrader.parent}:/opt/mcpgrader:ro", "-v", f"{out}:/out"]
        if entry["kind"] != "image":
            cmd += ["-v", f"{pkg}:/pkg:ro"]
        cmd += [image, "/opt/mcpgrader/mcpgrader"] + snap
        return self.run(cmd, GRADE_TIMEOUT, name)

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


def write_error(out: Path, message: str, install_kind: bool = False) -> None:
    """error.txt, and with `install_kind` an index.json that gives the error kind `install` (a failed release install)."""
    out.mkdir(parents=True, exist_ok=True)
    (out / "error.txt").write_text(clean_text(message) + "\n", encoding="utf-8")
    if install_kind:
        (out / "index.json").write_text(json.dumps([{"errorKind": "install"}]) + "\n", encoding="utf-8")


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
    cli = entry.get("subject") == "cli"
    images = json.loads((HERE / "images.json").read_text(encoding="utf-8"))
    examples = Path(args.examples)
    if not cli:
        prepare_examples(examples)
    runner = Runner(args.isolation, images, Path(args.mcpgrader).resolve(), args.python, examples)

    work = Path(args.work or tempfile.mkdtemp(prefix=f"lb-{entry['id']}-"))
    pkg, cfg, produced = work / "pkg", work / "cfg", work / "out"
    for directory in (pkg, cfg, produced):
        shutil.rmtree(directory, ignore_errors=True)
        directory.mkdir(parents=True)
        directory.chmod(0o777)

    if entry["kind"] == "release":
        try:
            install_release(entry, pkg, work)
        except InstallError as error:
            write_error(out, f"install failed: {error}", install_kind=True)
            print(f"{entry['id']}: install failed")
            return 0
    elif entry["kind"] in ("npm", "pypi"):
        code, tail = runner.install(entry, pkg)
        if code != 0:
            write_error(out, f"install failed (exit {code}): {tail}")
            print(f"{entry['id']}: install failed")
            return 0
    runtime_pkg = str(pkg) if args.isolation == "none" else "/pkg"
    try:
        if cli:
            launch = stage.cli_launch(entry, pkg, runtime_pkg)
        else:
            python = runner.python if args.isolation == "none" else "python"
            text = stage.build_config(entry, pkg, runtime_pkg, python)
    except stage.StageError as error:
        write_error(out, f"cannot run the package: {error}")
        print(f"{entry['id']}: cannot run the package")
        return 0
    if cli:
        (produced / entry["id"]).mkdir()
        (produced / entry["id"]).chmod(0o777)
        code, tail = runner.snapshot(entry, pkg, launch, produced)
    else:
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
