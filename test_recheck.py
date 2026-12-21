"""Local Git fixtures for the pinned static-evidence cycle."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from repohunter_explorer import build_map, recheck


class Recheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name) / 'repo'
        self.repo.mkdir()
        self.file = self.repo.parent / 'plan.json'
        self.output = self.repo.parent / 'report.html'
        self.git('init', '-q', '-b', 'main')
        self.commit('engine.py', 'value = 1\n')
        self.commit('client.py', 'import engine\n')
        self.plan = self.baseline()
        self.pin = self.save()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), '-c', 'user.name=Fixture',
                                        '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
                                        '-c', 'core.hooksPath=/dev/null', *args], text=True).strip()

    def commit(self, path='engine.py', body='value = 2\n'):
        (self.repo / path).write_text(body)
        self.git('add', '--', path)
        self.git('commit', '-qm', 'fixture')
        return self.git('rev-parse', 'HEAD')

    def baseline(self):
        graph = build_map(self.repo)
        scope = graph['agent_scopes']['engine.py']
        return {'schema': 'repohunter.cycle.v1', 'scope': scope, 'kind': 'untested-importers',
                'typescript_version': None, 'before': {'importers': 1, 'direct_tests': 0},
                'files': sorted(n['id'] for n in graph['nodes']), 'unresolved': 0, 'excluded': 0}

    def save(self):
        raw = json.dumps(self.plan).encode()
        self.file.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def invoke(self, pin=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = recheck.main(['--repo', str(self.repo), '--plan', str(self.file),
                                   '--pin', pin or self.pin, '-o', str(self.output)])
        return status, out.getvalue() + err.getvalue()

    def reject(self, reason, pin=None):
        status, message = self.invoke(pin)
        self.assertNotEqual(status, 0)
        self.assertIn(reason, message)
        self.assertNotIn('sensitive', message)
        self.assertFalse(self.output.exists())

    def test_clean_descendant_writes_private_offline_report_even_when_signal_persists(self):
        head = self.commit(body='raise Exception("sensitive source must never run")\n')
        status, message = self.invoke()
        self.assertEqual(status, 0, message)
        html = self.output.read_text()
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        self.assertNotIn('sensitive', html)
        graph = json.loads(re.search(r'<script id="embedded-map"[^>]*>(.*?)</script>', html)[1])
        self.assertEqual(graph['recheck'], {
            'schema': 'repohunter.recheck.v1', 'selected': 'engine.py', 'kind': self.plan['kind'],
            'base': self.plan['scope']['snapshot']['head'], 'head': head, 'pin': self.pin,
            'before': self.plan['before'], 'after': self.plan['before'], 'changed_count': 1,
            'lost_tests': [], 'added_tests': []})
        self.assertNotEqual(self.invoke()[0], 0)
        self.assertEqual(self.output.read_text(), html)

    def test_exact_bytes_bind_scope_and_counts(self):
        self.commit()
        self.file.write_bytes(self.file.read_bytes() + b'\n')
        self.reject('pin')
        self.plan['before']['direct_tests'] = True
        self.reject('counts', self.save())
        self.plan['before']['direct_tests'] = 0
        self.plan['scope']['allowed_paths'].append('client.py')
        self.reject('scope', self.save())

    def test_same_revision_and_divergent_history(self):
        self.reject('descendant')
        self.git('checkout', '-qb', 'other', 'HEAD^')
        self.commit()
        self.reject('descendant')

    def test_rename_to_unapproved_path(self):
        self.git('mv', 'engine.py', 'sensitive.py')
        self.git('commit', '-qm', 'rename')
        self.reject('outside')

    def test_untracked_staged_and_outside_changes(self):
        self.commit()
        (self.repo / 'sensitive.txt').write_text('not mapped')
        self.reject('clean')
        self.git('add', '--', 'sensitive.txt')
        self.reject('clean')
        self.commit('client.py', 'value = 3\n')
        self.reject('outside')

    def test_self_hiding_untracked_gitignore(self):
        self.commit()
        (self.repo / '.gitignore').write_text('*\n')
        (self.repo / 'sensitive.txt').write_text('ignored')
        self.reject('clean')

    def test_git_status_cannot_hide_assume_unchanged(self):
        self.commit()
        self.git('update-index', '--assume-unchanged', 'client.py')
        (self.repo / 'client.py').write_text('value = 2\n')
        self.reject('clean')

    def test_stale_missing_or_dirty_baseline(self):
        self.commit()
        hashes = self.plan['scope']['evidence_hashes']
        hashes['client.py'] = '0' * 64
        self.reject('Stale', self.save())
        hashes['client.py'] = None
        self.reject('hashes', self.save())
        self.plan['scope']['snapshot']['state'] = 'modified'
        self.reject('clean', self.save())

    def test_parse_failure_missing_file_or_changed_analyzer(self):
        self.commit(body='def broken(\n')
        self.reject('analysis')
        self.plan['typescript_version'] = '5.9.3'
        self.reject('TypeScript', self.save())
        self.plan['typescript_version'] = None
        analyzer = self.plan['scope']['snapshot']['analyzer']
        self.plan['scope']['snapshot']['analyzer'] = '0' * 64
        self.reject('Analyzer', self.save())
        self.plan['scope']['snapshot']['analyzer'] = analyzer
        self.git('rm', '-q', 'engine.py')
        self.git('commit', '-qm', 'removed')
        self.reject('file set', self.save())

    def test_increased_unresolved_imports(self):
        self.commit()
        graph = build_map(self.repo)
        graph['unresolved_imports'].append({'reason': 'relative-unresolved'})
        with patch.object(recheck, 'build_map', return_value=graph):
            self.reject('unresolved')

    def test_empty_commit_still_rejected(self):
        self.git('commit', '--allow-empty', '-qm', 'unchanged')
        self.reject('unchanged')

    def _test_only_change(self, body):
        base = self.commit('test_engine.py', 'import engine\n')
        self.plan = self.baseline()
        self.plan.update(kind='inspect', before={'importers': 2, 'direct_tests': 1})
        self.pin = self.save()
        head = self.commit('test_engine.py', body)
        status, message = self.invoke()
        self.assertEqual(status, 0, message)
        html = self.output.read_text()
        graph = json.loads(re.search(r'<script id="embedded-map"[^>]*>(.*?)</script>', html)[1])
        receipt = graph['recheck']
        self.assertEqual((receipt['base'], receipt['head'], receipt['changed_count']), (base, head, 1))
        self.assertEqual(receipt['added_tests'], [])
        return receipt

    def test_editing_only_an_allowed_test_retains_direct_import(self):
        receipt = self._test_only_change('import engine\nassert engine.value\n')
        self.assertEqual(receipt['lost_tests'], [])
        self.assertEqual(receipt['after'], receipt['before'])

    def test_lost_direct_import_reported_for_test_only_change(self):
        receipt = self._test_only_change('assert True\n')
        self.assertEqual(receipt['lost_tests'], ['test_engine.py'])
        self.assertEqual(receipt['after'], {'importers': 1, 'direct_tests': 0})

    def test_local_driver_is_refused_before_scan(self):
        self.commit()
        self.git('config', 'filter.sensitive.clean', 'false')
        with patch.object(recheck, 'build_map', side_effect=AssertionError):
            self.reject('Cannot recheck')
