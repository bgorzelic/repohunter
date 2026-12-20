"""Include dependency-free Node geometry checks in the standard unittest gate."""
from pathlib import Path
import shutil
import subprocess
import unittest


class MapGeometry(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node required for frontend geometry checks')
    def test_projection_and_district_bounds(self):
        result = subprocess.run(['node', '--test', 'tests/test_map_geometry.cjs', 'tests/test_decision_lenses.cjs', 'tests/test_city.cjs',
                                 'tests/test_comparison.cjs', 'tests/test_authorship_lens.cjs',
                                 'tests/test_recommend.cjs', 'tests/test_assignment.cjs', 'tests/test_metrics.cjs', 'tests/test_private.cjs'],
                                cwd=Path(__file__).resolve().parent,
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
