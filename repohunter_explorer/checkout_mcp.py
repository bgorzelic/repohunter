"""Read-only MCP for one operator-selected checkout. No repository argument is accepted."""
import json
from pathlib import Path
import secrets
from threading import Lock

from . import _REPO_SCOPES, RepoCommandConfig, _git, _isolated_roots, build_map, refuse_repo_filters
from .decisions import agent_scope
from .mcp_tools import DEFINITIONS, PATH, _blast, _provenance, schema, valid_args
from .verify_scope import load_scope, verify


def _refuse_remote_commands(root):
    """A repo can name the program git runs to fetch (partial clones, ssh, credentials). Refuse those entries."""
    fields = _git(root, 'config', '--list', '--includes', '--show-scope', '--name-only', '-z').decode(errors='replace').split('\0')
    for scope, key in zip(fields[0::2], fields[1::2]):
        lowered, last = key.lower(), key.lower().rsplit('.', 1)[-1]
        if scope in _REPO_SCOPES and ((lowered.startswith('remote.') and last in ('uploadpack', 'receivepack', 'promisor'))
                                      or lowered in ('extensions.partialclone', 'core.sshcommand', 'core.gitproxy', 'core.askpass')
                                      or (lowered.startswith('credential.') and last == 'helper')):
            raise RepoCommandConfig('unsafe remote command configuration')


def _identity(root):
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError('invalid root')
    git = root / '.git'
    if git.is_symlink() or not (git.is_dir() or git.is_file()):
        raise ValueError('no Git checkout')
    if Path(_git(root, 'rev-parse', '--show-toplevel').decode().rstrip('\n')) != root:
        raise ValueError('unexpected repository')
    gitdir = Path(_git(root, 'rev-parse', '--absolute-git-dir').decode().rstrip('\n')).resolve(strict=True)
    common = (root / _git(root, 'rev-parse', '--git-common-dir').decode().rstrip('\n')).resolve(strict=True)
    if git.is_file():
        # Linked worktrees have a reciprocal pointer from their Git metadata.
        backlink = gitdir / 'gitdir'
        if (gitdir.parent != common / 'worktrees' or backlink.is_symlink()
                or Path(backlink.read_text().rstrip('\n')).resolve(strict=True) != git):
            raise ValueError('unrecognized linked worktree')
    elif gitdir != git or common != git:
        raise ValueError('unexpected Git directory')
    objects = common / 'objects'
    alternates = objects / 'info' / 'alternates'
    if (objects.is_symlink() or alternates.parent.is_symlink()
            or alternates.is_symlink() or alternates.exists()):
        raise RepoCommandConfig('external object store')
    refuse_repo_filters(root)
    _refuse_remote_commands(root)
    return [(s.st_dev, s.st_ino) for s in (root.stat(), git.stat(), gitdir.stat(), common.stat())]


_session_start = Lock()


def checkout_skills(path):
    if not Path(path).is_absolute():
        raise ValueError('absolute root required')
    root = Path(path).resolve(strict=True)
    # A failed setup may only undo its own registration, even for concurrent callers.
    with _session_start:
        already_isolated = root in _isolated_roots
        _isolated_roots.add(root)
        try:
            identity = _identity(root)
        except Exception:
            if not already_isolated:
                _isolated_roots.discard(root)
            raise

    # One process serves one checkout. Store the original scope, never a client-edited copy.
    scopes = {}
    definitions = {
        'get_blast_radius': ('Read current direct or transitive static imports in the selected checkout.',
                             DEFINITIONS['get_blast_radius'][1]),
        'agent_scope': ('Save an advisory scope in this session before editing. Returns a scope_id.',
                        schema({'file_path': PATH}, ['file_path'])),
        'verify_scope': ('Compare current changes against a scope issued by this session.',
                         {'type': 'object', 'additionalProperties': False, 'required': ['scope_id'],
                          'properties': {'scope_id': {'type': 'string', 'pattern': '^[0-9a-f]{32}$'}}}),
    }

    def bind(name):
        def call(args):
            if not valid_args(args, definitions[name][1]):
                return {'error': 'invalid_arguments'}
            # Re-check root identity and unsafe Git config (filters etc.) on every call.
            try:
                current = _identity(root)
            except RepoCommandConfig:
                return {'error': 'unsafe_git_config'}
            if current != identity:
                return {'error': 'checkout_changed'}
            if name == 'verify_scope':
                scope = scopes.get(args['scope_id'])
                if not scope:
                    return {'error': 'unknown_scope'}
                report = verify(root, scope, scope['head'])
                report['scope_id'] = args['scope_id']
                return report
            graph = build_map(root)
            provenance = _provenance(graph)
            provenance['freshness_check'] = 'checkout_at_request'
            provenance['caveats'] = [
                'Map pins apply to this request. Check the saved scope again after editing.'
                if line.startswith('HEAD/digest checks') else line for line in provenance['caveats']
            ]
            if (args.get('expected_head', provenance['head']) != provenance['head']
                    or args.get('expected_digest', provenance['map_hash']) != provenance['map_hash']):
                return {'error': 'stale_snapshot', 'provenance': provenance}
            path = args['file_path']
            if name == 'get_blast_radius':
                result = _blast(graph, args)
            else:
                if path not in graph['agent_scopes']:
                    return {'error': 'not_in_snapshot', 'provenance': provenance}
                result = agent_scope(graph, path)
                handle = secrets.token_hex(16)
                if len(scopes) >= 32:
                    scopes.pop(next(iter(scopes)))
                scopes[handle] = load_scope(json.dumps(result))
                result['scope_id'] = handle
            return {**result, 'provenance': provenance}
        return call

    return {name: (bind(name), *definition) for name, definition in definitions.items()}
