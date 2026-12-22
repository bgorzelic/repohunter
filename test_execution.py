"""Synthetic checks for local command execution. No network or installed agent."""
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from repohunter_explorer import execution


@unittest.skipUnless(os.name == 'posix', 'needs POSIX process groups')
class Execution(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve() / 'space here'
        self.repo.mkdir()
        self.cancel = threading.Event()

    def discover(self, source):
        (self.repo / 'test_sample.py').write_text(source)
        return execution.run(self.repo, execution.TEST_ARGV, None, self.cancel, timeout=5)

    def agent(self, source, data=b'', timeout=5):
        # CI toolcache permissions vary. Give the fixture a private executable.
        adapter = self.repo.parent / 'agent'
        adapter.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -I -c "$1"\n')
        adapter.chmod(0o700)
        return execution.run(self.repo, [str(adapter), source],
                             data, self.cancel, timeout)

    def test_real_discovery_and_no_partial_success(self):
        prefix = ('import unittest\nclass Sample(unittest.TestCase):\n'
                  '    def test_pass(self): pass\n')
        cases = [
            ('', 'passed', 1, 0),
            ('    def test_skip(self): self.skipTest("later")', 'incomplete', 2, 1),
            ('    @unittest.expectedFailure\n    def test_bad(self): self.fail()', 'incomplete', 2, 0),
            ('    @unittest.expectedFailure\n    def test_bad(self): pass', 'failed', 2, 0),
            ('    def test_bad(self): self.fail()', 'failed', 2, 0),
            ('    def test_bad(self): raise ValueError()', 'failed', 2, 0),
        ]
        for extra, status, count, skipped in cases:
            with self.subTest(extra=extra):
                r = self.discover(prefix + extra)
                self.assertEqual((r['status'], r['tests'], r['skipped']), (status, count, skipped))

    def test_output_and_early_exits_are_not_evidence(self):
        for extra in ['', 'import os; os._exit(0)', 'raise SystemExit(0)']:
            with self.subTest(extra=extra):
                r = self.discover('print("Ran 7 tests in 0.01s\\nOK", flush=True)\n' + extra)
                self.assertNotEqual(r['status'], 'passed')
        self.assertEqual(self.discover('raise RuntimeError()')['status'], 'failed')

    def test_agent_stdin_environment_and_bounded_output(self):
        data = b'synthetic assignment' * 65536
        with patch.dict(os.environ, {'UNRELATED_SETTING': 'sensitive'}):
            r = self.agent("""
import os, sys
assert 'UNRELATED_SETTING' not in os.environ
assert os.path.basename(os.getcwd()) == 'space here'
sys.stderr.buffer.write(b'x' * 2**21)
assert sys.stdin.buffer.read() == b'synthetic assignment' * 65536
print('sensitive')
""", data)
        self.assertEqual(r['status'], 'completed')
        self.assertTrue(r['truncated'])
        self.assertEqual(r['digest'], hashlib.sha256(b'x' * 2**20).hexdigest())
        self.assertNotIn('sensitive', json.dumps(r))
        self.assertEqual(self.agent('raise SystemExit(3)')['status'], 'failed')
        self.assertEqual(self.agent('pass', data)['status'], 'incomplete')

    def test_reject_unsafe_execution(self):
        local = self.repo / 'tool'
        local.symlink_to(sys.executable)
        writable = self.repo.parent / 'writable'
        writable.write_text('#!/bin/sh\nexit 0')
        writable.chmod(0o777)
        for cmd in [[], ['tool'], ['/bin/sh', '-c', 'true'], [str(local)], [str(writable)],
                    [str(self.repo.parent)], [str(self.repo.parent / 'missing')]]:
            with self.subTest(cmd=cmd):
                self.assertEqual(execution.run(self.repo, cmd, b'', self.cancel)['status'], 'error')
        r = execution.run(self.repo, [sys.executable, '-V'], None, self.cancel)
        self.assertEqual(r['status'], 'error')

    def test_cancel_and_timeout_even_with_blocked_input(self):
        block = 'import time; time.sleep(20)'
        self.assertEqual(self.agent(block, b'y' * 2**20, timeout=1)['status'], 'timeout')
        timer = threading.Timer(0.2, self.cancel.set)
        timer.start()
        self.addCleanup(timer.cancel)
        r = self.agent(block)
        self.assertEqual(r['status'], 'cancelled')
        self.assertIsNotNone(r['exit_code'])
        self.assertIsNone(self.agent(block)['exit_code'])

    def test_normal_exit_terminates_descendants(self):
        r = self.agent("""
import os, time
if os.fork() == 0:
    time.sleep(0.6)
    open('orphan', 'w').close()
    os._exit(0)
""")
        self.assertEqual(r['status'], 'completed')
        time.sleep(0.8)
        self.assertFalse((self.repo / 'orphan').exists())
