"""scripts/push_data.sh against a temporary bare remote: the data branch is always one parentless commit of data/."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

import support

SCRIPT = support.SCRIPTS / "push_data.sh"
SECRET = "tok-SECRET-VALUE"


class PushDataTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.remote = self.root / "remote.git"
        self.git(["init", "--bare", "--quiet", "-b", "main", str(self.remote)])
        # The script uses `base64 -w0` (GNU). A shim keeps the test runnable where base64 is the BSD one.
        shim = self.root / "shim"
        shim.mkdir()
        (shim / "base64").write_text("#!/bin/sh\nexec /usr/bin/base64 | tr -d '\\n'\n", encoding="utf-8")
        (shim / "base64").chmod(0o755)
        self.env = dict(
            os.environ, PATH=f"{shim}{os.pathsep}{os.environ['PATH']}", GITHUB_TOKEN=SECRET,
            GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0",
        )

    def git(self, args, cwd=None, check=True):
        done = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=getattr(self, "env", None) or os.environ, check=False)
        if check and done.returncode:
            self.fail(f"git {' '.join(args)} failed: {done.stderr}")
        return done.stdout.strip()

    def fresh_checkout(self, name="checkout") -> Path:
        """What the workflow has before the script runs: a checkout of `data` or, with no such branch, an empty repo."""
        path = self.root / name
        shutil.rmtree(path, ignore_errors=True)
        if self.git(["ls-remote", "--heads", str(self.remote), "data"]):
            self.git(["clone", "--quiet", "-b", "data", str(self.remote), str(path)])
        else:
            self.git(["init", "--quiet", "-b", "data", str(path)])
            self.git(["remote", "add", "origin", str(self.remote)], cwd=path)
        return path

    def write_data(self, checkout: Path, files: dict[str, str]) -> None:
        shutil.rmtree(checkout / "data", ignore_errors=True)
        for name, text in files.items():
            path = checkout / "data" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def push(self, checkout: Path, env=None):
        done = subprocess.run(["sh", str(SCRIPT), str(checkout)], capture_output=True, text=True, env=env or self.env, check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    # facts about the remote
    def commits(self) -> list[str]:
        return self.git(["rev-list", "data"], cwd=self.remote).split()

    def tree_paths(self, ref="data") -> list[str]:
        return self.git(["ls-tree", "-r", "--name-only", ref], cwd=self.remote).splitlines()

    def test_first_push_with_no_data_branch(self):
        self.assertEqual(self.git(["ls-remote", "--heads", str(self.remote)]), "")
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n", "servers/a/state.json": "{}\n"})
        self.push(checkout)
        self.assertEqual(len(self.commits()), 1)
        self.assertEqual(self.git(["rev-list", "--parents", "-n1", "data"], cwd=self.remote).split(), self.commits(), "no parent")
        self.assertEqual(self.tree_paths(), ["data/meta.json", "data/servers/a/state.json"])
        self.assertRegex(self.git(["log", "-1", "--format=%s", "data"], cwd=self.remote), r"^data: \d{4}-\d{2}-\d{2}$")
        self.assertEqual(self.git(["log", "-1", "--format=%an <%ae>", "data"], cwd=self.remote),
                         "github-actions[bot] <41898282+github-actions[bot]@users.noreply.github.com>")

    def test_after_two_pushes_the_branch_is_still_one_commit_with_no_parent(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": '{"run": 1}\n'})
        self.push(checkout)
        first = self.commits()

        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": '{"run": 2}\n', "servers/b/state.json": "{}\n"})
        self.push(checkout)
        second = self.commits()

        self.assertEqual(len(second), 1, "history of the data branch must be discarded")
        self.assertNotEqual(first, second)
        self.assertEqual(self.git(["rev-list", "--parents", "-n1", "data"], cwd=self.remote).split(), second)
        self.assertEqual(self.tree_paths(), ["data/meta.json", "data/servers/b/state.json"], "the old tree is replaced, not merged")
        self.assertEqual(self.git(["show", "data:data/meta.json"], cwd=self.remote), '{"run": 2}')

    def test_only_data_is_committed(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n"})
        for stray in ("README.md", "notes/todo.txt", ".github/workflows/evil.yml", "datafile.json"):
            (checkout / stray).parent.mkdir(parents=True, exist_ok=True)
            (checkout / stray).write_text("x", encoding="utf-8")
        self.push(checkout)
        self.assertEqual(self.tree_paths(), ["data/meta.json"])

    def test_stray_files_from_an_earlier_commit_are_dropped(self):
        old = self.fresh_checkout("old")
        self.write_data(old, {"meta.json": "{}\n"})
        (old / "stray.txt").write_text("x", encoding="utf-8")
        self.git(["add", "-A"], cwd=old)
        self.git(["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "old layout"], cwd=old)
        self.git(["push", "-q", "origin", "data"], cwd=old)
        self.assertEqual(self.tree_paths(), ["data/meta.json", "stray.txt"])
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": '{"new": true}\n'})
        self.push(checkout)
        self.assertEqual(self.tree_paths(), ["data/meta.json"])
        self.assertEqual(len(self.commits()), 1)

    def test_unchanged_tree_skips_the_push(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n", "servers/a/state.json": "{}\n"})
        self.push(checkout)
        before = self.commits()

        checkout = self.fresh_checkout()   # the same data again
        self.write_data(checkout, {"meta.json": "{}\n", "servers/a/state.json": "{}\n"})
        done = self.push(checkout)
        self.assertIn("No changes to commit.", done.stdout)
        self.assertEqual(self.commits(), before, "the remote branch must not move when nothing changed")

    def test_unchanged_data_with_a_stray_root_file_still_skips(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n"})
        self.push(checkout)
        before = self.commits()
        checkout = self.fresh_checkout()
        (checkout / "stray.txt").write_text("x", encoding="utf-8")
        done = self.push(checkout)
        self.assertIn("No changes to commit.", done.stdout)
        self.assertEqual(self.commits(), before)

    def test_a_changed_file_is_pushed(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n"})
        self.push(checkout)
        before = self.commits()
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": '{"changed": 1}\n'})
        done = self.push(checkout)
        self.assertNotIn("No changes", done.stdout)
        self.assertNotEqual(self.commits(), before)

    def test_removing_a_server_directory_is_pushed(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"servers/a/state.json": "{}\n", "servers/b/state.json": "{}\n"})
        self.push(checkout)
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"servers/a/state.json": "{}\n"})
        self.push(checkout)
        self.assertEqual(self.tree_paths(), ["data/servers/a/state.json"])

    def test_the_token_is_not_printed_or_stored(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n"})
        done = self.push(checkout)
        self.assertNotIn(SECRET, done.stdout + done.stderr)
        config = (checkout / ".git" / "config").read_text(encoding="utf-8")
        self.assertNotIn(SECRET, config)
        self.assertNotIn("extraheader", config, "the credential header is passed per command, never saved")

    def test_missing_token_fails_instead_of_pushing_anonymously(self):
        checkout = self.fresh_checkout()
        self.write_data(checkout, {"meta.json": "{}\n"})
        env = {k: v for k, v in self.env.items() if k != "GITHUB_TOKEN"}
        done = subprocess.run(["sh", str(SCRIPT), str(checkout)], capture_output=True, text=True, env=env, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertEqual(self.git(["ls-remote", "--heads", str(self.remote)]), "", "nothing may reach the remote")

    def test_directory_argument_is_required(self):
        done = subprocess.run(["sh", str(SCRIPT)], capture_output=True, text=True, env=self.env, check=False)
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("usage: push_data.sh CHECKOUT_DIR", done.stderr)

    def test_script_is_executable_and_posix_sh(self):
        self.assertTrue(SCRIPT.stat().st_mode & stat.S_IXUSR)
        self.assertEqual(SCRIPT.read_text(encoding="utf-8").splitlines()[0], "#!/bin/sh")


if __name__ == "__main__":
    unittest.main()
