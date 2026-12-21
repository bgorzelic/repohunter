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

    def test_exactly_32_scopes_are_all_kept_and_the_33rd_evicts_only_the_oldest(self):
        self.start()
        ids = [self.call('agent_scope', file_path='engine.py')['scope_id'] for _ in range(32)]
        self.assertEqual(32, len(set(ids)))
        for handle in ids:
            self.assertIn('result', self.call('verify_scope', scope_id=handle))
        newest = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.assertEqual('unknown_scope', self.call('verify_scope', scope_id=ids[0])['error'])
        for handle in ids[1:] + [newest]:
            self.assertIn('result', self.call('verify_scope', scope_id=handle))

    def test_a_refused_request_does_not_consume_a_scope_slot(self):
        self.start()
        first = self.call('agent_scope', file_path='engine.py')['scope_id']
        for _ in range(40):  # none of these issue a scope, so none may evict anything
            self.assertEqual('not_in_snapshot', self.call('agent_scope', file_path='only_in_other.py')['error'])
            self.assertEqual('stale_snapshot', self.call('agent_scope', file_path='engine.py', expected_head='a' * 40)['error'])
            self.assertEqual('invalid_arguments', self.call('agent_scope', file_path='engine.py', cwd='/')['error'])
        self.assertIn('result', self.call('verify_scope', scope_id=first))

    # -- the scope outlives edits, commits and a moved HEAD ----------------------------------------------------------
    def test_committing_an_out_of_scope_edit_does_not_launder_it(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.assertEqual('pass', self.call('verify_scope', scope_id=scope)['result'])
        (self.root / 'client.py').write_text('import engine\n# committed\n')
        self.git('add', 'client.py')
        self.git('-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'out of scope')
        report = self.call('verify_scope', scope_id=scope)
        self.assertEqual('fail', report['result'])
        self.assertEqual(['client.py'], [v['path'] for v in report['violations']])
        self.assertEqual(scope, report['scope_id'])

    def test_a_scope_issued_before_head_moved_is_still_held_after_it(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.git('-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                 'commit', '--allow-empty', '-qm', 'move head')
        self.assertEqual('pass', self.call('verify_scope', scope_id=scope)['result'])
        newer = self.call('agent_scope', file_path='engine.py')
        self.assertNotEqual(scope, newer['scope_id'])
        self.assertIn('result', self.call('verify_scope', scope_id=scope))

    # -- identity re-check -------------------------------------------------------------------------------------------
    def test_replacing_dot_git_in_place_is_detected_by_every_tool(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        (self.root / '.git').rename(self.root / '.git-old')  # same root directory, brand-new repository metadata
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=T', '-c', 'user.email=t@example.invalid', '-c', 'commit.gpgsign=false',
                 'commit', '-qm', 'fresh')
        for tool, args in (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                           ('verify_scope', {'scope_id': scope})):
            with self.subTest(tool=tool):
                self.assertEqual('checkout_changed', self.call(tool, **args)['error'])

    def test_removing_the_checkout_while_running_fails_closed_for_every_tool(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.root.rename(self.base / 'gone')
        for tool, args in (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                           ('verify_scope', {'scope_id': scope})):
            with self.subTest(tool=tool):
                out = self.call(tool, **args)  # call() also proves the response carries no local path
                self.assertIn('error', out)
                self.assertNotIn('result', out)

    # -- more unsafe configuration, at runtime, on every tool --------------------------------------------------------
    def test_every_tool_refuses_filter_diff_and_gpg_programs_added_while_running(self):
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        calls = (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                 ('verify_scope', {'scope_id': scope}))
        for key in ('filter.x.clean', 'filter.x.smudge', 'filter.x.process', 'diff.x.textconv', 'gpg.program'):
            with self.subTest(key=key):
                self.git('config', key, 'cat')
                for name, args in calls:
                    self.assertEqual('unsafe_git_config', self.call(name, **args)['error'], name)
                self.git('config', '--unset', key)
                self.assertNotIn('error', self.call('verify_scope', scope_id=scope))

    def test_unsafe_config_pulled_in_through_an_included_file_is_refused(self):
        extra = self.base / 'extra.gitconfig'
        extra.write_text('[core]\n\tsshCommand = ssh\n')
        self.git('config', 'include.path', str(extra))
        self.assertNotEqual(0, self.startup().returncode)
        self.git('config', '--unset', 'include.path')
        self.start()
        scope = self.call('agent_scope', file_path='engine.py')['scope_id']
        self.git('config', 'include.path', str(extra))
        for tool, args in (('get_blast_radius', {'file_path': 'engine.py'}), ('agent_scope', {'file_path': 'engine.py'}),
                           ('verify_scope', {'scope_id': scope})):
            with self.subTest(tool=tool):
                self.assertEqual('unsafe_git_config', self.call(tool, **args)['error'])

    # -- startup layouts ---------------------------------------------------------------------------------------------
    def test_startup_rejects_a_dot_git_symlink_and_a_forged_linked_worktree_pointer(self):
        linked = self.base / 'symlinked'
        linked.mkdir()
        (linked / '.git').symlink_to(self.other / '.git')
        self.assertNotEqual(0, self.startup(REPOHUNTER_REPO=str(linked)).returncode)
        forged = self.base / 'forged'
        forged.mkdir()
        (forged / '.git').write_text(f'gitdir: {self.other / ".git"}\n')  # a real repo, but not a worktree of itself
        self.assertNotEqual(0, self.startup(REPOHUNTER_REPO=str(forged)).returncode)

    def test_choosing_a_repo_and_a_snapshot_together_is_refused_even_for_a_real_file(self):
        snapshot = self.base / 'map.json'
        snapshot.write_text('{}')
        run = self.startup(REPOHUNTER_SNAPSHOT=str(snapshot))
        self.assertNotEqual(0, run.returncode)
        self.assertEqual('', run.stdout)

    # -- the wire protocol -------------------------------------------------------------------------------------------
    def test_malformed_tool_calls_get_a_specific_path_free_error_and_the_server_keeps_serving(self):
        self.start()
        cases = ((dict(name='get_blast_radius', arguments='engine.py'), 'invalid_arguments'),
                 (dict(name='get_blast_radius', arguments=['engine.py']), 'invalid_arguments'),
                 (dict(name='agent_scope', arguments=None), 'invalid_arguments'),
                 (dict(name='verify_scope', arguments=7), 'invalid_arguments'),
                 (dict(name='get_blast_radius', arguments={'file_path': ['engine.py']}), 'invalid_arguments'),
                 (dict(name='agent_scope', arguments={'file_path': 5}), 'invalid_arguments'),
                 (dict(name='no_such_tool', arguments={'file_path': 'engine.py'}), 'unknown_tool'),
                 (dict(name=5, arguments={}), 'unknown_tool'),
                 (['engine.py'], 'invalid_arguments'))  # params that are not an object
        for params, code in cases:
            with self.subTest(params=params):
                self.server.stdin.write(json.dumps(dict(jsonrpc='2.0', id=1, method='tools/call', params=params)) + '\n')
                self.server.stdin.flush()
                line = self.server.stdout.readline()
                self.assertTrue(line, 'the server exited')
                self.no_private_text(line)
                result = json.loads(line)['result']
                self.assertTrue(result['isError'])
                self.assertEqual(code, json.loads(result['content'][0]['text'])['error'])
        self.assertIn('scope_id', self.call('agent_scope', file_path='engine.py'))


if __name__ == '__main__':
    unittest.main()
