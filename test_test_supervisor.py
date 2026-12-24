"""The test supervisor: a lower bound read from source, and the forgeries it does and does not stop.

Results stay self-reported. Every event comes from a process that runs repository code, so a forger
that writes the expected events itself still gets "passed". See test_known_limit_*.
"""
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest

from repohunter_explorer import execution

HEADER = 'import unittest\n'
PAIR = ('class Sample(unittest.TestCase):\n'
        '    def test_a(self): pass\n'
        '    def test_b(self): self.fail("real failure")\n')


@unittest.skipUnless(os.name == 'posix', 'needs POSIX process groups')
class Supervisor(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()

    def write(self, path, source):
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source)

    def run_tests(self):
        return execution.run(self.repo, execution.TEST_ARGV, None, threading.Event(), timeout=20)

    # Forgeries the old in-process counter accepted and the lower bound now stops.

    def test_load_tests_cannot_hide_a_failing_test(self):
        self.write('test_sample.py', HEADER + PAIR +
                   'def load_tests(loader, tests, pattern):\n'
                   '    return unittest.TestSuite([Sample("test_a")])\n')
        result = self.run_tests()
        self.assertNotEqual('passed', result['status'])

    def test_deleting_a_test_at_import_does_not_pass(self):
        self.write('test_sample.py', HEADER + PAIR + 'del Sample.test_b\n')
        self.assertNotEqual('passed', self.run_tests()['status'])

    def test_a_helper_module_cannot_shrink_the_suite(self):
        self.write('helper.py', 'import unittest\n'
                   '_load = unittest.TestLoader.loadTestsFromModule\n'
                   'def only_a(self, module, *a, **k):\n'
                   '    suite = _load(self, module, *a, **k)\n'
                   '    return unittest.TestSuite(t for s in suite for t in s if t.id().endswith("test_a"))\n'
                   'unittest.TestLoader.loadTestsFromModule = only_a\n')
        self.write('test_0_import.py', 'import helper\n')
        self.write('test_sample.py', HEADER + PAIR)
        self.assertNotEqual('passed', self.run_tests()['status'])

    def test_writing_a_fake_count_to_every_descriptor_does_not_pass(self):
        self.write('test_sample.py', HEADER + PAIR.replace('self.fail("real failure")', 'pass') +
                   'import os, struct\n'
                   'for fd in range(3, 64):\n'
                   '    try: os.write(fd, struct.pack("!4Q?", 2, 2, 0, 0, True))\n'
                   '    except OSError: pass\n'
                   'os._exit(0)\n')
        result = self.run_tests()
        self.assertNotEqual('passed', result['status'])
        self.assertIs(True, result['self_reported'])

    def test_no_test_classes_never_passes(self):
        self.write('test_sample.py', 'print("Ran 3 tests in 0.01s\\nOK")\n')
        self.assertNotEqual('passed', self.run_tests()['status'])

    # Honest suites must keep passing.

    def test_packages_and_inherited_tests_pass(self):
        self.write('tests/__init__.py', '')
        self.write('tests/test_pkg.py', HEADER +
                   'class Base(unittest.TestCase):\n    def test_base(self): pass\n'
                   'class Child(Base):\n    def test_child(self): pass\n')
        self.write('test_top.py', HEADER + 'class Top(unittest.TestCase):\n'
                   '    def test_top(self):\n'
                   '        for i in range(2):\n'
                   '            with self.subTest(i=i): pass\n')
        self.write('fixtures/test_not_a_package.py', 'raise SystemExit("never imported")\n')
        result = self.run_tests()
        self.assertEqual(('passed', 4), (result['status'], result['tests']))
        self.assertIs(True, result['self_reported'])

    def test_a_failing_subtest_fails(self):
        self.write('test_top.py', HEADER + 'class Top(unittest.TestCase):\n'
                   '    def test_top(self):\n'
                   '        for i in range(2):\n'
                   '            with self.subTest(i=i): self.assertEqual(i, 0)\n')
        self.assertEqual('failed', self.run_tests()['status'])

    def test_shortfalls_are_incomplete_not_failed(self):
        # Every test is green, but the source list cannot be confirmed: incomplete, never failed.
        self.write('helpers.py', HEADER + 'class Base(unittest.TestCase):\n    def test_base(self): pass\n')
        self.write('test_imported.py', 'import helpers\nclass Child(helpers.Base):\n'
                   '    def test_own(self): pass\n')
        # An imported base cannot be confirmed from source, so nothing is listed.
        self.assertEqual('incomplete', self.run_tests()['status'])
        (self.repo / 'test_imported.py').write_text('import helpers\nclass Child(helpers.Base): pass\n')
        result = self.run_tests()
        self.assertEqual(('incomplete', 1), (result['status'], result['tests']))
        self.write('test_sample.py', HEADER + PAIR + 'del Sample.test_b\n')
        self.assertEqual('incomplete', self.run_tests()['status'])

    def test_deleted_abstract_base_and_package_load_tests_pass(self):
        self.write('test_abstract.py', HEADER +
                   'class Base(unittest.TestCase):\n    def test_shared(self): pass\n'
                   'class One(Base): pass\nclass Two(Base):\n    def test_two(self): pass\n'
                   'del Base\n')
        self.write('suite/__init__.py', 'import os\n'
                   'def load_tests(loader, standard_tests, pattern):\n'
                   '    this_dir = os.path.dirname(__file__)\n'
                   '    standard_tests.addTests(loader.discover(start_dir=this_dir, pattern=pattern))\n'
                   '    return standard_tests\n')
        self.write('suite/test_inner.py', HEADER + 'class Inner(unittest.TestCase):\n'
                   '    def test_inner(self): pass\n')
        result = self.run_tests()
        self.assertEqual(('passed', 4), (result['status'], result['tests']))

    def test_an_import_error_fails_without_counting_a_test(self):
        self.write('test_broken.py', 'import not_a_module_anywhere\n')
        self.write('test_sample.py', HEADER + 'class S(unittest.TestCase):\n    def test_a(self): pass\n')
        result = self.run_tests()
        self.assertEqual('failed', result['status'])

    def test_a_leftover_background_process_does_not_hold_the_run(self):
        self.write('test_sample.py', HEADER + 'import os\nclass S(unittest.TestCase):\n'
                   '    def test_a(self): os.system("sleep 30 &")\n')
        started = time.monotonic()
        result = self.run_tests()
        self.assertEqual('passed', result['status'])
        self.assertLess(time.monotonic() - started, 10)

    # What the supervisor cannot stop: the worker runs repository code and can write events itself.

    def test_known_limit_a_forger_that_writes_the_expected_events_passes(self):
        self.write('test_sample.py', HEADER + PAIR +
                   'import json, os\n'
                   'lines = [json.dumps(["ok", "test_sample.Sample." + n]) for n in ("test_a", "test_b")]\n'
                   'data = ("\\n".join(lines + [\'["done", ""]\']) + "\\n").encode()\n'
                   'for fd in range(3, 64):\n'
                   '    try: os.write(fd, data)\n'
                   '    except OSError: pass\n'
                   'os._exit(0)\n')
        result = self.run_tests()
        self.assertEqual('passed', result['status'])
        self.assertIs(True, result['self_reported'])


if __name__ == '__main__':
    unittest.main()
