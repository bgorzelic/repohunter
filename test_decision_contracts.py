"""Contract tests for decision evidence and advisory scopes (repohunter_explorer.decisions)."""
import unittest

from repohunter_explorer.decisions import agent_scope, annotate


def node(path, role, analysis='typescript-ast', sha256='a' * 64):
    return {'id': path, 'role': role, 'analysis': analysis, 'sha256': sha256, 'git_status': 'Clean'}


def graph(nodes, edges, runners=()):
    return {'nodes': nodes, 'edges': [{'source': s, 'target': t} for s, t in edges],
            'snapshot': {'head': 'fixture', 'digest': 'bytes'}, 'test_runners': list(runners)}


class ScopeEvidence(unittest.TestCase):
    def test_structure_only_selection_gets_no_writable_paths_even_when_hashed(self):
        g = graph([node('view.tsx', 'interface', analysis='structure-only'),
                   node('view.test.tsx', 'tests')], [('view.test.tsx', 'view.tsx')])
        annotate(g)
        scope = agent_scope(g, 'view.tsx')
        self.assertEqual([], scope['allowed_paths'])
        self.assertEqual(['view.test.tsx', 'view.tsx'], scope['read_only_paths'])
        self.assertIsNone(g['nodes'][0]['decisions']['untested_hotspot'])

    def test_unhashed_direct_test_is_evidence_but_read_only(self):
        g = graph([node('engine.ts', 'engine'), node('engine.test.ts', 'tests', sha256=None)],
                  [('engine.test.ts', 'engine.ts')])
        annotate(g)
        self.assertEqual(['engine.test.ts'], g['nodes'][0]['decisions']['direct_tests'])
        scope = agent_scope(g, 'engine.ts')
        self.assertEqual(['engine.ts'], scope['allowed_paths'])
        self.assertEqual(['engine.test.ts'], scope['read_only_paths'])
        self.assertEqual({'engine.ts': 'a' * 64, 'engine.test.ts': None}, scope['evidence_hashes'])
        scope['snapshot']['head'] = 'edited'
        self.assertEqual('fixture', g['snapshot']['head'], 'scope must copy the snapshot')

    def test_self_and_dangling_edges_are_ignored(self):
        g = graph([node('engine.ts', 'engine'), node('engine.test.ts', 'tests')],
                  [('engine.ts', 'engine.ts'), ('engine.test.ts', 'engine.test.ts'),
                   ('missing.test.ts', 'engine.ts'), ('engine.ts', 'missing.ts')])
        annotate(g)
        d = g['nodes'][0]['decisions']
        self.assertEqual(([], [], []), (d['importers'], d['dependencies'], d['direct_tests']))
        self.assertFalse(d['untested_hotspot'], 'a file nobody imports is not a hotspot')
        self.assertEqual(['engine.ts'], agent_scope(g, 'engine.ts')['allowed_paths'])


class TestSuggestion(unittest.TestCase):
    def fixture(self, runners):
        g = graph([node('packages/app/src/a.ts', 'engine'), node('packages/app/src/a.test.ts', 'tests'),
                   node('packages/app2/b.ts', 'engine'), node('packages/app2/b.test.ts', 'tests')],
                  [('packages/app/src/a.test.ts', 'packages/app/src/a.ts'),
                   ('packages/app2/b.test.ts', 'packages/app2/b.ts'),
                   # A test inside the runner directory that imports a file outside it.
                   ('packages/app/src/a.test.ts', 'packages/app2/b.ts')],
                  [{'directory': d, 'kind': k, 'manifest_sha256': 'c' * 64} for d, k in runners])
        annotate(g)
        return g

    def test_deepest_vitest_runner_wins_and_argv_is_relative_to_it(self):
        g = self.fixture([('.', 'vitest'), ('packages/app', 'vitest')])
        s = agent_scope(g, 'packages/app/src/a.ts')['suggested_test']
        self.assertEqual('packages/app', s['cwd'])
        self.assertEqual(['npm', 'test', '--', 'src/a.test.ts'], s['argv'])
        self.assertFalse(s['executed'])

    def test_no_suggestion_for_non_vitest_or_sibling_prefix_runner(self):
        self.assertIsNone(agent_scope(self.fixture([('packages/app', 'jest')]),
                                      'packages/app/src/a.ts')['suggested_test'])
        # b.ts is outside packages/app ('app' is only a string prefix of 'app2'), even though one of
        # its direct tests lives there: the selection itself must be under the runner directory.
        self.assertIsNone(agent_scope(self.fixture([('packages/app', 'vitest')]),
                                      'packages/app2/b.ts')['suggested_test'])


if __name__ == '__main__':
    unittest.main()
