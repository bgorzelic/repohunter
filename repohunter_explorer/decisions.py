"""Direct-static decision evidence. Scopes are advisory, never access enforcement."""
def safe_path(path):
    return (isinstance(path, str) and bool(path) and not path.startswith('/')
            and '\\' not in path and not any(ord(c) < 32 for c in path)
            and all(p not in ('', '.', '..') and not p.startswith('-') for p in path.split('/')))


def annotate(graph):
    nodes = {n['id']: n for n in graph['nodes']}
    incoming = {p: set() for p in nodes}
    outgoing = {p: set() for p in nodes}
    mocks, dynamic, value = ({p: set() for p in nodes} for _ in range(3))
    for e in graph['edges']:
        if e['source'] not in nodes or e['target'] not in nodes or e['source'] == e['target']:
            continue
        kind = e.get('kind', 'import')
        if kind == 'mock':  # A module mock replaces the target; it is not an import of it.
            mocks[e['target']].add(e['source'])
            continue
        incoming[e['target']].add(e['source'])
        outgoing[e['source']].add(e['target'])
        if kind == 'dynamic-import':
            dynamic[e['target']].add(e['source'])
        if e.get('type_only') is not True:
            value[e['target']].add(e['source'])
    for path, node in nodes.items():
        mocking = sorted(p for p in mocks[path] if nodes[p]['role'] == 'tests')
        # Direct test evidence needs a runtime-visible import and no module mock of this file.
        tests = sorted(p for p in incoming[path] if nodes[p]['role'] == 'tests'
                       and p in value[path] and p not in mocks[path])
        known = node['analysis'] in ('python-ast', 'typescript-ast')
        node['decisions'] = {
            'importers': sorted(incoming[path]), 'dependencies': sorted(outgoing[path]),
            'direct_tests': tests, 'mocking_tests': mocking,
            'dynamic_importers': sorted(dynamic[path]),
            'type_only_importers': sorted(incoming[path] - value[path]),
            'analysis_known': known,
            'untested_hotspot': bool(incoming[path] and not tests and node['role'] in
                                     ('engine', 'interface', 'tools')) if known else None,
            'changed': node.get('git_status', 'Clean') != 'Clean',
            'imports_changed': any(nodes[p].get('git_status', 'Clean') != 'Clean'
                                   for p in outgoing[path])}


def agent_scope(graph, selected):
    nodes = {n['id']: n for n in graph['nodes']}
    if not safe_path(selected) or selected not in nodes:
        raise ValueError('Select an included safe repository-relative path.')
    node = nodes[selected]
    d = node['decisions']
    writable = [selected, *d['direct_tests']] if node.get('sha256') and d['analysis_known'] else []
    allowed = sorted({p for p in writable if safe_path(p) and nodes[p].get('sha256')})
    neighbors = {selected, *d['importers'], *d['dependencies'], *d['direct_tests'], *d['mocking_tests']}
    readonly = sorted(p for p in neighbors if safe_path(p) and p not in allowed)
    suggestion = None
    for runner in sorted(graph.get('test_runners', []), key=lambda r: len(r['directory']), reverse=True):
        directory = runner['directory']
        prefix = '' if directory == '.' else directory + '/'
        tests = [p for p in d['direct_tests'] if p.startswith(prefix) and safe_path(p)]
        if selected.startswith(prefix) and tests and runner['kind'] == 'vitest':
            suggestion = {'cwd': directory, 'argv': ['npm', 'test', '--',
                          *[p[len(prefix):] for p in tests]], 'basis': 'observed vitest test script',
                          'manifest_sha256': runner['manifest_sha256'], 'executed': False}
            break
    return {'schema': 'repohunter.agent-scope.v1', 'advisory_only': True,
            'selected': selected, 'snapshot': dict(graph['snapshot']),
            'allowed_paths': allowed, 'read_only_paths': readonly,
            'forbidden_paths': ['**/*'], 'rule_order': ['allowed_paths', 'read_only_paths', 'forbidden_paths'],
            'default_access': 'forbidden',
            'path_policy': 'Exact allowed/read-only exceptions first; deny every other path, including unmapped paths.',
            'evidence_hashes': {p: nodes[p].get('sha256') for p in sorted(set(allowed + readonly))},
            'mocking_tests': [p for p in d['mocking_tests'] if safe_path(p)],
            'suggested_test': suggestion,
            'limits': ['Advisory scope, not a sandbox or permission grant. Revalidate snapshot and hashes before editing.',
                       'Direct static declarations only. Unresolved, dynamic and excluded relationships may be missing.',
                       'Direct test imports are not measured coverage. No tests or commands were executed.',
                       'Tests that mock the selected file, or import only its types, are read-only and are not suggested as its tests. A mock may be partial.',
                       'Unread or unanalyzed selections get no automatic writable paths.']}
