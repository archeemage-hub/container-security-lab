import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from check_evidence import audit, check_bundle


class ControlEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.document = json.loads((ROOT / 'evidence/controls/results.json').read_text())

    def test_actual_controls_include_ineffective_and_invalid_measurements(self):
        self.assertEqual(audit(self.document), {'not_confirmed': 3 * self.document['metadata']['repeats'],
                                                 'inconclusive': 2 * self.document['metadata']['repeats']})

    def test_startup_failure_cannot_be_relabelled_as_security_effect(self):
        row = next(r for r in self.document['pairs'] if r['factor'] == 'control_missing_entrypoint')
        row['controlled']['allowed'] = False
        row['verdict'] = 'confirmed'
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_accepted_valid_pod_cannot_be_counted_as_blocked(self):
        row = next(r for r in self.document['pairs'] if r['factor'] == 'control_admission_valid')
        row['controlled']['allowed'] = False
        row['verdict'] = 'confirmed'
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_unknown_suite_is_rejected(self):
        self.document['metadata']['suite'] = 'unspecified'
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_require_controls_rejects_an_incomplete_bundle(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("evidence/research/results.json", "experiments/PROTOCOL.md",
                         "scripts/research.py"):
                target = root / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            self.assertEqual(len(check_bundle(root)), 1)
            with self.assertRaisesRegex(ValueError, "control series is missing"):
                check_bundle(root, require_controls=True)


if __name__ == '__main__':
    unittest.main()
