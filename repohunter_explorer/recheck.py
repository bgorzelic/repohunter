"""Recheck a human-pinned improvement plan against a clean local descendant."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from . import _git, _isolated_roots, _role, build_map, refuse_repo_filters, report, verify_scope
from .decisions import safe_path

PLAN_KEYS = {'schema', 'scope', 'kind', 'typescript_version', 'before', 'files', 'unresolved', 'excluded'}
METRICS = ('importers', 'direct_tests')
DIGEST = re.compile('[0-9a-f]{64}')
PLAN_LIMIT = 8 * 1024 * 1024


class Rejected(Exception):
    """Fixed messages only. Do not print untrusted paths or parser errors."""


def _unique(pairs: list) -> dict:
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Rejected('Duplicate JSON key in plan.')
    return result


def _load(path: Path, pin: str) -> tuple:
    if not path.is_file() or not DIGEST.fullmatch(pin):
        raise Rejected('Expected a local plan and its original SHA-256 pin.')
    with path.open('rb') as stream:
        raw = stream.read(PLAN_LIMIT + 1)
    if len(raw) > PLAN_LIMIT or hashlib.sha256(raw).hexdigest() != pin:
        raise Rejected('Plan exceeds 8 MiB or does not match the original pin.')
    plan = json.loads(raw.decode('utf-8'), object_pairs_hook=_unique)
    return _validate(plan)


def _validate(plan: dict) -> tuple:
    if (not isinstance(plan, dict) or set(plan) != PLAN_KEYS or plan['schema'] != 'repohunter.cycle.v1'
            or plan['kind'] not in ('untested-importers', 'highly-connected', 'inspect')):
        raise Rejected('Expected a RepoHunter cycle v1 plan.')
    scope = verify_scope.load_scope(json.dumps(plan['scope'], allow_nan=False))
    snapshot = plan['scope']['snapshot']
    datetime.fromisoformat(snapshot['observed_at'])
    if (scope['modified'] or not DIGEST.fullmatch(snapshot['digest'])
            or not DIGEST.fullmatch(snapshot['analyzer'])):
        raise Rejected('Expected a clean baseline with a known analyzer and digest.')
    before, files = plan['before'], plan['files']
    if (not isinstance(files, list) or not all(safe_path(p) for p in files)
            or files != sorted(set(files), key=lambda p: p.encode('utf-16-be'))
            or not isinstance(before, dict) or set(before) != set(METRICS)
            or not all(type(n) is int and n >= 0 for n in (*before.values(), plan['unresolved'], plan['excluded']))
            or not before['direct_tests'] <= before['importers'] < len(files)
            or (plan['kind'] == 'untested-importers' and (not before['importers'] or before['direct_tests']))
            or (plan['kind'] == 'highly-connected' and before['importers'] < 5)):
        raise Rejected('Invalid baseline files or static evidence counts.')
    selected, allowed, readonly = scope['selected'], scope['allowed'], scope['read_only']
    evidence = allowed | readonly
    if (selected not in allowed or allowed & readonly or not evidence.issubset(files)
            or set(scope['hashes']) != evidence or not all(scope['hashes'].values())
            or before['importers'] >= len(evidence)
            or len(allowed) != 1 + before['direct_tests']
            or any(_role(p) != 'tests' for p in allowed - {selected})):
        raise Rejected('Expected the original scope with complete evidence hashes.')
    return plan, scope


def _clean_head(root: Path) -> str:
    refuse_repo_filters(root)
    # Do not scan sparse or assume-unchanged entries that Git status can overlook.
    entries = _git(root, 'ls-files', '-v', '-z').split(b'\0')
    ignored = _git(root, 'ls-files', '--others', '--ignored', '--exclude-standard', '--directory', '-z')
    if (any(e and not e.startswith(b'H ') for e in entries)
            or any(p.rsplit(b'/', 1)[-1] == b'.gitignore' for p in ignored.split(b'\0'))
            or _git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=dirty')):
        raise Rejected('Expected a clean checkout without untracked files or hidden index changes.')
    return _git(root, 'rev-parse', '--verify', 'HEAD^{commit}').decode().strip()


def _rescan(root: Path, plan: dict, scope: dict, pin: str) -> dict:
    head, base = _clean_head(root), scope['head']
    checked = verify_scope.verify(root, scope, base, head)
    if head == base or checked['start'] != base or checked['head'] != head:
        raise Rejected('HEAD must be a distinct descendant of the pinned baseline.')
    if checked['stale_evidence'] or checked['unverifiable']:
        raise Rejected('Stale or unverifiable baseline evidence.')
    if checked['result'] != 'pass':
        raise Rejected('Committed changes outside the pinned scope.')
    graph = build_map(root)
    current, original = graph['snapshot'], plan['scope']['snapshot']
    if current['state'] != 'clean' or current['head'] != head or _clean_head(root) != head:
        raise Rejected('Checkout changed during the scan.')
    info = graph['scope']
    if (current['analyzer'] != original['analyzer']
            or info['typescript_version'] != plan['typescript_version']):
        raise Rejected('Analyzer or TypeScript version changed. Start a new plan.')
    if (info['parse_errors'] or info['script_structure_only'] or info['typescript_status']
            or len(graph['unresolved_imports']) > plan['unresolved'] or len(graph['excluded']) > plan['excluded']):
        raise Rejected('Incomplete analysis or increased unresolved imports or exclusions.')
    nodes = {n['id']: n for n in graph['nodes']}
    if set(nodes) != set(plan['files']):
        raise Rejected('Mapped file set changed. Start a new plan.')
    selected = scope['selected']
    node = nodes[selected]
    for path in scope['read_only']:
        if nodes[path]['sha256'] != scope['hashes'][path]:
            raise Rejected('Stale read-only evidence after the scan.')
    changed = False
    for path in scope['allowed']:
        if not nodes[path]['decisions']['analysis_known'] or not nodes[path]['sha256']:
            raise Rejected('Missing analysis of an allowed file.')
        digest = hashlib.sha256(_git(root, 'cat-file', 'blob', head + ':' + path)).hexdigest()
        if digest != nodes[path]['sha256']:
            raise Rejected('Scanned evidence does not match the committed files.')
        if digest != scope['hashes'][path]:
            changed = True
    if not changed or current['digest'] == original['digest']:
        raise Rejected('Allowed file evidence is unchanged.')
    previous_tests = scope['allowed'] - {selected}
    current_tests = set(node['decisions']['direct_tests'])
    graph['recheck'] = {
        'schema': 'repohunter.recheck.v1', 'selected': selected, 'kind': plan['kind'],
        'base': base, 'head': head, 'pin': pin, 'before': plan['before'],
        'after': {key: len(node['decisions'][key]) for key in METRICS},
        'lost_tests': sorted(previous_tests - current_tests),
        'added_tests': sorted(current_tests - previous_tests),
        'changed_count': checked['changed_count']}
    return graph


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='repohunter recheck', description=__doc__, allow_abbrev=False)
    parser.add_argument('--repo', type=Path, required=True, help='Clean local Git root')
    parser.add_argument('--plan', type=Path, required=True, help='Original private cycle JSON')
    parser.add_argument('--pin', required=True, help='SHA-256 of the exact bytes saved at review time')
    parser.add_argument('-o', '--output', type=Path, required=True, help='New private offline .html report')
    try:
        args = parser.parse_args(argv)
        root = args.repo.resolve(strict=True)
        if not (root / '.git').exists():
            raise Rejected('Expected a local Git repository root.')
        if args.output.suffix.lower() != '.html' or args.output.exists():
            raise Rejected('Choose a new .html output file.')
        plan, scope = _load(args.plan, args.pin.lower())
        _isolated_roots.add(root)  # No lazy fetch, network protocols or user-configured Git drivers.
        try:
            graph = _rescan(root, plan, scope, args.pin.lower())
        finally:
            _isolated_roots.discard(root)
        html = report.report_html(graph)
        fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(html)
    except SystemExit as stop:
        return 2 if stop.code else 0
    except Rejected as exc:
        print('Cannot recheck:', exc, file=sys.stderr)
        return 1
    except (OSError, subprocess.SubprocessError, verify_scope.CannotVerify, KeyError, TypeError, ValueError,
            RecursionError, OverflowError):
        print('Cannot recheck: invalid plan, unavailable Git history, unreadable checkout or output.', file=sys.stderr)
        return 2
    print('Offline report written. Static evidence only. Tests and improvement remain unverified.')
    return 0
