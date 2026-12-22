"""Self-contained, offline 3-D reports from RepoHunter maps."""
import base64
import hashlib
from importlib import resources
import json
import re
from typing import Optional


def _embed(graph: dict, element_id: str, comparing: bool) -> str:
    if not isinstance(graph, dict) or graph.get('schema') != 'repohunter.map.v1':
        raise ValueError('Expected a RepoHunter map.')
    snapshot = graph.get('snapshot')
    if (not isinstance(graph.get('repository'), str) or not isinstance(graph.get('scope'), dict)
            or not isinstance(graph['scope'].get('omitted_source_types'), dict)
            or not isinstance(snapshot, dict)
            or not all(isinstance(snapshot.get(k), str) and snapshot[k]
                       for k in ('head', 'digest', 'observed_at', 'state'))
            or not all(isinstance(graph.get(k), list)
                       for k in ('nodes', 'edges', 'limits', 'excluded', 'unresolved_imports'))):
        raise ValueError('Incomplete map. Export a new RepoHunter snapshot.')
    ids = set()
    for node in graph['nodes']:
        if (not isinstance(node, dict) or not all(isinstance(node.get(key), str)
                for key in ('id', 'name', 'role', 'analysis')) or not node['id'] or node['id'] in ids
                or not isinstance(node.get('lines'), int)):
            raise ValueError('Invalid file in map.')
        if comparing:
            digest = node.get('sha256', '')
            if digest is not None and (not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest)):
                raise ValueError('Invalid comparison hash.')
            samples = node.get('fingerprints', [])
            if (not isinstance(samples, list) or len(samples) > 256
                    or any(not isinstance(h, str) or not re.fullmatch('[a-f0-9]{64}', h) for h in samples)):
                raise ValueError('Invalid comparison fingerprints.')
        ids.add(node['id'])
    for edge in graph['edges']:
        if not isinstance(edge, dict) or edge.get('source') not in ids or edge.get('target') not in ids:
            raise ValueError('Invalid edge in map.')
    data = json.dumps(graph, ensure_ascii=True, separators=(',', ':'), allow_nan=False).replace('<', r'\u003c')
    return f'<script id="{element_id}" type="application/json">{data}</script>'


def report_html(graph: dict, *, baseline: Optional[dict] = None) -> str:
    """Bundle the viewer with inert JSON for one map and an optional comparison."""
    maps = _embed(graph, 'embedded-map', baseline is not None)
    if baseline is not None:
        maps += _embed(baseline, 'embedded-baseline', True)
    assets = resources.files(__package__).joinpath('static')
    template = assets.joinpath('index.html').read_text(encoding='utf-8')
    # The offline report has neither a launch endpoint nor an execution interface.
    template = template.replace('<link rel="stylesheet" href="./control.css" />', '').replace(
        '<script src="./control.js" defer></script>', '')
    style = assets.joinpath('style.css').read_text(encoding='utf-8')
    # Maintain classic script order from the bundled template, never from the input.
    tags = re.compile(r'<script src="\./([a-zA-Z0-9_-]+\.js)" defer></script>')
    scripts = [assets.joinpath(name).read_text(encoding='utf-8') for name in tags.findall(template)]
    if not scripts or any('</script' in src.lower() for src in scripts):
        raise ValueError('Cannot bundle the installed explorer assets.')
    template = tags.sub('', template)
    hashes = [base64.b64encode(hashlib.sha256(src.encode()).digest()).decode() for src in scripts]
    allowed = ' '.join(f"'sha256-{digest}'" for digest in hashes)
    bundle = ''.join(f'<script>{src}</script>' for src in scripts)
    policy = (f"default-src 'none'; script-src {allowed}; style-src 'unsafe-inline'; "
              "base-uri 'none'; form-action 'none'")
    return (template.replace('<link rel="stylesheet" href="./style.css" />',
                             f'<meta http-equiv="Content-Security-Policy" content="{policy}"><style>{style}</style>')
            .replace('href="./" aria-label="RepoHunter explorer home"', 'href="#title" aria-label="Report overview"')
            .replace('Local · read-only', 'Offline report')
            .replace('</body>', f'{maps}{bundle}</body>'))


def diligence_mode(argv):
    """Write a new offline review of one explicit checkout, public GitHub repo or public gitlab.com project."""
    import argparse
    from pathlib import Path
    import subprocess
    from . import build_map, github_map, github_slug, gitlab_map, gitlab_path, RepoCommandConfig

    parser = argparse.ArgumentParser(prog='repohunter diligence', description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--repo', type=Path, help='Local Git checkout')
    source.add_argument('--github', type=github_slug, help='Public OWNER/REPO (shallow clone)')
    source.add_argument('--gitlab', type=gitlab_path, help='Public gitlab.com GROUP/PROJECT (shallow clone)')
    parser.add_argument('--reuse', action='store_true', help='Include partial-match fingerprints for comparison')
    parser.add_argument('-o', '--output', required=True, type=Path, help='New private HTML file')
    parser.add_argument('--compare', type=Path, help='Embed a second map JSON as a comparison')
    parser.add_argument('--audit', type=Path, help='Summarize a local npm audit v2 or pip-audit JSON')
    parser.add_argument('--prepared-by', help='Organization or team to credit on the report')
    parser.add_argument('--prepared-for', help='Intended audience for the report')
    args = parser.parse_args(argv)
    if args.output.suffix.lower() != '.html':
        parser.error('Choose a new .html file.')
    try:
        if args.output.exists():
            raise FileExistsError
        # Check the comparison before mapping: a clone can take minutes, and a rejected comparison
        # must name its own problem instead of the generic repository/Git error below.
        baseline = None
        if args.compare:
            try:
                if not args.compare.is_file():
                    raise ValueError
                with args.compare.open('rb') as source:
                    raw = source.read(50 * 1024 * 1024 + 1)
                if len(raw) > 50 * 1024 * 1024:
                    raise ValueError
                baseline = json.loads(raw)
                if not isinstance(baseline, dict):
                    raise ValueError
            except (OSError, ValueError, RecursionError):
                parser.error('Expected comparison map JSON under 50 MB.')
            try:
                _embed(baseline, 'embedded-baseline', True)
            except ValueError as exc:  # _embed raises fixed messages only, never input text
                parser.error('Comparison map rejected: %s' % exc)
        graph = (github_map(args.github, reuse=args.reuse) if args.github
                 else gitlab_map(args.gitlab, reuse=args.reuse) if args.gitlab
                 else build_map(args.repo, reuse=args.reuse))
        graph['brief'] = {'by': (args.prepared_by or '')[:100], 'for': (args.prepared_for or '')[:100]}
        if args.audit:
            from .audit_evidence import audit_summary
            try:
                graph['scope']['dependency_audit'] = audit_summary(args.audit)
            except (OSError, ValueError, TypeError, AttributeError, RecursionError):
                parser.error('Expected complete npm audit v2 or pip-audit JSON under 10 MB.')
        report = report_html(graph, baseline=baseline).replace('<body>', '<body data-diligence>', 1)
        with args.output.open('x', encoding='utf-8') as stream:
            stream.write(report)
    except FileExistsError:
        parser.error('Output already exists. Choose a new file.')
    except RepoCommandConfig as exc:
        parser.error(str(exc))
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, RecursionError):
        parser.error('Cannot generate report. Check the repository, Git and output directory.')
    print(f'Open {args.output} in your browser. Review paths, identifiers and hashes before sharing.')
    return 0
