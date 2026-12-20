"""Frozen local-snapshot MCP tools. No target reads, execution or network calls."""
import json
from pathlib import Path
import re

from .decisions import annotate, agent_scope, safe_path

ROLES = {'Engine': 'engine', 'Interface': 'interface', 'Tools': 'tools',
         'Configuration': 'config', 'Documentation': 'docs', 'Tests': 'tests'}
CAVEATS = [
    'Static declarations only; not runtime calls, measured coverage, or test execution.',
    'Aliases, package exports, dynamic imports and HTML/CSS/shell wiring may be unresolved.',
    'HEAD/digest checks compare only to this loaded snapshot, not the live checkout. Refresh independently before edits.',
    'Scopes and worktree briefs are advisory, not permission grants or filesystem enforcement.',
    'Source bodies are not returned; paths and identifiers can still be sensitive. Snapshots are not signed attestations.',
]
LEGACY_DIGEST = ('This map uses digest version 1, which covers file bytes only, not edges or the parser. '
                 'Rebuild it before relying on a digest pin.')
PIN = {'expected_head': {'type': 'string', 'pattern': '^(?:[0-9a-f]{40}|[0-9a-f]{64})$'},
       'expected_digest': {'type': 'string', 'pattern': '^[0-9a-f]{64}$'}}
PATH = {'type': 'string', 'minLength': 1, 'maxLength': 4096}


def schema(properties, required=()):
    return {'type': 'object', 'properties': {**properties, **PIN},
            'required': list(required), 'additionalProperties': False}


DEFINITIONS = {
    'get_blast_radius': ('Bounded 1–3 hop static importers/dependencies from a frozen local map, not runtime calls.',
        schema({'file_path': PATH, 'depth': {'type': 'integer', 'minimum': 1, 'maximum': 3, 'default': 1}}, ['file_path'])),
    'list_untested_buildings': ('Known AST files with no direct test import; not proof of absent tests or coverage.',
        schema({'roles': {'type': 'array', 'items': {'type': 'string', 'enum': list(ROLES)[:-1]},
                          'default': ['Engine', 'Interface', 'Tools']},
                'min_lines': {'type': 'integer', 'minimum': 1, 'maximum': 10_000_000, 'default': 50},
                'require_incoming_importers': {'type': 'boolean', 'default': False}})),
    'get_snapshot_gaps': ('Recorded exclusions and partial analysis. Ignored paths are not enumerated; no binary detection claim.',
        schema({'reason_filter': {'type': 'string', 'enum': ['all', 'scope_excluded', 'read_limit',
                'structure_only', 'parser_unavailable', 'unsupported_extension', 'parser_error', 'untracked_metadata'], 'default': 'all'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': 200, 'default': 50}})),
    'export_worktree_brief': ('Advisory exact-path scope with source hashes and default deny. Does not create or enforce a worktree.',
        schema({'target_path': PATH, 'branch_name': {'type': 'string', 'minLength': 1, 'maxLength': 160,
                'pattern': '^[a-zA-Z0-9._/-]+$'},
                'include_direct_importers_readonly': {'type': 'boolean', 'default': True}}, ['target_path'])),
}


def _provenance(graph):
    snapshot = graph.get('snapshot', {})
    version = snapshot.get('digest_version', 1)
    return {'head': snapshot.get('head'), 'map_hash': snapshot.get('digest'),
            'map_hash_version': version, 'observed_at': snapshot.get('observed_at'),
            'includes_local_changes': snapshot.get('state') != 'clean',
            'excluded_count': len(graph.get('excluded', [])),
            'ts_js_enabled': bool(graph.get('scope', {}).get('typescript_version')),
            'freshness_check': 'loaded_snapshot_only',
            'caveats': list(CAVEATS) + ([LEGACY_DIGEST] if version == 1 else [])}


def failure(graph, code):
    return {'error': code, 'message': {
        'snapshot_unavailable': 'No valid local map was loaded. Configure REPOHUNTER_SNAPSHOT and restart.',
        'invalid_arguments': 'Arguments do not match the local tool schema or safe path/ref policy.',
        'stale_snapshot': 'Expected HEAD or digest differs from the loaded map. Refresh and review before acting.',
        'not_in_snapshot': 'Target is absent or excluded from this snapshot.',
        'tool_failed': 'Local tool could not complete. No target action was taken.',
        'unknown_tool': 'Only the configured local snapshot tools are available in this mode.',
    }[code], 'provenance': _provenance(graph)}


def _valid_value(value, definition):
    kind = definition['type']
    if kind == 'integer':
        return type(value) is int and definition.get('minimum', 0) <= value <= definition.get('maximum', 10_000_000)
    if kind == 'boolean':
        return type(value) is bool
    if kind == 'array':
        return isinstance(value, list) and len(value) <= 6 and all(_valid_value(v, definition['items']) for v in value)
    return (isinstance(value, str) and definition.get('minLength', 0) <= len(value) <= definition.get('maxLength', 4096)
            and ('enum' not in definition or value in definition['enum'])
            and ('pattern' not in definition or re.fullmatch(definition['pattern'], value) is not None))


def _load(path):
    target = Path(path)
    if target.stat().st_size > 32_000_000:
        raise ValueError('snapshot limit')
    raw = json.loads(target.read_bytes())
    if raw.get('schema') != 'repohunter.map.v1' or len(raw['nodes']) > 2000 or len(raw['edges']) > 100_000:
        raise ValueError('snapshot schema')
    pin = raw['snapshot']
    if not re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', pin['head']) or not re.fullmatch(r'[0-9a-f]{64}', pin['digest']):
        raise ValueError('snapshot pin')
    from datetime import datetime
    datetime.fromisoformat(pin['observed_at'])
    if pin['state'] not in ('clean', 'modified'):
        raise ValueError('snapshot state')
    version = pin.get('digest_version', 1)  # absent in maps built before edges and parser were hashed
    if type(version) is not int or version not in (1, 2) or (version == 2 and not re.fullmatch(r'[0-9a-f]{64}', str(pin.get('analyzer')))):
        raise ValueError('snapshot digest version')
    graph = {'schema': raw['schema'], 'snapshot': {k: pin[k] for k in ('head', 'digest', 'observed_at', 'state')},
             'nodes': [], 'edges': [], 'excluded': [], 'scope': {}, 'test_runners': []}
    graph['snapshot']['digest_version'] = version
    ids = set()
    for n in raw['nodes']:
        if not safe_path(n['id']) or n['id'] in ids or n['role'] not in ROLES.values():
            raise ValueError('snapshot path')
        if type(n['lines']) is not int or not 0 <= n['lines'] <= 10_000_000:
            raise ValueError('snapshot lines')
        if n.get('sha256') is not None and not re.fullmatch(r'[0-9a-f]{64}', n['sha256']):
            raise ValueError('snapshot hash')
        if n['analysis'] not in ('python-ast', 'typescript-ast', 'structure-only', 'parse-error', 'untracked-metadata'):
            raise ValueError('snapshot analysis')
        status = n.get('git_status', 'Modified' if n.get('modified') else 'Clean')
        if status not in ('Clean', 'Modified', 'Untracked'):
            raise ValueError('snapshot status')
        ids.add(n['id'])
        graph['nodes'].append({k: n.get(k) for k in ('id', 'role', 'lines', 'sha256', 'analysis')})
        graph['nodes'][-1]['git_status'] = status
    for e in raw['edges']:
        if e['source'] not in ids or e['target'] not in ids:
            raise ValueError('snapshot edge')
        if (type(e.get('line')) is not int or e['line'] < 1 or
                e.get('kind') not in ('import', 're-export', 'dynamic-import', 'require', 'mock') or
                e.get('evidence') not in ('python-ast', 'typescript-ast')):
            raise ValueError('snapshot edge evidence')
        graph['edges'].append({k: e[k] for k in ('source', 'target', 'line', 'kind', 'evidence')})
        if e.get('type_only') is True:
            graph['edges'][-1]['type_only'] = True
    for e in raw.get('excluded', []):
        if isinstance(e.get('path'), str) and isinstance(e.get('reason'), str):
            graph['excluded'].append({'path': e['path'], 'reason': e['reason']})
    version = raw.get('scope', {}).get('typescript_version')
    graph['scope']['typescript_version'] = version if isinstance(version, str) and re.fullmatch(r'\d+\.\d+\.\d+(?:[-.\w]*)?', version) else None
    for runner in raw.get('test_runners', []):
        if (runner.get('kind') == 'vitest' and (runner.get('directory') == '.' or safe_path(runner.get('directory')))
                and re.fullmatch(r'[0-9a-f]{64}', runner.get('manifest_sha256', ''))):
            graph['test_runners'].append({k: runner[k] for k in ('directory', 'kind', 'manifest_sha256')})
    annotate(graph)  # Never trust imported decision/scope fields; recompute from the normalized graph.
    return graph


def _meta(node):
    return {'file_path': node['id'], 'role': next(k for k, v in ROLES.items() if v == node['role']),
            'lines': node['lines'], 'sha256': node['sha256'], 'git_status': node['git_status']}


def _blast(graph, args):
    nodes = {n['id']: n for n in graph['nodes']}
    path, depth = args['file_path'], args.get('depth', 1)
    if path not in nodes:
        return failure(graph, 'not_in_snapshot')
    def walk(direction):
        seen, frontier, results = {path}, [path], []
        for hop in range(1, depth + 1):
            following = sorted({p for cur in frontier for p in nodes[cur]['decisions'][direction]} - seen)
            results.extend({**_meta(nodes[p]), 'hop': hop} for p in following)
            seen.update(following)
            frontier = following
        return results
    upstream, downstream = walk('importers'), walk('dependencies')
    neighborhood = {path, *[n['file_path'] for n in upstream], *[n['file_path'] for n in downstream]}
    return {'target': _meta(nodes[path]), 'depth': depth,
            'upstream_static_importers': upstream, 'downstream_static_imports': downstream,
            'static_test_importers': [n['file_path'] for n in upstream if n['role'] == 'Tests'],
            'direct_test_importers': nodes[path]['decisions']['direct_tests'],
            'mocking_test_files': nodes[path]['decisions']['mocking_tests'],
            'dynamic_importers': nodes[path]['decisions']['dynamic_importers'],
            'type_only_importers': nodes[path]['decisions']['type_only_importers'],
            'declaration_evidence': [dict(e) for e in graph['edges'] if e['source'] in neighborhood and e['target'] in neighborhood],
            'provenance': _provenance(graph)}


def _untested(graph, args):
    roles = {ROLES[r] for r in args.get('roles', ['Engine', 'Interface', 'Tools'])}
    nodes = {n['id']: n for n in graph['nodes']}
    candidates = []
    for n in nodes.values():
        d = n['decisions']
        if n['role'] not in roles or not d['analysis_known'] or n['lines'] < args.get('min_lines', 50) or d['direct_tests']:
            continue
        incoming = sum(nodes[p]['role'] != 'tests' for p in d['importers'])
        if args.get('require_incoming_importers', False) and not incoming:
            continue
        candidates.append({**_meta(n), 'non_test_static_importers': incoming})
    candidates.sort(key=lambda n: (-n['non_test_static_importers'], -n['lines'], n['file_path']))
    return {'count': len(candidates), 'buildings': candidates,
            'unknown_analysis_count': sum(not n['decisions']['analysis_known'] for n in nodes.values()),
            'provenance': _provenance(graph)}


def _gaps(graph, args):
    from . import EXTENSIONS, SCRIPT_EXTENSIONS
    rows = []
    for e in graph['excluded']:
        category = ('read_limit' if e['reason'] in ('size-limit', 'file-count-limit') else
                    'unsupported_extension' if Path(e['path']).suffix not in EXTENSIONS
                    and e['reason'] == 'outside-public-text-scope' else 'scope_excluded')
        rows.append({'file_path': e['path'], 'reason': category, 'recorded_reason': e['reason']})
    for n in graph['nodes']:
        category = ('parser_error' if n['analysis'] == 'parse-error' else
                    'untracked_metadata' if n['analysis'] == 'untracked-metadata' else
                    'parser_unavailable' if n['analysis'] == 'structure-only' and Path(n['id']).suffix in SCRIPT_EXTENSIONS else
                    'structure_only' if n['analysis'] == 'structure-only' else None)
        if category:
            rows.append({'file_path': n['id'], 'reason': category})
    from collections import Counter
    selected = [e for e in rows if args.get('reason_filter', 'all') in ('all', e['reason'])]
    limit = args.get('limit', 50)
    return {'excluded_count': len(graph['excluded']), 'total_excluded_or_partial': len(rows),
            'counts_by_reason': dict(Counter(e['reason'] for e in rows)), 'matching_count': len(selected),
            'sample_entries': selected[:limit], 'truncated': len(selected) > limit,
            'parser_status': {'python_ast': 'observed' if any(n['analysis']=='python-ast' for n in graph['nodes']) else 'not_observed',
                              'typescript_javascript_ast': 'observed' if any(n['analysis']=='typescript-ast' for n in graph['nodes']) else 'not_observed',
                              'compiler_version': graph['scope']['typescript_version']},
            'ignored_paths_enumerated': False, 'provenance': _provenance(graph)}


def _brief(graph, args):
    path = args['target_path']
    if path not in {n['id'] for n in graph['nodes']}:
        return failure(graph, 'not_in_snapshot')
    scope = agent_scope(graph, path)
    branch = args.get('branch_name') or 'agent/' + re.sub(r'[^a-zA-Z0-9_-]', '-', path)[:100].strip('-')
    if ('..' in branch or '@{' in branch or '//' in branch or branch.startswith(('/', '.', '-'))
            or branch.endswith(('/', '.')) or any(p.endswith('.lock') or p.startswith('.') for p in branch.split('/'))):
        return failure(graph, 'invalid_arguments')
    if not args.get('include_direct_importers_readonly', True):
        node = next(n for n in graph['nodes'] if n['id'] == path)
        keep = set(node['decisions']['dependencies']) | {path}
        scope['read_only_paths'] = [p for p in scope['read_only_paths'] if p in keep]
        scope['evidence_hashes'] = {p: h for p, h in scope['evidence_hashes'].items()
                                    if p in scope['allowed_paths'] or p in scope['read_only_paths']}
    scope.update(worktree_branch=branch, snapshot_pin={'head': graph['snapshot']['head'],
                 'map_hash': graph['snapshot']['digest'], 'target_sha256': scope['evidence_hashes'].get(path)},
                 provenance=_provenance(graph))
    return scope


def valid_args(args, definition):
    return not (not isinstance(args, dict) or set(args) - set(definition['properties'])
                or any(k not in args for k in definition['required'])
                or any(not _valid_value(v, definition['properties'][k]) for k, v in args.items())
                or any(k in args and not safe_path(args[k]) for k in ('file_path', 'target_path')))


def local_skills(path):
    try:
        graph = _load(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        graph = {}
    handlers = {'get_blast_radius': _blast, 'list_untested_buildings': _untested,
                'get_snapshot_gaps': _gaps, 'export_worktree_brief': _brief}
    def bind(name):
        def call(args):
            if not graph:
                return failure(graph, 'snapshot_unavailable')
            definition = DEFINITIONS[name][1]
            if not valid_args(args, definition):
                return failure(graph, 'invalid_arguments')
            if ((args.get('expected_head') and args['expected_head'] != graph['snapshot']['head'])
                    or (args.get('expected_digest') and args['expected_digest'] != graph['snapshot']['digest'])):
                return failure(graph, 'stale_snapshot')
            try:
                return handlers[name](graph, args)
            except Exception:
                return failure(graph, 'tool_failed')
        return call
    return {name: (bind(name), description, definition) for name, (description, definition) in DEFINITIONS.items()}
