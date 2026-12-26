"""Check the launch boundary using two private disposable worktrees."""
import http.client
import json
import os
import threading
import time
import unittest
from unittest.mock import patch

import test_workbench
from repohunter_explorer import _isolated_roots, control, workbench


@unittest.skipUnless(os.name == 'posix', 'local control needs POSIX')
class Control(unittest.TestCase):
    git = staticmethod(test_workbench.Workbench.git)
    save = test_workbench.Workbench.save
    invoke = test_workbench.Workbench.invoke
    commit = test_workbench.Workbench.commit

    def setUp(self):
        test_workbench.Workbench.setUp(self)
        self.invoke('--prepare')
        jobs = [(self.out / f'task-{i}', f'repohunter-{self.pin[:16]}-{i}', task)
                for i, task in enumerate(workbench._load(self.file, self.pin), 1)]
        paths = {self.repo, *(folder / 'checkout' for folder, _, _ in jobs)}
        _isolated_roots.update(paths)
        self.addCleanup(_isolated_roots.difference_update, paths)
        self.adapter = self.repo.parent / 'adapter'
        self.adapter.write_text('#!/bin/sh\nexit 1\n')
        self.adapter.chmod(0o700)
        self.panel = control.Panel(self.repo, self.repo / '.git', jobs, self.pin,
                                   {'Local': [str(self.adapter)]})
        self.addCleanup(self.panel.close)

    def preview(self, task='task-1', agent='Local'):
        return self.panel.request(dict(action='preview', task=task, agent=agent))['ticket']

    def launch(self, ticket):
        self.panel.request(dict(action='launch', ticket=ticket))

    def test_config_and_preview_only(self):
        config = self.repo.parent / 'agents.json'
        for value in ({'Tests': [str(self.adapter)]}, {'Local': ['relative']},
                      {'Local': [str(self.child / 'engine.py')]}, {'Claude': 'command'}):
            config.write_text(json.dumps(value))
            with self.assertRaises(control.Rejected):
                control._agents(config, (self.out, self.repo))
        with self.assertRaises(control.Rejected):
            self.preview(agent='Tests')
        with patch.object(control.execution, 'run') as run:
            t = self.preview()
            self.adapter.write_text('#!/bin/sh\nexit 2\n')
            with self.assertRaises(control.Rejected):
                self.launch(t)
            t = self.preview()
            self.commit()
            with self.assertRaises(control.Rejected):
                self.launch(t)
            t = self.preview()
            with patch.object(time, 'monotonic', return_value=time.monotonic() + 125):
                with self.assertRaises(control.Rejected):
                    self.launch(t)
            self.commit('other.py')
            with self.assertRaises(control.Rejected):
                self.preview()
            run.assert_not_called()

    def test_parallel_tasks_single_use_and_scoped_cancellation(self):
        self.adapter.write_text('#!/bin/sh\nsleep 30\n')
        self.launch(self.preview())
        t = self.preview('task-2')
        self.launch(t)
        with self.assertRaises(KeyError):
            self.launch(t)
        with self.assertRaises(control.Rejected):
            self.preview()
        state = self.panel.request({'action': 'state'})
        self.assertEqual([row['status'] for row in state['tasks']], ['running', 'running'])
        self.assertNotIn('sensitive', str(state))
        first, second = state['tasks']
        with self.assertRaises(control.Rejected):
            self.panel.request(dict(action='cancel', task='task-1', run=second['run']['id']))
        self.panel.request(dict(action='cancel', task='task-1', run=first['run']['id']))
        self.panel.close()
        for name, run in self.panel.runs.items():
            self.assertEqual(run['status'], 'cancelled')
            receipt, = (self.out / name).glob('run-*.json')
            self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)
            self.assertNotIn('sensitive', receipt.read_text())

    def test_ignored_test_appearing_during_rescan_blocks_launch(self):
        self.commit()
        ticket = self.preview(agent='Tests')
        rescan = control.recheck._rescan
        marker = self.repo.parent / 'executed'
        (self.repo / '.git/info/exclude').write_text('test_temp.py\n')

        def drift(*args):
            facts = rescan(*args)
            (self.child / 'test_temp.py').write_text(
                f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
            return facts

        with patch.object(control.recheck, '_rescan', drift):
            self.launch(ticket)
            self.panel.workers['task-1'][0].join(20)
        self.assertFalse(marker.exists())
        self.assertEqual(self.panel.runs['task-1']['status'], 'error')

    def test_test_results_reach_the_panel_marked_self_reported(self):
        self.commit()
        self.launch(self.preview(agent='Tests'))
        self.panel.workers['task-1'][0].join(30)
        run = self.panel.request({'action': 'state'})['tasks'][0]['run']
        self.assertIs(True, json.loads(json.dumps(run))['self_reported'])

    def test_a_forged_pass_is_labelled_in_the_panel_and_the_saved_record(self):
        # The committed test fails, but its module writes the events a pass would have produced.
        forged = ('import os, unittest\n'
                  'class Forged(unittest.TestCase):\n'
                  '    def test_change(self): self.fail("real failure")\n'
                  'for fd in range(3, 64):\n'
                  '    try: os.write(fd, b\'["ok", "test_forged.Forged.test_change"]\\n["done", ""]\\n\')\n'
                  '    except OSError: pass\n'
                  'os._exit(0)\n')
        run_tests = control.execution.run

        def forging(cwd, *args):
            path = cwd / 'test_forged.py'
            path.write_text(forged)
            try:
                return run_tests(cwd, *args)
            finally:
                path.unlink()
        self.commit()
        with patch.object(control.execution, 'run', forging):
            self.launch(self.preview(agent='Tests'))
            self.panel.workers['task-1'][0].join(30)
        run = self.panel.request({'action': 'state'})['tasks'][0]['run']
        record = json.loads((self.panel.jobs['task-1'][0] / ('run-' + run['id'] + '.json')).read_text())
        for result in (run, record):
            self.assertEqual(('passed', 1, True),
                             (result['status'], result['listed'], result['self_reported']))

    def test_a_failure_outranks_a_later_cancel_and_the_record_keeps_both(self):
        self.commit()

        def failing(cwd, argv, assignment, cancel, *args):
            cancel.set()
            return dict(status='failed', conditions=['failed'], tests=1)
        with patch.object(control.execution, 'run', failing):
            self.launch(self.preview(agent='Tests'))
            self.panel.workers['task-1'][0].join(20)
        run = self.panel.runs['task-1']
        self.assertEqual(('failed', ['cancelled', 'failed']), (run['status'], run['conditions']))
        record = json.loads((self.panel.jobs['task-1'][0] / ('run-' + run['id'] + '.json')).read_text())
        self.assertEqual(('repohunter.run.v2', 'failed', run['id']),
                         (record['schema'], record['status'], record['id']))

    def test_an_unverifiable_checkout_outranks_a_cancel(self):
        self.commit()

        def rejected():
            raise control.Rejected('checkout moved')

        def cancelled(cwd, argv, assignment, cancel, *args):
            cancel.set()
            self.panel._original = rejected
            return dict(status='cancelled', conditions=['cancelled'])
        self.addCleanup(lambda: self.panel.__dict__.pop('_original', None))
        with patch.object(control.execution, 'run', cancelled):
            self.launch(self.preview(agent='Tests'))
            self.panel.workers['task-1'][0].join(20)
        run = self.panel.runs['task-1']
        self.assertEqual(('error', ['cancelled', 'error']), (run['status'], run['conditions']))

    def test_revision_change_during_tests(self):
        self.commit()

        def changing(*args):
            self.commit(value=3)
            return dict(status='passed', tests=1)
        with patch.object(control.execution, 'run', changing):
            self.launch(self.preview(agent='Tests'))
            self.panel.workers['task-1'][0].join(20)
        self.assertEqual(self.panel.runs['task-1']['status'], 'stale')
        self.assertEqual(['passed', 'stale'], self.panel.runs['task-1']['conditions'])

    def test_exact_origin_capability_and_no_arbitrary_command(self):
        server = control.make_server({}, control=self.panel)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        host = '127.0.0.1:%d' % server.server_port
        headers = {'Host': host, 'Origin': 'http://' + host, 'Content-Type': 'application/json',
                   'X-RepoHunter': self.panel.token}

        def post(body, **change):
            conn = http.client.HTTPConnection(host, timeout=10)
            self.addCleanup(conn.close)
            conn.request('POST', '/control', json.dumps(body), {**headers, **change})
            res = conn.getresponse()
            self.assertEqual(res.getheader('Cache-Control'), 'no-store')
            self.assertIsNone(res.getheader('Access-Control-Allow-Origin'))
            return res.status

        for key, value in [('Origin', 'null'), ('Origin', 'https://repohunter.dev'),
                           ('Host', 'example.org'), ('Content-Type', 'text/plain'), ('X-RepoHunter', '')]:
            self.assertEqual(post({'action': 'state'}, **{key: value}), 403)
        self.assertEqual(post({'action': 'launch', 'argv': ['echo']}), 409)
        self.assertEqual(post({'action': 'state'}), 200)
