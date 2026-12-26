"""Check actual Git evidence and self-contained HTML output."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from repohunter import generate_report
from repohunter_explorer import build_map


class ProvenanceMap(unittest.TestCase):
    def test_declarations_and_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                subprocess.run(['git', '-C', str(root), '-c', 'user.email=fixture@example.invalid',
                                '-c', 'user.name=Fixture', '-c', 'commit.gpgsign=false', *args], check=True)

            git('init', '-q')
            (root / 'app.py').write_text(''.join(f'value_{i} = {i}\n' for i in range(12)))
            git('add', 'app.py')
            git('commit', '-qm', 'change\n\nAI-Tool: Codex\nAI-Model: gpt-4o\nHuman-Reviewed: yes')
            before = build_map(root)
            self.assertNotIn('fingerprints', before['nodes'][0])
            self.assertNotIn('reuse', before['scope'])
            (root / 'untracked.py').write_text('sensitive body\n' * 10)
            after = build_map(root, reuse=True)
            node, untracked = after['nodes']
            self.assertTrue(node['fingerprints'])
            self.assertNotIn('fingerprints', untracked)
            self.assertEqual(node['declarations'], {'tools': {'Codex': 1}, 'models': {'gpt-4o': 1},
                                                    'human_involvement': 1, 'conflicts': 0})
            self.assertNotIn('fixture@example.invalid', json.dumps(after))
            self.assertNotIn('sensitive body', json.dumps(after))

    def test_unnamed_ai_use_is_retained(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'app.py').write_text('value = 1\n')
            for args in [('init', '-q'), ('add', 'app.py'),
                         ('commit', '-qm', 'edit\n\nAI-Assisted: yes')]:
                subprocess.run(['git', '-C', str(root), '-c', 'user.name=Fixture',
                                '-c', 'user.email=fixture@example.invalid', '-c', 'commit.gpgsign=false',
                                *args], check=True)
            graph = build_map(root)
            self.assertEqual(graph['nodes'][0]['authorship']['ai'], 1)
            self.assertEqual(graph['scope']['authorship']['ai_commits'], 1)
            self.assertEqual(graph['nodes'][0]['declarations']['tools'], {'AI (tool unspecified)': 1})

    def test_lines_are_split_by_declared_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def git(*args):
                subprocess.run(['git', '-C', str(root), '-c', 'user.email=fixture@example.invalid',
                                '-c', 'user.name=Fixture', '-c', 'commit.gpgsign=false', *args], check=True)

            clock = iter(range(1700000000, 1800000000, 3600))

            def commit(lines, message):
                with (root / 'app.py').open('a') as f:
                    f.write(''.join(f'v_{len(message)}_{i} = {i}\n' for i in range(lines)))
                git('add', 'app.py')
                # Distinct author times: "unmarked" means at or after the first AI marker.
                git('commit', '-qm', message, '--date', f'{next(clock)} +0000')

            git('init', '-q')
            commit(2, 'human start')
            commit(3, 'a\n\nCo-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>')
            commit(4, 'bb\n\nCo-Authored-By: Claude Fable 5.2 <noreply@anthropic.com>')
            commit(5, 'ccc\n\nCo-authored-by: Claude <noreply@anthropic.com>')
            commit(1, 'dddd no marker after markers began')
            commit(6, 'squash (#9)\n\n* part one\n\nCo-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>\n\n'
                      '* part two\n\nCo-Authored-By: Claude Opus 4.8 <noreply@anthropic.com>\n\n'
                      'Co-authored-by: Claude <noreply@anthropic.com>')
            graph = build_map(root)
            node = graph['nodes'][0]
            # The squash merge's body names the model; its own trailer does not.
            self.assertEqual(node['model_lines'], {'Claude Opus 4.8': 9, 'Claude Fable 5.2': 4,
                                                   'AI, model not declared': 5})
            self.assertEqual(node['authorship'], {'ai': 18, 'human': 2, 'unmarked': 1, 'bot': 0, 'unknown': 0})
            # The declaration summary still reads trailers only.
            self.assertEqual(graph['scope']['authorship']['declarations']['models'],
                             {'Claude Opus 4.8': 1, 'Claude Fable 5.2': 1})
            meta = graph['scope']['authorship']
            self.assertEqual(meta['lines'], node['authorship'])
            self.assertEqual(list(meta['model_lines']), ['Claude Opus 4.8', 'AI, model not declared',
                                                         'Claude Fable 5.2'])
            self.assertNotIn('fixture@example.invalid', json.dumps(graph))

    def test_incomplete_report_is_rejected(self):
        with self.assertRaises(ValueError):
            generate_report({'schema': 'repohunter.map.v1', 'scope': {}, 'nodes': [],
                             'edges': [], 'snapshot': {}}, 'html')

    def test_missing_scope_metadata_is_rejected(self):
        source = Path(__file__).parent / 'site/explorer/api/map.json'
        data = json.loads(source.read_text())
        data['scope'] = {}
        with self.assertRaises(ValueError):
            generate_report(data, 'html')

    def test_html_map_keeps_input_inert(self):
        source = Path(__file__).parent / 'site/explorer/api/map.json'
        data = json.loads(source.read_text())
        data['repository'] = '</script><script>alert(1)</script>'
        page = generate_report(data, 'html')
        self.assertIn('id="embedded-map"', page)
        self.assertIn("script-src 'sha256-", page)
        self.assertNotIn('<script src=', page)
        self.assertNotIn(data['repository'], page)
        self.assertNotIn('<link rel="stylesheet"', page)
