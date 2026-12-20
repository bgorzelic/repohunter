"""Exercise checkout-only MCP over its actual stdio transport."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

# Fake credential: must never appear in any response or error output.
SENTINEL = 'ghp_' + 'SENTINELdoNotLeak0123456789abcdefABCD'


def make_repo(root):
    (root / 'engine.py').write_text('value = 1\n')
    (root / 'client.py').write_text('import engine\n')
    for args in (('init', '-q'), ('add', '.'),
                 ('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid',
                  '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')):
        subprocess.run(['git', '-C', str(root), *args], check=True)


class CheckoutMCP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        make_repo(self.root)

    def git(self, *args):
        subprocess.run(['git', '-C', str(self.root), *args], check=True)

    def env(self, **env):
        options = dict(os.environ, REPOHUNTER_REPO=str(self.root), REPOHUNTER_SNAPSHOT='',
                       GITHUB_TOKEN=SENTINEL)
        options.update(env)
        return options

    def start(self, **env):
        self.server = subprocess.Popen([sys.executable, '-m', 'repohunter_mcp'],
            env=self.env(**env), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)

    def stop(self):
        self.server.stdin.close()
        self.server.wait(timeout=10)
        self.server.stdout.close()

    def request(self, method, **params):
        self.server.stdin.write(json.dumps(dict(jsonrpc='2.0', id=1, method=method, params=params)) + '\n')
        self.server.stdin.flush()
        line = self.server.stdout.readline()
        self.assertNotIn(SENTINEL, line)
        return json.loads(line)['result']

    def call(self, name, **args):
        return json.loads(self.request('tools/call', name=name, arguments=args)['content'][0]['text'])

    def test_live_read_pins_and_scope_verification(self):
        self.start()
        tools = self.request('tools/list')['tools']
        self.assertEqual({t['name'] for t in tools}, {'get_blast_radius', 'agent_scope', 'verify_scope'})
        blast = self.call('get_blast_radius', file_path='engine.py')
        self.assertEqual('client.py', blast['upstream_static_importers'][0]['file_path'])
        self.assertEqual('checkout_at_request', blast['provenance']['freshness_check'])
        digest = blast['provenance']['map_hash']
        head = blast['provenance']['head']
        scope = self.call('agent_scope', file_path='engine.py', expected_digest=digest, expected_head=head)
        handle = scope['scope_id']
        # Allowed edit: the scoped file itself.
        (self.root / 'engine.py').write_text('value = 2\n')
        self.assertEqual('pass', self.call('verify_scope', scope_id=handle)['result'])
        # Stale digest pin is refused after the checkout changed.
        self.assertEqual('stale_snapshot', self.call('agent_scope', file_path='engine.py',
                                                     expected_digest=digest)['error'])
        self.assertEqual('stale_snapshot', self.call('get_blast_radius', file_path='engine.py',
                                                     expected_digest=digest)['error'])
        # Forbidden edit: a file outside the scope.
        (self.root / 'client.py').write_text('import engine\nprint(engine.value)\n')
        report = self.call('verify_scope', scope_id=handle)
        self.assertEqual('fail', report['result'])
        self.assertEqual('client.py', report['violations'][0]['path'])
        # Client cannot widen the server-held scope.
        self.assertIn('error', self.call('verify_scope', scope_id=handle, allowed_paths=['client.py']))

    def test_root_is_fixed_and_config_is_rechecked(self):
        self.start()
        for args in ({'file_path': '../other.py'}, {'file_path': '/tmp/secret'},
                     {'file_path': 'engine.py', 'repo': '/tmp'}):
            self.assertEqual('invalid_arguments', self.call('get_blast_radius', **args)['error'])
        self.assertIn('error', self.call('verify_scope', scope_id='0'*32))
        handle = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.git('config', 'filter.test.clean', 'cat')
        for name, args in [('get_blast_radius', {'file_path': 'engine.py'}),
                           ('agent_scope', {'file_path': 'engine.py'}), ('verify_scope', {'scope_id': handle})]:
            response = self.call(name, **args)
            self.assertEqual('unsafe_git_config', response['error'])
            self.assertNotIn(str(self.root), json.dumps(response))

    def test_second_repo_is_rejected(self):
        other_tmp = tempfile.TemporaryDirectory()
        self.addCleanup(other_tmp.cleanup)
        other = Path(other_tmp.name).resolve()
        make_repo(other)
        self.start()
        for name, args in [('get_blast_radius', {'file_path': 'engine.py', 'repo': str(other)}),
                           ('get_blast_radius', {'file_path': str(other / 'engine.py')}),
                           ('agent_scope', {'file_path': 'engine.py', 'root': str(other)}),
                           ('agent_scope', {'file_path': str(other / 'engine.py')})]:
            response = self.call(name, **args)
            self.assertEqual('invalid_arguments', response['error'])
            self.assertNotIn(str(other), json.dumps(response))

    def test_offline_mode_refuses_external_object_stores(self):
        self.start()
        self.assertIn('scope_id', self.call('agent_scope', file_path='engine.py'))
        info = self.root / '.git/objects/info'
        info.mkdir(exist_ok=True)
        (info / 'alternates').write_text('../external-objects\n')
        self.assertIn('error', self.call('agent_scope', file_path='engine.py'))

    def test_refuse_repository_transport_configuration(self):
        for key, value in [('remote.origin.uploadpack', 'x'), ('remote.origin.promisor', 'true'),
                           ('core.sshCommand', 'ssh'), ('credential.helper', 'store'),
                           ('credential.https://example.org.helper', 'store')]:
            with self.subTest(key=key):
                self.git('config', key, value)
                run = subprocess.run([sys.executable, '-m', 'repohunter_mcp'], input='', text=True,
                                     env=self.env(), capture_output=True, timeout=10)
                self.assertNotEqual(0, run.returncode)
                self.assertNotIn(str(self.root), run.stderr + run.stdout)
                self.git('config', '--unset', key)
        self.start()
        self.assertIn('scope_id', self.call('agent_scope', file_path='engine.py'))
        self.git('config', 'remote.origin.promisor', 'true')
        self.assertEqual('unsafe_git_config', self.call('agent_scope', file_path='engine.py')['error'])

    def test_linked_worktree_is_supported(self):
        with tempfile.TemporaryDirectory() as temp:
            linked = Path(temp, 'linked')
            self.git('worktree', 'add', '--quiet', '--detach', str(linked))
            self.start(REPOHUNTER_REPO=str(linked))
            self.assertIn('scope_id', self.call('agent_scope', file_path='engine.py'))

    def test_no_fallback_to_network_or_parent_repo(self):
        sub = self.root / 'nested'
        sub.mkdir()
        for env in ({'REPOHUNTER_REPO': str(sub)}, {'REPOHUNTER_SNAPSHOT': 'map.json'},
                    {'REPOHUNTER_REPO': 'relative'}, {'REPOHUNTER_REPO': ''}):
            with self.subTest(env=env):
                run = subprocess.run([sys.executable, '-m', 'repohunter_mcp'], input='', text=True,
                                     env=self.env(**env), capture_output=True, timeout=10)
                self.assertNotEqual(0, run.returncode)
                self.assertNotIn(str(self.root), run.stderr)
                self.assertNotIn(SENTINEL, run.stderr + run.stdout)


if __name__ == '__main__':
    unittest.main()
