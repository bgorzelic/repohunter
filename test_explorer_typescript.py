"""Regression fixtures for source-only TypeScript mapping; no target execution."""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from repohunter_explorer import build_map, _typescript

HAS_COMPILER = _typescript([]) is not None


class TypeScriptMap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write('src/value.ts', 'export function value() { return 1; }\n')
        self.write('src/index.ts', 'import { value } from "./value.js";\nexport { value };\n')
        self.write('README.md', '# Synthetic\n')
        self.git('init', '-q')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-qm', 'fixture')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.root), *args], stderr=subprocess.DEVNULL)

    def write(self, path, text):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def _status_without_compiler(self, tsc_env=None, fake_tsc=True):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ):
            os.environ.pop('REPOHUNTER_TYPESCRIPT', None)
            if tsc_env:
                os.environ['REPOHUNTER_TYPESCRIPT'] = tsc_env
            tsc = Path(d, 'pkg', 'bin', 'tsc')
            tsc.parent.mkdir(parents=True)
            tsc.write_text('')
            found = {'node': '/usr/bin/node', 'tsc': str(tsc) if fake_tsc else None}
            with patch('repohunter_explorer.shutil.which', side_effect=found.get), \
                    patch.object(Path, 'home', return_value=Path(d)):
                scope = build_map(self.root)['scope']
            return scope, d

    def test_tsc_without_parser_api_is_explained_not_silent(self):
        # TypeScript 7+ has no lib/typescript.js, so the explorer cannot parse scripts with it.
        scope, tmp = self._status_without_compiler()
        self.assertIsNone(scope['typescript_version'])
        self.assertEqual(2, scope['script_structure_only'])
        self.assertIn('lib/typescript.js', scope['typescript_status'])
        self.assertIn('typescript@5.9.3', scope['typescript_status'])
        self.assertNotIn(tmp, scope['typescript_status'])  # static exports are published: no local paths

    def test_missing_configured_compiler_is_explained(self):
        scope, _ = self._status_without_compiler(tsc_env='/nonexistent/typescript.js')
        self.assertIn('does not point to an existing file', scope['typescript_status'])

    def test_no_compiler_at_all_is_explained(self):
        scope, _ = self._status_without_compiler(fake_tsc=False)
        self.assertIn('No tsc on PATH', scope['typescript_status'])

    def test_script_budget_is_distinct_from_missing_compiler(self):
        with patch('repohunter_explorer.SCRIPT_BUDGET_BYTES', 1):
            scope = build_map(self.root)['scope']
        self.assertEqual(2, scope['script_budget_skipped'])
        self.assertIn('input budget', scope['typescript_status'])
        self.assertNotIn('compiler', scope['typescript_status'])

    def test_typescript_files_are_included_and_classified(self):
        graph = build_map(self.root)
        nodes = {n['id']: n for n in graph['nodes']}
        self.assertIn('src/index.ts', nodes)
        self.assertEqual('engine', nodes['src/index.ts']['role'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_ast_resolves_nodenext_without_executing_code(self):
        self.write('src/index.ts', 'throw new Error("NEVER EXECUTE");\nimport { value } from "./value.js";\n')
        graph = build_map(self.root)
        self.assertIn({'source': 'src/index.ts', 'target': 'src/value.ts', 'line': 2,
                       'kind': 'import', 'evidence': 'typescript-ast'}, graph['edges'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_tsx_multiline_types_reexports_and_no_comment_edges(self):
        self.write('src/ui.tsx', '// import "./fake";\nconst s = `import "./fake"`;\n'
                   'import type {\n Value\n} from "./value.js";\nexport * from "./value.js";\n'
                   'import "./value.js";\nexport const View = () => <div>hello</div>;\n')
        self.git('add', 'src/ui.tsx')
        graph = build_map(self.root)
        edges = [e for e in graph['edges'] if e['source'] == 'src/ui.tsx']
        self.assertEqual([3, 6, 7], [e['line'] for e in edges])
        node = next(n for n in graph['nodes'] if n['id'] == 'src/ui.tsx')
        self.assertEqual('interface', node['role'])
        self.assertTrue(any(s['name'] == 'View' for s in node['symbols']))

    def test_unparsed_languages_are_shown_as_structure_only_not_hidden(self):
        self.write('src/kernel.rs', 'fn main() {}\n')
        self.git('add', 'src/kernel.rs')
        graph = build_map(self.root)
        node = next(n for n in graph['nodes'] if n['id'] == 'src/kernel.rs')
        self.assertEqual(('structure-only', 'engine'), (node['analysis'], node['role']))
        self.assertIsNone(graph['scope']['omitted_source_types'].get('.rs'))

    def test_missing_compiler_preserves_structural_nodes_and_reports_gap(self):
        with patch.dict('os.environ', {'REPOHUNTER_TYPESCRIPT': str(self.root / 'not-installed.cjs')}):
            graph = build_map(self.root)
        self.assertEqual(2, graph.get('scope', {}).get('script_structure_only'))
        self.assertIsNone(graph['scope']['typescript_version'])
        self.assertEqual([], graph['edges'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_private_and_symlink_targets_cannot_be_resolved(self):
        self.write('src/credential.ts', 'export const fake = "synthetic";')
        self.write('src/index.ts', 'import "./credential.js";\nimport "./linked.js";\n')
        (self.root / 'src/linked.ts').symlink_to(self.root / 'src/value.ts')
        self.git('add', 'src')
        graph = build_map(self.root)
        self.assertEqual([], graph['edges'])
        self.assertNotIn('src/credential.ts', {n['id'] for n in graph['nodes']})
        self.assertNotIn('src/linked.ts', {n['id'] for n in graph['nodes']})

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_parse_errors_emit_no_partial_import_evidence(self):
        self.write('src/index.ts', 'import "./value.js";\nexport const broken = ;\n')
        graph = build_map(self.root)
        node = next(n for n in graph['nodes'] if n['id'] == 'src/index.ts')
        self.assertEqual('parse-error', node['analysis'])
        self.assertEqual([], graph['edges'])
        self.assertEqual(1, graph['scope']['parse_errors'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_unresolved_and_ambiguous_imports_do_not_invent_edges(self):
        self.write('src/index.ts', 'import "@/alias";\nimport "./missing.js";\nimport "./ambiguous";\n')
        self.write('src/ambiguous.ts', 'export {};')
        self.write('src/ambiguous.tsx', 'export {};')
        self.git('add', 'src')
        graph = build_map(self.root)
        self.assertEqual([], graph['edges'])
        unresolved = graph.get('unresolved_imports', [])
        self.assertEqual({'@/alias', './missing.js', './ambiguous'}, {x['specifier'] for x in unresolved})

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_dynamic_mock_and_type_only_declarations_are_distinguished(self):
        self.write('src/types.ts', 'export type T = number;\nexport const v = 1;\n')
        self.write('src/lazy.ts', '// import("./value.js")\nexport async function load(name: string) {\n'
                   '  await import(name);\n  return import("./value.js");\n}\n'
                   'import type { T } from "./types.js";\nimport { type T as U } from "./types.js";\n'
                   'import { v, type T as W } from "./types.js";\nexport type { T } from "./types.js";\n')
        self.write('src/value.test.ts', 'import { vi } from "vitest";\nvi.mock("./value.js", () => ({}));\n'
                   'vi.doMock("./types.js");\nimport { value } from "./value.js";\n')
        self.git('add', 'src')
        graph = build_map(self.root)
        lazy = [(e['line'], e['kind'], e['target'], e.get('type_only', False))
                for e in graph['edges'] if e['source'] == 'src/lazy.ts']
        self.assertEqual([(4, 'dynamic-import', 'src/value.ts', False),
                          (6, 'import', 'src/types.ts', True), (7, 'import', 'src/types.ts', False),
                          (8, 'import', 'src/types.ts', False), (9, 're-export', 'src/types.ts', True)],
                         sorted(lazy))
        test = sorted((e['line'], e['kind'], e['target']) for e in graph['edges']
                      if e['source'] == 'src/value.test.ts')
        self.assertEqual([(2, 'mock', 'src/value.ts'), (3, 'mock', 'src/types.ts'),
                          (4, 'import', 'src/value.ts')], test)
        value = next(n for n in graph['nodes'] if n['id'] == 'src/value.ts')['decisions']
        self.assertEqual(['src/value.test.ts'], value['mocking_tests'])
        self.assertEqual([], value['direct_tests'])
        self.assertEqual(['src/lazy.ts'], value['dynamic_importers'])
        self.assertIn('src/lazy.ts', value['importers'])
        self.assertNotIn('src/value.test.ts', graph['agent_scopes']['src/value.ts']['allowed_paths'])
        self.assertIn('src/value.test.ts', graph['agent_scopes']['src/value.ts']['read_only_paths'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_tsconfig_paths_alias_resolves_to_included_files_only(self):
        self.write('tsconfig.json', '{\n // comments and trailing commas are tolerated\n'
                   '"compilerOptions": {"baseUrl": ".", "paths": {"@/*": ["./src/*"],},},\n}\n')
        self.write('src/app/page.tsx', 'import { value } from "@/value";\nimport "@/missing";\nimport "react";\n'
                   'export const Page = () => <p>{value()}</p>;\n')
        self.git('add', '.')
        graph = build_map(self.root)
        self.assertIn({'source': 'src/app/page.tsx', 'target': 'src/value.ts', 'line': 1,
                       'kind': 'import', 'evidence': 'typescript-ast'}, graph['edges'])
        reasons = {u['specifier']: u['reason'] for u in graph['unresolved_imports']}
        self.assertEqual({'@/missing': 'alias-target-not-included', 'react': 'package-or-alias-not-resolved'}, reasons)
        self.assertEqual(1, graph['scope']['alias_configs']['used'])
        self.assertEqual(1, graph['scope']['unresolved_alias'])
        self.assertTrue(any('baseUrl/paths' in limit for limit in graph['limits']))

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_alias_config_must_be_tracked_and_not_a_symlink(self):
        self.write('src/app.ts', 'import "@/value";\n')
        self.git('add', 'src/app.ts')

        def app_edges():
            return [e for e in build_map(self.root)['edges'] if e['source'] == 'src/app.ts']

        config = '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'
        self.write('tsconfig.json', config)  # untracked: never read
        self.assertEqual([], app_edges())
        (self.root / 'tsconfig.json').unlink()
        self.write('real.json', config)
        (self.root / 'tsconfig.json').symlink_to(self.root / 'real.json')
        self.git('add', 'real.json', 'tsconfig.json')  # tracked symlink: never read
        self.assertEqual([], app_edges())
        (self.root / 'tsconfig.json').unlink()
        self.write('tsconfig.json', config)  # tracked regular file: read
        self.git('add', 'tsconfig.json')
        self.assertEqual(['src/value.ts'], [e['target'] for e in app_edges()])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_require_literals_are_edges_and_dynamic_require_is_not(self):
        self.write('src/cjs.js', 'const a = require("./value");\nconst name = "./value";\nconst b = require(name);\n'
                   'const c = require.resolve("./value");\nconst d = require("./value", 1);\n')
        self.git('add', 'src/cjs.js')
        graph = build_map(self.root)
        edges = [(e['line'], e['kind'], e['target']) for e in graph['edges'] if e['source'] == 'src/cjs.js']
        self.assertEqual([(1, 'require', 'src/value.ts')], edges)


    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_shadowed_require_is_not_a_commonjs_dependency(self):
        self.write('src/index.ts', 'function run(require) { return require("./value"); }')
        self.assertFalse(build_map(self.root)['edges'])


    def track(self, *paths):
        self.git('add', *paths)

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_config_whose_include_misses_a_file_does_not_wire_its_aliases(self):
        # create-t3-app layout: cli/tsconfig.json includes only src, so template files are not governed by it.
        self.write('cli/tsconfig.json', '{"compilerOptions": {"baseUrl": "./", "paths": {"~/*": ["./src/*"]}},'
                   ' "include": ["src", "tsup.config.ts"]}')
        self.write('cli/src/env.ts', 'export const env = 1;\n')
        self.write('cli/src/main.ts', 'import { env } from "~/env";\nexport { env };\n')
        self.write('cli/template/extras/page.ts', 'import { env } from "~/env";\nexport { env };\n')
        self.track('cli')
        graph = build_map(self.root)
        edges = [(e['source'], e['target']) for e in graph['edges'] if e['source'].startswith('cli/')]
        self.assertEqual([('cli/src/main.ts', 'cli/src/env.ts')], edges)
        unresolved = {u['source']: u['reason'] for u in graph['unresolved_imports'] if u['source'].startswith('cli/')}
        self.assertEqual({'cli/template/extras/page.ts': 'package-or-alias-not-resolved'}, unresolved)

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_monorepo_extends_wires_aliases_relative_to_the_declaring_config(self):
        self.write('tsconfig.base.json', '{"compilerOptions": {"baseUrl": ".", "paths": {"@lib/*": ["packages/lib/src/*"]}}}')
        self.write('apps/web/tsconfig.json', '{"extends": "../../tsconfig.base.json", // inherited aliases\n}')
        self.write('packages/lib/src/util.ts', 'export const util = 1;\n')
        self.write('apps/web/src/page.ts', 'import { util } from "@lib/util";\nexport { util };\n')
        self.track('tsconfig.base.json', 'apps', 'packages')
        edges = [(e['source'], e['target']) for e in build_map(self.root)['edges'] if e['source'].startswith('apps/')]
        self.assertEqual([('apps/web/src/page.ts', 'packages/lib/src/util.ts')], edges)

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_secret_named_base_config_cannot_supply_aliases(self):
        self.write('tsconfig.secret.json', '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}')
        self.write('tsconfig.json', '{"extends": "./tsconfig.secret.json"}')
        self.write('src/app.ts', 'import "@/value";\n')
        self.track('tsconfig.secret.json', 'tsconfig.json', 'src/app.ts')
        graph = build_map(self.root)
        self.assertEqual([], [e for e in graph['edges'] if e['source'] == 'src/app.ts'])
        self.assertEqual(1, graph['scope']['alias_configs']['extends_not_followed'])

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_jsconfig_aliases_apply_to_javascript_and_require(self):
        self.write('jsconfig.json', '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}')
        self.write('src/page.js', 'import { value } from "@/value";\nconst again = require("@/value");\n')
        self.track('jsconfig.json', 'src/page.js')
        edges = [(e['line'], e['kind'], e['target']) for e in build_map(self.root)['edges'] if e['source'] == 'src/page.js']
        self.assertEqual([(1, 'import', 'src/value.ts'), (2, 'require', 'src/value.ts')], sorted(edges))

    @unittest.skipUnless(HAS_COMPILER, 'working local Node/TypeScript compiler required')
    def test_ambiguous_alias_is_reported_not_guessed(self):
        self.write('tsconfig.json', '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}')
        self.write('src/dup.ts', 'export {};\n')
        self.write('src/dup.tsx', 'export {};\n')
        self.write('src/app.ts', 'import "@/dup";\n')
        self.track('tsconfig.json', 'src')
        graph = build_map(self.root)
        self.assertEqual([], [e for e in graph['edges'] if e['source'] == 'src/app.ts'])
        self.assertEqual([{'source': 'src/app.ts', 'specifier': '@/dup', 'line': 1, 'kind': 'import',
                           'reason': 'alias-ambiguous'}], graph['unresolved_imports'])
        self.assertEqual(1, graph['scope']['unresolved_alias'])


if __name__ == '__main__':
    unittest.main()
