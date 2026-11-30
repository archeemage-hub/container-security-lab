import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify import output_directory


class VerifyOutputTest(unittest.TestCase):
    def test_default_runs_are_separate_from_each_other_and_published_results(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            checks = root / "evidence" / "checks.json"
            checks.parent.mkdir()
            checks.write_text("published", encoding="utf-8")

            first = output_directory(root)
            second = output_directory(root)
            self.assertNotEqual(first, second)
            self.assertEqual(first.parent, root / ".runtime" / "verification")
            self.assertEqual(second.parent, first.parent)
            self.assertEqual(checks.read_text(encoding="utf-8"), "published")

    def test_explicit_run_directory_is_created_with_its_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            requested = root / "run" / "first"
            self.assertEqual(output_directory(root, requested), requested)
            self.assertTrue(requested.is_dir())
