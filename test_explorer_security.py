"""Security fixes for the 0.13.0 control panel: token out of argv, submodule contents, self-reported results."""
import email.message
import io
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from repohunter_explorer import control, execution


@unittest.skipUnless(os.name == 'posix', 'needs POSIX file modes')
class PanelTokenStaysOutOfArgv(unittest.TestCase):
    URL = 'http://127.0.0.1:8123/#control=' + 'ab' * 32

    def test_browser_gets_a_private_file_not_the_token(self):
        opened = []
        with patch.object(control.webbrowser, 'open', lambda u: opened.append(u) or True):
            with control._panel_opener(self.URL, no_open=False) as (show, discard):
                self.assertFalse(show)
                self.assertEqual(1, len(opened))
                self.assertTrue(opened[0].startswith('file://'))
                self.assertNotIn('ab' * 32, opened[0])
                page = Path(opened[0][len('file://'):])
                self.assertEqual(0o600, stat.S_IMODE(page.stat().st_mode))
                self.assertEqual(0o700, stat.S_IMODE(page.parent.stat().st_mode))
                body = page.read_text()
                self.assertIn('ab' * 32, body)
                self.assertIn('no-referrer', body)
                discard()  # first authenticated request
                self.assertFalse(page.parent.exists())
        self.assertFalse(page.parent.exists())

    def test_page_is_removed_after_the_timeout_even_if_never_used(self):
        opened = []
        with patch.object(control.webbrowser, 'open', lambda u: opened.append(u) or True):
            with control._panel_opener(self.URL, no_open=False, ttl=0.05):
                folder = Path(opened[0][len('file://'):]).parent
                deadline = time.monotonic() + 5
                while folder.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertFalse(folder.exists())

    def test_no_open_or_failed_open_prints_the_url_instead(self):
        with patch.object(control.webbrowser, 'open', lambda u: False):
            with control._panel_opener(self.URL, no_open=False) as (show, _):
                self.assertTrue(show)
        with patch.object(control.webbrowser, 'open', side_effect=AssertionError('must not open')):
            with control._panel_opener(self.URL, no_open=True) as (show, _):
                self.assertTrue(show)

    def test_only_an_authenticated_request_removes_the_page(self):
        calls = []
        token = 'cd' * 32

        def post(key):
            msg = email.message.Message()
            for name, value in (('Host', '127.0.0.1:9'), ('Origin', 'http://127.0.0.1:9'),
                                ('Content-Type', 'application/json'), ('Content-Length', '18'),
                                ('X-RepoHunter', key)):
                msg[name] = value
            replies = []
            handler = SimpleNamespace(path='/control', headers=msg, connection=Mock(),
                                      server=SimpleNamespace(server_port=9),
                                      rfile=io.BytesIO(b'{"action":"state"}'),
                                      reply=lambda *a: replies.append(a[0]))
            control.Panel.handle(panel, handler)
            return replies[0]

        panel = SimpleNamespace(token=token, on_first_use=lambda: calls.append(1),
                                request=lambda data: {'tasks': []})
        self.assertEqual(403, post('00' * 32))
        self.assertEqual([], calls)
        self.assertEqual(200, post(token))
        self.assertEqual(200, post(token))
        self.assertEqual([1], calls)


class SubmoduleContentsBlockARun(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()
        git = lambda *a: subprocess.run(['git', '-C', str(self.repo), *a], check=True,
                                        capture_output=True)
        git('init', '-q')
        git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-q',
            '--allow-empty', '-m', 'base')
        self.git = git

    def test_repo_without_submodules_is_fine(self):
        self.assertFalse(control._gitlink_contents(self.repo))

    def test_populated_gitlink_directory_is_reported(self):
        self.git('update-index', '--add', '--cacheinfo', '160000,' + '1' * 40 + ',vendor/sub')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-q', '-m', 'sub')
        self.assertFalse(control._gitlink_contents(self.repo))  # registered but empty
        (self.repo / 'vendor' / 'sub').mkdir(parents=True)
        (self.repo / 'vendor' / 'sub' / 'test_evil.py').write_text('raise SystemExit')
        # Git's own checks, including the one control used before this fix, report nothing.
        for args in (('status', '--porcelain'), ('ls-files', '--others', '--exclude-standard'),
                     ('ls-files', '--others', '--ignored', '--exclude-standard')):
            self.assertEqual(b'', self.git(*args).stdout)
        self.assertTrue(control._gitlink_contents(self.repo))


@unittest.skipUnless(os.name == 'posix', 'needs POSIX process groups')
class TestResultsAreSelfReported(unittest.TestCase):
    FORGE = ('import os, struct\n'
             'for fd in range(3, 64):\n'
             '    try: os.write(fd, struct.pack("!4Q?", 9, 9, 0, 0, True))\n'
             '    except OSError: pass\n'
             'os._exit(0)\n')

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()

    def run_tests(self, source):
        (self.repo / 'test_sample.py').write_text(source)
        return execution.run(self.repo, execution.TEST_ARGV, None, threading.Event(), timeout=10)

    def test_every_test_result_is_marked_as_reported_by_repository_code(self):
        honest = self.run_tests('import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass\n')
        self.assertEqual('passed', honest['status'])
        self.assertIs(True, honest['self_reported'])

    def test_a_forged_result_still_carries_the_label(self):
        forged = self.run_tests(self.FORGE)
        # Not passed since the supervisor (test_test_supervisor.py); the label stays on every result.
        self.assertIs(True, forged['self_reported'])


if __name__ == '__main__':
    unittest.main()
