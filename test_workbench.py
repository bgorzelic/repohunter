"""Real local Git fixtures for pinned batch preparation and commit observation."""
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

from repohunter_explorer import build_map, workbench


class Workbench(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        parent = Path(temp.name).resolve()
        self.repo = parent / 'repo'
        self.repo.mkdir()
        self.file = parent / 'batch.json'
        self.out = parent / 'work bench'
        self.task = self.out / 'task-1'
        self.child = self.task / 'checkout'
        self.git(self.repo, 'init', '-q', '-b', 'main')
        for path in ('engine.py', 'other.py'):
            (self.repo / path).write_text('value = 1\n')
        (self.repo / 'client.py').write_text('import engine\nimport other\n')
        self.git(self.repo, 'add', 'engine.py', 'other.py', 'client.py')
        self.git(self.repo, 'commit', '-qm', 'fixture')
        self.base = self.git(self.repo, 'rev-parse', 'HEAD')
        graph = build_map(self.repo)
        self.tasks = []
        for path, agent in [('engine.py', 'Codex'), ('other.py', 'Human'), ('client.py', 'Gemini')]:
            scope = graph['agent_scopes'][path]
            plan = {'schema': 'repohunter.cycle.v1', 'scope': scope, 'kind': 'inspect',
                    'typescript_version': None, 'before': {'importers': int(path != 'client.py'), 'direct_tests': 0},
                    'files': sorted(n['id'] for n in graph['nodes']), 'unresolved': 0, 'excluded': 0}
            self.tasks.append({'agent': agent, 'plan': plan, 'assignment': 'sensitive assignment'})
        self.save(self.tasks[:2])

    @staticmethod
    def git(root, *args):
        return subprocess.check_output(['git', '-C', str(root), '-c', 'user.name=Fixture',
                                        '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
                                        '-c', 'core.hooksPath=/dev/null', *args], text=True).strip()

    def commit(self, path='engine.py', value=2):
        (self.child / path).write_text(f'value = {value}\n')
        self.git(self.child, 'add', '--', path)
        self.git(self.child, 'commit', '-qm', 'fixture')
        return self.git(self.child, 'rev-parse', 'HEAD')

    def save(self, tasks):
        raw = json.dumps({'schema': 'repohunter.batch.v1', 'tasks': tasks}).encode()
        self.file.write_bytes(raw)
        self.pin = hashlib.sha256(raw).hexdigest()

    def invoke(self, *flags, ok=True):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            result = workbench.main(['--repo', str(self.repo), '--batch', str(self.file),
                                     '--pin', self.pin, '--out', str(self.out), *flags])
        message = output.getvalue()
        self.assertEqual(result == 0, ok, message)
        self.assertNotIn('sensitive', message)
        return message

    def reject(self):
        self.invoke('--prepare', ok=False)
        self.assertFalse(self.out.exists())
        self.assertEqual(self.git(self.repo, 'branch', '--format=%(refname:short)'), 'main')

    def test_prepare_observe_history_and_no_hooks(self):
        hook = self.repo / '.git/hooks/post-checkout'
        hook.parent.mkdir(exist_ok=True)
        marker = self.repo.parent / 'ran'
        hook.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
        hook.chmod(0o700)
        self.invoke('--prepare')
        self.assertFalse(marker.exists())
        self.assertEqual((self.task / 'assignment.md').stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.git(self.child, 'branch', '--show-current'), f'repohunter-{self.pin[:16]}-1')
        self.assertEqual(self.invoke().count('pending'), 2)
        self.invoke('--prepare', ok=False)
        head = self.commit()
        self.assertIn('observed', self.invoke())
        report = self.task / (head + '.html')
        self.assertEqual(report.stat().st_mode & 0o777, 0o600)
        html = report.read_text()
        graph = json.loads(re.search(r'<script id="embedded-map"[^>]*>(.*?)</script>', html)[1])
        self.assertEqual(graph['recheck']['head'], head)
        plan = json.dumps(self.tasks[0]['plan'], indent=2) + '\n'
        self.assertEqual(graph['recheck']['pin'], hashlib.sha256(plan.encode()).hexdigest())
        self.assertNotIn('sensitive assignment', html)
        self.invoke()
        second = self.commit(value=3)
        self.assertIn(second, self.invoke())
        self.assertEqual(report.read_text(), html)
        self.assertEqual(self.git(self.repo, 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(self.git(self.repo, 'status', '--porcelain'), '')

    def test_pinned_shape_overlap_and_clean_baseline(self):
        self.file.write_bytes(self.file.read_bytes() + b' ')
        self.reject()
        first, second, reader = self.tasks
        for tasks in ([], [first] * 5, [first, first], [first, reader], [reader, first],
                      [dict(first, agent='../sensitive')], [dict(first, assignment='')]):
            self.save(tasks)
            self.reject()
        second['plan']['scope']['evidence_hashes']['other.py'] = '0' * 64
        self.save([first, second])
        self.reject()
        self.save([first])
        (self.repo / 'other.py').write_text('changed\n')
        self.reject()

    def test_no_repo_commands_even_under_conditional_includes(self):
        self.git(self.repo, 'config', 'includeIf.onbranch:repohunter-*.path', '../sensitive')
        self.reject()
        self.git(self.repo, 'config', '--unset', 'includeIf.onbranch:repohunter-*.path')
        self.git(self.repo, 'config', 'filter.example.smudge', 'touch sensitive')
        self.reject()
        self.assertFalse((self.repo / 'sensitive').exists())

    def test_dirty_out_of_scope_wrong_branch_and_tampering(self):
        self.invoke('--prepare')
        (self.child / 'dirty').write_text('untracked')
        self.assertIn('rejected', self.invoke(ok=False))
        (self.child / 'dirty').unlink()
        self.commit('other.py')
        self.assertIn('outside', self.invoke(ok=False))
        self.assertFalse(list(self.out.rglob('*.html')))
        self.git(self.child, 'switch', '-qc', 'unexpected')
        self.assertIn('branch', self.invoke(ok=False))
        (self.out / 'batch.sha256').write_text('sensitive')
        self.invoke(ok=False)

    def test_external_output_only_and_no_overwrites(self):
        out = self.out
        self.out = self.repo / 'unsafe'
        self.reject()
        self.out = out
        self.invoke('--prepare')
        head = self.commit()
        (self.task / (head + '.html')).symlink_to(self.file)
        self.assertIn('rejected', self.invoke(ok=False))
        self.assertEqual(hashlib.sha256(self.file.read_bytes()).hexdigest(), self.pin)

    def test_private_workbench_and_conflict_normalization(self):
        self.assertEqual(workbench._path_key('Å.py'), workbench._path_key('a\u030a.py'))
        self.assertEqual(workbench._path_key('Straße.py'), workbench._path_key('STRASSE.py'))
        self.invoke('--prepare')
        if workbench.os.name == 'posix':
            self.task.chmod(0o755)
            self.assertIn('private', self.invoke(ok=False))
            self.task.chmod(0o700)
        (self.task / 'assignment.md').write_text('modified')
        self.assertIn('rejected', self.invoke(ok=False))

    def test_watch_rechecks_a_new_commit_and_stops(self):
        self.invoke('--prepare')
        calls = []

        def advance(_):
            if calls:
                raise KeyboardInterrupt
            calls.append(self.commit())

        # Mock only this module's clock. Git subprocess waits can also use time.sleep.
        with patch.object(workbench, 'time') as clock:
            clock.sleep.side_effect = advance
            message = self.invoke('--watch', ok=False)
        self.assertIn('pending', message)
        self.assertIn('observed', message)
        self.assertIn('Stopped', message)
        self.assertEqual(clock.sleep.call_count, 2)
