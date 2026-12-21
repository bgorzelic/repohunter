"""Contract tests for checkout_skills sessions (repohunter_explorer.checkout_mcp), called in-process."""
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from repohunter_explorer import _git_env, _isolated_roots
from repohunter_explorer.checkout_mcp import checkout_skills
from test_live_checkout import make_repo


class CheckoutSessions(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        make_repo(self.root)
        # checkout_skills keeps its root isolated for the life of the process; don't leak that.
        self.addCleanup(_isolated_roots.discard, self.root)

    def session(self):
        skills = checkout_skills(str(self.root))
        return lambda name, **args: skills[name][0](args)

    def issue(self, call):
        scope = call('agent_scope', file_path='engine.py')
        self.assertEqual(['engine.py'], scope['allowed_paths'])
        self.assertRegex(scope['scope_id'], '^[0-9a-f]{32}$')
        return scope

    def violations(self, report):
        return [v['path'] for v in report.get('violations', [])]

    def test_scope_ids_are_private_to_the_issuing_session(self):
        a, b = self.session(), self.session()
        handle = self.issue(a)['scope_id']
        self.assertEqual({'error': 'unknown_scope'}, b('verify_scope', scope_id=handle))
        self.assertEqual('pass', a('verify_scope', scope_id=handle)['result'])
        other = self.issue(b)['scope_id']
        self.assertNotEqual(handle, other)
        self.assertEqual({'error': 'unknown_scope'}, a('verify_scope', scope_id=other))

    def test_editing_the_returned_scope_does_not_widen_the_held_scope(self):
        a = self.session()
        scope = self.issue(a)
        scope['allowed_paths'].append('client.py')
        (self.root / 'client.py').write_text('import engine\nprint(engine.value)\n')
        report = a('verify_scope', scope_id=scope['scope_id'])
        self.assertEqual('fail', report['result'])
        self.assertIn('client.py', self.violations(report))

    def test_verification_base_is_the_head_the_scope_was_issued_at(self):
        a = self.session()
        handle = self.issue(a)['scope_id']
        (self.root / 'client.py').write_text('import engine\nprint(engine.value)\n')
        subprocess.run(['git', '-C', str(self.root), '-c', 'user.name=Fixture',
                        '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
                        'commit', '-qam', 'out of scope'], check=True)
        # Committing an out-of-scope edit must not launder it past the scope.
        report = a('verify_scope', scope_id=handle)
        self.assertEqual('fail', report['result'])
        self.assertIn('client.py', self.violations(report))

    def test_failed_second_session_preserves_first_session_isolation(self):
        first = self.session()
        with patch('repohunter_explorer.checkout_mcp._identity', side_effect=ValueError):
            with self.assertRaises(ValueError):
                self.session()
        self.assertEqual('', _git_env(self.root).get('GIT_ALLOW_PROTOCOL'))
        self.issue(first)

    def test_failed_session_does_not_leave_root_isolated(self):
        with tempfile.TemporaryDirectory() as plain:
            root = Path(plain).resolve()
            with self.assertRaises(ValueError):
                checkout_skills(str(root))
            self.assertNotIn(root, _isolated_roots)


if __name__ == '__main__':
    unittest.main()
