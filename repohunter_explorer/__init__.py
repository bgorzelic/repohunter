"""Local, source-derived repository map. No analyzed code is executed."""
import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import metadata, resources
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
from .decisions import annotate, agent_scope
from .tsconfig import AliasResolver
from .provenance import parse_declarations
from .fingerprints import fingerprints
from .license_evidence import ROOT_LICENSE_FILES, license_signal

MAX_BYTES = 512_000
MAX_FILES = 4000
SCRIPT_BUDGET_BYTES = 16_000_000
SCRIPT_EXTENSIONS = {'.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.mts', '.cts'}
SOURCE_EXTENSIONS = SCRIPT_EXTENSIONS | {'.py', '.rs', '.go', '.java', '.kt', '.swift', '.rb', '.php', '.c', '.cpp', '.h', '.vue', '.svelte'}
EXTENSIONS = {'.py', '.html', '.css', '.md', '.toml', '.yml', '.yaml', '.sh'} | SOURCE_EXTENSIONS  # non-Python, non-script sources are structure-only
SPECIAL = {'LICENSE', 'Dockerfile', 'MANIFEST.in'}
PRIVATE = {'data', '.cache', '.git', '.claude', '.agents', 'node_modules', 'build', 'dist'}
FEATURE_FILES = ('repohunter_explorer/__init__.py', 'repohunter_explorer/__main__.py',
                 'repohunter_explorer/static/index.html', 'repohunter_explorer/static/app.js',
                 'repohunter_explorer/static/style.css', 'repohunter_explorer/typescript.cjs',
                 'repohunter_explorer/tsconfig.py', 'test_explorer_tsconfig.py',
                 'test_explorer.py', 'test_explorer_typescript.py', 'test_explorer_geometry.py',
                 'tests/test_map_geometry.cjs', 'tests/test_explorer_browser.mjs',
                 'tests/TEST_PLAN.md', 'docs/explorer.md')
FEATURE_FILES += ('repohunter_explorer/decisions.py', 'test_explorer_decisions.py',
                  'repohunter_explorer/mcp_tools.py', 'test_explorer_mcp.py',
                  'tests/test_decision_lenses.cjs', 'tests/test_decision_browser.mjs')


# Commit-metadata markers only. Word-bounded so a person named Devin or Gemini is not an AI tool.
AI_MARKER = re.compile(r'\bclaude\b|anthropic\.com|\bcopilot\b|\bcodex\b|openai|chatgpt|cursoragent|'
                       r'cursor agent|\baider\b|devin-ai|devin\[bot\]|windsurf|\bgemini\b|\bjules\b',
                       re.IGNORECASE)
BOT_AUTHOR = re.compile(r'\[bot\]|dependabot|renovate|github-actions', re.IGNORECASE)
BLAME_BUDGET_SECONDS = 60
BLAME_WORKERS = 8
MAX_COMMITS = 50_000
BLAME_HEADER = re.compile(r'^([0-9a-f]{40}) \d+ \d+ (\d+)$')

DIGEST_VERSION = 2  # 1 hashed (path, sha256) pairs only, so a parser change kept the same digest.


def _scanner_version():
    """An unrelated installed package may shadow the source checkout."""
    try:
        dist = metadata.distribution("repohunter")
    except metadata.PackageNotFoundError:
        return None
    if Path(dist.locate_file("repohunter_explorer/__init__.py")).resolve() == Path(__file__).resolve():
        return dist.version
    return None


def _analyzer_id():
    """Identity of the extraction code: editing the parser changes evidence without changing file bytes."""
    files = resources.files(__package__)
    return hashlib.sha256(b'\0'.join(files.joinpath(name).read_bytes()
                                      for name in ('__init__.py', 'typescript.cjs', 'tsconfig.py', 'provenance.py', 'fingerprints.py', 'license_evidence.py',
                                                   'decisions.py', 'static/recommend.js', 'static/cycle.js'))).hexdigest()


def map_digest(nodes, edges, analyzer, typescript_version):
    """Order-independent identity of the evidence. Observation time and Git status are deliberately excluded."""
    payload = {'version': DIGEST_VERSION, 'analyzer': analyzer, 'typescript_version': typescript_version,
               'nodes': sorted([n['id'], n['sha256'], n['analysis']] for n in nodes),
               'edges': sorted([e['source'], e['target'], e['line'], e['kind'], e['evidence'],
                                e.get('type_only') is True] for e in edges)}
    return hashlib.sha256(json.dumps(payload, separators=(',', ':'), sort_keys=True).encode()).hexdigest()


# Repo-local git config can name commands that git would run for us. fsmonitor, hooks, external diff
# and the pager are switched off for every scope. Clean/smudge/process filters cannot be switched off
# without enumerating them, so a repo whose own (local or worktree) config defines one is refused;
# drivers from the user's global/system config, such as git-lfs, are theirs and stay allowed.
_GIT_NO_EXEC = ('-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=/dev/null',
                '-c', 'diff.external=', '-c', 'core.pager=cat', '-c', 'log.showSignature=false')
_REPO_SCOPES = ('local', 'worktree')


class RepoCommandConfig(OSError):
    """The repository's own git config defines a command git would run while mapping it."""


# Blame workers also need the anonymous Git environment. Leave unrelated local
# checkouts alone so their global ignore rules still apply.
_isolated_roots = set()


def _git_env(root):
    if root not in _isolated_roots:
        return dict(os.environ, GIT_OPTIONAL_LOCKS='0')
    return dict(_anonymous_env(), GIT_ALLOW_PROTOCOL="")


def _anonymous_env():
    return dict(PATH=os.environ.get('PATH', os.defpath), GIT_OPTIONAL_LOCKS='0',
                GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='https')


def _git(root, *args):
    return subprocess.check_output(['git', *_GIT_NO_EXEC, '-C', str(root), *args],
                                   stderr=subprocess.DEVNULL, env=_git_env(root))


def refuse_repo_filters(root):
    """Fail closed on repo-defined filter drivers; reading config runs nothing."""
    fields = _git(root, 'config', '--list', '--includes', '--show-scope', '--name-only', '-z') \
        .decode(errors='replace').split('\0')
    for scope, key in zip(fields[0::2], fields[1::2]):
        lowered = key.lower()
        last = lowered.rsplit('.', 1)[-1]
        # git blame runs diff textconv drivers and cannot be told not to, so those are refused too.
        if scope in _REPO_SCOPES and ((lowered.startswith('filter.') and last in ('clean', 'smudge', 'process'))
                                      or (lowered.startswith('diff.') and last in ('textconv', 'command'))
                                      or (lowered.startswith('gpg.') and last == 'program')):
            raise RepoCommandConfig(
                'This repository\'s own git config defines a filter, diff or gpg program command (%s config: %s). '
                'Git could run it while reading the checkout, so the explorer will not map it. '
                'Remove that entry or map a clean checkout.' % (scope, key))


def _statuses(root):
    entries = iter(_git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all', '--ignore-submodules=all').decode().split('\0'))
    result = {}
    for entry in entries:
        if not entry:
            continue
        xy, path = entry[:2], entry[3:]
        result[path] = xy
        if 'R' in xy or 'C' in xy:
            next(entries, None)  # porcelain -z: destination followed by original path
    return result


def _test_runners(root, tracked):
    runners = []
    for path in tracked:
        p = Path(path)
        if p.name != 'package.json' or set(p.parts) & PRIVATE:
            continue
        target = root / p
        if (not target.is_file() or any(q.is_symlink() for q in (target, *target.parents) if q != root)
                or root not in target.resolve().parents or target.stat().st_size > MAX_BYTES):
            continue
        try:
            raw = target.read_bytes()
            data = json.loads(raw)
            if data.get('scripts', {}).get('test', '').strip() == 'vitest run':
                runners.append({'directory': p.parent.as_posix(), 'kind': 'vitest',
                                'manifest_sha256': hashlib.sha256(raw).hexdigest()})
        except (OSError, ValueError, AttributeError):
            continue
    return runners


def _classify_commits(root):
    """Classify every commit: ai (marked), bot, human (before any AI marker existed here) or unmarked.

    'unmarked' means no marker, but made on/after the repo's first marked commit, so it cannot be
    called human. Author names are matched, never kept.
    """
    # NUL separates fields even if commit messages contain other control characters.
    raw = _git(root, 'log', '--no-show-signature', f'--max-count={MAX_COMMITS}', '-z',
               '--format=%H%x00%at%x00%an <%ae>%x00%B%x00%(trailers:only)').decode('utf-8', 'replace')
    fields = iter(raw.split('\0'))
    parsed, declarations = [], {}
    recent = Counter()
    latest = None
    for sha, when, author, body, trailers in zip(fields, fields, fields, fields, fields):
        # Aggregate only. Never include an identity or a per-person breakdown in a map.
        if len(parsed) < 100:
            latest = max(latest or 0, int(when))
            email = author.rpartition('<')[2].rstrip('>').strip().casefold()
            if email and not BOT_AUTHOR.search(author):
                recent[email] += 1
        declaration = parse_declarations(trailers)
        marked = [line for line in body.splitlines()
                  if line.lower().startswith('co-authored-by:') or 'generated with' in line.lower()]
        if declaration['tools'] and not declaration['models']:
            # A GitHub squash merge keeps each squashed commit's trailers as body lines and ends with a
            # bare "Co-authored-by: Claude". Those body lines still name the model; read them for the
            # per-model line count only, so the declaration summary stays trailer-only.
            squashed = sorted({m for line in marked if line.lower().startswith('co-authored-by:')
                               for m in parse_declarations(line.strip())['models']})
            if squashed:
                declaration = {**declaration, 'squashed_models': squashed}
        if any(declaration.values()):
            declarations[sha] = declaration
        is_ai = bool(declaration['tools'] or declaration['models'] or AI_MARKER.search(author)
                     or any(AI_MARKER.search(line) for line in marked))
        parsed.append((sha, int(when), is_ai, bool(BOT_AUTHOR.search(author)) and not is_ai))
    era_start = min((when for _, when, is_ai, _ in parsed if is_ai), default=None)
    classes = {}
    for sha, when, is_ai, is_bot in parsed:
        classes[sha] = ('ai' if is_ai else 'bot' if is_bot
                        else 'unmarked' if era_start is not None and when >= era_start else 'human')
    sample = sum(recent.values())
    continuity = {'sample': sample, 'window': min(100, len(parsed)),
                  'largest_share_pct': round(100 * max(recent.values()) / sample) if sample >= 5 else None,
                  'latest_author_time': latest}
    return classes, era_start, declarations, continuity


UNDECLARED_MODEL = 'AI, model not declared'


def model_label(declaration):
    """Who a commit says wrote it: one declared model, several joined with ' + ', or undeclared.

    Trailer models win; a squash merge's body lines are used only when the trailers name no model.

    A label is self-reported in the commit trailer. It does not prove which model wrote a line."""
    declaration = declaration or {}
    models = declaration.get('models') or declaration.get('squashed_models') or []
    return ' + '.join(models) if models else UNDECLARED_MODEL


def _summary(records):
    """Count declarations once per commit, regardless of how many lines remain."""
    rows = list(records)
    return {'tools': dict(Counter(name for r in rows for name in r['tools'])),
            'models': dict(Counter(name for r in rows for name in r['models'])),
            'human_involvement': sum(r['human'] for r in rows),
            'conflicts': sum(r['conflict'] for r in rows)}


def _blame_counts(root, path):
    """Lines per commit for one file's working copy, plus the shas that are shallow-clone boundaries."""
    flags = ['-w', '-M']  # ignore whitespace and in-file moves so a reformat does not take the credit
    if (root / '.git-blame-ignore-revs').is_file():
        flags.append('--ignore-revs-file=.git-blame-ignore-revs')
    out = _git_timeout(root, 10, 'blame', '--porcelain', *flags, '--', path).decode('utf-8', 'replace')
    counts, boundary = Counter(), set()
    sha = None
    for line in out.splitlines():
        match = BLAME_HEADER.match(line)
        if match:
            sha = match.group(1)
            counts[sha] += int(match.group(2))
        elif line == 'boundary' and sha:
            boundary.add(sha)
    return counts, boundary


def _git_timeout(root, seconds, *args):
    return subprocess.check_output(['git', *_GIT_NO_EXEC, '-C', str(root), *args],
                                   stderr=subprocess.DEVNULL, env=_git_env(root), timeout=seconds)


def _authorship(root, nodes):
    """Add per-file line counts: ai, human, unmarked, bot, unknown. Counts only; no identities leave Git."""
    try:
        classes, era_start, declarations, continuity = _classify_commits(root)
        shallow = _git(root, 'rev-parse', '--is-shallow-repository').decode().strip() == 'true'
    except (subprocess.CalledProcessError, OSError):
        return {'available': False, 'ai_commits': 0, 'commits_scanned': 0, 'shallow': False,
                'unattributed_files': 0, 'era_start': None, 'era_marker_rate': None}
    deadline = time.monotonic() + BLAME_BUDGET_SECONDS
    targets = [n for n in nodes if n.setdefault('authorship', None) is None
               and n.get('git_status') != 'Untracked' and n.get('sha256')]

    def blame(node):
        if time.monotonic() > deadline:
            return None
        try:
            return _blame_counts(root, node['id'])
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
            return None

    unattributed = 0
    totals, model_totals = Counter(), Counter()
    with ThreadPoolExecutor(max_workers=BLAME_WORKERS) as pool:  # git blame is a subprocess: threads suffice
        for node, result in zip(targets, pool.map(blame, targets)):
            if result is None:
                unattributed += 1
                continue
            counts, boundary = result
            lines = dict.fromkeys(('ai', 'human', 'unmarked', 'bot', 'unknown'), 0)
            by_model = Counter()
            for sha, n in counts.items():
                kind = classes.get(sha)  # None: uncommitted or beyond the commit cap
                kind = 'unknown' if kind is None or (shallow and sha in boundary) else kind
                lines[kind] += n
                if kind == 'ai':
                    by_model[model_label(declarations.get(sha))] += n
            node['authorship'] = lines
            if by_model:
                node['model_lines'] = dict(by_model)
            totals.update(lines)
            model_totals.update(by_model)
            retained = [declarations[sha] for sha in counts
                        if sha in declarations and not (shallow and sha in boundary)]
            if retained:
                node['declarations'] = _summary(retained)
    ai = sum(k == 'ai' for k in classes.values())
    in_era = ai + sum(k == 'unmarked' for k in classes.values())
    if shallow:
        continuity['largest_share_pct'] = None
    return {'available': True, 'continuity': continuity, 'ai_commits': ai, 'commits_scanned': len(classes), 'shallow': shallow,
            'lines': {k: totals[k] for k in ('ai', 'human', 'unmarked', 'bot', 'unknown')},
            'model_lines': dict(model_totals.most_common()),
            'unattributed_files': unattributed, 'declarations': _summary(declarations.values()),
            'era_start': datetime.fromtimestamp(era_start, timezone.utc).date().isoformat()
            if era_start is not None else None,
            'era_marker_rate': round(ai / in_era, 3) if in_era else None}


def _role(path):
    parts = Path(path).parts
    if (Path(path).name.startswith('test_') or set(parts) & {'tests', '__tests__'}
            or any(marker in Path(path).name for marker in ('.test.', '.spec.'))):
        return 'tests'
    if (parts[0] in ('site', 'brand-assets', 'landing', 'observatory-ui', 'agent-log')
            or Path(path).suffix in ('.html', '.css', '.tsx', '.jsx')
            or 'static' in parts):
        return 'interface'
    if parts[0] in ('scripts', 'examples', 'worker'):
        return 'tools'
    if Path(path).suffix == '.md' or Path(path).name == 'LICENSE':
        return 'docs'
    if Path(path).suffix in SOURCE_EXTENSIONS:
        return 'engine'
    return 'config'


def _trusted_compiler():
    """Prefer an explicit API, then a global JS compiler, then the dedicated user install."""
    configured = os.environ.get('REPOHUNTER_TYPESCRIPT')
    if configured:
        compiler = Path(configured).resolve()
        return compiler if compiler.is_file() else None
    tsc = shutil.which('tsc')
    if tsc:
        compiler = Path(tsc).resolve().parent.parent / 'lib' / 'typescript.js'
        if compiler.is_file():
            return compiler
    compiler = Path.home() / '.repohunter/typescript/node_modules/typescript/lib/typescript.js'
    return compiler if compiler.is_file() else None


def _typescript_compiler():
    """Return (node, compiler path, reason). The reason names what is missing and holds no local paths."""
    node = shutil.which('node')
    if not node:
        return None, None, 'Node.js was not found on PATH.'
    compiler = _trusted_compiler()
    if compiler:
        return node, compiler, None
    setup = 'Run: npm install --prefix ~/.repohunter/typescript --ignore-scripts typescript@5.9.3'
    if os.environ.get('REPOHUNTER_TYPESCRIPT'):
        return None, None, 'REPOHUNTER_TYPESCRIPT does not point to an existing file.'
    if shutil.which('tsc'):
        return None, None, ('The tsc on PATH has no lib/typescript.js: TypeScript 7 and later ship a native compiler '
                            'without that JavaScript parser API. ' + setup)
    return None, None, 'No tsc on PATH and REPOHUNTER_TYPESCRIPT is not set. ' + setup


def _typescript(sources):
    """Use a trusted installed compiler; never execute target application modules."""
    node, compiler, _ = _typescript_compiler()
    if not node or not compiler:
        return None
    try:
        helper = resources.files(__package__).joinpath('typescript.cjs')
        result = subprocess.run([node, str(helper), str(compiler)],
                                input=json.dumps(sources), text=True, capture_output=True,
                                check=True, timeout=30)
        parsed = json.loads(result.stdout)
        if not isinstance(parsed.get('files'), list):
            return None
        return parsed
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _script_matches(base, included):
    """Included script files a module path could name, before any ambiguity rule."""
    suffix = Path(base).suffix
    replacements = {'.js': ('.ts', '.tsx'), '.jsx': ('.tsx',), '.mjs': ('.mts',), '.cjs': ('.cts',)}
    candidates = [base]
    if suffix in replacements:
        candidates += [base[:-len(suffix)] + ext for ext in replacements[suffix]]
    elif not suffix:
        candidates += [base + ext for ext in sorted(SCRIPT_EXTENSIONS)]
        candidates += [base + '/index' + ext for ext in sorted(SCRIPT_EXTENSIONS)]
    return {p for p in candidates if p in included}


def _script_target(source, specifier, included):
    if not specifier.startswith(('./', '../')):
        return None
    base = posixpath.normpath(posixpath.join(posixpath.dirname(source), specifier))
    if base.startswith('../') or base.startswith('/'):
        return None
    matches = _script_matches(base, included)
    # Ambiguity is not evidence. Do not guess TypeScript/project-specific precedence.
    return next(iter(matches)) if len(matches) == 1 else None


def _resolve_script(source, specifier, included, aliases=None):
    """Return ``(target, reason)``; reason names why an import stayed unresolved."""
    if specifier.startswith('.'):
        target = _script_target(source, specifier, included)
        return target, None if target else 'relative-unresolved'
    bases, matched = aliases.candidates(source, specifier) if aliases else ([], False)
    for base in bases:
        found = _script_matches(base, included)
        if found:
            return (next(iter(found)), None) if len(found) == 1 else (None, 'alias-ambiguous')
    return None, 'alias-target-not-included' if matched else 'package-or-alias-not-resolved'


def _alias_resolver(root, tracked):
    """tsconfig/jsconfig reader limited to tracked, non-private, non-symlink JSON inside the repository."""
    def allowed(path):
        p = Path(path)
        return (p.suffix == '.json' and not set(p.parts) & PRIVATE
                and not any(word in p.name.lower() for word in ('secret', 'credential', '.env', '.key')))
    names = {p for p in tracked if p and allowed(p)}

    def read(path):
        target = root / path
        try:
            if any(parent.is_symlink() for parent in [target, *target.parents] if parent != root):
                return None
            if not target.is_file() or root not in target.resolve().parents or target.stat().st_size > MAX_BYTES:
                return None
            return target.read_text(encoding='utf-8')
        except (OSError, UnicodeError):
            return None
    return AliasResolver(names, read)


def build_map(root, *, reuse=False, review_inputs=None):
    """Map current working files, recording hashes rather than exporting file contents."""
    root = Path(root).resolve()
    refuse_repo_filters(root)
    head = _git(root, 'rev-parse', 'HEAD').decode().strip()
    tracked = _git(root, 'ls-files', '-z').decode().split('\0')
    statuses = _statuses(root)
    changed = set(_git(root, 'diff', 'HEAD', '--name-only', '-z', '--no-ext-diff', '--no-textconv', '--ignore-submodules=all').decode().split('\0'))
    paths = sorted(set(filter(None, tracked)) | {p for p, xy in statuses.items() if xy == '??'} |
                   {p for p in FEATURE_FILES if (root / p).is_file()})
    nodes, excluded, trees, scripts = [], [], {}, []
    script_bytes = budget_skipped = 0
    signals = []
    checked_sources = 0
    reuse_bytes = reuse_skipped = reuse_count = 0
    for path in paths[:MAX_FILES]:
        p = Path(path)
        if (set(p.parts) & PRIVATE or any(word in p.name.lower() for word in
                ('secret', 'credential', '.env', '.key', 'config.json', 'lock'))
                or not (p.suffix in EXTENSIONS or p.name in SPECIAL)):
            excluded.append({'path': path, 'reason': 'outside-public-text-scope'})
            continue
        target = root / p
        if any(parent.is_symlink() for parent in [target, *target.parents] if parent != root):
            excluded.append({'path': path, 'reason': 'symlink'})
            continue
        if not target.is_file() or root not in target.resolve().parents:
            excluded.append({'path': path, 'reason': 'missing-or-outside-root'})
            continue
        if target.stat().st_size > MAX_BYTES:
            excluded.append({'path': path, 'reason': 'size-limit'})
            continue
        if statuses.get(path) == '??' and path not in FEATURE_FILES:
            nodes.append({'id': path, 'name': p.name, 'role': _role(path),
                          'lines': 0, 'bytes': None, 'sha256': None, 'symbols': [],
                          'modified': True, 'git_status': 'Untracked', 'git_xy': '??',
                          'analysis': 'untracked-metadata'})
            continue  # Include eligible path metadata only; never read this source body.
        try:
            raw = target.read_bytes()
            text = raw.decode('utf-8')
        except (OSError, UnicodeError):
            excluded.append({'path': path, 'reason': 'unreadable-text'})
            continue
        node = {'id': path, 'name': p.name, 'role': _role(path),
                'lines': len(text.splitlines()), 'bytes': len(raw),
                'sha256': hashlib.sha256(raw).hexdigest(), 'symbols': [],
                'modified': path in changed or path not in tracked,
                'analysis': 'structure-only'}
        if review_inputs is not None and path in tracked:
            review_inputs(path, text)
        if path in tracked and (p.suffix in SOURCE_EXTENSIONS or path in ROOT_LICENSE_FILES):
            checked_sources += int(p.suffix in SOURCE_EXTENSIONS)
            signal = license_signal(path, text)
            if signal:
                signals.append(signal)
        if reuse and p.suffix in SOURCE_EXTENSIONS and path in tracked:
            # Limit input work and the resulting JSON independently.
            if reuse_bytes + len(raw) > SCRIPT_BUDGET_BYTES or reuse_count >= 150_000:
                reuse_skipped += 1
            else:
                node['fingerprints'] = fingerprints(text)
                reuse_bytes += len(raw)
                reuse_count += len(node['fingerprints'])
        node['git_xy'] = statuses.get(path, '  ')
        node['git_status'] = 'Untracked' if path not in tracked else 'Modified' if path in statuses else 'Clean'
        if p.suffix in SCRIPT_EXTENSIONS:
            script_bytes += len(raw)
            if script_bytes <= SCRIPT_BUDGET_BYTES:
                scripts.append({'path': path, 'text': text})
            else:
                budget_skipped += 1
        if p.suffix == '.py':
            try:
                tree = ast.parse(text)
                trees[path] = tree
                node['analysis'] = 'python-ast'
                node['symbols'] = [
                    {'name': item.name, 'kind': 'class' if isinstance(item, ast.ClassDef)
                     else 'function', 'line': item.lineno}
                    for item in tree.body
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
                for item in tree.body:
                    if isinstance(item, ast.ClassDef):
                        node['symbols'].extend(
                            {'name': item.name + '.' + method.name, 'kind': 'method',
                             'line': method.lineno} for method in item.body
                            if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)))
            except (SyntaxError, ValueError, RecursionError):
                node['analysis'] = 'parse-error'
        nodes.append(node)
    if len(paths) > MAX_FILES:
        excluded.append({'path': '(remaining files)', 'reason': 'file-count-limit'})
    modules = {}
    for path in trees:
        module = path[:-3].replace('/', '.')
        if module.endswith('.__init__'):
            module = module[:-9]
        modules[module] = path
    edges = []
    external = set()
    unresolved = []
    parser = _typescript(scripts) if scripts else None
    reasons = []
    if scripts and not parser:
        reasons.append(_typescript_compiler()[2] or 'The TypeScript helper failed or timed out.')
    if budget_skipped:
        reasons.append(f'{budget_skipped} script {"file" if budget_skipped == 1 else "files"} exceeded the '
                       f'{SCRIPT_BUDGET_BYTES:,}-byte input budget.')
    ts_status = ' '.join(reasons) or None
    aliases = _alias_resolver(root, tracked)
    if parser:
        by_id = {n['id']: n for n in nodes}
        for record in parser['files']:
            node = by_id[record['path']]
            node['analysis'] = 'parse-error' if record.get('error') else 'typescript-ast'
            node['symbols'] = record['symbols']
            for declaration in record['imports']:
                target, reason = _resolve_script(node['id'], declaration['specifier'], by_id, aliases)
                if target and target != node['id']:
                    edges.append({'source': node['id'], 'target': target, 'line': declaration['line'],
                                  'kind': declaration['kind'], 'evidence': 'typescript-ast'})
                    if declaration.get('type_only') is True:
                        edges[-1]['type_only'] = True  # erased at compile time; still a declaration
                elif not target:
                    unresolved.append({'source': node['id'], **declaration, 'reason': reason})
    for source, tree in trees.items():
        package = source[:-3].replace('/', '.').split('.')[:-1]
        for item in ast.walk(tree):
            candidates = []
            if isinstance(item, ast.Import):
                candidates = [a.name for a in item.names]
            elif isinstance(item, ast.ImportFrom):
                base = item.module or ''
                if item.level:
                    if item.level > len(package):
                        continue  # Invalid beyond-top-level import: do not invent a dependency.
                    base = '.'.join(package[:len(package) - item.level + 1] + ([base] if base else []))
                candidates = [base] + [base + '.' + a.name for a in item.names]
            else:
                continue
            resolved = set()
            for name in candidates:
                if name in modules and modules[name] != source:
                    resolved.add(modules[name])
            for target in sorted(resolved):
                edges.append({'source': source, 'target': target, 'line': item.lineno,
                              'kind': 'import', 'evidence': 'python-ast'})
            if not resolved and candidates:
                external.add(candidates[0].split('.')[0])
    analyzer = _analyzer_id()
    fingerprint = map_digest(nodes, edges, analyzer, parser['version'] if parser else None)
    omitted = Counter(Path(e['path']).suffix for e in excluded
                      if Path(e['path']).suffix in SOURCE_EXTENSIONS)
    # The cap excludes paths before inspection, but their source-type counts are still known.
    omitted.update(Path(p).suffix for p in paths[MAX_FILES:] if Path(p).suffix in SOURCE_EXTENSIONS)
    graph = {'schema': 'repohunter.map.v1', 'repository': root.name,
            'snapshot': {'head': head, 'digest': fingerprint,
                         'digest_version': DIGEST_VERSION, 'analyzer': analyzer,
                         'scanner_version': _scanner_version(),
                         'state': 'modified' if changed - {''} or any(n['modified'] for n in nodes) else 'clean',
                         'observed_at': datetime.now(timezone.utc).isoformat()},
            'nodes': nodes, 'edges': edges, 'excluded': excluded,
            'external_modules': sorted(external),
            'unresolved_imports': unresolved,
            'scope': {'omitted_source_types': dict(sorted(omitted.items())),
                      'structure_only': sum(n['analysis'] == 'structure-only' for n in nodes),
                      'parse_errors': sum(n['analysis'] == 'parse-error' for n in nodes),
                      'script_structure_only': sum(Path(n['id']).suffix in SCRIPT_EXTENSIONS
                                                   and n['analysis'] == 'structure-only' for n in nodes),
                      'typescript_version': parser['version'] if parser else None,
                      'typescript_status': ts_status,
                      'script_budget_skipped': budget_skipped,
                      'unresolved_relative': sum(d['reason'] == 'relative-unresolved' for d in unresolved),
                      'unresolved_alias': sum(d['reason'].startswith('alias-') for d in unresolved),
                      'alias_configs': dict(aliases.stats)},
            'limits': [
                'Static Python and optional TypeScript/JavaScript AST declarations, not calls, execution traces, or test coverage.',
                'TypeScript/JavaScript needs Node and a trusted installed compiler (tsc or REPOHUNTER_TYPESCRIPT). No project code or plugins are executed; tsconfig/jsconfig files are read as plain JSON data.',
                'Only unambiguous included script imports resolve: relative paths, and baseUrl/paths aliases from the nearest tsconfig.json or jsconfig.json (relative extends inside tracked files only). Package extends, project references, package.json imports/exports and node_modules are not resolved; anything else stays under unresolved_imports with its reason.',
                'HTML, CSS, shell and docs are structure-only. Unsupported source types and parser gaps are reported above the map.',
                'Literal import(), require(\'literal\') and vi.mock/jest.mock targets are labelled; computed imports or require(), runtime resolution, generated code and external packages are not mapped.',
                'Layout groups are presentation rules; building height is line count, not code quality.',
                'Only allowlisted Git-indexed text plus explicit new explorer files are read; eligible untracked paths are metadata-only.',
                'File paths, identifiers and hashes are exported; source bodies and exception text are not.',
                'Authorship is commit-metadata evidence, not detection: ai = lines last changed by a commit whose author or Co-authored-by/Generated-with line names an AI tool (a marked commit may contain human edits). human = commits before the repo\'s first marker; unmarked = no marker, but made after markers began, so not proven human. Squashed history, bots and shallow clones are unknown.',
                'This is a startup snapshot. Restart to refresh. No security certification is implied.']}
    graph['test_runners'] = _test_runners(root, tracked)
    graph['scope']['untracked_metadata'] = sum(n['analysis'] == 'untracked-metadata' for n in nodes)
    graph['scope']['deleted_paths'] = sum('D' in xy for xy in statuses.values())
    graph['scope']['licensing'] = {'sources_checked': checked_sources, 'signals': signals}
    graph['scope']['authorship'] = _authorship(root, nodes)
    if reuse:
        graph['scope']['reuse'] = {'method': 'lines-v1', 'hashes': reuse_count, 'skipped': reuse_skipped}
    annotate(graph)
    graph['agent_scopes'] = {}
    for node in nodes:
        try:
            graph['agent_scopes'][node['id']] = agent_scope(graph, node['id'])
        except ValueError:
            pass  # Unsafe filenames are never emitted as executable/advisory paths.
    return graph


SECURITY_POLICY = ("default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self'; "
                   "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
                   "base-uri 'none'; form-action 'none'")


VIEWER_SCRIPTS = ('app.js', 'recommend.js', 'assignment.js', 'cycle.js', 'queue.js', 'workbench.js', 'control.js', 'review.js', 'metrics.js', 'buyer.js', 'diligence.js', 'investigation.js')


def export_map(graph, destination):
    """Write an offline-hostable demo, refusing to overwrite an existing directory."""
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    assets = resources.files(__package__).joinpath('static')
    for name in ('index.html', 'style.css', 'control.css', *VIEWER_SCRIPTS):
        (destination / name).write_bytes(assets.joinpath(name).read_bytes())
    (destination / 'api').mkdir()
    (destination / 'api/map').write_text(json.dumps(graph, ensure_ascii=True), encoding='utf-8')
    (destination / 'api/map.json').write_text(json.dumps(graph, ensure_ascii=True), encoding='utf-8')
    (destination / '_headers').write_text(
        '/*\n  Content-Security-Policy: ' + SECURITY_POLICY +
        '\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n'
        '/api/map\n  Content-Type: application/json; charset=utf-8\n', encoding='utf-8')


def make_server(graph, port=0, *, activity=None, control=None):
    """Fixed loopback assets. Only the explicit workbench panel accepts actions."""
    payload = json.dumps(graph, ensure_ascii=True).encode()
    assets = {'/': ('index.html', 'text/html'),
              '/style.css': ('style.css', 'text/css'),
              '/control.css': ('control.css', 'text/css')}

    assets.update({'/' + name: (name, 'text/javascript') for name in VIEWER_SCRIPTS})

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body=b'', content_type='text/plain'):
            self.send_response(code)
            self.send_header('Content-Type', content_type + '; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', SECURITY_POLICY)
            self.end_headers()
            if self.command != 'HEAD':
                self.wfile.write(body)

        def do_GET(self):
            allowed = {'127.0.0.1:%d' % self.server.server_port,
                       'localhost:%d' % self.server.server_port}
            if self.headers.get('Host', '').lower() not in allowed:
                return self.reply(403)
            if activity and self.path == '/api/activity.json':
                return self.reply(200, activity(), 'application/json')
            if self.path in ('/api/map', '/api/map.json'):
                return self.reply(200, payload, 'application/json')
            # A selection is interpreted by the browser against the map only.
            asset = '/' if self.path.startswith('/?file=') else self.path
            if asset not in assets:
                return self.reply(404)
            name, content_type = assets[asset]
            body = resources.files(__package__).joinpath('static').joinpath(name).read_bytes()
            self.reply(200, body, content_type)

        do_HEAD = do_GET

        def do_POST(self):
            self.reply(405)

        do_PUT = do_DELETE = do_PATCH = do_POST
        if control is not None:
            def do_POST(self):
                control.handle(self)

    return ThreadingHTTPServer(('127.0.0.1', port), Handler)


DEFAULT_PORT = 8768
_TS_SKIP = {'.git', 'node_modules', 'build', 'dist', '.next', '__pycache__', '.venv', 'venv'}


def find_repo_typescript(root, max_depth=3):
    """Locate a ``node_modules/typescript/lib/typescript.js`` inside the target repository.

    Discovery only. That compiler is code from the repository being mapped, so it is never
    run unless the user opts in (``--trust-repo-typescript``). The shallowest match wins;
    symlinks and anything resolving outside the repository are ignored.
    """
    root = Path(root).resolve()
    found = []
    for dirpath, dirnames, _ in os.walk(root):
        here = Path(dirpath)
        depth = len(here.relative_to(root).parts)
        candidate = here / 'node_modules' / 'typescript' / 'lib' / 'typescript.js'
        links = any(p.is_symlink() for p in (candidate, *candidate.parents) if root in p.parents)
        if candidate.is_file() and not links and root in candidate.resolve().parents:
            found.append((depth, str(candidate.resolve())))
        dirnames[:] = sorted(d for d in dirnames if d not in _TS_SKIP and not (here / d).is_symlink()) \
            if depth < max_depth else []
    return Path(min(found)[1]) if found else None


def bind_server(graph, port=None):
    """Serve on the requested port. With no explicit port, prefer 8768 and fall back to any free one."""
    if port is not None:
        return make_server(graph, port)
    try:
        return make_server(graph, DEFAULT_PORT)
    except OSError:
        return make_server(graph, 0)


def github_slug(value):
    match = re.fullmatch(r'(?:https://github\.com/)?([A-Za-z0-9][A-Za-z0-9-]{0,38})/'
                         r'([A-Za-z0-9_.-]{1,104})/?', value)
    if match:
        owner, repo = match.groups()
        repo = repo.removesuffix('.git')
        if repo and repo not in ('.', '..') and len(repo) <= 100:
            return owner + '/' + repo
    if re.match(r'(?:https?://)?(?:www\.)?gitlab\.com/', value, re.I):
        raise argparse.ArgumentTypeError('--github maps GitHub repositories only. Use --gitlab for a '
                                         'gitlab.com project.')
    raise argparse.ArgumentTypeError('Use OWNER/REPO or https://github.com/OWNER/REPO')


def gitlab_path(value):
    """'gitlab.com/GROUP/PROJECT' (subgroups allowed) from a gitlab.com URL or that bare form."""
    from repohunter_providers import GITLAB
    text = value if re.match(r'(?:https?://)?(?:www\.)?gitlab\.com/', value, re.I) else 'gitlab.com/' + value
    path = GITLAB.parse_path(text)
    if not path:
        raise argparse.ArgumentTypeError('Use GROUP/PROJECT or https://gitlab.com/GROUP/PROJECT')
    return 'gitlab.com/' + path


def github_map(slug, *, reuse=False):
    """Read a public GitHub default branch without hooks, credentials, submodules or target compilers."""
    return _remote_map('https://github.com/' + slug + '.git', slug, 'GitHub repository', reuse=reuse)


def gitlab_map(label, *, reuse=False):
    """Same as github_map, for a public gitlab.com project ('gitlab.com/<path>')."""
    return _remote_map('https://' + label + '.git', label, 'GitLab project', reuse=reuse)


def _remote_map(clone_url, label, kind, *, reuse=False):
    with tempfile.TemporaryDirectory(prefix='repohunter-') as tmp:
        root = Path(tmp).resolve() / 'source'
        env = dict(_anonymous_env(), HOME=tmp, GIT_LFS_SKIP_SMUDGE='1')
        try:
            subprocess.run(['git', *_GIT_NO_EXEC, '-c', 'http.followRedirects=false', 'clone',
                            '--depth=1', '--no-tags', '--no-recurse-submodules', '--template=',
                            '--', clone_url, str(root)],
                           cwd=tmp, env=env, check=True, timeout=120, stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            raise RepoCommandConfig('Cannot clone public %s. Check the URL, network and Git installation.' % kind) from exc
        _isolated_roots.add(root)
        try:
            graph = build_map(root, reuse=reuse)
        finally:
            _isolated_roots.discard(root)
        graph['repository'] = label
        graph['limits'].append('Public default branch, shallow clone. Earlier commit history is unavailable.')
        return graph


def main(argv=None):
    parser = argparse.ArgumentParser(description='Explore a local Git repository in 3-D. Read-only.')
    source = parser.add_mutually_exclusive_group()
    source.add_argument('--github', type=github_slug, help='Map a public GitHub URL or OWNER/REPO via a temporary shallow clone')
    source.add_argument('--gitlab', type=gitlab_path, help='Map a public gitlab.com URL or GROUP/PROJECT via a temporary shallow clone')
    source.add_argument('--repo', type=Path, default=Path.cwd(), help='Repository to map (default: current directory)')
    parser.add_argument('--port', type=int, default=None,
                        help='Port to serve on (default: %d, or any free port if that one is busy)' % DEFAULT_PORT)
    parser.add_argument('--no-open', action='store_true', help='Do not open the browser automatically')
    parser.add_argument('--trust-repo-typescript', action='store_true',
                        help="Use the TypeScript compiler found in the target repo's node_modules. "
                             'That is code from the repo being mapped, so it is off by default.')
    parser.add_argument('--reuse', action='store_true',
                        help='Include sampled code hashes for local partial matching. Treat exports as sensitive.')
    parser.add_argument('--json', action='store_true', help='Print the evidence manifest instead of serving')
    parser.add_argument('--export', type=Path, help='Write a new static demo directory; never publish')
    args = parser.parse_args(argv)
    remote = args.github or args.gitlab
    if remote and args.trust_repo_typescript:
        parser.error('--trust-repo-typescript is only available for local checkouts')
    # An explicit opt-in wins even if some tsc is on PATH (it may be broken); the hint only fires
    # when nothing trusted is configured.
    wants_local = args.trust_repo_typescript or not _trusted_compiler()
    if not remote and not os.environ.get('REPOHUNTER_TYPESCRIPT') and wants_local and shutil.which('node'):
        local = find_repo_typescript(args.repo) if args.repo.is_dir() else None
        if local and args.trust_repo_typescript:
            os.environ['REPOHUNTER_TYPESCRIPT'] = str(local)
            print('Using the repo-local TypeScript compiler: %s' % local, file=sys.stderr)
        elif local:
            print('TypeScript/JavaScript connections are not analyzed: no trusted compiler is installed.\n'
                  'A compiler exists inside the repo (%s), but it is code from that repo, so it was not run.\n'
                  'Re-run with --trust-repo-typescript to use it.' % local, file=sys.stderr)
    try:
        options = {'reuse': True} if args.reuse else {}
        graph = (github_map(args.github, **options) if args.github else
                 gitlab_map(args.gitlab, **options) if args.gitlab else build_map(args.repo, **options))
        scope = graph.get('scope', {})
        if scope.get('typescript_status'):
            print(scope['typescript_status'], file=sys.stderr)
        if args.export:
            export_map(graph, args.export)
            print('Static demo written to %s. Not published.' % args.export)
            return 0
        if args.json:
            print(json.dumps(graph, indent=2))
            return 0
        server = bind_server(graph, args.port)
    except RepoCommandConfig as error:
        parser.exit(1, '%s\n' % error)
    except (OSError, subprocess.SubprocessError):
        parser.exit(1, 'Cannot open repository or local port. Check the Git checkout and port availability.\n')
    url = 'http://127.0.0.1:%d' % server.server_port
    print('RepoHunter explorer: ' + url, flush=True)
    print('%d files · %d static import declarations · snapshot %s' %
          (len(graph['nodes']), sum(e['kind'] != 'mock' for e in graph['edges']),
           graph['snapshot']['digest'][:12]), flush=True)
    if not args.no_open and sys.stdout.isatty():
        try:
            webbrowser.open(url)
        except webbrowser.Error:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
