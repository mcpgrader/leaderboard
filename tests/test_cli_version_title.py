"""aggregate: a CLI's detected version is the pinned version or a clean number from its --version text."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import aggregate  # noqa: E402


class VersionIn(unittest.TestCase):
    def test_versions_are_taken_from_free_text(self):
        cases = {
            "yq (https://github.com/mikefarah/yq/) version v4.54.3": "4.54.3",
            "jq-1.8.2": "1.8.2",
            "\\x1b[36mVersion:\\x1b[0m v0.60.0": "0.60.0",
            "\x1b[36mVersion:\x1b[0m v0.60.0": "0.60.0",
            "git version 2.39.5": "2.39.5",
            "Docker version 29.10.1, build abc": "29.10.1",
            "deno 2.9.8 (stable, release, x86_64)": "2.9.8",
            "": "",
            "no version here": "",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(aggregate.version_in(text), expected)

    def test_the_pinned_version_wins_for_a_cli(self):
        run = aggregate.Run.__new__(aggregate.Run)
        report = {"kind": "cli", "cli": {"version": "yq (https://x) version v4.54.3"}}
        self.assertEqual(run.detected_version({"version": "4.54.3"}, report)[0], "4.54.3")
        self.assertEqual(run.detected_version({"version": ""}, {"kind": "cli", "cli": {"version": "git version 2.39.5"}})[0], "2.39.5")
        self.assertEqual(run.detected_version({"version": ""}, {"kind": "cli", "cli": {"version": None}})[0], "")


class Title(unittest.TestCase):
    def test_titles(self):
        self.assertEqual(aggregate.DEFAULT_TITLE, "MCP server leaderboard")
        self.assertEqual(aggregate.DEFAULT_TITLE_CLI, "MCP server and CLI leaderboard")


if __name__ == "__main__":
    unittest.main()
