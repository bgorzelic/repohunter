"""Single-checkout MCP (REPOHUNTER_REPO): behaviours test_live_checkout.py does not pin, over the real stdio transport."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_live_checkout import SENTINEL, make_repo

HERE = Path(__file__).resolve().parent
TRANSPORT_CONFIG = (('remote.origin.uploadpack', 'x'), ('remote.origin.receivepack', 'x'),
                    ('remote.origin.promisor', 'true'), ('extensions.partialClone', 'origin'),
                    ('core.sshCommand', 'ssh'), ('core.gitProxy', 'proxy'), ('core.askPass', 'ask'),
                    ('credential.helper', 'store'))


class CheckoutMCPGaps(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root, self.other = self.base / 'chosen', self.base / 'other'
        for root in (self.root, self.other):
            root.mkdir()
            make_repo(root)
        (self.other / 'only_in_other.py').write_text('x = 1\n')

    def git(self, *args, root=None):
        subprocess.run(['git', '-C', str(root or self.root), *args], check=True, capture_output=True)

    def env(self, **env):
        options = dict(os.environ, REPOHUNTER_REPO=str(self.root), REPOHUNTER_SNAPSHOT='', GITHUB_TOKEN=SENTINEL)
        options.update(env)
        return {k: v for k, v in options.items() if v is not None}

    def no_private_text(self, text):
        for private in (str(self.root), str(self.other), str(self.base), SENTINEL):
            self.assertNotIn(private, text, 'a local path or credential reached the client')

    def start(self, **env):
        self.server = subprocess.Popen([sys.executable, '-m', 'repohunter_mcp'], env=self.env(**env), cwd=str(HERE),
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(self.stop)

    def stop(self):
        self.server.stdin.close()
        self.server.wait(timeout=10)
        self.server.stdout.close()

    def request(self, method, **params):
        self.server.stdin.write(json.dumps(dict(jsonrpc='2.0', id=1, method=method, params=params)) + '\n')
        self.server.stdin.flush()
        line = self.server.stdout.readline()
        self.no_private_text(line)
        return json.loads(line)['result']

    def call(self, name, **args):
        result = self.request('tools/call', name=name, arguments=args)
        body = json.loads(result['content'][0]['text'])
        self.assertEqual(bool(body.get('error')), bool(result.get('isError')), body)  # errors are flagged as errors
        return body

    def startup(self, **env):
        run = subprocess.run([sys.executable, '-m', 'repohunter_mcp'], input='', text=True, env=self.env(**env),
                             cwd=str(HERE), capture_output=True, timeout=15)
        self.no_private_text(run.stdout + run.stderr)
        return run

    # -- surface ---------------------------------------------------------------------------------------------------
    def test_no_tool_schema_accepts_a_repository_directory_or_scope(self):
        self.start()
        tools = {t['name']: t['inputSchema'] for t in self.request('tools/list')['tools']}
        for name, schema in tools.items():
            with self.subTest(tool=name):
                self.assertIs(False, schema['additionalProperties'])
                self.assertFalse({'repo', 'root', 'path', 'cwd', 'scope', 'allowed_paths', 'base', 'head'} & set(schema['properties']))

    def test_default_mode_is_unchanged_without_a_selected_checkout(self):
        self.start(REPOHUNTER_REPO=None, REPOHUNTER_SNAPSHOT=None)
        names = {t['name'] for t in self.request('tools/list')['tools']}
        self.assertLessEqual({'evaluate_repo', 'find_repos', 'portfolio_scan'}, names)
        self.assertFalse(names & {'get_blast_radius', 'agent_scope', 'verify_scope'})  # checkout tools are opt-in only

    # -- the client cannot pick another checkout or edit the scope -----------------------------------------------
    def test_more_ways_to_name_another_checkout_are_rejected(self):
        self.start()
        for tool, args in (('get_blast_radius', {'file_path': 'engine.py', 'cwd': str(self.other)}),
                           ('agent_scope', {'file_path': '../other/engine.py'}),
                           ('verify_scope', {'scope_id': '0' * 32, 'repo': str(self.other)})):
            with self.subTest(tool=tool):
                self.assertEqual('invalid_arguments', self.call(tool, **args)['error'])
        for tool in ('get_blast_radius', 'agent_scope'):  # a file that exists only in the other repo is not mapped
            self.assertEqual('not_in_snapshot', self.call(tool, file_path='only_in_other.py')['error'])

    def test_a_client_cannot_supply_or_rewrite_a_scope(self):
        self.start()
        issued = self.call('agent_scope', file_path='engine.py')['scope_id']
        widened = {'schema': 'repohunter.agent-scope.v1', 'allowed_paths': ['client.py']}
        for args in ({'scope': widened}, {'scope_id': issued, 'scope': widened}, {'scope_id': issued, 'base': 'HEAD'},
                     {'scope_id': issued.upper()}, {'scope_id': issued[:-1]}, {'scope_id': 'x'}, {}):
            with self.subTest(args=sorted(args)):
                self.assertEqual('invalid_arguments', self.call('verify_scope', **args)['error'])
        self.assertEqual('unknown_scope', self.call('verify_scope', scope_id='0' * 32)['error'])
        self.assertNotEqual(issued, self.call('agent_scope', file_path='engine.py')['scope_id'])
        (self.root / 'client.py').write_text('import engine\n# edit\n')
        self.assertEqual('fail', self.call('verify_scope', scope_id=issued)['result'])  # the scope held is the one issued

    def test_swapping_another_checkout_into_the_chosen_path_is_detected(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.root.rename(self.base / 'moved')
        self.other.rename(self.root)  # same path, different repository (different device/inode identity)
        for tool, args in (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                           ('verify_scope', {'scope_id': scope})):
            with self.subTest(tool=tool):
                self.assertEqual('checkout_changed', self.call(tool, **args)['error'])

    # -- unsafe git configuration ----------------------------------------------------------------------------------
    def test_filter_diff_and_gpg_programs_are_refused_at_startup(self):
        for key in ('filter.x.clean', 'filter.x.smudge', 'diff.x.textconv', 'gpg.program'):
            with self.subTest(key=key):
                self.git('config', key, 'cat')
                self.assertNotEqual(0, self.startup().returncode)
                self.git('config', '--unset', key)
        self.assertEqual(0, self.startup().returncode)  # clean again: it starts (and exits on closed stdin)

    def test_external_object_store_is_refused_at_startup(self):
        info = self.root / '.git' / 'objects' / 'info'
        info.mkdir(exist_ok=True)
        (info / 'alternates').write_text(str(self.other / '.git' / 'objects') + '\n')
        self.assertNotEqual(0, self.startup().returncode)

    def test_every_tool_refuses_unsafe_config_added_while_running_and_recovers_when_it_is_removed(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        calls = (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                 ('verify_scope', {'scope_id': scope}))
        for key, value in TRANSPORT_CONFIG:
            with self.subTest(key=key):
                self.git('config', key, value)
                for name, args in calls:
                    self.assertEqual('unsafe_git_config', self.call(name, **args)['error'], name)
                self.git('config', '--unset', key)
                self.assertNotIn('error', self.call('verify_scope', scope_id=scope))
        alternates = self.root / '.git' / 'objects' / 'info' / 'alternates'
        alternates.parent.mkdir(exist_ok=True)
        alternates.write_text(str(self.other / '.git' / 'objects') + '\n')
        for name, args in calls:
            with self.subTest(alternates=name):
                self.assertEqual('unsafe_git_config', self.call(name, **args)['error'])
        alternates.unlink()
        self.assertNotIn('error', self.call('verify_scope', scope_id=scope))

    def test_startup_rejects_a_missing_path_and_a_parent_directory_but_follows_an_operator_symlink(self):
        for value in (str(self.base / 'missing'), str(self.base)):
            with self.subTest(value='missing' if 'missing' in value else 'parent'):
                self.assertNotEqual(0, self.startup(REPOHUNTER_REPO=value).returncode)
        (self.base / 'link').symlink_to(self.root)
        self.start(REPOHUNTER_REPO=str(self.base / 'link'))
        self.assertIn('scope_id', self.call('agent_scope', file_path='engine.py'))

    # -- pins and the scope store ------------------------------------------------------------------------------------
    def test_expected_head_and_digest_pins_are_enforced(self):
        self.start()
        pin = self.call('get_blast_radius', file_path='engine.py')['provenance']
        for tool in ('get_blast_radius', 'agent_scope'):
            for bad in ({'expected_head': 'a' * 40}, {'expected_digest': 'b' * 64}):
                with self.subTest(tool=tool, pin=sorted(bad)):
                    out = self.call(tool, file_path='engine.py', **bad)
                    self.assertEqual('stale_snapshot', out['error'])
                    self.assertEqual('checkout_at_request', out['provenance']['freshness_check'])
            ok = self.call(tool, file_path='engine.py', expected_head=pin['head'], expected_digest=pin['map_hash'])
            self.assertNotIn('error', ok)
        self.git('-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                 'commit', '--allow-empty', '-qm', 'move head')
        for tool in ('get_blast_radius', 'agent_scope'):  # same files, new commit: only the head pin notices
            self.assertEqual('stale_snapshot', self.call(tool, file_path='engine.py', expected_head=pin['head'])['error'])

    def test_the_server_keeps_only_the_latest_32_scopes(self):
        self.start()
        first = self.call('agent_scope', file_path='engine.py')['scope_id']
        last = [self.call('agent_scope', file_path='engine.py')['scope_id'] for _ in range(32)]
        self.assertEqual('unknown_scope', self.call('verify_scope', scope_id=first)['error'])
        self.assertIn('result', self.call('verify_scope', scope_id=last[0]))
        self.assertIn('result', self.call('verify_scope', scope_id=last[-1]))


if __name__ == '__main__':
    unittest.main()
