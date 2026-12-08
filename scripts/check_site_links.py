#!/usr/bin/env python3
"""Check that every internal link of a built site resolves. Python 3 standard library only.

    python3 scripts/check_site_links.py SITE_DIR [--base-url /leaderboard/]

For every .html file under SITE_DIR, each `href` and `src` that points inside the site must reach a file
of the site: a path relative to the page, or an absolute path under --base-url (default `/`). A path that
names a folder resolves to its index.html. A `#anchor` must exist on the target page as an `id` or as the
`name` of an `<a>`. Links with a scheme (https:, mailto:, data:, ...) and `//host` links are not checked.

Exits 0 when all links resolve, 1 and lists the broken ones otherwise (also when SITE_DIR holds no page).
"""

from __future__ import annotations

import argparse
import posixpath
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

LINK_ATTRS = ("href", "src")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


class PageParser(HTMLParser):
    """Collects the internal-looking links and the anchors of one page."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[tuple[str, str, str]] = []   # (tag, attribute, value)
        self.anchors: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list) -> None:
        values = {name: value for name, value in attrs if value is not None}
        if values.get("id"):
            self.anchors.add(values["id"])
        if tag == "a" and values.get("name"):
            self.anchors.add(values["name"])
        for attr in LINK_ATTRS:
            if attr in values:
                self.links.append((tag, attr, values[attr]))


def parse_page(path: Path) -> PageParser:
    parser = PageParser()
    parser.feed(path.read_text(encoding="utf-8", errors="replace"))
    parser.close()
    return parser


def normalise_base(base_url: str) -> str:
    if not base_url.startswith("/"):
        raise ValueError("--base-url must start with /")
    return base_url if base_url.endswith("/") else base_url + "/"


def is_external(value: str) -> bool:
    return bool(SCHEME_RE.match(value)) or value.startswith("//")


def resolve(site: Path, page: Path, path: str, base: str) -> tuple[Path | None, str | None]:
    """The file a link path reaches, or (None, reason)."""
    if path.startswith("/"):
        if not path.startswith(base) and path + "/" != base:
            return None, f"absolute path is outside the base URL {base}"
        relative = posixpath.normpath(path[len(base):] or ".")
    else:
        folder = page.parent.relative_to(site).as_posix()
        relative = posixpath.normpath(posixpath.join(folder, path))
    if relative == ".." or relative.startswith("../") or relative.startswith("/"):
        return None, "path leaves the site"
    target = site / relative
    if target.is_dir():
        target = target / "index.html"
    if not target.is_file():
        return None, "no such file in the site"
    if not target.resolve().is_relative_to(site.resolve()):
        return None, "path leaves the site"
    return target, None


def check_site(site: Path, base_url: str = "/") -> tuple[list[str], int, int]:
    """(broken links as text lines, number of links checked, number of pages)."""
    base = normalise_base(base_url)
    pages = sorted(p for p in site.rglob("*.html") if p.is_file() and not p.is_symlink())
    parsed: dict[Path, PageParser] = {}

    def page_info(path: Path) -> PageParser:
        if path not in parsed:
            parsed[path] = parse_page(path)
        return parsed[path]

    broken: list[str] = []
    checked = 0
    for page in pages:
        shown = page.relative_to(site).as_posix()
        for tag, attr, raw in page_info(page).links:
            value = raw.strip()
            if not value or is_external(value):
                continue
            checked += 1
            parts = urlsplit(value)
            fragment = unquote(parts.fragment)
            path = unquote(parts.path)
            if path:
                target, reason = resolve(site, page, path, base)
            else:
                target, reason = page, None   # `#anchor` or `?query` alone: the page itself
            if reason is None and fragment not in ("", "top") and target.suffix == ".html":
                if fragment not in page_info(target).anchors:
                    reason = f"no anchor #{fragment} on {target.relative_to(site).as_posix()}"
            if reason:
                broken.append(f'{shown}: <{tag} {attr}="{raw}">: {reason}')
    return broken, checked, len(pages)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", help="directory of the built site")
    parser.add_argument("--base-url", default="/", help="path the site is served from, for example /leaderboard/ (default /)")
    args = parser.parse_args()
    site = Path(args.site)
    if not site.is_dir():
        print(f"error: {site} is not a directory", file=sys.stderr)
        return 1
    try:
        broken, checked, pages = check_site(site, args.base_url)
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    if pages == 0:
        print(f"error: no .html files in {site}", file=sys.stderr)
        return 1
    if broken:
        for line in broken:
            print(f"broken: {line}", file=sys.stderr)
        print(f"{len(broken)} broken link(s) in {site}", file=sys.stderr)
        return 1
    print(f"ok: {checked} internal links in {pages} pages resolve")
    return 0


if __name__ == "__main__":
    sys.exit(main())
