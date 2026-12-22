"""Security fixes for the 0.13.0 control panel: token out of argv, submodule contents, self-reported results."""
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import threading
import unittest
from unittest.mock import patch

from repohunter_explorer import control, execution


@unittest.skipUnless(os.name == 'posix', 'needs POSIX file modes')
class PanelTokenStaysOutOfArgv(unittest.TestCase):
    URL = 'http://127.0.0.1:8123/#control=' + 'ab' * 32

    def test_browser_gets_a_private_file_not_the_token(self):
        opened = []
        with patch.object(control.webbrowser, 'open', lambda u: opened.append(u) or True):
            with control._panel_opener(self.URL, no_open=False) as shown:
                self.assertFalse(shown)
                self.assertEqual(1, len(opened))
                self.assertTrue(opened[0].startswith('file://'))
                self.assertNotIn('ab' * 32, opened[0])
                page = Path(opened[0][len('file://'):])
                self.assertEqual(0o600, stat.S_IMODE(page.stat().st_mode))
                self.assertEqual(0o700, stat.S_IMODE(page.parent.stat().st_mode))
                body = page.read_text()
                self.assertIn('ab' * 32, body)
                self.assertIn('no-referrer', body)
        self.assertFalse(page.parent.exists())

    def test_no_open_or_failed_open_prints_the_url_instead(self):
        with patch.object(control.webbrowser, 'open', lambda u: False):
            with control._panel_opener(self.URL, no_open=False) as shown:
                self.assertTrue(shown)
        with patch.object(control.webbrowser, 'open', side_effect=AssertionError('must not open')):
            with control._panel_opener(self.URL, no_open=True) as shown:
                self.assertTrue(shown)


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
        self.assertFalse(control._gitlink_contents(self.repo))  # registered but empty
        (self.repo / 'vendor' / 'sub').mkdir(parents=True)
        (self.repo / 'vendor' / 'sub' / 'test_evil.py').write_text('raise SystemExit')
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
        # Repository code shares the reporting process, so it can forge the count. The label stays.
        self.assertIs(True, forged['self_reported'])


if __name__ == '__main__':
    unittest.main()
