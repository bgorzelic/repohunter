import http.client
import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest

from repohunter_explorer import build_map, export_map, main, make_server


def _git(root, *args):
    subprocess.run(['git', '-C', str(root), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _init_repo(root):
    _git(root, 'init')
    _git(root, 'config', 'user.email', 'test@example.com')
    _git(root, 'config', 'user.name', 'Test User')


class BuildMapTests(unittest.TestCase):
    def test_authorship_splits_lines_by_commit_markers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            (root / 'a.py').write_text('x = 1\ny = 2\n', encoding='utf-8')
            _git(root, 'add', '.')
            _git(root, 'commit', '--date=2026-01-01T00:00:00', '-m', 'human work')
            with (root / 'a.py').open('a', encoding='utf-8') as f:
                f.write('z = 3\n')
            _git(root, 'commit', '--date=2026-01-02T00:00:00', '-am',
                 'ai work\n\nCo-authored-by: Claude <noreply@anthropic.com>')
            with (root / 'a.py').open('a', encoding='utf-8') as f:
                f.write('w = 4\n')
            _git(root, 'commit', '--date=2026-01-03T00:00:00', '-am', 'later, unmarked')
            with (root / 'a.py').open('a', encoding='utf-8') as f:
                f.write('v = 5\n')  # uncommitted

            graph = build_map(root)
            node = next(n for n in graph['nodes'] if n['id'] == 'a.py')
            self.assertEqual(node['authorship'],
                             {'ai': 1, 'human': 2, 'unmarked': 1, 'bot': 0, 'unknown': 1})
            meta = graph['scope']['authorship']
            self.assertEqual((meta['ai_commits'], meta['era_start'], meta['era_marker_rate']),
                             (1, '2026-01-02', 0.5))
            self.assertNotIn('anthropic', json.dumps(graph))

    def test_authorship_does_not_mistake_people_or_bots_for_ai(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            (root / 'a.py').write_text('x = 1\n', encoding='utf-8')
            _git(root, 'add', '.')
            _git(root, 'commit', '-m', 'pair\n\nCo-authored-by: Devin Smith <devin@example.com>')
            (root / 'b.py').write_text('y = 2\n', encoding='utf-8')
            _git(root, 'add', '.')
            _git(root, 'commit', '--author=dependabot[bot] <bot@example.com>', '-m', 'bump')

            graph = build_map(root)
            by_id = {n['id']: n['authorship'] for n in graph['nodes']}
            self.assertEqual(by_id['a.py'], {'ai': 0, 'human': 1, 'unmarked': 0, 'bot': 0, 'unknown': 0})
            self.assertEqual(by_id['b.py'], {'ai': 0, 'human': 0, 'unmarked': 0, 'bot': 1, 'unknown': 0})
            self.assertIsNone(graph['scope']['authorship']['era_start'])

    def test_maps_python_symbols_imports_and_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            (root / 'pkg').mkdir()
            (root / 'pkg' / '__init__.py').write_text('def root_fn():\n    pass\n', encoding='utf-8')
            (root / 'pkg' / 'sub.py').write_text(
                'import json\nfrom . import root_fn\n\nclass Worker:\n    async def run(self):\n        return 1\n',
                encoding='utf-8',
            )
            (root / 'test_pkg.py').write_text('import pkg.sub\n\ndef test_ok():\n    assert True\n', encoding='utf-8')
            (root / 'README.md').write_text('# Demo\n', encoding='utf-8')
            (root / '.env').write_text('TOKEN=secret\n', encoding='utf-8')
            (root / 'data').mkdir()
            (root / 'data' / 'dump.py').write_text('x = 1\n', encoding='utf-8')
            (root / 'binary.bin').write_bytes(b'\x00\x01\x02')
            _git(root, 'add', '.')
            # Explicitly index synthetic sensitive paths despite host/global ignore rules.
            _git(root, 'add', '-f', '.env', 'data/dump.py')
            _git(root, 'commit', '-m', 'init')

            # Uncommitted modification
            (root / 'README.md').write_text('# Demo\nUpdated\n', encoding='utf-8')

            graph = build_map(root)
            self.assertEqual(graph['schema'], 'repohunter.map.v1')
            self.assertEqual(graph['snapshot']['state'], 'modified')

            by_id = {n['id']: n for n in graph['nodes']}
            self.assertIn('pkg/__init__.py', by_id)
            self.assertIn('pkg/sub.py', by_id)
            self.assertIn('test_pkg.py', by_id)
            self.assertIn('README.md', by_id)
            self.assertTrue(by_id['README.md']['modified'])
            self.assertEqual(by_id['test_pkg.py']['role'], 'tests')
            self.assertEqual(by_id['README.md']['role'], 'docs')

            # Symbols
            sub_symbols = {(s['name'], s['kind']) for s in by_id['pkg/sub.py']['symbols']}
            self.assertIn(('Worker', 'class'), sub_symbols)
            self.assertIn(('Worker.run', 'method'), sub_symbols)

            # Edges & external modules
            edges = {(e['source'], e['target']) for e in graph['edges']}
            self.assertIn(('pkg/sub.py', 'pkg/__init__.py'), edges)
            self.assertIn(('test_pkg.py', 'pkg/sub.py'), edges)
            self.assertIn('json', graph['external_modules'])

            # Exclusions
            excluded = {e['path']: e['reason'] for e in graph['excluded']}
            self.assertEqual(excluded.get('.env'), 'outside-public-text-scope')
            self.assertEqual(excluded.get('data/dump.py'), 'outside-public-text-scope')
            self.assertEqual(excluded.get('binary.bin'), 'outside-public-text-scope')

    def test_excludes_symlinks_and_handles_parse_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_repo(root)
            (root / 'broken.py').write_text('def oops(:\n', encoding='utf-8')
            (root / 'real.md').write_text('hi\n', encoding='utf-8')
            (root / 'link.md').symlink_to(root / 'real.md')
            _git(root, 'add', '.')
            _git(root, 'commit', '-m', 'init')

            graph = build_map(root)
            by_id = {n['id']: n for n in graph['nodes']}
            self.assertEqual(by_id['broken.py']['analysis'], 'parse-error')
            excluded = {e['path']: e['reason'] for e in graph['excluded']}
            self.assertEqual(excluded.get('link.md'), 'symlink')


class ServerAndExportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        _init_repo(self.root)
        (self.root / 'app.py').write_text('x = 1\n', encoding='utf-8')
        _git(self.root, 'add', '.')
        _git(self.root, 'commit', '-m', 'init')
        self.graph = build_map(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_server_routes_security_headers_and_host_check(self):
        try:
            server = make_server(self.graph, port=0)
        except PermissionError as exc:
            self.skipTest(f'Loopback socket bind blocked in sandbox: {exc}')
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
            conn.request('GET', '/api/map', headers={'Host': f'127.0.0.1:{port}'})
            res = conn.getresponse()
            body = res.read()
            self.assertEqual(res.status, 200)
            self.assertEqual(res.getheader('X-Content-Type-Options'), 'nosniff')
            self.assertEqual(res.getheader('Referrer-Policy'), 'no-referrer')
            self.assertIn("default-src 'self'", res.getheader('Content-Security-Policy'))
            self.assertEqual(json.loads(body)['schema'], 'repohunter.map.v1')

            # DNS rebinding / invalid Host blocked
            conn.request('GET', '/api/map', headers={'Host': 'evil.example:8768'})
            res = conn.getresponse()
            res.read()
            self.assertEqual(res.status, 403)

            # Mutations rejected
            conn.request('POST', '/api/map', headers={'Host': f'127.0.0.1:{port}'})
            res = conn.getresponse()
            res.read()
            self.assertEqual(res.status, 405)

            # Unknown route 404
            conn.request('GET', '/nonexistent', headers={'Host': f'127.0.0.1:{port}'})
            res = conn.getresponse()
            res.read()
            self.assertEqual(res.status, 404)
            conn.close()
        finally:
            server.shutdown()
            server.server_close()

    def test_export_map_writes_bundle_and_refuses_overwrite(self):
        out = self.root / 'out_bundle'
        export_map(self.graph, out)
        self.assertTrue((out / 'index.html').is_file())
        self.assertTrue((out / 'app.js').is_file())
        self.assertTrue((out / 'style.css').is_file())
        self.assertTrue((out / '_headers').is_file())
        exported = json.loads((out / 'api' / 'map').read_text(encoding='utf-8'))
        self.assertEqual(exported['snapshot']['digest'], self.graph['snapshot']['digest'])

        with self.assertRaises(FileExistsError):
            export_map(self.graph, out)

    def test_cli_json_and_export(self):
        out = self.root / 'cli_export'
        self.assertEqual(main(['--repo', str(self.root), '--export', str(out)]), 0)
        self.assertTrue((out / 'api' / 'map').is_file())


if __name__ == '__main__':
    unittest.main()
