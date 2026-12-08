"""scripts/check_site_links.py: internal links, base URL handling and anchors."""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import support  # noqa: F401  (puts scripts/ on sys.path)

import check_site_links as links


class SiteCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.site = Path(self._tmp.name) / "site"
        self.site.mkdir()

    def page(self, name: str, body: str = "", head: str = "") -> None:
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"<!doctype html><html><head>{head}</head><body>{body}</body></html>", encoding="utf-8")

    def asset(self, name: str, content: str = "x") -> None:
        path = self.site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")

    def check(self, base="/"):
        return links.check_site(self.site, base)[0]

    def run_main(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.argv", ["check_site_links.py", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = links.main()
        return code, out.getvalue(), err.getvalue()


class ResolutionTest(SiteCase):
    def test_relative_links_resolve_from_the_page_folder(self):
        self.page("index.html", '<a href="servers/a.html">a</a><a href="./about.html">x</a><img src="og/a.png">')
        self.page("about.html")
        self.page("servers/a.html", '<a href="../index.html">home</a><a href="b.html">b</a><link href="../style.css" rel="stylesheet">')
        self.page("servers/b.html")
        self.asset("og/a.png")
        self.asset("style.css")
        self.assertEqual(self.check(), [])

    def test_missing_file_is_reported_with_page_tag_and_value(self):
        self.page("index.html", '<a href="gone.html">x</a><img src="og/gone.png">')
        broken = self.check()
        self.assertEqual(len(broken), 2)
        self.assertIn('index.html: <a href="gone.html">: no such file in the site', broken[0])
        self.assertIn('<img src="og/gone.png">', broken[1])

    def test_script_and_link_and_source_attributes_are_checked(self):
        self.page("index.html", '<script src="app.js"></script><source src="v.mp4">', head='<link rel="icon" href="favicon.ico">')
        self.assertEqual(len(self.check()), 3)

    def test_folder_links_need_an_index_html(self):
        self.page("index.html", '<a href="servers/">list</a><a href="empty/">empty</a><a href="/">root</a>')
        self.page("servers/index.html")
        (self.site / "empty").mkdir()
        broken = self.check()
        self.assertEqual(len(broken), 1)
        self.assertIn('href="empty/"', broken[0])

    def test_extensionless_link_to_an_html_file_is_broken(self):
        self.page("index.html", '<a href="about">about</a>')
        self.page("about.html")
        self.assertEqual(len(self.check()), 1, "a static host is not assumed to add .html")

    def test_external_and_special_links_are_ignored(self):
        self.page("index.html", ''.join(f'<a href="{u}">x</a>' for u in (
            "https://example.invalid/x", "http://example.invalid", "//cdn.example.invalid/x.js", "mailto:a@example.invalid",
            "data:image/png;base64,AAAA", "javascript:void(0)", "tel:+1", "", "  ")))
        self.assertEqual(self.check(), [])

    def test_query_strings_and_percent_encoding(self):
        self.page("index.html", '<a href="servers/a%20b.html?x=1">x</a><a href="?only-query">y</a>')
        self.page("servers/a b.html")
        self.assertEqual(self.check(), [])

    def test_links_that_climb_out_of_the_site_are_broken(self):
        self.page("index.html", '<a href="../outside.html">x</a><a href="servers/../../outside.html">y</a>')
        (self.site.parent / "outside.html").write_text("x", encoding="utf-8")
        self.assertEqual(len(self.check()), 2)

    def test_symlink_out_of_the_site_is_broken(self):
        outside = self.site.parent / "outside.html"
        outside.write_text("x", encoding="utf-8")
        (self.site / "link.html").symlink_to(outside)
        self.page("index.html", '<a href="link.html">x</a>')
        broken = self.check()
        self.assertEqual(len(broken), 1)
        self.assertIn("leaves the site", broken[0])


class BaseUrlTest(SiteCase):
    def test_absolute_paths_under_the_base_resolve(self):
        self.page("index.html", '<a href="/leaderboard/servers/a.html">a</a><a href="/leaderboard/">home</a>'
                                '<a href="/leaderboard">home</a><img src="/leaderboard/og/a.png">')
        self.page("servers/a.html", '<a href="/leaderboard/index.html">h</a>')
        self.asset("og/a.png")
        self.assertEqual(self.check("/leaderboard/"), [])

    def test_base_url_without_a_trailing_slash_is_accepted(self):
        self.page("index.html", '<a href="/leaderboard/index.html">h</a>')
        self.assertEqual(self.check("/leaderboard"), [])

    def test_absolute_path_outside_the_base_is_broken(self):
        self.page("index.html", '<a href="/servers/a.html">a</a>')
        self.page("servers/a.html")
        broken = self.check("/leaderboard/")
        self.assertEqual(len(broken), 1)
        self.assertIn("outside the base URL /leaderboard/", broken[0])

    def test_base_prefix_is_not_confused_with_a_similar_folder(self):
        self.page("index.html", '<a href="/leaderboard-old/x.html">x</a>')
        self.assertEqual(len(self.check("/leaderboard/")), 1)

    def test_root_relative_links_with_the_default_base(self):
        self.page("index.html", '<a href="/servers/a.html">a</a><a href="/missing.html">m</a>')
        self.page("servers/a.html")
        broken = self.check()
        self.assertEqual(len(broken), 1)
        self.assertIn("missing.html", broken[0])

    def test_relative_links_ignore_the_base(self):
        self.page("index.html", '<a href="servers/a.html">a</a>')
        self.page("servers/a.html")
        self.assertEqual(self.check("/leaderboard/"), [])

    def test_base_must_start_with_a_slash(self):
        code, _, err = self.run_main(str(self.site), "--base-url", "leaderboard/")
        self.assertEqual(code, 1)
        self.assertIn("--base-url must start with /", err)


class AnchorTest(SiteCase):
    def test_anchor_on_the_same_page_and_on_another_page(self):
        self.page("index.html", '<h2 id="tools">t</h2><a href="#tools">here</a><a href="servers/a.html#grade">there</a>')
        self.page("servers/a.html", '<p id="grade">g</p><a name="old-style">o</a><a href="../index.html#tools">back</a>')
        self.assertEqual(self.check(), [])

    def test_missing_anchors_are_reported_on_both_kinds_of_link(self):
        self.page("index.html", '<a href="#nope">here</a><a href="servers/a.html#nope">there</a>')
        self.page("servers/a.html", '<p id="grade">g</p>')
        broken = self.check()
        self.assertEqual(len(broken), 2)
        self.assertIn("no anchor #nope on index.html", broken[0])
        self.assertIn("no anchor #nope on servers/a.html", broken[1])

    def test_anchors_with_a_base_url_prefix(self):
        self.page("index.html", '<a href="/leaderboard/servers/a.html#grade">x</a><a href="/leaderboard/servers/a.html#zzz">y</a>')
        self.page("servers/a.html", '<p id="grade">g</p>')
        broken = self.check("/leaderboard/")
        self.assertEqual(len(broken), 1)
        self.assertIn("#zzz", broken[0])

    def test_empty_fragment_and_top_are_always_valid(self):
        self.page("index.html", '<a href="#">a</a><a href="#top">b</a><a href="servers/a.html#">c</a>')
        self.page("servers/a.html")
        self.assertEqual(self.check(), [])

    def test_anchor_matching_is_case_sensitive_and_decoded(self):
        self.page("index.html", '<p id="Two Words">x</p><a href="#Two%20Words">a</a><a href="#two%20words">b</a>')
        broken = self.check()
        self.assertEqual(len(broken), 1)
        self.assertIn("#two words", broken[0])

    def test_anchor_on_a_non_html_target_is_not_checked(self):
        self.page("index.html", '<a href="data.json#whatever">d</a>')
        self.asset("data.json", "{}")
        self.assertEqual(self.check(), [])

    def test_a_name_attribute_counts_only_on_anchor_tags(self):
        self.page("index.html", '<input name="field"><a href="#field">x</a>')
        self.assertEqual(len(self.check()), 1)


class CommandLineTest(SiteCase):
    def test_success_prints_counts_and_exits_0(self):
        self.page("index.html", '<a href="a.html">a</a>')
        self.page("a.html")
        code, out, err = self.run_main(str(self.site))
        self.assertEqual((code, err), (0, ""))
        self.assertIn("ok: 1 internal links in 2 pages resolve", out)

    def test_failure_lists_every_broken_link_and_exits_1(self):
        self.page("index.html", '<a href="one.html">1</a><a href="two.html">2</a>')
        self.page("sub/p.html", '<img src="three.png">')
        code, out, err = self.run_main(str(self.site))
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        for fragment in ("index.html: <a href=\"one.html\">", "two.html", "sub/p.html: <img src=\"three.png\">", "3 broken link(s)"):
            self.assertIn(fragment, err)

    def test_the_base_url_option_is_used(self):
        self.page("index.html", '<a href="/leaderboard/a.html">a</a>')
        self.page("a.html")
        self.assertEqual(self.run_main(str(self.site), "--base-url", "/leaderboard/")[0], 0)
        self.assertEqual(self.run_main(str(self.site))[0], 1)

    def test_a_missing_directory_or_an_empty_site_fails(self):
        code, _, err = self.run_main(str(self.site / "nope"))
        self.assertEqual(code, 1)
        self.assertIn("is not a directory", err)
        code, _, err = self.run_main(str(self.site))
        self.assertEqual(code, 1)
        self.assertIn("no .html files", err)

    def test_pages_in_nested_folders_are_all_checked(self):
        self.page("a/b/c/deep.html", '<a href="../../../gone.html">x</a>')
        code, _, err = self.run_main(str(self.site))
        self.assertEqual(code, 1)
        self.assertIn("a/b/c/deep.html", err)

    def test_malformed_html_does_not_crash(self):
        self.asset("index.html", '<a href="a.html"><div <<< href=x <img src="b.png" <p id=">')
        code, _, _ = self.run_main(str(self.site))
        self.assertIn(code, (0, 1))


if __name__ == "__main__":
    unittest.main()
