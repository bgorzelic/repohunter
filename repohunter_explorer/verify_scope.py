"""Check a change against a saved agent scope. Reads Git objects only; edits and runs nothing.

Exit codes: 0 the change stayed in scope and the scope was current, 1 it did not, 2 it could not be verified.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from . import RepoCommandConfig, _git, refuse_repo_filters
from .decisions import safe_path

SCOPE_SCHEMA = 'repohunter.agent-scope.v1'
REPORT_SCHEMA = 'repohunter.scope-verification.v1'
_SHA = re.compile(r'[0-9a-f]{40}([0-9a-f]{24})?\Z')
_SHA256 = re.compile(r'[0-9a-f]{64}\Z')
# Submodule pointer changes must stay visible, so they are never ignored. 'dirty' only stops git from
# inspecting a submodule's own working tree; it still reports a changed pointer.
_DIFF = ('--name-status', '-z', '--no-renames', '--no-ext-diff', '--no-textconv', '--ignore-submodules=dirty')
LIMITS = [
    'Checks which paths changed, not what the change does. A pass is not a review.',
    'Paths are matched as exact strings. A rename counts as deleting the old path and adding the new one.',
    'Staleness compares the committed content at the diff start with the recorded hashes. Line-ending '
    'conversion can make a committed file differ from the working copy the scope was built from.',
    'Working-tree mode cannot see files that Git ignores, apart from flagging an untracked .gitignore. '
    'Commit mode (--head) is the gate; ignored files only reach a commit once they are tracked.',
    'A scope file that the change itself can edit is not a gate. Read it from the base commit '
    '(--scope-at-base) or keep it outside the repository.',
]


class CannotVerify(Exception):
    """The inputs do not allow a verdict. Never treated as a pass."""


def _paths(scope, key):
    value = scope.get(key)
    if not isinstance(value, list) or not all(safe_path(p) for p in value):
        raise CannotVerify('Invalid scope: %s must be a list of safe repository-relative paths.' % key)
    return value


def load_scope(text):
    """Validate untrusted scope JSON. Anything unexpected fails closed."""
    try:
        scope = json.loads(text)
    except ValueError:
        raise CannotVerify('Invalid scope: not JSON.') from None
    if not isinstance(scope, dict) or scope.get('schema') != SCOPE_SCHEMA:
        raise CannotVerify('Invalid scope: expected an object with schema %s.' % SCOPE_SCHEMA)
    allowed, read_only = _paths(scope, 'allowed_paths'), _paths(scope, 'read_only_paths')
    hashes, snapshot = scope.get('evidence_hashes'), scope.get('snapshot')
    if not isinstance(hashes, dict) or not all(
            safe_path(p) and (h is None or (isinstance(h, str) and _SHA256.match(h))) for p, h in hashes.items()):
        raise CannotVerify('Invalid scope: evidence_hashes must map safe paths to sha256 hex digests or null.')
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('head'), str) or not _SHA.match(snapshot['head']):
        raise CannotVerify('Invalid scope: snapshot.head must be a full commit id.')
    return {'selected': scope.get('selected') if isinstance(scope.get('selected'), str) else None,
            'allowed': set(allowed), 'read_only': set(read_only), 'hashes': hashes,
            'head': snapshot['head'], 'modified': snapshot.get('state') != 'clean'}


def _commit(root, ref):
    """Resolve a caller-supplied ref to a commit id; only the id is ever passed on to git."""
    try:
        sha = _git(root, 'rev-parse', '--verify', '--quiet', '--end-of-options', ref + '^{commit}').decode().strip()
    except subprocess.CalledProcessError:
        sha = ''
    if not _SHA.match(sha):
        raise CannotVerify('Cannot find commit %s in this checkout. In CI, fetch full history '
                           '(actions/checkout with fetch-depth: 0).' % json.dumps(ref))
    return sha


def _changes(root, *revisions):
    fields = _git(root, 'diff', *_DIFF, *revisions, '--').decode('utf-8', 'surrogateescape').split('\0')
    return {path: status for status, path in zip(fields[0::2], fields[1::2])}


def verify(root, scope, base, head=None, scope_path=None):
    """Compare the change from merge-base(base, head) to head, or to the working tree when head is None."""
    base = _commit(root, base)
    tip = _commit(root, head if head is not None else 'HEAD')
    try:
        start = _git(root, 'merge-base', base, tip).decode().strip()
    except subprocess.CalledProcessError:
        start = ''
    if not _SHA.match(start):
        raise CannotVerify('The base and the change share no history in this checkout. In CI, fetch full '
                           'history (actions/checkout with fetch-depth: 0).')
    notes = []
    if head is not None:
        changed = _changes(root, start, tip)  # tree to tree: no working files read, no filters run
    else:
        refuse_repo_filters(root)  # comparing working files can run repo-configured filter commands
        # Committed, staged and working-file changes are collected separately: an unpopulated submodule
        # or a staged-then-removed file can be missing from any one of them.
        changed = {**_changes(root, start, tip), **_changes(root, '--cached', start), **_changes(root, start)}
        untracked = _git(root, 'ls-files', '-z', '--others', '--exclude-standard').decode('utf-8', 'surrogateescape')
        for path in filter(None, untracked.split('\0')):
            if path == scope_path:
                notes.append('The scope file is untracked inside the repository, so it is not protected '
                             'from the change it gates.')
            else:
                changed[path] = '??'
        ignored = _git(root, 'ls-files', '-z', '--others', '--ignored', '--exclude-standard', '--directory') \
            .decode('utf-8', 'surrogateescape')
        ignored = [path for path in ignored.split('\0') if path and path != scope_path]
        for path in ignored:
            if path.rsplit('/', 1)[-1] == '.gitignore':  # an ignore file that hides itself and its siblings
                changed[path] = '!!'
        if ignored:
            notes.append('%d untracked path%s ignored by Git %s not checked. Ignored files are invisible to '
                         'this check until they are committed.' % (
                             len(ignored), '' if len(ignored) == 1 else 's', 'was' if len(ignored) == 1 else 'were'))
    if start != scope['head']:
        notes.append('The scope was built at %s but the change starts at %s.' % (scope['head'][:12], start[:12]))
    violations = [{'path': path, 'status': status, 'kind': 'read_only' if path in scope['read_only'] else 'forbidden'}
                  for path, status in sorted(changed.items()) if path not in scope['allowed']]
    stale, unverifiable = [], []
    for path, recorded in sorted(scope['hashes'].items()):
        if recorded is None:
            unverifiable.append({'path': path, 'reason': 'no_recorded_hash'})
            continue
        try:
            current = hashlib.sha256(_git(root, 'cat-file', 'blob', '%s:%s' % (start, path))).hexdigest()
        except subprocess.CalledProcessError:
            current = None
        if current == recorded:
            continue
        if scope['modified']:  # hashes of uncommitted content match no commit; that is not drift
            unverifiable.append({'path': path, 'reason': 'snapshot_had_uncommitted_changes'})
        else:
            stale.append({'path': path, 'reason': 'changed_before_start' if current else 'missing_at_start'})
    return {'schema': REPORT_SCHEMA, 'result': 'fail' if violations or stale else 'pass',
            'mode': 'commits' if head is not None else 'worktree', 'start': start,
            'head': tip if head is not None else None, 'selected': scope['selected'],
            'scope_snapshot_head': scope['head'], 'changed_count': len(changed),
            'violations': violations, 'stale_evidence': stale, 'unverifiable': unverifiable,
            'notes': notes, 'limits': LIMITS}


def _text(report):
    lines = ['Scope check: %s (%d changed path%s, %s mode)' % (
        report['result'].upper(), report['changed_count'], '' if report['changed_count'] == 1 else 's', report['mode'])]
    # Paths are untrusted text; JSON quoting keeps control characters out of the terminal.
    for v in report['violations']:
        lines.append('  outside scope (%s, %s): %s' % (v['kind'].replace('_', '-'), v['status'], json.dumps(v['path'])))
    for s in report['stale_evidence']:
        lines.append('  stale scope (%s): %s' % (s['reason'].replace('_', ' '), json.dumps(s['path'])))
    for u in report['unverifiable']:
        lines.append('  not verifiable (%s): %s' % (u['reason'].replace('_', ' '), json.dumps(u['path'])))
    lines += ['  note: ' + note for note in report['notes']]
    if report['stale_evidence']:
        lines.append('  The scope no longer matches the code it was built from. Regenerate it.')
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='repohunter verify-scope',
        description='Check that a change stayed inside a saved agent scope. Read-only. '
                    'Exit 0: in scope. Exit 1: outside scope or stale scope. Exit 2: could not verify.')
    parser.add_argument('--scope', required=True, help='Saved agent scope JSON (repohunter.agent-scope.v1)')
    parser.add_argument('--repo', type=Path, default=Path.cwd(), help='Repository to check (default: current directory)')
    parser.add_argument('--base', help='Commit the change is based on (default: the commit the scope was built at)')
    parser.add_argument('--head', help='Commit holding the change. Without it, the working tree is checked.')
    parser.add_argument('--scope-at-base', action='store_true',
                        help='Read --scope as a repository path from the --base commit, so the change cannot edit it')
    parser.add_argument('--json', action='store_true', help='Print the report as JSON')
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        root = Path(_git(args.repo, 'rev-parse', '--show-toplevel').decode().rstrip('\n'))
        scope_path = None
        if args.scope_at_base:
            if not args.base or not safe_path(args.scope):
                raise CannotVerify('--scope-at-base needs --base and a scope path relative to the repository root.')
            try:
                text = _git(root, 'cat-file', 'blob', '%s:%s' % (_commit(root, args.base), args.scope)).decode()
            except (subprocess.CalledProcessError, UnicodeError):
                raise CannotVerify('Scope file %s is not in the base commit.' % json.dumps(args.scope)) from None
        else:
            try:
                file = Path(args.scope).resolve()
                text = file.read_text(encoding='utf-8')
            except (OSError, UnicodeError):
                raise CannotVerify('Cannot read scope file %s.' % json.dumps(args.scope)) from None
            if root.resolve() in file.parents:
                scope_path = file.relative_to(root.resolve()).as_posix()
        scope = load_scope(text)
        report = verify(root, scope, args.base or scope['head'], args.head, scope_path)
    except (CannotVerify, RepoCommandConfig) as error:
        print('Cannot verify scope: %s' % error, file=sys.stderr)
        return 2
    except (OSError, subprocess.SubprocessError):
        print('Cannot verify scope: not a readable Git checkout.', file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.json else _text(report))
    return 0 if report['result'] == 'pass' else 1


if __name__ == '__main__':
    sys.exit(main())
