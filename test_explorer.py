"""Exercise source-derived graph evidence and its read-only transport."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request


class Explorer(unittest.TestCase):
    def setUp(self):
        self.assertIsNotNone(importlib.util.find_spec('repohunter_explorer'),
                             'The local explorer package must exist')
        import repohunter_explorer as explorer
        self.explorer = explorer
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.git('init', '-q')
        self.write('engine.py', 'def evaluate():\n    return 1\n')
        self.write('test_engine.py', 'import engine\nfrom engine import evaluate\n')
        self.write('pkg/__init__.py', '')
        self.write('pkg/a.py', 'from . import b\n')
        self.write('pkg/b.py', 'class Tool:\n    pass\n')
        self.write('README.md', '# Example\n')
        self.write('config.json', '{"private": "not for the manifest"}')
        self.write('.gitignore', 'ignored.py\n')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '-qm', 'fixture')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], text=True).strip()

    def write(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def graph(self):
        return self.explorer.build_map(self.root)

    def test_scanner_version_must_belong_to_this_install(self):
        with unittest.mock.patch.object(self.explorer.metadata, 'distribution') as lookup:
            dist = lookup.return_value
            dist.version = '1.2.3'
            dist.locate_file.return_value = self.root / 'unrelated.py'
            self.assertIsNone(self.explorer._scanner_version())
            dist.locate_file.return_value = self.explorer.__file__
            self.assertEqual('1.2.3', self.explorer._scanner_version())
            lookup.side_effect = self.explorer.metadata.PackageNotFoundError()
            self.assertIsNone(self.explorer._scanner_version())

    def test_license_scope_and_offline_diligence(self):
        from repohunter_explorer.report import diligence_mode
        self.write('engine.py', '# SPDX-License-Identifier: MIT\n')
        self.write('LICENSE.md', 'Custom terms')
        self.write('secret.py', '# SPDX-License-Identifier: ISC\n')
        self.git('add', 'engine.py', 'LICENSE.md', 'secret.py')
        self.write('local.py', '# SPDX-License-Identifier: ISC\n')
        evidence = self.graph()['scope']['licensing']
        self.assertEqual(evidence['sources_checked'], 5)
        self.assertEqual([(s['path'], s['label']) for s in evidence['signals']],
                         [('LICENSE.md', 'Unidentified'), ('engine.py', 'MIT')])
        output = self.root / 'review.html'
        args = ['--repo', str(self.root), '-o', str(output)]
        self.assertEqual(diligence_mode(args), 0)
        data = output.read_text()
        self.assertIn('<body data-diligence>', data)
        self.assertIn('function diligenceMetrics(', data)
        self.assertNotIn('<script src=', data)
        with self.assertRaises(SystemExit) as err:
            diligence_mode(args)
        self.assertEqual(err.exception.code, 2)
        self.assertEqual(data, output.read_text())

    def test_diligence_names_a_rejected_comparison_before_mapping(self):
        import contextlib
        import io
        from repohunter_explorer.report import diligence_mode
        output = self.root / 'compare.html'
        cases = {'not-a-map.json': ({'repos': []}, 'Comparison map rejected: Expected a RepoHunter map.'),
                 'incomplete.json': ({'schema': 'repohunter.map.v1'},
                                     'Comparison map rejected: Incomplete map. Export a new RepoHunter snapshot.')}
        for name, (payload, message) in cases.items():
            earlier = self.root / name
            earlier.write_text(json.dumps(payload))
            err = io.StringIO()
            with unittest.mock.patch.object(self.explorer, 'build_map', side_effect=AssertionError('mapped')), \
                    contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as exit_:
                diligence_mode(['--repo', str(self.root), '--compare', str(earlier), '-o', str(output)])
            self.assertEqual(exit_.exception.code, 2)
            self.assertIn(message, err.getvalue())
            self.assertNotIn('Check the repository, Git', err.getvalue())
            self.assertFalse(output.exists())

    def test_diligence_delegates_only_valid_public_slugs(self):
        from repohunter_explorer.report import diligence_mode
        output = self.root / 'public.html'
        with unittest.mock.patch.object(self.explorer, 'github_map', return_value=self.graph()) as fetch:
            with self.assertRaises(SystemExit):
                diligence_mode(['--github', 'bad/../repo', '-o', str(output)])
            fetch.assert_not_called()
            diligence_mode(['--github', 'a/b', '--reuse', '-o', str(output)])
            fetch.assert_called_once_with('a/b', reuse=True)
        self.assertIn('<body data-diligence>', output.read_text())

    def test_observed_imports_have_exact_source_lines(self):
        graph = self.graph()
        edges = {(e['source'], e['target'], e['line']) for e in graph['edges']}
        self.assertIn(('test_engine.py', 'engine.py', 1), edges)
        self.assertIn(('test_engine.py', 'engine.py', 2), edges)
        self.assertIn(('pkg/a.py', 'pkg/b.py', 1), edges)
        node = next(n for n in graph['nodes'] if n['id'] == 'engine.py')
        self.assertEqual([{'name': 'evaluate', 'kind': 'function', 'line': 1}], node['symbols'])
        self.assertEqual('clean', graph['snapshot']['state'])

    def test_manifest_does_not_copy_source_or_private_untracked_files(self):
        self.write('ignored.py', 'PRIVATE_IGNORED = True')
        self.write('untracked.py', 'PRIVATE_UNTRACKED = True')
        graph = self.graph()
        ids = {n['id'] for n in graph['nodes']}
        self.assertFalse({'config.json', 'ignored.py'} & ids)
        untracked = next(n for n in graph['nodes'] if n['id'] == 'untracked.py')
        self.assertEqual('untracked-metadata', untracked['analysis'])
        self.assertIsNone(untracked['sha256'])
        self.assertNotIn('not for the manifest', json.dumps(graph))
        self.assertNotIn('return 1', json.dumps(graph))

    def test_repo_config_cannot_run_commands_during_mapping(self):
        marker = self.root.parent / (self.root.name + '-fsmonitor-ran')
        hook = self.root.parent / (self.root.name + '-fsmonitor.sh')
        hook.write_text('#!/bin/sh\ntouch "%s"\nprintf "\\0"\n' % marker)
        hook.chmod(0o755)
        self.addCleanup(lambda: [f.unlink(missing_ok=True) for f in (hook, marker)])
        self.git('config', 'core.fsmonitor', str(hook))
        self.explorer.build_map(self.root)
        self.assertFalse(marker.exists(), 'a repo-configured fsmonitor command was executed')

    def _filter_marker(self):
        marker = self.root.parent / (self.root.name + '-filter-ran')
        self.addCleanup(lambda: marker.unlink(missing_ok=True))
        self.write('.gitattributes', '*.py filter=evil diff=evil\n')
        self.write('engine.py', 'def evaluate():\n    return 2  # changed so git must re-read it\n')
        return marker

    def test_repo_filter_drivers_are_refused_not_run(self):
        marker = self._filter_marker()
        self.git('config', 'filter.evil.clean', 'touch "%s"; cat' % marker)
        self.git('config', 'diff.evil.textconv', 'touch "%s"; cat' % marker)
        with self.assertRaises(self.explorer.RepoCommandConfig):
            self.explorer.build_map(self.root)
        self.assertFalse(marker.exists(), 'a repo-configured filter or diff driver was executed')

    def test_repo_textconv_driver_is_refused_before_blame_can_run_it(self):
        marker = self._filter_marker()
        self.git('config', 'diff.evil.textconv', 'touch "%s"; cat' % marker)
        with self.assertRaises(self.explorer.RepoCommandConfig):
            self.explorer.build_map(self.root)
        self.assertFalse(marker.exists(), 'a repo-configured textconv driver was executed')

    def _sign_head_with_fake_signature(self):
        raw = self.git('cat-file', 'commit', 'HEAD')
        headers, _, message = raw.partition('\n\n')
        signature = 'gpgsig -----BEGIN PGP SIGNATURE-----\n \n AAAA\n -----END PGP SIGNATURE-----'
        signed = subprocess.run(['git', '-C', str(self.root), 'hash-object', '-t', 'commit', '-w', '--stdin'],
                                input=headers + '\n' + signature + '\n\n' + message + '\n', text=True,
                                capture_output=True, check=True).stdout.strip()
        self.git('update-ref', 'HEAD', signed)

    def test_signature_verification_cannot_run_a_gpg_program(self):
        marker = self.root.parent / (self.root.name + '-gpg-ran')
        gpg = self.root.parent / (self.root.name + '-gpg.sh')
        gpg.write_text('#!/bin/sh\ntouch "%s"\n' % marker)
        gpg.chmod(0o755)
        self.addCleanup(lambda: [f.unlink(missing_ok=True) for f in (gpg, marker)])
        self._sign_head_with_fake_signature()  # git only calls gpg for commits that carry a signature
        self.git('config', 'log.showSignature', 'true')
        # A repo-defined program is refused outright.
        self.git('config', 'gpg.program', str(gpg))
        with self.assertRaises(self.explorer.RepoCommandConfig):
            self.explorer.build_map(self.root)
        self.git('config', '--unset', 'gpg.program')
        # A program from the user's own config is trusted, but log.showSignature must still be off.
        global_config = self.root.parent / (self.root.name + '-global-gpg.cfg')
        global_config.write_text('[gpg]\n\tprogram = %s\n' % gpg)
        self.addCleanup(lambda: global_config.unlink(missing_ok=True))
        with unittest.mock.patch.dict('os.environ', {'GIT_CONFIG_GLOBAL': str(global_config)}):
            self.explorer.build_map(self.root)
        self.assertFalse(marker.exists(), 'git log ran a gpg program to verify signatures')

    def test_filter_drivers_from_included_and_worktree_config_are_refused(self):
        marker = self._filter_marker()
        include = self.root.parent / (self.root.name + '-include.cfg')
        include.write_text('[filter "a=b.c"]\n\tclean = touch "%s"; cat\n' % marker)
        self.addCleanup(lambda: include.unlink(missing_ok=True))
        self.git('config', 'include.path', str(include))
        with self.assertRaises(self.explorer.RepoCommandConfig):
            self.explorer.build_map(self.root)
        self.git('config', '--unset', 'include.path')
        self.git('config', 'extensions.worktreeConfig', 'true')
        self.git('config', '--worktree', 'filter.w.smudge', 'touch "%s"' % marker)
        with self.assertRaises(self.explorer.RepoCommandConfig):
            self.explorer.build_map(self.root)
        self.assertFalse(marker.exists(), 'a repo-configured filter was executed')

    def test_users_own_global_filter_driver_such_as_lfs_is_not_refused(self):
        global_config = self.root.parent / (self.root.name + '-global.cfg')
        global_config.write_text('[filter "lfs"]\n\tclean = cat\n\tsmudge = cat\n\tprocess = cat\n')
        self.addCleanup(lambda: global_config.unlink(missing_ok=True))
        with unittest.mock.patch.dict('os.environ', {'GIT_CONFIG_GLOBAL': str(global_config)}):
            self.assertEqual(self.explorer.build_map(self.root)['snapshot']['head'],
                             self.git('rev-parse', 'HEAD'))

    def test_symlink_and_deleted_files_are_not_followed(self):
        (self.root / 'engine.py').unlink()
        (self.root / 'engine.py').symlink_to('/etc/hosts')
        (self.root / 'README.md').unlink()
        graph = self.graph()
        ids = {n['id'] for n in graph['nodes']}
        self.assertNotIn('engine.py', ids)
        self.assertNotIn('README.md', ids)
        self.assertIn('symlink', {x['reason'] for x in graph['excluded']})

    def test_digest_is_repeatable_and_changes_with_content(self):
        before = self.graph()
        self.assertEqual(before['snapshot']['digest'], self.graph()['snapshot']['digest'])
        self.write('engine.py', 'def evaluate():\n    return 2\n')
        after = self.graph()
        self.assertNotEqual(before['snapshot']['digest'], after['snapshot']['digest'])
        self.assertEqual('modified', after['snapshot']['state'])
        self.assertTrue(next(n for n in after['nodes'] if n['id'] == 'engine.py')['modified'])

    def test_digest_covers_edges_parser_and_analysis_but_not_order(self):
        digest = self.explorer.map_digest
        nodes = [{'id': 'a.ts', 'sha256': 'a' * 64, 'analysis': 'typescript-ast'},
                 {'id': 'b.ts', 'sha256': None, 'analysis': 'untracked-metadata'}]
        edges = [{'source': 'a.ts', 'target': 'b.ts', 'line': 1, 'kind': 'import', 'evidence': 'typescript-ast'},
                 {'source': 'b.ts', 'target': 'a.ts', 'line': 2, 'kind': 'import', 'evidence': 'typescript-ast'}]
        base = digest(nodes, edges, 'p' * 64, '5.9.3')
        self.assertRegex(base, '^[0-9a-f]{64}$')
        self.assertEqual(base, digest(nodes[::-1], edges[::-1], 'p' * 64, '5.9.3'))
        self.assertEqual(base, digest(nodes, [dict(edges[0], type_only=False), edges[1]], 'p' * 64, '5.9.3'))
        changed = [
            digest(nodes, [dict(edges[0], kind='mock'), edges[1]], 'p' * 64, '5.9.3'),
            digest(nodes, [dict(edges[0], type_only=True), edges[1]], 'p' * 64, '5.9.3'),
            digest(nodes, edges[:1], 'p' * 64, '5.9.3'),
            digest([dict(nodes[0], analysis='parse-error'), nodes[1]], edges, 'p' * 64, '5.9.3'),
            digest(nodes, edges, 'q' * 64, '5.9.3'),  # parser edited, compiler unchanged
            digest(nodes, edges, 'p' * 64, None),  # compiler unavailable
            digest(nodes, edges, 'p' * 64, '6.0.0')]
        self.assertEqual(len(changed) + 1, len({base, *changed}))

    def test_parser_change_alone_makes_an_older_map_reject_the_new_pin(self):
        from unittest import mock
        from repohunter_explorer import mcp_tools
        old = self.graph()
        self.assertEqual(2, old['snapshot']['digest_version'])
        self.assertEqual(self.explorer._analyzer_id(), old['snapshot']['analyzer'])
        with mock.patch.object(self.explorer, '_analyzer_id', return_value='f' * 64):
            new = self.graph()  # same file bytes, different extraction code
        self.assertEqual([n['sha256'] for n in old['nodes']], [n['sha256'] for n in new['nodes']])
        self.assertNotEqual(old['snapshot']['digest'], new['snapshot']['digest'])
        path = self.root / 'old-map.json'
        path.write_text(json.dumps(old))
        blast = mcp_tools.local_skills(path)['get_blast_radius'][0]
        stale = blast({'file_path': 'engine.py', 'expected_digest': new['snapshot']['digest']})
        self.assertEqual('stale_snapshot', stale['error'])
        current = blast({'file_path': 'engine.py', 'expected_digest': old['snapshot']['digest']})
        self.assertNotIn('error', current)
        self.assertEqual(2, current['provenance']['map_hash_version'])

    def test_broken_and_oversize_files_are_explicit(self):
        self.write('engine.py', 'def invalid(\n')
        self.write('README.md', 'x' * (self.explorer.MAX_BYTES + 1))
        graph = self.graph()
        node = next(n for n in graph['nodes'] if n['id'] == 'engine.py')
        self.assertEqual('parse-error', node['analysis'])
        self.assertIn('size-limit', {x['reason'] for x in graph['excluded']})

    def test_server_is_read_only_and_does_not_serve_repo_files(self):
        server = self.explorer.make_server(self.graph(), port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = 'http://127.0.0.1:%d' % server.server_port
        with urllib.request.urlopen(base + '/api/map') as response:
            self.assertEqual('repohunter.map.v1', json.load(response)['schema'])
            self.assertIn("default-src 'self'", response.headers['Content-Security-Policy'])
        for path in ('/engine.py', '/../../config.json', '/api/map?path=/etc/hosts'):
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base + path)
            self.assertEqual(404, error.exception.code)
            error.exception.close()
        request = urllib.request.Request(base + '/api/map', data=b'{}')
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        self.assertEqual(405, error.exception.code)
        error.exception.close()
        request = urllib.request.Request(base + '/api/map', headers={'Host': 'attacker.invalid'})
        with self.assertRaises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)
        self.assertEqual(403, error.exception.code)
        error.exception.close()

    def test_viewer_assets_are_packaged_and_available(self):
        server = self.explorer.make_server(self.graph(), port=0)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        for path, content_type in (('/', 'text/html'), ('/app.js', 'text/javascript'),
                                   ('/style.css', 'text/css'), ('/?file=engine.py', 'text/html'),
                                   ('/recommend.js','text/javascript'), ('/assignment.js','text/javascript'),
                                   ('/metrics.js','text/javascript'), ('/diligence.js','text/javascript'),
                                   ('/queue.js','text/javascript'), ('/workbench.js','text/javascript'),
                                   ('/cycle.js','text/javascript'), ('/buyer.js','text/javascript'), ('/review.js','text/javascript')):
            with urllib.request.urlopen('http://127.0.0.1:%d%s' % (server.server_port, path)) as response:
                self.assertTrue(response.headers['Content-Type'].startswith(content_type))
                self.assertGreater(len(response.read()), 100)

    def test_static_export_matches_evidence_and_refuses_overwrite(self):
        graph = self.graph()
        destination = self.root / 'demo-output'
        self.explorer.export_map(graph, destination)
        self.assertEqual(graph, json.loads((destination / 'api/map').read_text()))
        assets = Path(self.explorer.__file__).parent / 'static'
        for name in ('index.html', 'style.css', *self.explorer.VIEWER_SCRIPTS):
            self.assertEqual((assets / name).read_bytes(), (destination / name).read_bytes())
        self.assertIn("script-src 'self'", (destination / '_headers').read_text())
        with self.assertRaises(FileExistsError):
            self.explorer.export_map(graph, destination)

    def test_repo_typescript_is_found_but_only_shallowest_real_file_counts(self):
        compiler = 'node_modules/typescript/lib/typescript.js'
        self.write('web/' + compiler, '// fixture\n')
        self.write('web/deep/er/est/' + compiler, '// too deep\n')
        self.write('web/node_modules/other/' + compiler, '// inside node_modules is not searched\n')
        found = self.explorer.find_repo_typescript(self.root)
        self.assertEqual((self.root / 'web' / compiler).resolve(), found)
        self.write(compiler, '// root-level wins\n')
        self.assertEqual((self.root / compiler).resolve(), self.explorer.find_repo_typescript(self.root))

    def test_repo_typescript_ignores_symlinks_and_absence(self):
        self.assertIsNone(self.explorer.find_repo_typescript(self.root))
        outside = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(outside, ignore_errors=True))
        (outside / 'typescript.js').write_text('// elsewhere\n')
        lib = self.root / 'pkg' / 'node_modules' / 'typescript' / 'lib'
        lib.mkdir(parents=True)
        (lib / 'typescript.js').symlink_to(outside / 'typescript.js')
        self.assertIsNone(self.explorer.find_repo_typescript(self.root))

    def test_repo_typescript_is_only_run_with_explicit_trust(self):
        import contextlib, io, os
        compiler = self.root / 'web' / 'node_modules' / 'typescript' / 'lib' / 'typescript.js'
        compiler.parent.mkdir(parents=True)
        compiler.write_text('// fixture\n')

        def run(*flags):
            err = io.StringIO()
            with unittest.mock.patch.dict(os.environ, clear=False), \
                    unittest.mock.patch.object(self.explorer, '_trusted_compiler', return_value=None), \
                    unittest.mock.patch.object(self.explorer.shutil, 'which',
                                               lambda name: '/usr/bin/node' if name == 'node' else None), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                os.environ.pop('REPOHUNTER_TYPESCRIPT', None)
                self.explorer.main(['--repo', str(self.root), '--json', *flags])
                return os.environ.get('REPOHUNTER_TYPESCRIPT'), err.getvalue()

        configured, message = run()
        self.assertIsNone(configured)
        self.assertIn('--trust-repo-typescript', message)
        configured, message = run('--trust-repo-typescript')
        self.assertEqual(str(compiler.resolve()), configured)

        # A tsc on PATH (possibly broken) must not swallow an explicit opt-in.
        with unittest.mock.patch.object(self.explorer.shutil, 'which', lambda name: '/usr/bin/' + name):
            err = io.StringIO()
            with unittest.mock.patch.dict(os.environ, clear=False), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                os.environ.pop('REPOHUNTER_TYPESCRIPT', None)
                self.explorer.main(['--repo', str(self.root), '--json', '--trust-repo-typescript'])
                self.assertEqual(str(compiler.resolve()), os.environ.get('REPOHUNTER_TYPESCRIPT'))

    def test_default_port_falls_back_when_busy_but_explicit_port_does_not(self):
        graph = self.graph()
        # Use a throwaway "default" so the test does not depend on 8768 being free on this machine.
        blocker = self.explorer.make_server(graph, port=0)
        self.addCleanup(blocker.server_close)
        busy = blocker.server_port
        with unittest.mock.patch.object(self.explorer, 'DEFAULT_PORT', busy):
            fallback = self.explorer.bind_server(graph)
            self.addCleanup(fallback.server_close)
            self.assertNotEqual(busy, fallback.server_port)
            with self.assertRaises(OSError):
                self.explorer.bind_server(graph, busy)

    def test_class_methods_are_source_evidence_not_runtime_calls(self):
        self.write('pkg/b.py', 'class Tool:\n    def run(self):\n        pass\n')
        node = next(n for n in self.graph()['nodes'] if n['id'] == 'pkg/b.py')
        self.assertIn({'name': 'Tool.run', 'kind': 'method', 'line': 2}, node['symbols'])

    def test_overdeep_relative_import_does_not_invent_internal_edge(self):
        self.write('pkg/a.py', 'from ...engine import evaluate\n')
        graph = self.graph()
        self.assertFalse([e for e in graph['edges'] if e['source'] == 'pkg/a.py'])

    def test_static_json_route_has_portable_content_type(self):
        from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
        from functools import partial
        graph = self.graph()
        destination = self.root / 'static-output'
        self.explorer.export_map(graph, destination)
        server = ThreadingHTTPServer(('127.0.0.1', 0),
                                     partial(SimpleHTTPRequestHandler, directory=str(destination)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        with urllib.request.urlopen('http://127.0.0.1:%d/api/map.json' % server.server_port) as response:
            self.assertIn('application/json', response.headers['Content-Type'])
            self.assertEqual(graph, json.load(response))
