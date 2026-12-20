"""Local-only MCP contracts: frozen evidence, bounded traversal, safe errors."""
import importlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_explorer_decisions import graph_fixture


class LocalMCP(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('repohunter_explorer.mcp_tools'),
                             'local snapshot MCP tools must exist')
        self.module = importlib.import_module('repohunter_explorer.mcp_tools')
        self.g = graph_fixture()
        self.g['schema'] = 'repohunter.map.v1'
        self.g['snapshot'] = {'head': 'a'*40, 'digest': 'b'*64, 'state': 'modified',
                              'observed_at': '2026-12-06T21:00:00+00:00'}
        self.g['scope'] = {'typescript_version': '5.9.3', 'script_structure_only': 0}
        self.g['excluded'] = [{'path': 'kernel.rs', 'reason': 'outside-public-text-scope'}]
        for n in self.g['nodes']:
            n['lines'] = 120
        for e in self.g['edges']:
            e.update(line=1, kind='import', evidence='typescript-ast')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'map.json'
        self.path.write_text(json.dumps(self.g))
        self.skills = self.module.local_skills(self.path)

    def call(self, tool, args):
        return self.skills[tool][0](args)

    def test_blast_cycles_dedup_and_stale_digest_errors(self):
        out = self.call('get_blast_radius', {'file_path': 'engine.ts', 'depth': 3})
        paths = [n['file_path'] for n in out['upstream_static_importers']]
        self.assertEqual(3, len(paths))
        self.assertNotIn('engine.ts', paths)
        error = self.call('get_blast_radius', {'file_path': 'engine.ts', 'expected_digest': 'c'*64})
        self.assertEqual('stale_snapshot', error['error'])
        self.assertEqual('loaded_snapshot_only', error['provenance']['freshness_check'])

    def test_legacy_digest_is_labelled_and_malformed_versions_are_refused(self):
        out = self.call('get_blast_radius', {'file_path': 'engine.ts', 'expected_digest': 'b'*64})
        self.assertEqual(1, out['provenance']['map_hash_version'])
        self.assertTrue(any('digest version 1' in c for c in out['provenance']['caveats']))
        self.g['snapshot'].update(digest_version=2, analyzer='d'*64)
        self.path.write_text(json.dumps(self.g))
        out = self.module.local_skills(self.path)['get_blast_radius'][0]({'file_path': 'engine.ts'})
        self.assertEqual(2, out['provenance']['map_hash_version'])
        self.assertFalse(any('digest version 1' in c for c in out['provenance']['caveats']))
        for bad in ({'digest_version': 2, 'analyzer': None}, {'digest_version': 3}, {'digest_version': True}):
            self.g['snapshot'] = {**self.g['snapshot'], 'analyzer': 'd'*64, **bad}
            self.path.write_text(json.dumps(self.g))
            out = self.module.local_skills(self.path)['get_blast_radius'][0]({'file_path': 'engine.ts'})
            self.assertEqual('snapshot_unavailable', out['error'], bad)

    def test_mock_dynamic_and_type_only_kinds_load_and_stay_separate(self):
        self.g['nodes'].append({'id': 'mock.test.ts', 'role': 'tests', 'analysis': 'typescript-ast',
                                'sha256': 'c'*64, 'git_status': 'Clean', 'lines': 120})
        self.g['edges'] += [
            {'source': 'mock.test.ts', 'target': 'engine.ts', 'line': 2, 'kind': 'mock', 'evidence': 'typescript-ast'},
            {'source': 'mock.test.ts', 'target': 'engine.ts', 'line': 3, 'kind': 'import', 'evidence': 'typescript-ast'},
            {'source': 'view.tsx', 'target': 'engine.ts', 'line': 4, 'kind': 'dynamic-import', 'evidence': 'typescript-ast'},
            {'source': 'dependency.ts', 'target': 'consumer.ts', 'line': 5, 'kind': 'import',
             'evidence': 'typescript-ast', 'type_only': True}]
        self.path.write_text(json.dumps(self.g))
        skills = self.module.local_skills(self.path)
        out = skills['get_blast_radius'][0]({'file_path': 'engine.ts'})
        self.assertNotIn('error', out)
        self.assertEqual(['mock.test.ts'], out['mocking_test_files'])
        self.assertEqual(['test_engine.ts'], out['direct_test_importers'])
        self.assertEqual(['view.tsx'], out['dynamic_importers'])
        brief = skills['export_worktree_brief'][0]({'target_path': 'engine.ts'})
        self.assertNotIn('mock.test.ts', brief['allowed_paths'])
        self.assertIn('mock.test.ts', brief['read_only_paths'])
        self.g['edges'][-1]['kind'] = 'require'  # CommonJS require('literal') is a valid declaration kind
        self.path.write_text(json.dumps(self.g))
        self.assertNotIn('error', self.module.local_skills(self.path)['get_blast_radius'][0]({'file_path': 'engine.ts'}))
        self.g['edges'][-1]['kind'] = 'eval'
        self.path.write_text(json.dumps(self.g))
        self.assertEqual('snapshot_unavailable',
                         self.module.local_skills(self.path)['get_blast_radius'][0]({'file_path': 'engine.ts'})['error'])

    def test_strict_argument_validation_with_provenance(self):
        for args in ({'file_path':'engine.ts','depth':True}, {'file_path':'../secret'},
                     {'file_path':'engine.ts','depth':4}, {'file_path':'engine.ts','unknown':1}):
            out = self.call('get_blast_radius', args)
            self.assertEqual('invalid_arguments', out['error'])
            self.assertTrue(out['provenance']['caveats'])

    def test_unknown_analysis_not_reported_as_untested(self):
        out = self.call('list_untested_buildings', {})
        paths = {n['file_path'] for n in out['buildings']}
        self.assertIn('dependency.ts', paths)
        self.assertNotIn('engine.ts', paths)
        self.assertNotIn('view.tsx', paths)

    def test_gaps_preserve_real_reasons_and_do_not_claim_ignored_enumeration(self):
        out = self.call('get_snapshot_gaps', {'reason_filter':'all','limit':1})
        self.assertEqual(1, out['excluded_count'])
        self.assertFalse(out['ignored_paths_enumerated'])
        self.assertTrue(out['provenance']['caveats'])

    def test_brief_is_advisory_safe_and_frozen(self):
        self.path.write_text('THIS_IS_NOT_RELOADED')
        out = self.call('export_worktree_brief', {'target_path':'engine.ts'})
        self.assertTrue(out['advisory_only'])
        self.assertEqual(['engine.ts','test_engine.ts'], out['allowed_paths'])
        self.assertFalse(set(out['allowed_paths']) & set(out['read_only_paths']))
        out = self.call('export_worktree_brief', {'target_path':'engine.ts','branch_name':'bad/../ref'})
        self.assertEqual('invalid_arguments', out['error'])

    def test_stdio_registers_only_local_tools_and_never_leaks_load_errors(self):
        requests = [{'jsonrpc':'2.0','id':1,'method':'tools/list'},
                    {'jsonrpc':'2.0','id':2,'method':'tools/call','params':{'name':'get_snapshot_gaps','arguments':{}}}]
        env = dict(os.environ, REPOHUNTER_SNAPSHOT=str(self.path))
        p = subprocess.run([sys.executable,'repohunter_mcp.py'], env=env,
                           input='\n'.join(map(json.dumps,requests))+'\n', text=True,
                           capture_output=True, timeout=15)
        self.assertEqual(0,p.returncode,p.stderr)
        messages = [json.loads(line) for line in p.stdout.splitlines()]
        self.assertEqual(set(self.skills), {t['name'] for t in messages[0]['result']['tools']})
        self.assertNotIn('evaluate_repo', {t['name'] for t in messages[0]['result']['tools']})
        self.assertIn('provenance', json.loads(messages[1]['result']['content'][0]['text']))
        self.path.write_text('SYNTHETIC_MARKER_DO_NOT_ECHO')
        p = subprocess.run([sys.executable,'repohunter_mcp.py'], env=env,
                           input=json.dumps(requests[1])+'\n',text=True,capture_output=True,timeout=15)
        self.assertNotIn('SYNTHETIC_MARKER_DO_NOT_ECHO',p.stdout+p.stderr)
        self.assertIn('snapshot_unavailable',p.stdout)


if __name__ == '__main__':
    unittest.main()
