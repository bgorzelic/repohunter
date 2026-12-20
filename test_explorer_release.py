"""Public repository input and compiler discovery regressions."""
from pathlib import Path
import argparse
import os
import tempfile
import unittest
from unittest.mock import patch

import repohunter_explorer as explorer


class ReleaseExplorer(unittest.TestCase):
    def test_public_github_only(self):
        for value in ('org/tool', 'https://github.com/org/tool.git', 'https://github.com/org/tool/'):
            self.assertEqual(explorer.github_slug(value), 'org/tool')
        for value in ('-c/foo', 'org/..', 'https://github.com.evil/org/tool', 'owner/../repo',
                      'https://me@github.com/org/tool', 'org/name?args', 'owner/name;id',
                      'file:///tmp/repo', 'a/b\n', 'org/.git', 'org/--upload-pack=foo'):
            with self.subTest(value=value), self.assertRaises(argparse.ArgumentTypeError):
                explorer.github_slug(value)

    def test_clone_is_anonymous_shallow_and_temporary(self):
        with patch.object(explorer.subprocess, 'run') as clone, \
                patch.object(explorer, 'build_map', return_value={'limits': []}) as build:
            graph = explorer.github_map('org/tool')
        args = clone.call_args.args[0]
        self.assertIn('--depth=1', args)
        self.assertIn('https://github.com/org/tool.git', args)
        self.assertEqual(clone.call_args.kwargs['env']['GIT_TERMINAL_PROMPT'], '0')
        self.assertFalse(build.call_args.args[0].exists())
        self.assertEqual(graph['repository'], 'org/tool')

    def test_native_tsc_without_javascript_api_can_use_user_install(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'REPOHUNTER_TYPESCRIPT': ''}), \
                patch.object(Path, 'home', return_value=Path(tmp)), \
                patch.object(explorer.shutil, 'which', return_value=str(Path(tmp) / 'bin/tsc')):
            self.assertIsNone(explorer._trusted_compiler())
            api = Path(tmp) / '.repohunter/typescript/node_modules/typescript/lib/typescript.js'
            api.parent.mkdir(parents=True)
            api.touch()
            self.assertEqual(explorer._trusted_compiler(), api)
            os.environ['REPOHUNTER_TYPESCRIPT'] = str(Path(tmp) / 'missing')
            self.assertIsNone(explorer._trusted_compiler())
