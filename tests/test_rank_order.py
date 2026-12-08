"""aggregate.rank_key: the leaderboard's rank order, shared with `mcpgrader site` 0.3.3."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from aggregate import rank_key  # noqa: E402


def report(score=95, exact=None, errors=0, warns=0, infos=0, tokens=1000):
    findings = [{"severity": "error"}] * errors + [{"severity": "warn"}] * warns + [{"severity": "info"}] * infos
    r = {"score": score, "findings": findings, "metrics": {"toolsListTokens": {"o200k_base": tokens}}}
    if exact is not None:
        r["scoreExact"] = exact
    return r


class RankKey(unittest.TestCase):
    def test_unrounded_score_first(self):
        self.assertLess(rank_key(report(95, 95.4)), rank_key(report(95, 95.2, tokens=10)))

    def test_integer_score_when_no_exact(self):
        self.assertLess(rank_key(report(96)), rank_key(report(95)))

    def test_errors_then_warnings_then_info(self):
        self.assertLess(rank_key(report(exact=95.0, warns=5)), rank_key(report(exact=95.0, errors=1)))
        self.assertLess(rank_key(report(exact=95.0, infos=9)), rank_key(report(exact=95.0, warns=1)))
        self.assertLess(rank_key(report(exact=95.0, infos=1)), rank_key(report(exact=95.0, infos=2)))

    def test_tokens_last(self):
        self.assertLess(rank_key(report(exact=95.0, tokens=600)), rank_key(report(exact=95.0, tokens=700)))

    def test_full_tie_is_equal(self):
        self.assertEqual(rank_key(report(exact=95.0)), rank_key(report(exact=95.0)))

    def test_inconsistent_exact_is_ignored(self):
        # scoreExact 99 does not round to score 70, so the row ranks by 70.
        self.assertLess(rank_key(report(90)), rank_key(report(70, 99.0)))
        self.assertLess(rank_key(report(90)), rank_key(report(70, 150.0)))

    def test_bad_values_do_not_crash(self):
        for bad in ({"score": "x"}, {"scoreExact": float("nan"), "score": 90}, {"findings": [None, "x"]}, {}):
            rank_key(bad)
        self.assertLess(rank_key(report(exact=95.0, tokens=100)), rank_key({"scoreExact": 95.0}))


if __name__ == "__main__":
    unittest.main()
