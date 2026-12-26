"""Verify the actual executable bytes in a portable explorer report."""
import base64
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from repohunter_explorer.report import report_html


ROOT = Path(__file__).resolve().parent
STATIC = ROOT / 'repohunter_explorer/static'
SOURCE = ROOT / 'site/explorer/api/map.json'


class ReportParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.policy = ''
        self.scripts = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and attrs.get('http-equiv') == 'Content-Security-Policy':
            self.policy = attrs['content']
        if tag == 'script':
            self.current = attrs, []

    def handle_data(self, data):
        if self.current:
            self.current[1].append(data)

    def handle_endtag(self, tag):
        if tag == 'script':
            attrs, parts = self.current
            self.scripts.append((attrs, ''.join(parts)))
            self.current = None


class OfflineReport(unittest.TestCase):
    def test_script_order_and_policy_match_exact_executable_bytes(self):
        graph = json.loads(SOURCE.read_text(encoding='utf-8'))
        parser = ReportParser()
        parser.feed(report_html(graph))
        template = (STATIC / 'index.html').read_text(encoding='utf-8')
        names = re.findall(r'<script src="\./([^"]+)" defer></script>', template)
        # Offline HTML omits the live control interface and retains all other scripts.
        names.remove('control.js')
        # The map may list control.css as a file, so check for the stylesheet link, not the name.
        self.assertNotIn('href="./control.css"', report_html(graph))
        self.assertTrue(names)
        scripts = []
        data = {}
        for attrs, body in parser.scripts:
            self.assertNotIn('src', attrs)
            if attrs.get('type') == 'application/json':
                data[attrs['id']] = json.loads(body)
            else:
                scripts.append(body)
        self.assertEqual({'embedded-map': graph}, data)
        self.assertEqual([(STATIC / name).read_text(encoding='utf-8') for name in names], scripts)
        hashes = [base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() for s in scripts]
        self.assertIn("default-src 'none'", parser.policy)
        directive = next(d for d in parser.policy.split(';') if d.strip().startswith('script-src '))
        self.assertEqual(["'sha256-" + h + "'" for h in hashes], directive.split()[1:])

    def test_cli_embeds_earlier_map_as_inert_json(self):
        graph = json.loads(SOURCE.read_text(encoding='utf-8'))
        graph['repository'] = '</script><script>bad()</script>'
        with tempfile.TemporaryDirectory() as tmp:
            earlier = Path(tmp) / 'earlier.json'
            earlier.write_text(json.dumps(graph), encoding='utf-8')
            output = Path(tmp) / 'review.html'
            subprocess.run([sys.executable, str(ROOT / 'repohunter.py'), 'report', str(SOURCE),
                            '--format', 'html', '--compare', str(earlier), '-o', str(output)],
                           cwd=tmp, check=True, stdout=subprocess.PIPE)
            html = output.read_text(encoding='utf-8')
        self.assertNotIn(graph['repository'], html)
        parser = ReportParser()
        parser.feed(html)
        maps = {a['id']: json.loads(body) for a, body in parser.scripts if a.get('type') == 'application/json'}
        self.assertEqual(graph, maps['embedded-baseline'])
        self.assertNotEqual(graph['repository'], maps['embedded-map']['repository'])

    def test_invalid_baseline_is_rejected(self):
        graph = json.loads(SOURCE.read_text(encoding='utf-8'))
        with self.assertRaises(ValueError):
            report_html(graph, baseline=dict(graph, edges=[{'source': 'missing', 'target': 'unknown'}]))

    def test_both_maps_require_valid_or_explicitly_unavailable_hashes(self):
        graph = json.loads(SOURCE.read_text(encoding='utf-8'))
        other = dict(graph, nodes=[dict(n) for n in graph['nodes']])
        node = other['nodes'][0]
        del node['sha256']
        for current, earlier in ((graph, other), (other, graph)):
            with self.assertRaises(ValueError):
                report_html(current, baseline=earlier)
        node['sha256'] = 'unverified'
        with self.assertRaises(ValueError):
            report_html(graph, baseline=other)
        node['sha256'] = None
        self.assertIn('embedded-baseline', report_html(graph, baseline=other))

    def test_comparison_rejects_unusable_reuse_samples(self):
        graph = json.loads(SOURCE.read_text(encoding='utf-8'))
        graph['nodes'][0]['fingerprints'] = ['invalid']
        with self.assertRaises(ValueError):
            report_html(graph, baseline=graph)
