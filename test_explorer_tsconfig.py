"""tsconfig/jsconfig alias resolution as plain data: no compiler, no git, no execution."""
from pathlib import Path
import tempfile
import unittest

from repohunter_explorer import MAX_BYTES, _alias_resolver, _resolve_script
from repohunter_explorer.tsconfig import AliasResolver, parse_jsonc


def resolver(files):
    return AliasResolver(files, files.get)


def resolve(files, source, specifier, included):
    return _resolve_script(source, specifier, set(included), resolver(files))


class ParseJsonc(unittest.TestCase):
    def test_comments_and_trailing_commas_without_touching_strings(self):
        data = parse_jsonc('\ufeff{\n // line\n "a": "x//y /* z */", /* block */\n "b": [1, 2,],\n}\n')
        self.assertEqual({'a': 'x//y /* z */', 'b': [1, 2]}, data)

    def test_invalid_or_non_object_is_none(self):
        self.assertIsNone(parse_jsonc('{"a": '))
        self.assertIsNone(parse_jsonc('[1]'))


class AliasResolution(unittest.TestCase):
    def test_exact_alias_beats_wildcard_matching_empty_suffix(self):
        files = {'tsconfig.json': '{"compilerOptions":{"paths":{"pkg*":["wild*"],"pkg":["exact"]}}}'}
        self.assertEqual(('exact.ts', None), resolve(files, 'a.ts', 'pkg', ['wild.ts', 'exact.ts']))

    def test_repeated_extends_does_not_multiply_config_reads(self):
        files = {'tsconfig.json': '{"extends":["./a","./a"]}', 'a.json': '{"extends":["./b","./b"]}',
                 'b.json': '{"compilerOptions":{"baseUrl":"src"}}'}
        calls = []
        def read(path):
            calls.append(path)
            return files[path]
        r = AliasResolver(files, read)
        self.assertEqual((['src/v'], False), r.candidates('index.ts', 'v'))
        self.assertEqual(3, len(calls))


    def test_paths_alias_resolves_to_included_file(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        self.assertEqual(('src/lib/db.ts', None),
                         resolve(files, 'src/app/page.tsx', '@/lib/db', ['src/lib/db.ts']))

    def test_directory_index_and_extension_swap(self):
        files = {'tsconfig.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"~/*": ["src/*"]}}}'}
        self.assertEqual(('src/ui/index.tsx', None),
                         resolve(files, 'src/a.ts', '~/ui', ['src/ui/index.tsx']))
        self.assertEqual(('src/x.ts', None), resolve(files, 'src/a.ts', '~/x.js', ['src/x.ts']))

    def test_base_url_only_resolves_bare_specifier_to_included_file(self):
        files = {'tsconfig.json': '{"compilerOptions": {"baseUrl": "src"}}'}
        self.assertEqual(('src/utils/log.ts', None),
                         resolve(files, 'src/a.ts', 'utils/log', ['src/utils/log.ts']))
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve(files, 'src/a.ts', 'react', []))

    def test_longest_prefix_pattern_wins_and_targets_fall_through_in_order(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./a/*"], "@/ui/*": ["./x/*", "./y/*"]}}}'}
        self.assertEqual(('y/button.ts', None),
                         resolve(files, 'a.ts', '@/ui/button', ['a/ui/button.ts', 'y/button.ts']))

    def test_exact_pattern_without_star(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"config": ["./conf/index.ts"]}}}'}
        self.assertEqual(('conf/index.ts', None), resolve(files, 'a.ts', 'config', ['conf/index.ts']))

    def test_ambiguous_alias_is_not_guessed(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        self.assertEqual((None, 'alias-ambiguous'),
                         resolve(files, 'a.ts', '@/m', ['src/m.ts', 'src/m.tsx']))

    def test_matched_alias_without_included_target_reports_reason(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        self.assertEqual((None, 'alias-target-not-included'), resolve(files, 'a.ts', '@/gone', ['src/other.ts']))

    def test_no_config_or_no_match_stays_package_or_alias(self):
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve({}, 'a.ts', '@/x', ['src/x.ts']))
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve(files, 'a.ts', 'lodash', ['src/lodash.ts']))

    def test_relative_imports_keep_their_reason(self):
        self.assertEqual((None, 'relative-unresolved'), resolve({}, 'a.ts', './missing', []))
        self.assertEqual(('b.ts', None), resolve({}, 'a.ts', './b', ['b.ts']))

    def test_nearest_config_wins_and_tsconfig_beats_jsconfig_in_one_directory(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./root/*"]}}}',
                 'web/jsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./js/*"]}}}',
                 'web/tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./ts/*"]}}}'}
        included = ['root/m.ts', 'web/js/m.ts', 'web/ts/m.ts']
        self.assertEqual(('web/ts/m.ts', None), resolve(files, 'web/src/a.ts', '@/m', included))
        self.assertEqual(('root/m.ts', None), resolve(files, 'other/a.ts', '@/m', included))

    def test_base_url_is_not_a_fallback_after_a_paths_match(self):  # Verified against TypeScript 5.9 resolveModuleName.
        files = {'tsconfig.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"other/*": ["src/*"]}}}'}
        self.assertEqual((None, 'alias-target-not-included'),
                         resolve(files, 'a.ts', 'other/x', ['other/x.ts', 'src/y.ts']))
        base_only = {'tsconfig.json': '{"compilerOptions": {"baseUrl": "."}}'}
        self.assertEqual(('other/z.ts', None), resolve(base_only, 'a.ts', 'other/z', ['other/z.ts']))

    def test_alias_cannot_escape_the_repository(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["../*"]}}}'}
        self.assertEqual((None, 'alias-target-not-included'), resolve(files, 'a.ts', '@/x', ['x.ts']))


class Coverage(unittest.TestCase):
    PATHS = '"compilerOptions": {"paths": {"~/*": ["./src/*"]}}'

    def test_config_whose_include_misses_the_file_does_not_govern_it(self):
        files = {'cli/tsconfig.json': '{%s, "include": ["src", "tsup.config.ts"]}' % self.PATHS}
        self.assertEqual((None, 'package-or-alias-not-resolved'),
                         resolve(files, 'cli/template/extras/a.ts', '~/env', ['cli/src/env.ts']))
        self.assertEqual(('cli/src/env.ts', None), resolve(files, 'cli/src/a.ts', '~/env', ['cli/src/env.ts']))

    def test_uncovered_file_falls_through_to_the_next_config_up(self):
        files = {'cli/tsconfig.json': '{"include": ["src"], "compilerOptions": {"paths": {"~/*": ["./src/*"]}}}',
                 'tsconfig.json': '{"compilerOptions": {"paths": {"~/*": ["./app/*"]}}}'}
        self.assertEqual(('app/x.ts', None), resolve(files, 'cli/template/a.ts', '~/x', ['app/x.ts', 'cli/src/x.ts']))

    def test_plain_exclude_entries_and_wildcard_includes(self):
        files = {'tsconfig.json': '{%s, "exclude": ["template", "dist/**", "**/*.test.ts"]}' % self.PATHS}
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve(files, 'template/a.ts', '~/x', ['src/x.ts']))
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve(files, 'dist/a.ts', '~/x', ['src/x.ts']))
        self.assertEqual(('src/x.ts', None), resolve(files, 'app/a.test.ts', '~/x', ['src/x.ts']))  # unknown pattern: not excluded
        files = {'tsconfig.json': '{%s, "include": ["**/*.ts", "next-env.d.ts"]}' % self.PATHS}
        self.assertEqual(('src/x.ts', None), resolve(files, 'any/where/a.ts', '~/x', ['src/x.ts']))

    def test_files_only_config_covers_just_those_files(self):
        files = {'tsconfig.json': '{%s, "files": ["main.ts"]}' % self.PATHS}
        self.assertEqual(('src/x.ts', None), resolve(files, 'main.ts', '~/x', ['src/x.ts']))
        self.assertEqual((None, 'package-or-alias-not-resolved'), resolve(files, 'other.ts', '~/x', ['src/x.ts']))


class Extends(unittest.TestCase):
    def test_relative_extends_inside_tracked_files_is_followed(self):
        files = {'tsconfig.base.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"@lib/*": ["packages/lib/src/*"]}}}',
                 'apps/web/tsconfig.json': '{"extends": "../../tsconfig.base", "compilerOptions": {"strict": true}}'}
        r = resolver(files)
        self.assertEqual((['packages/lib/src/x'], True), r.candidates('apps/web/src/a.ts', '@lib/x'))
        self.assertEqual(1, r.stats['used'])

    def test_child_paths_replace_parent_paths_and_base_url_is_inherited(self):
        files = {'tsconfig.base.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"@a/*": ["a/*"]}}}',
                 'pkg/tsconfig.json': '{"extends": "../tsconfig.base.json", "compilerOptions": {"paths": {"@b/*": ["b/*"]}}}'}
        r = resolver(files)
        self.assertEqual((['b/x'], True), r.candidates('pkg/a.ts', '@b/x'))  # relative to inherited baseUrl
        self.assertEqual((['@a/x'], False), r.candidates('pkg/a.ts', '@a/x'))  # parent paths were replaced

    def test_package_extends_and_missing_extends_are_not_followed(self):
        files = {'tsconfig.json': '{"extends": ["@tsconfig/node18/tsconfig.json", "./nope.json"],'
                                  ' "compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        r = resolver(files)
        self.assertEqual((['src/x'], True), r.candidates('a.ts', '@/x'))
        self.assertEqual(2, r.stats['extends_not_followed'])

    def test_extends_cycle_and_untracked_target_do_not_loop_or_read(self):
        files = {'a.json': '{"extends": "./b.json"}', 'b.json': '{"extends": "./a.json"}',
                 'tsconfig.json': '{"extends": "./a.json", "compilerOptions": {"baseUrl": "."}}'}
        r = resolver(files)
        self.assertEqual((['x'], False), r.candidates('s.ts', 'x'))

    def test_unreadable_config_is_counted_not_fatal(self):
        r = resolver({'tsconfig.json': '{"compilerOptions": '})
        self.assertEqual(([], False), r.candidates('a.ts', '@/x'))
        self.assertEqual(1, r.stats['unreadable'])

    def test_config_text_is_data_never_code(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}, "plugins": [{"name": "./evil.js"}]}'}
        self.assertEqual((['src/x'], True), resolver(files).candidates('a.ts', '@/x'))

class PathsSemantics(unittest.TestCase):
    """Where `paths` and `baseUrl` are anchored, and which entries are never trusted."""

    def test_paths_without_base_url_are_relative_to_their_own_config(self):
        files = {'apps/web/tsconfig.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}'}
        self.assertEqual((['apps/web/src/x'], True), resolver(files).candidates('apps/web/a.ts', '@/x'))

    def test_inherited_paths_stay_relative_to_the_config_that_declared_them(self):
        files = {'tsconfig.base.json': '{"compilerOptions": {"paths": {"@/*": ["./src/*"]}}}',
                 'apps/web/tsconfig.json': '{"extends": "../../tsconfig.base.json"}'}
        self.assertEqual((['src/x'], True), resolver(files).candidates('apps/web/a.ts', '@/x'))

    def test_base_url_is_relative_to_the_config_that_declared_it(self):
        files = {'apps/web/tsconfig.json': '{"compilerOptions": {"baseUrl": "src"}}'}
        self.assertEqual((['apps/web/src/lib/x'], False), resolver(files).candidates('apps/web/a.ts', 'lib/x'))

    def test_later_extends_entry_overrides_earlier_one(self):
        files = {'a.json': '{"compilerOptions": {"paths": {"@/*": ["a/*"]}}}',
                 'b.json': '{"compilerOptions": {"paths": {"@/*": ["b/*"]}}}',
                 'tsconfig.json': '{"extends": ["./a.json", "./b.json"]}'}
        self.assertEqual((['b/x'], True), resolver(files).candidates('s.ts', '@/x'))

    def test_pattern_with_a_suffix_matches_only_that_suffix(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@f/*/api": ["./f/*/api"]}}}'}
        r = resolver(files)
        self.assertEqual((['f/user/api'], True), r.candidates('s.ts', '@f/user/api'))
        self.assertEqual(([], False), r.candidates('s.ts', '@f/user/other'))

    def test_two_star_patterns_and_config_dir_templates_are_never_expanded(self):
        files = {'tsconfig.json': '{"compilerOptions": {"paths": {"@/*/*": ["x/*"], "~/*": ["${configDir}/src/*", "ok/*"]}}}'}
        r = resolver(files)
        self.assertEqual(([], False), r.candidates('s.ts', '@/a/b'))
        self.assertEqual((['ok/x'], True), r.candidates('s.ts', '~/x'))

    def test_absolute_and_relative_specifiers_are_never_aliases(self):
        files = {'tsconfig.json': '{"compilerOptions": {"baseUrl": ".", "paths": {"*": ["src/*"]}}}'}
        r = resolver(files)
        self.assertEqual(([], False), r.candidates('s.ts', '/abs/x'))
        self.assertEqual(([], False), r.candidates('s.ts', './rel'))


class ConfigFileSafety(unittest.TestCase):
    """The real reader: extends targets must be tracked, ordinary, non-private files inside the repo."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve() / 'repo'
        self.root.mkdir()

    def put(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def candidates(self, extends, *tracked):
        self.put('tsconfig.json', '{"extends": "%s"}' % extends)
        r = _alias_resolver(self.root, ['tsconfig.json', *tracked])
        return r.candidates('a.ts', 'x'), r.stats

    BASE = '{"compilerOptions": {"baseUrl": "src"}}'

    def test_ordinary_tracked_base_config_is_followed(self):  # Positive control for the refusals below.
        self.put('tsconfig.base.json', self.BASE)
        self.assertEqual((['src/x'], False), self.candidates('./tsconfig.base.json', 'tsconfig.base.json')[0])

    def test_untracked_base_config_is_not_read(self):
        self.put('tsconfig.base.json', self.BASE)
        groups, stats = self.candidates('./tsconfig.base.json')
        self.assertEqual(([], False), groups)
        self.assertEqual(1, stats['extends_not_followed'])

    def test_symlinked_base_config_is_not_read(self):
        self.put('real/base.json', self.BASE)
        (self.root / 'base.json').symlink_to(self.root / 'real/base.json')
        groups, stats = self.candidates('./base.json', 'base.json', 'real/base.json')
        self.assertEqual(([], False), groups)
        self.assertEqual(1, stats['extends_not_followed'])

    def test_base_config_under_a_symlinked_directory_is_not_read(self):
        self.put('real/base.json', self.BASE)
        (self.root / 'linked').symlink_to(self.root / 'real', target_is_directory=True)
        self.assertEqual(([], False), self.candidates('./linked/base.json', 'linked/base.json')[0])

    def test_secret_named_base_config_is_not_read(self):
        for name in ('tsconfig.secret.json', 'credentials.json', '.env.json', 'tsconfig.key.json'):
            with self.subTest(name=name):
                self.put(name, self.BASE)
                self.assertEqual(([], False), self.candidates('./' + name, name)[0])

    def test_private_directory_base_config_is_not_read(self):
        self.put('node_modules/@acme/tsconfig/base.json', self.BASE)
        path = 'node_modules/@acme/tsconfig/base.json'
        self.assertEqual(([], False), self.candidates('./' + path, path)[0])

    def test_oversized_base_config_is_not_read(self):
        self.put('big.json', '/*' + 'x' * MAX_BYTES + '*/' + self.BASE)
        self.assertEqual(([], False), self.candidates('./big.json', 'big.json')[0])

    def test_base_config_above_the_repository_root_is_not_followed(self):
        (self.root.parent / 'outside.json').write_text(self.BASE)  # a real file, just not inside the repository
        groups, stats = self.candidates('../outside.json', '../outside.json')
        self.assertEqual(([], False), groups)
        self.assertEqual(1, stats['extends_not_followed'])



if __name__ == '__main__':
    unittest.main()
