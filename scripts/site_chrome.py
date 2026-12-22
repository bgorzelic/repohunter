#!/usr/bin/env python3
"""Stamp the shared header and footer into every page under site/.

The site is plain static HTML with no build step, so the header and footer are
copied into each page. This script is the one place they are written. Edit the
templates below, run it, and commit the pages it changes.

    python3 scripts/site_chrome.py          # rewrite pages in place
    python3 scripts/site_chrome.py --check  # exit 1 if any page is out of date

Stdlib only. A page's own footer line (a disclaimer, a source link) is kept as
the footer note; everything else in the header and footer is replaced.
"""
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
REPO = "https://github.com/bgorzelic/repohunter"

LOGO_LINK = '<a class="brand" href="/"><img src="/logo-mark.svg" alt="" width="34" height="34">RepoHunter</a>'

GITHUB_ICON = (
    '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17'
    ".55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 "
    "1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08"
    "-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27s1.36.09 2 .27c1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 "
    "1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15"
    '.46.55.38A8.01 8.01 0 0 0 16 8c0-4.42-3.58-8-8-8Z"/></svg>'
)

# (href, label, hidden first when the header runs out of room)
NAV_LINKS = [
    ("/explorer/", "3-D Explorer", False),
    ("/learn", "Learn", False),
    ("/field-notes/01-token-optimization", "Field notes", False),
    ("/scoring", "Scoring", True),
    ("/teams", "Teams", True),
]

FOOTER_COLUMNS = [
    ("Product", [
        ("/start", "Start here"),
        ("/install", "Install"),
        ("/compare", "Compare repos"),
        ("/trending", "What's active"),
        ("/scoring", "How scoring works"),
        ("/badge", "README badge"),
        ("/free", "Free alternatives"),
        ("/teams", "Team audit"),
    ]),
    ("Learn", [
        ("/learn", "The reuse-first path"),
        ("/field-notes/01-token-optimization", "Field notes 01"),
        ("/is-this-repo-good", "Is this repo any good?"),
        ("/what-is-mcp", "What is MCP?"),
        ("/supply-chain-basics", "Supply-chain basics"),
    ]),
    ("Project", [
        (REPO, "GitHub"),
        (REPO + "/blob/main/CHANGELOG.md", "Changelog"),
        (REPO + "/blob/main/SECURITY.md", "Security"),
        ("/about", "About"),
        ("/brand", "Brand"),
        ("/terms", "Terms"),
    ]),
]

FOOTER_ABOUT = "Checks what already exists before your AI builds or installs it. Runs on your machine."
FOOTER_LEGAL = (
    "<span>MIT licensed. Built by Brian Gorzelic, AI-assisted.</span>"
    "<span>A heuristic read of public data, not a security audit.</span>"
)

NAV_RE = re.compile(r"<nav\b[^>]*>.*?</nav>", re.S)
FOOTER_RE = re.compile(r"[ \t]*<footer\b([^>]*)>(.*?)</footer>", re.S)
NOTE_RE = re.compile(r'<p class="rh-foot-note">(.*?)</p>', re.S)


def current(href, path):
    return ' aria-current="page"' if href == path else ""


def nav(path):
    links = "".join(
        '\n      <a%s href="%s"%s>%s</a>' % (' class="rh-opt"' if optional else "", href, current(href, path), label)
        for href, label, optional in NAV_LINKS
    )
    return (
        '<nav class="rh-nav" aria-label="Main">\n'
        "    " + LOGO_LINK + "\n"
        '    <div class="rh-links">' + links + "\n    </div>\n"
        '    <div class="rh-acts">\n'
        '      <a class="rh-gh" href="' + REPO + '" data-track="nav:github" aria-label="RepoHunter on GitHub">' + GITHUB_ICON + "<span>GitHub</span></a>\n"
        '      <a class="rh-cta" href="/install" data-track="nav:install"' + current("/install", path) + ">Install</a>\n"
        "    </div>\n"
        "  </nav>"
    )


def footer(path, note, full_width):
    columns = ""
    for title, links in FOOTER_COLUMNS:
        items = "".join('<li><a href="%s"%s>%s</a></li>' % (href, current(href, path), label) for href, label in links)
        columns += '\n      <div><h2>%s</h2><ul>%s</ul></div>' % (title, items)
    note_html = '\n    <p class="rh-foot-note">%s</p>' % note if note else ""
    return (
        '<footer class="rh-foot%s">\n' % (" rh-foot-full" if full_width else "")
        + '  <div class="rh-foot-in">\n'
        '    <div class="rh-foot-grid">\n'
        '      <div class="rh-foot-brand"><a class="rh-foot-name" href="/">'
        '<img src="/logo-mark.svg" alt="" width="28" height="28">RepoHunter</a>'
        '<p class="rh-foot-about">' + FOOTER_ABOUT + "</p></div>" + columns + "\n"
        "    </div>" + note_html + "\n"
        '    <p class="rh-foot-legal">' + FOOTER_LEGAL + "</p>\n"
        "  </div>\n"
        '  <script defer src="/track.js"></script>\n'
        "</footer>"
    )


def page_note(attrs, inner):
    """The page's own footer line, kept across runs. Old link-row and bare copyright footers carry none."""
    if "rh-foot" in attrs:
        found = NOTE_RE.search(inner)
        return found.group(1) if found else ""
    if 'class="spacer"' in inner:
        return ""
    text = re.sub(r"^\s*<div class=\"wrap\">(.*)</div>\s*$", r"\1", inner, flags=re.S)
    text = re.sub(r"\s+", " ", text.replace("\U0001fab2", "")).strip()
    return "" if text.startswith("MIT ©") else text


def render(path, html):
    html, count = NAV_RE.subn(lambda _: nav(path), html, count=1)
    if count != 1:
        raise SystemExit("%s: no <nav> to replace" % path)
    old = FOOTER_RE.search(html)
    if old:
        attrs, inner = old.group(1), old.group(2)
        full = "rh-foot-full" in attrs if "rh-foot" in attrs else '<div class="wrap">' in inner
        html = html[: old.start()] + footer(path, page_note(attrs, inner), full) + html[old.end():]
    else:
        html = html.replace("</body>", footer(path, "", True) + "\n</body>", 1)
    if path == "/connect":
        html = html.replace('  <script defer src="/track.js"></script>\n', "")
    return html


def url_path(page):
    rel = page.relative_to(SITE).with_suffix("").as_posix()
    return "/" if rel == "index" else "/" + rel


def main():
    check = "--check" in sys.argv[1:]
    stale = []
    for page in sorted(SITE.rglob("*.html")):
        if page.relative_to(SITE).parts[0] == "explorer":
            continue  # the exported explorer app carries its own header
        before = page.read_text(encoding="utf-8")
        after = render(url_path(page), before)
        if after != before:
            stale.append(page.relative_to(SITE).as_posix())
            if not check:
                page.write_text(after, encoding="utf-8")
    if check and stale:
        print("Out of date, run scripts/site_chrome.py: " + ", ".join(stale), file=sys.stderr)
        sys.exit(1)
    print(("%d page(s) out of date" if check else "%d page(s) rewritten") % len(stale))


if __name__ == "__main__":
    main()
