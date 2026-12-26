#!/usr/bin/env python3
"""Rebuild the public explorer demo from the two most recent release tags.

    python3 scripts/refresh_demo_map.py            # latest two v* tags
    python3 scripts/refresh_demo_map.py v0.13.0 v0.13.1

Writes site/explorer/api/map.json (the newer release) and site/explorer/api/baseline.json (the one
before), each with reuse fingerprints, the recorded offline investigation and a ``release`` label in
``snapshot``. The homepage and /explorer/ compare the two, so the strip always reads
"<previous> → <latest>". Needs full history (tags and blame); a shallow clone is refused.
"""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from repohunter_explorer import build_map  # noqa: E402
from repohunter_explorer.investigation import investigate  # noqa: E402

API = ROOT / 'site/explorer/api'
RELEASE = re.compile(r'v[0-9]+\.[0-9]+\.[0-9]+')


def git(*args):
    return subprocess.run(['git', '-C', str(ROOT), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def latest_two():
    tags = [t for t in git('tag', '--list', 'v*', '--sort=-v:refname').split() if RELEASE.fullmatch(t)]
    if len(tags) < 2:
        raise SystemExit('Need at least two vX.Y.Z tags. Fetch tags first (git fetch --tags).')
    return tags[1], tags[0]


def snapshot_of(tag, parent):
    # The map's repository field is the checkout's folder name, so both builds sit in a "repohunter" folder.
    checkout = Path(parent) / tag / 'repohunter'
    checkout.parent.mkdir()
    git('worktree', 'add', '--quiet', '--detach', str(checkout), tag)
    try:
        graph = build_map(checkout, reuse=True)
        graph['snapshot']['release'] = tag
        graph['investigation'] = investigate(graph)
        return graph
    finally:
        git('worktree', 'remove', '--force', str(checkout))


def main(argv):
    if git('rev-parse', '--is-shallow-repository') == 'true':
        raise SystemExit('Shallow clone: authorship and tags would be incomplete. Fetch full history first.')
    if argv and len(argv) != 2:
        raise SystemExit('Usage: refresh_demo_map.py [EARLIER_TAG LATER_TAG]')
    earlier, later = argv or latest_two()
    with tempfile.TemporaryDirectory() as tmp:
        baseline, current = snapshot_of(earlier, tmp), snapshot_of(later, tmp)
    for name, graph in (('baseline.json', baseline), ('map.json', current)):
        (API / name).write_text(json.dumps(graph, ensure_ascii=True), encoding='utf-8')
    print(f'Demo now compares {earlier} → {later}.')


if __name__ == '__main__':
    main(sys.argv[1:])
