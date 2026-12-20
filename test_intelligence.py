"""Regression checks for offline repository intelligence and local exports."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from repohunter_explorer import _classify_commits
from repohunter_explorer.audit_evidence import audit_summary
from repohunter_explorer.badge import badge_mode
from repohunter_explorer.report import diligence_mode


class Intelligence(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.audit = self.directory / 'audit.json'

    def test_package_counts_and_redaction(self):
        self.audit.write_text(json.dumps({'dependencies': [
            {'name': 'internal-name', 'vulns': [{'id': 'one'}, {'id': 'two'}]},
            {'name': 'another', 'vulns': []}, {'name': 'skip', 'skip_reason': 'private'}]}))
        evidence = audit_summary(self.audit)
        self.assertEqual((evidence['affected'], evidence['checked'], evidence['skipped']), (1, 2, 1))
        self.assertNotIn('internal-name', str(evidence))
        self.audit.write_text(json.dumps({'auditReportVersion': 2, 'metadata': {'vulnerabilities': {'total': 1}},
                                         'vulnerabilities': {'internal-name': {'severity': 'high'}}}))
        evidence = audit_summary(self.audit)
        self.assertEqual(evidence['severity']['high'], 1)
        self.assertNotIn('internal-name', str(evidence))

    def test_incomplete_audits_never_become_zero_findings(self):
        for obj in ({}, {'error': {}}, {'dependencies': []}, {'dependencies': [{'name': 'a'}]},
                    {'auditReportVersion': 2, 'vulnerabilities': {}}):
            self.audit.write_text(json.dumps(obj))
            with self.assertRaises(ValueError):
                audit_summary(self.audit)

    def test_concentration_aggregates_without_exporting_names(self):
        data = b''.join(f'{i:040x}\\0{100+i}\\0User <{i%2}@invalid>\\0message\\0\\0'.encode() for i in range(105))
        with patch('repohunter_explorer._git', return_value=data):
            stats = _classify_commits(self.directory)[-1]
        self.assertEqual(stats, {'sample': 100, 'window': 100, 'latest_author_time': 199,
                                 'largest_share_pct': 50})

    def test_cli_embeds_baseline_and_escapes_credit(self):
        baseline = Path(__file__).parent / 'site/explorer/api/baseline.json'
        current = json.loads((baseline.parent / 'map.json').read_bytes())
        self.audit.write_text('{"dependencies":[{"name":"sensitive-name","vulns":[]}]}')
        output = self.directory / 'client.html'
        with patch('repohunter_explorer.build_map', return_value=current):
            self.assertEqual(diligence_mode(['--repo', '.', '--compare', str(baseline),
                                             '--audit', str(self.audit), '--prepared-for', 'Team <sample>',
                                             '-o', str(output)]), 0)
        html = output.read_text()
        self.assertIn('id="embedded-baseline"', html)
        self.assertIn('pip-audit', html)
        self.assertNotIn('Team <sample>', html)
        self.assertNotIn('sensitive-name', html)

    def test_badge_cli_preserves_existing_file(self):
        path = self.directory / 'report.svg'
        with patch('repohunter_explorer.build_map', return_value={'nodes': []}):
            args = ['--repo', '.', '-o', str(path)]
            self.assertEqual(badge_mode(args), 0)
            self.assertTrue(path.read_text().startswith('<svg'))
            path.write_text('preserve')
            with self.assertRaises(SystemExit):
                badge_mode(args)
            self.assertEqual(path.read_text(), 'preserve')
