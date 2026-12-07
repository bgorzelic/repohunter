"""Direct-static evidence and advisory scope regression tests."""
import unittest
import importlib
import importlib.util


def graph_fixture():
    nodes = [{'id': p, 'role': r, 'analysis': a, 'sha256': 'a'*64, 'git_status': status}
             for p, r, a, status in [
                 ('engine.ts', 'engine', 'typescript-ast', 'Modified'),
                 ('consumer.ts', 'engine', 'typescript-ast', 'Clean'),
                 ('test_engine.ts', 'tests', 'typescript-ast', 'Clean'),
                 ('dependency.ts', 'tools', 'typescript-ast', 'Clean'),
                 ('view.tsx', 'interface', 'structure-only', 'Clean')]]
    return {'nodes': nodes, 'edges': [
        {'source': 'consumer.ts', 'target': 'engine.ts'},
        {'source': 'consumer.ts', 'target': 'engine.ts'},
        {'source': 'test_engine.ts', 'target': 'engine.ts'},
        {'source': 'engine.ts', 'target': 'dependency.ts'},
        {'source': 'dependency.ts', 'target': 'engine.ts'},
    ], 'snapshot': {'head': 'fixture', 'digest': 'bytes', 'observed_at': '2026-12-06'},
        'test_runners': []}


class Decisions(unittest.TestCase):
    def setUp(self):
        global decisions
        self.assertIsNotNone(importlib.util.find_spec('repohunter_explorer.decisions'),
                             'decision evidence module must exist')
        decisions = importlib.import_module('repohunter_explorer.decisions')

    def test_deduplicated_direction_and_direct_test_evidence(self):
        graph = graph_fixture()
        decisions.annotate(graph)
        d = graph['nodes'][0]['decisions']
        self.assertEqual(['consumer.ts', 'dependency.ts', 'test_engine.ts'], d['importers'])
        self.assertEqual(['dependency.ts'], d['dependencies'])
        self.assertEqual(['test_engine.ts'], d['direct_tests'])
        self.assertFalse(d['untested_hotspot'])
        self.assertTrue(graph['nodes'][3]['decisions']['untested_hotspot'])
        self.assertIsNone(graph['nodes'][4]['decisions']['untested_hotspot'])

    def test_mocking_and_type_only_tests_are_not_direct_test_evidence(self):
        graph = graph_fixture()
        graph['nodes'] += [{'id': p, 'role': 'tests', 'analysis': 'typescript-ast', 'sha256': 'b'*64,
                            'git_status': 'Clean'} for p in ('mock.test.ts', 'types.test.ts', 'only_mock.test.ts')]
        graph['edges'] += [
            {'source': 'mock.test.ts', 'target': 'engine.ts', 'kind': 'import'},
            {'source': 'mock.test.ts', 'target': 'engine.ts', 'kind': 'mock'},
            {'source': 'types.test.ts', 'target': 'engine.ts', 'kind': 'import', 'type_only': True},
            {'source': 'only_mock.test.ts', 'target': 'engine.ts', 'kind': 'mock'},
            {'source': 'view.tsx', 'target': 'engine.ts', 'kind': 'dynamic-import'}]
        decisions.annotate(graph)
        d = graph['nodes'][0]['decisions']
        self.assertEqual(['test_engine.ts'], d['direct_tests'])
        self.assertEqual(['mock.test.ts', 'only_mock.test.ts'], d['mocking_tests'])
        self.assertEqual(['types.test.ts'], d['type_only_importers'])
        self.assertEqual(['view.tsx'], d['dynamic_importers'])
        self.assertNotIn('only_mock.test.ts', d['importers'])
        self.assertIn('view.tsx', d['importers'])
        scope = decisions.agent_scope(graph, 'engine.ts')
        self.assertEqual(['engine.ts', 'test_engine.ts'], scope['allowed_paths'])
        for path in ('mock.test.ts', 'only_mock.test.ts', 'types.test.ts', 'view.tsx'):
            self.assertIn(path, scope['read_only_paths'])
        self.assertEqual(['mock.test.ts', 'only_mock.test.ts'], scope['mocking_tests'])
        graph['edges'] = [e for e in graph['edges'] if e['source'] != 'test_engine.ts']
        decisions.annotate(graph)
        self.assertTrue(graph['nodes'][0]['decisions']['untested_hotspot'])

    def test_diff_marks_changed_files_and_direct_importers_not_transitive(self):
        graph = graph_fixture()
        decisions.annotate(graph)
        self.assertTrue(graph['nodes'][0]['decisions']['changed'])
        self.assertTrue(graph['nodes'][1]['decisions']['imports_changed'])
        self.assertTrue(graph['nodes'][2]['decisions']['imports_changed'])
        self.assertFalse(graph['nodes'][4]['decisions']['imports_changed'])

    def test_scope_writes_selected_and_direct_tests_only(self):
        graph = graph_fixture()
        decisions.annotate(graph)
        scope = decisions.agent_scope(graph, 'engine.ts')
        self.assertEqual(['engine.ts', 'test_engine.ts'], scope['allowed_paths'])
        self.assertEqual(['consumer.ts', 'dependency.ts'], scope['read_only_paths'])
        self.assertEqual('forbidden', scope['default_access'])
        self.assertTrue(scope['advisory_only'])
        self.assertEqual('bytes', scope['snapshot']['digest'])
        self.assertIsNone(scope['suggested_test'])

    def test_scope_rejects_unsafe_paths_and_does_not_authorize_unread_files(self):
        graph = graph_fixture()
        decisions.annotate(graph)
        with self.assertRaises(ValueError):
            decisions.agent_scope(graph, '../outside')
        graph['nodes'][0]['sha256'] = None
        scope = decisions.agent_scope(graph, 'engine.ts')
        self.assertEqual([], scope['allowed_paths'])
        self.assertIn('engine.ts', scope['read_only_paths'])

    def test_npm_test_suggestion_is_bound_to_observed_runner_and_direct_tests(self):
        graph = graph_fixture()
        graph['test_runners'] = [{'directory': '.', 'kind': 'vitest', 'manifest_sha256': 'b'*64}]
        decisions.annotate(graph)
        scope = decisions.agent_scope(graph, 'engine.ts')
        self.assertEqual(['npm', 'test', '--', 'test_engine.ts'], scope['suggested_test']['argv'])
        self.assertEqual('.', scope['suggested_test']['cwd'])


class WorkingTree(unittest.TestCase):
    def setUp(self):
        from test_explorer import Explorer
        self.fixture = Explorer()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)

    def test_modified_staged_and_untracked_metadata_are_distinguished(self):
        f = self.fixture
        f.write('engine.py', 'def evaluate(): return 2\n')
        f.git('add', 'engine.py')
        f.write('new.ts', 'PRIVATE_BODY_NOT_TO_READ')
        f.write('ignored.py', 'IGNORED_BODY')
        g = f.graph()
        n = {x['id']: x for x in g['nodes']}
        self.assertEqual('Modified', n['engine.py'].get('git_status'))
        self.assertEqual('Untracked', n.get('new.ts', {}).get('git_status'))
        self.assertIsNone(n['new.ts']['sha256'])
        self.assertEqual('untracked-metadata', n['new.ts']['analysis'])
        self.assertNotIn('ignored.py', n)
        self.assertNotIn('PRIVATE_BODY_NOT_TO_READ', str(g))

    def test_rename_status_consumes_original_path_without_creating_phantom_nodes(self):
        f = self.fixture
        f.git('mv', 'engine.py', 'renamed.py')
        g = f.graph()
        n = {x['id']: x for x in g['nodes']}
        self.assertNotIn('engine.py', n)
        self.assertEqual('Modified', n['renamed.py'].get('git_status'))


if __name__ == '__main__':
    unittest.main()
