"""Local-only, non-recursive project discovery. No project files are opened."""
from __future__ import annotations

import argparse
from collections import Counter
from fnmatch import fnmatchcase
from html import escape
import json
from pathlib import Path

MARKERS = (
    ("JavaScript / TypeScript", ("package.json", "deno.json", "deno.jsonc")),
    ("Python", ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")),
    ("Go", ("go.mod", "go.work")),
    ("Rust", ("Cargo.toml",)),
    ("Swift", ("Package.swift", "*.xcodeproj", "*.xcworkspace")),
    ("JVM / Android", ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")),
    ("Flutter / Dart", ("pubspec.yaml",)),
    (".NET", ("*.sln", "*.csproj", "*.fsproj")),
    ("Ruby", ("Gemfile",)),
    ("PHP", ("composer.json",)),
    ("Container", ("Dockerfile", "compose.yaml", "compose.yml", "docker-compose.yml")),
)


def matches(name, patterns):
    return any(fnmatchcase(name.casefold(), pattern.casefold()) for pattern in patterns)


def catalog(root, excluded=(), included=()):
    projects, skipped = [], 0
    for path in sorted(root.iterdir(), key=lambda p: p.name.casefold()):
        if path.name.startswith(".") or path.is_symlink() or not path.is_dir():
            continue
        if matches(path.name, excluded) or (included and not matches(path.name, included)):
            skipped += 1
            continue
        try:
            names = {child.name for child in path.iterdir() if not child.is_symlink()}
        except OSError:
            continue
        ecosystems = [label for label, patterns in MARKERS if any(matches(n, patterns) for n in names)]
        is_git = ".git" in names
        if is_git or ecosystems:
            projects.append({"name": path.name, "git": is_git, "ecosystems": ecosystems})
    return {"schema": "repohunter.workspace.v1", "projects": projects, "excluded_count": skipped,
            "ecosystems": dict(sorted(Counter(e for p in projects for e in p["ecosystems"]).items()))}


def view(report):
    rows = "".join(
        "<tr><th scope=row>" + escape(p["name"]) + "</th><td>" +
        escape(", ".join(p["ecosystems"]) or "No top-level build marker") + "</td><td>" +
        ("Yes" if p["git"] else "No marker") + "</td></tr>"
        for p in report["projects"]
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>RepoHunter | Local project inventory</title>
<style>
body{{font:16px system-ui,sans-serif;background:#111827;color:#f8fafc;max-width:65rem;margin:2rem auto;padding:0 1rem}}
p{{color:#cbd5e1;max-width:68ch}} table{{width:100%;border-collapse:collapse}} td,th{{text-align:left;padding:.65rem;border-bottom:1px solid #334155}} thead{{color:#bae6fd}}
</style><main><h1>RepoHunter: local project inventory</h1>
<p>{len(report['projects'])} project candidates. Build markers identify ecosystems, not deployed apps or license status.</p>
<p>One folder deep. No source, dependencies, remotes, or credentials read. {report['excluded_count']} folders not selected by name.</p>
<table><thead><tr><th scope=col>Project</th><th scope=col>Top-level markers</th><th scope=col>Git checkout</th></tr></thead>
<tbody>{rows}</tbody></table></main></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument("--include", action="append", default=[], metavar="GLOB")
    inputs.add_argument("--exclude", action="append", default=[], metavar="GLOB")
    parser.add_argument("--format", choices=("json", "html"), default="json")
    args = parser.parse_args(argv)
    try:
        report = catalog(args.root, args.exclude, args.include)
    except OSError:
        parser.exit(1, "Could not read workspace directory.\n")
    print(view(report) if args.format == "html" else json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
