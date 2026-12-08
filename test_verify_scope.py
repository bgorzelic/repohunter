"""verify-scope: does a change stay inside a saved agent scope, and was the scope still current?"""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import repohunter_explorer as explorer
from repohunter_explorer import verify_scope


class VerifyScope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'repo'
        self.root.mkdir()
        self.git('init', '-q', '-b', 'main')
        self.write('engine.py', 'def evaluate():\n    return 1\n')
        self.write('test_engine.py', 'from engine import evaluate\n')
        self.write('cli.py', 'import engine\n')
        self.write('other.py', 'VALUE = 1\n')
        self.base = self.commit('fixture')
        self.scope = explorer.build_map(self.root)['agent_scopes']['engine.py']
        self.scope_file = Path(self.tmp.name) / 'agent_scope.json'  # outside the repo
        self.save(self.scope)

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True,
                                       stderr=subprocess.DEVNULL).strip()

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self, message):
        self.git('add', '-A')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', message)
        return self.git('rev-parse', 'HEAD')

    def save(self, scope):
        self.scope_file.write_text(json.dumps(scope))

    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = verify_scope.main(['--repo', str(self.root), '--scope', str(self.scope_file), '--json', *args])
        return code, (json.loads(out.getvalue()) if out.getvalue().strip() else None), err.getvalue()

    def test_fixture_scope_has_the_expected_shape(self):
        self.assertEqual(self.scope['allowed_paths'], ['engine.py', 'test_engine.py'])
        self.assertEqual(self.scope['read_only_paths'], ['cli.py'])

    def test_no_change_and_allowed_changes_pass(self):
        code, report, _ = self.run_cli()
        self.assertEqual((code, report['result'], report['changed_count']), (0, 'pass', 0))
        self.write('engine.py', 'def evaluate():\n    return 2\n')
        self.write('test_engine.py', 'from engine import evaluate\nassert evaluate() == 2\n')
        code, report, _ = self.run_cli()
        self.assertEqual((code, report['result'], report['violations']), (0, 'pass', []))
        self.assertEqual(report['mode'], 'worktree')

    def test_read_only_forbidden_new_and_deleted_paths_are_violations(self):
        self.write('cli.py', 'import engine\nprint(1)\n')        # read-only neighbor
        self.write('other.py', 'VALUE = 2\n')                    # unrelated tracked file
        self.write('brand_new.py', 'x = 1\n')                    # untracked file
        (self.root / 'test_engine.py').unlink()                  # deleting an allowed path is allowed
        code, report, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertEqual(sorted((v['path'], v['kind']) for v in report['violations']),
                         [('brand_new.py', 'forbidden'), ('cli.py', 'read_only'), ('other.py', 'forbidden')])

    def test_submodule_pointer_changes_are_violations_in_both_modes(self):
        self.git('update-index', '--add', '--cacheinfo', '160000,%s,vendor/lib' % self.base)
        code, report, _ = self.run_cli()                         # staged only
        self.assertEqual((code, [v['path'] for v in report['violations']]), (1, ['vendor/lib']))
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'gitlink')
        head = self.git('rev-parse', 'HEAD')
        for args in ((), ('--base', self.base, '--head', head)):
            code, report, _ = self.run_cli(*args)
            self.assertEqual((code, [v['path'] for v in report['violations']]), (1, ['vendor/lib']), args)

    def test_self_hiding_gitignore_is_flagged_and_ignored_files_are_counted(self):
        self.write('hidden/.gitignore', '*\n')                   # ignores itself and everything beside it
        self.write('hidden/payload.py', 'x = 1\n')
        code, report, _ = self.run_cli()
        self.assertEqual((code, [(v['path'], v['status']) for v in report['violations']]),
                         (1, [('hidden/.gitignore', '!!')]))
        self.assertTrue(any('ignored by Git' in note for note in report['notes']))

    def test_rename_out_of_an_allowed_path_flags_the_new_name(self):
        self.git('mv', 'engine.py', 'engine2.py')
        code, report, _ = self.run_cli()
        self.assertEqual(code, 1)
        self.assertEqual([(v['path'], v['kind']) for v in report['violations']], [('engine2.py', 'forbidden')])

    def test_commit_mode_diffs_from_the_merge_base_not_the_base_tip(self):
        self.git('checkout', '-q', '-b', 'agent')
        self.write('engine.py', 'def evaluate():\n    return 3\n')
        head = self.commit('agent change')
        self.git('checkout', '-q', 'main')
        self.write('other.py', 'VALUE = 99\n')                   # main moved on after the branch point
        main_tip = self.commit('unrelated change on main')
        code, report, _ = self.run_cli('--base', main_tip, '--head', head)
        self.assertEqual((code, report['mode'], report['violations']), (0, 'commits', []))
        self.assertEqual(report['start'], self.base)
        # The working tree (now on main, with a forbidden edit) is not read in commit mode.
        self.write('cli.py', 'import engine\nprint(2)\n')
        self.assertEqual(self.run_cli('--base', main_tip, '--head', head)[0], 0)

    def test_commit_mode_reports_committed_violations(self):
        self.git('checkout', '-q', '-b', 'agent')
        self.write('other.py', 'VALUE = 5\n')
        head = self.commit('out of scope')
        code, report, _ = self.run_cli('--base', self.base, '--head', head)
        self.assertEqual((code, [v['path'] for v in report['violations']]), (1, ['other.py']))

    def test_evidence_that_moved_before_the_change_is_stale_not_a_violation(self):
        self.write('cli.py', 'import engine\n# edited by someone else\n')
        moved = self.commit('upstream edit to a read-only neighbor')
        self.write('engine.py', 'def evaluate():\n    return 4\n')
        code, report, _ = self.run_cli('--base', moved)
        self.assertEqual((code, report['violations']), (1, []))
        self.assertEqual([(s['path'], s['reason']) for s in report['stale_evidence']],
                         [('cli.py', 'changed_before_start')])

    def test_modified_snapshot_and_null_hashes_are_unverifiable_not_stale(self):
        scope = dict(self.scope, snapshot=dict(self.scope['snapshot'], state='modified'),
                     evidence_hashes=dict(self.scope['evidence_hashes'], **{'engine.py': '0' * 64, 'cli.py': None}))
        self.save(scope)
        code, report, _ = self.run_cli()
        self.assertEqual((code, report['stale_evidence']), (0, []))
        self.assertEqual(sorted((u['path'], u['reason']) for u in report['unverifiable']),
                         [('cli.py', 'no_recorded_hash'), ('engine.py', 'snapshot_had_uncommitted_changes')])

    def test_malformed_or_unsafe_scopes_fail_closed(self):
        bad = [dict(self.scope, schema='something.else'),
               dict(self.scope, allowed_paths=['../outside.py']),
               dict(self.scope, allowed_paths='engine.py'),
               dict(self.scope, read_only_paths=[7]),
               dict(self.scope, evidence_hashes={'engine.py': 'nothex'}),
               dict(self.scope, snapshot={'head': '--upload-pack=x'}),
               ['not', 'an', 'object']]
        for scope in bad:
            self.save(scope)
            code, report, err = self.run_cli()
            self.assertEqual((code, report), (2, None), scope)
            self.assertIn('scope', err.lower())
        self.scope_file.write_text('{not json')
        self.assertEqual(self.run_cli()[0], 2)

    def test_glob_looking_allowed_paths_are_exact_strings_not_patterns(self):
        self.save(dict(self.scope, allowed_paths=['*.py'], read_only_paths=[], evidence_hashes={}))
        self.write('engine.py', 'def evaluate():\n    return 6\n')
        code, report, _ = self.run_cli()
        self.assertEqual((code, [v['path'] for v in report['violations']]), (1, ['engine.py']))

    def test_unknown_or_option_like_refs_cannot_verify(self):
        for ref in ('no-such-ref', '--output=/tmp/x', '0' * 40):
            code, report, err = self.run_cli('--base=' + ref)  # '=' form, so argparse hands it through
            self.assertEqual((code, report), (2, None), ref)
            self.assertIn('fetch-depth', err)

    def test_scope_read_from_the_base_commit_ignores_a_rewritten_scope_file(self):
        self.write('agent_scope.json', json.dumps(self.scope))
        base = self.commit('commit the scope on the base branch')
        self.git('checkout', '-q', '-b', 'agent')
        widened = dict(self.scope, allowed_paths=[*self.scope['allowed_paths'], 'other.py'])
        self.write('agent_scope.json', json.dumps(widened))      # the change rewrites its own gate
        self.write('other.py', 'VALUE = 7\n')
        head = self.commit('widen scope and edit outside it')
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = verify_scope.main(['--repo', str(self.root), '--scope', 'agent_scope.json', '--scope-at-base',
                                      '--base', base, '--head', head, '--json'])
        report = json.loads(out.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(sorted(v['path'] for v in report['violations']), ['agent_scope.json', 'other.py'])

    def test_scope_at_base_needs_an_explicit_base_and_a_safe_relative_path(self):
        for args in (['--scope', 'agent_scope.json', '--scope-at-base'],
                     ['--scope', '../agent_scope.json', '--scope-at-base', '--base', self.base]):
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(verify_scope.main(['--repo', str(self.root), *args]), 2)

    def test_untracked_scope_file_inside_the_repo_is_noted_not_flagged(self):
        self.scope_file = self.root / 'agent_scope.json'
        self.save(self.scope)
        code, report, _ = self.run_cli()
        self.assertEqual((code, report['violations']), (0, []))
        self.assertTrue(any('not protected' in note for note in report['notes']))

    def test_worktree_mode_refuses_repo_defined_filter_commands_but_commit_mode_does_not_need_to(self):
        self.git('config', 'filter.evil.clean', 'cat')
        code, report, err = self.run_cli()
        self.assertEqual((code, report), (2, None))
        self.assertIn('filter', err)
        self.assertEqual(self.run_cli('--base', self.base, '--head', self.base)[0], 0)

    def test_text_output_and_cli_dispatch(self):
        import repohunter
        self.write('other.py', 'VALUE = 8\n')
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = repohunter.main(['verify-scope', '--repo', str(self.root), '--scope', str(self.scope_file)])
        self.assertEqual(code, 1)
        self.assertIn('FAIL', out.getvalue())
        self.assertIn('"other.py"', out.getvalue())


if __name__ == '__main__':
    unittest.main()
