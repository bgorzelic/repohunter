"""Prepare isolated local worktrees or observe clean commits against a human-pinned batch."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unicodedata

from . import _git, _isolated_roots, build_map, recheck, refuse_repo_filters, report, verify_scope
from .recheck import Rejected

AGENTS = ('Claude', 'Gemini', 'Viktor', 'ChatGPT', 'Codex', 'Human')
ERRORS = (OSError, subprocess.SubprocessError, verify_scope.CannotVerify, KeyError, TypeError,
          ValueError, RuntimeError, OverflowError)


def _path_key(path: str) -> str:
    # Keep compatibility aliases and decomposed macOS filenames in the same conflict set.
    folded = unicodedata.normalize('NFKC', path).upper().casefold()
    key = unicodedata.normalize('NFC', folded)
    if (not recheck.safe_path(key) or ':' in key or any(part == '.git' or part.endswith(('.', ' '))
                                                         for part in key.split('/'))):
        raise Rejected('Ambiguous scope path.')
    return key


def _load(path: Path, pin: str) -> list:
    if not path.is_file() or not recheck.DIGEST.fullmatch(pin):
        raise Rejected('Expected the original batch and SHA-256 pin.')
    with path.open('rb') as stream:
        raw = stream.read(recheck.PLAN_LIMIT + 1)
    if len(raw) > recheck.PLAN_LIMIT or hashlib.sha256(raw).hexdigest() != pin:
        raise Rejected('Batch exceeds 8 MiB or does not match the original pin.')
    batch = json.loads(raw.decode('utf-8'), object_pairs_hook=recheck._unique)
    if (not isinstance(batch, dict) or set(batch) != {'schema', 'tasks'}
            or batch['schema'] != 'repohunter.batch.v1' or not isinstance(batch['tasks'], list)
            or not 1 <= len(batch['tasks']) <= 4):
        raise Rejected('Expected a batch v1 with one to four tasks.')
    tasks, writes, reads = [], set(), set()
    for item in batch['tasks']:
        if (not isinstance(item, dict) or set(item) != {'agent', 'plan', 'assignment'}
                or item['agent'] not in AGENTS or not isinstance(item['assignment'], str)
                or not item['assignment'].strip() or '\0' in item['assignment']):
            raise Rejected('Invalid task or assignment.')
        plan, scope = recheck._validate(item['plan'])
        allowed = {_path_key(p) for p in scope['allowed']}
        readonly = {_path_key(p) for p in scope['read_only']}
        if (len(allowed) != len(scope['allowed']) or len(readonly) != len(scope['read_only'])
                or allowed & (writes | reads | readonly)
                or readonly & writes):
            raise Rejected('Overlapping write or read-only scopes.')
        writes.update(allowed)
        reads.update(readonly)
        tasks.append((plan, scope, item['agent'], item['assignment'].encode('utf-8')))
    return tasks


def _check_config(root: Path) -> Path:
    if not (root / '.git').exists() or (root / '.git').is_symlink():
        raise Rejected('Expected a local Git root.')
    # A conditional include could activate a filter only on the new branch or worktree.
    keys = _git(root, 'config', '--list', '--no-includes', '--name-only', '-z').lower().split(b'\0')
    if any(k.startswith((b'include.', b'includeif.', b'extensions.partialclone', b'core.worktree'))
           or k.endswith(b'.promisor') for k in keys):
        raise Rejected('Unsafe Git configuration or partial clone.')
    refuse_repo_filters(root)
    if Path(os.fsdecode(_git(root, 'rev-parse', '--show-toplevel').rstrip(b'\n'))) != root:
        raise Rejected('Unexpected Git checkout root.')
    return (root / os.fsdecode(_git(root, 'rev-parse', '--git-common-dir').rstrip(b'\n'))).resolve(strict=True)


def _baseline(root: Path, tasks: list) -> dict:
    base = recheck._clean_head(root)
    if any(scope['head'] != base for _, scope, _, _ in tasks):
        raise Rejected('Keep the original checkout at the approved clean base.')
    graph = build_map(root)
    info = graph['scope']
    if (recheck._clean_head(root) != base or info['parse_errors'] or info['script_structure_only']
            or info['typescript_status']):
        raise Rejected('Baseline changed or analysis incomplete.')
    nodes = {n['id']: n['decisions'] for n in graph['nodes']}
    for plan, scope, _, _ in tasks:
        selected = scope['selected']
        original = graph['agent_scopes'][selected]
        # Wall-clock observation time changes every scan. All other evidence must match.
        original['snapshot']['observed_at'] = plan['scope']['snapshot']['observed_at']
        if (original != plan['scope'] or not nodes[selected]['analysis_known']
                or plan['before'] != {k: len(nodes[selected][k]) for k in recheck.METRICS}
                or plan['typescript_version'] != info['typescript_version']
                or set(plan['files']) != set(nodes) or plan['excluded'] != len(graph['excluded'])
                or plan['unresolved'] != len(graph['unresolved_imports'])
                or verify_scope.verify(root, scope, base, base)['result'] != 'pass'):
            raise Rejected('Scope or baseline differs from the fresh local scan.')
    return graph


def _write(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)


def _prepare(root: Path, out: Path, jobs: list, pin: str) -> None:
    if out.exists() or out.is_symlink():
        raise Rejected('Choose a new external output directory.')
    for _, branch, _ in jobs:
        if _git(root, 'for-each-ref', '--format=%(refname)', 'refs/heads/' + branch):
            raise Rejected('Task branch already exists. Existing work is preserved.')
    out.mkdir(mode=0o700)
    for folder, branch, (_, scope, agent, assignment) in jobs:
        folder.mkdir(mode=0o700)
        _write(folder / 'assignment.md', assignment)
        _git(root, '-c', 'submodule.recurse=false', '-c', 'branch.autoSetupMerge=false',
             'worktree', 'add', '--quiet', '-b', branch, str(folder / 'checkout'), scope['head'])
        print(f'{folder.name} ({agent}) prepared: {folder.name}/checkout and {folder.name}/assignment.md')
    _write(out / 'batch.sha256', pin.encode('ascii'))


def _private(path: Path) -> None:
    if os.name == 'posix':
        info = path.stat()
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise Rejected('Expected private workbench files and directories owned by this user.')


def _checkout(common: Path, folder: Path, branch: str, assignment: bytes) -> str:
    child = folder / 'checkout'
    if (child.resolve(strict=True) != child or not (child / '.git').is_file()
            or _check_config(child) != common
            or _git(child, 'symbolic-ref', 'HEAD').strip() != ('refs/heads/' + branch).encode()):
        raise Rejected('Unexpected task checkout or branch.')
    gitdir = Path(os.fsdecode(_git(child, 'rev-parse', '--absolute-git-dir').rstrip(b'\n')))
    if gitdir.parent != common / 'worktrees' or gitdir.is_symlink():
        raise Rejected('Unexpected worktree registration.')
    backlink = os.fsdecode((gitdir / 'gitdir').read_bytes().rstrip(b'\n'))
    if (gitdir / backlink).resolve(strict=True) != child / '.git':
        raise Rejected('Unexpected worktree registration.')
    _private(folder)
    _match(folder / 'assignment.md', assignment)
    return recheck._clean_head(child)


def _observe(common: Path, folder: Path, branch: str, task: tuple, previous: str) -> str:
    plan, scope, _, assignment = task
    child = folder / 'checkout'
    head = _checkout(common, folder, branch, assignment)
    if head == scope['head']:
        return 'pending (no new commit)'
    target = folder / (head + '.html')
    if target.is_symlink() or target.exists() and not target.is_file():
        raise Rejected('Unexpected report path.')
    status = f'observed {folder.name}/{target.name}'
    if target.exists():
        _private(target)
    if previous.startswith(status) and target.exists():
        return previous
    raw = (json.dumps(plan, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    graph = recheck._rescan(child, plan, scope, hashlib.sha256(raw).hexdigest())
    if graph['recheck']['head'] != head or child.resolve(strict=True) != child:
        raise Rejected('Task checkout changed during analysis.')
    if target.exists():
        return status + ' (existing report preserved, contents unverified)'
    _write(target, report.report_html(graph).encode('utf-8'))
    return status


def _match(path: Path, expected: bytes) -> None:
    _private(path)
    if (path.is_symlink() or not path.is_file() or path.stat().st_size != len(expected)
            or path.read_bytes() != expected):
        raise Rejected('Prepared files differ from the pinned batch.')


def _run(args: argparse.Namespace) -> int:
    pin = args.pin.lower()
    root = args.repo.resolve(strict=True)
    out = args.out.parent.resolve(strict=True) / args.out.name
    tasks = _load(args.batch, pin)
    jobs = [(out / f'task-{i}', f'repohunter-{pin[:16]}-{i}', task)
            for i, task in enumerate(tasks, 1)]
    paths = {root, *(folder / 'checkout' for folder, _, _ in jobs)} - _isolated_roots
    _isolated_roots.update(paths)
    try:
        common = _check_config(root)
        if (out.resolve() != out or out == root or root in out.parents or common in out.parents
                or root in args.batch.resolve().parents or common in args.batch.resolve().parents):
            raise Rejected('Keep the batch and output outside the repository. Avoid symlinks.')
        graph = _baseline(root, tasks)
        if args.control:
            from .control import serve
            return serve(args, graph, root, common, jobs, pin)
        if args.prepare:
            _prepare(root, out, jobs, pin)
            return 0
        print('Static evidence only. Tests and improvement remain unverified.')
        previous = {}
        while True:
            if out.resolve(strict=True) != out or _check_config(root) != common:
                raise Rejected('Unexpected workbench location.')
            _private(out)
            _match(out / 'batch.sha256', pin.encode('ascii'))
            if recheck._clean_head(root) != tasks[0][1]['head']:
                raise Rejected('Original checkout changed.')
            failed = False
            for folder, branch, task in jobs:
                try:
                    status = _observe(common, folder, branch, task, previous.get(branch, ''))
                except Rejected as exc:
                    status = f'rejected: {exc}'
                    failed = True
                except ERRORS:
                    status = 'rejected: unavailable checkout, history or report'
                    failed = True
                if previous.get(branch) != status:
                    print(f'{folder.name} ({task[2]}) {status}', flush=True)
                    previous[branch] = status
            if not args.watch:
                return int(failed)
            time.sleep(5)
    finally:
        _isolated_roots.difference_update(paths)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='repohunter workbench', description=__doc__, allow_abbrev=False)
    parser.add_argument('--repo', type=Path, required=True, help='Original clean Git checkout')
    parser.add_argument('--batch', type=Path, required=True, help='Private batch JSON outside the checkout')
    parser.add_argument('--pin', required=True, help='Original SHA-256 of the exact approved batch bytes')
    parser.add_argument('--out', type=Path, required=True, help='Private workbench directory outside the checkout')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--prepare', action='store_true', help='Create new local branches and worktrees')
    mode.add_argument('--watch', action='store_true', help='Check for clean commits every five seconds until Ctrl-C')
    mode.add_argument('--control', action='store_true', help='Open the local launch panel on a prepared batch')
    parser.add_argument('--agents', type=Path, help='External trusted agent configuration for --control')
    parser.add_argument('--no-open', action='store_true', help='Print the private panel URL instead of opening it')
    try:
        args = parser.parse_args(argv)
        if (args.agents or args.no_open) and not args.control:
            parser.error('--agents and --no-open require --control')
        return _run(args)
    except SystemExit as stop:
        return 2 if stop.code else 0
    except KeyboardInterrupt:
        print('Stopped. Existing work is preserved.')
        return 130
    except Rejected as exc:
        print('Cannot run workbench:', exc, file=sys.stderr)
        return 1
    except ERRORS:
        print('Cannot run workbench: invalid batch, unsafe or unavailable checkout, history or output.', file=sys.stderr)
        return 2
