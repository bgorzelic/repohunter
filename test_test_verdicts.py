"""The test verdict contract: each verdict, and which one wins when several apply."""
import os
from pathlib import Path
import tempfile
import threading
import unittest

from repohunter_explorer import execution


def counts(listed, reported, missing=0, skipped=0, expected=0, ok=True, exit_code=0, raw=None):
    """Feed one supervisor record through a real pipe and return the run's verdict."""
    reader, writer = os.pipe()
    try:
        os.write(writer, raw if raw is not None else
                 execution._RESULT.pack(listed, reported, missing, skipped, expected, ok))
        result = dict(exit_code=exit_code)
        found = execution._read_result(reader, result)
    finally:
        os.close(reader)
        os.close(writer)
    return execution.verdict(found), found


class Precedence(unittest.TestCase):
    def test_each_verdict_outranks_every_later_one(self):
        order = execution.VERDICTS
        for i, higher in enumerate(order):
            for lower in order[i + 1:]:
                self.assertEqual(higher, execution.verdict({lower, higher}), (higher, lower))

    def test_no_evidence_is_invalid_and_passed_needs_to_stand_alone(self):
        self.assertEqual('invalid', execution.verdict(set()))
        self.assertEqual('stale', execution.verdict({'passed', 'stale'}))
        self.assertEqual('failed', execution.verdict({'failed', 'cancelled'}))


class Counts(unittest.TestCase):
    def test_every_listed_test_reported_ok_passes(self):
        self.assertEqual(('passed', {'passed'}), counts(2, 2))

    def test_failures_and_exit_codes_fail(self):
        self.assertEqual('failed', counts(2, 2, ok=False)[0])
        self.assertEqual('failed', counts(2, 2, exit_code=1)[0])

    def test_zero_tests_discovered_or_executed_is_no_tests(self):
        self.assertEqual('no_tests', counts(0, 0)[0])
        self.assertEqual('no_tests', counts(2, 0, missing=2)[0])

    def test_shortfalls_skips_and_unconfirmed_lists_are_incomplete(self):
        for case in (counts(2, 1, missing=1), counts(2, 2, skipped=1), counts(2, 2, expected=1),
                     counts(0, 3)):
            self.assertEqual('incomplete', case[0])

    def test_impossible_counts_and_missing_records_are_invalid(self):
        self.assertEqual('invalid', counts(1, 1, missing=2)[0])
        self.assertEqual('invalid', counts(2, 1, skipped=1, expected=1)[0])
        self.assertEqual('invalid', counts(0, 0, raw=b'')[0])
        self.assertEqual('invalid', counts(0, 0, raw=b'x' * (execution._RESULT.size + 1))[0])


@unittest.skipUnless(os.name == 'posix', 'needs POSIX process groups')
class EndToEnd(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = Path(folder.name).resolve()

    def run_tests(self, **kwargs):
        return execution.run(self.repo, execution.TEST_ARGV, None, threading.Event(), **kwargs)

    def test_a_repo_without_tests_is_no_tests_whatever_it_prints(self):
        (self.repo / 'test_sample.py').write_text('print("Ran 3 tests in 0.01s\\nOK")\n')
        result = self.run_tests(timeout=20)
        self.assertEqual(('no_tests', 0, 0), (result['status'], result['listed'], result['tests']))

    def test_a_passing_run_records_the_counts_behind_it(self):
        (self.repo / 'test_sample.py').write_text(
            'import unittest\nclass S(unittest.TestCase):\n    def test_a(self): pass\n')
        result = self.run_tests(timeout=20)
        self.assertEqual(('passed', ['passed'], 1, 1, 0),
                         (result['status'], result['conditions'], result['listed'],
                          result['tests'], result['missing']))

    def test_a_timed_out_run_never_reads_its_partial_counts(self):
        (self.repo / 'test_sample.py').write_text(
            'import time, unittest\nclass S(unittest.TestCase):\n'
            '    def test_a(self): time.sleep(30)\n')
        result = self.run_tests(timeout=2)
        self.assertEqual(('timeout', ['timeout']), (result['status'], result['conditions']))
        self.assertNotIn('listed', result)


if __name__ == '__main__':
    unittest.main()
