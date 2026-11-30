import sys
import unittest
import copy
import json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from research_lib import network_error_kind, paired_verdict
from check_evidence import audit


class EvidenceRulesTest(unittest.TestCase):
    def test_failed_positive_control_is_inconclusive(self):
        self.assertEqual(paired_verdict(False, False), "inconclusive")
        self.assertEqual(paired_verdict(None, False), "inconclusive")

    def test_missing_controlled_measurement_is_inconclusive(self):
        self.assertEqual(paired_verdict(True, None), "inconclusive")

    def test_restriction_must_change_observed_behavior(self):
        self.assertEqual(paired_verdict(True, False), "confirmed")
        self.assertEqual(paired_verdict(True, True), "not_confirmed")

    def test_connection_refused_is_not_a_timeout(self):
        self.assertEqual(network_error_kind({"error": "[Errno 111] Connection refused"}),
                         "connection_refused")
        self.assertEqual(network_error_kind({"error": "timed out"}), "timeout")

    def test_http_rejection_is_still_network_reachability(self):
        self.assertEqual(network_error_kind({"reachable": True, "status": 401}),
                         "http_response")


class EvidenceArchiveTest(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "evidence/research/results.json"
        self.document = json.loads(path.read_text())

    def test_completed_run_has_all_prespecified_pairs(self):
        self.assertEqual(audit(self.document), self.document["summary"])

    def test_rejects_a_forged_success(self):
        changed = copy.deepcopy(self.document)
        changed["pairs"][0]["reference"]["allowed"] = False
        with self.assertRaisesRegex(ValueError, "verdict"):
            audit(changed)

    def test_rejects_a_missing_repetition(self):
        changed = copy.deepcopy(self.document)
        changed["pairs"].pop()
        with self.assertRaisesRegex(ValueError, "Missing"):
            audit(changed)

    def test_rejects_partial_run_marked_with_a_success_summary(self):
        changed = copy.deepcopy(self.document)
        changed["metadata"]["completed"] = False
        with self.assertRaisesRegex(ValueError, "did not complete"):
            audit(changed)


if __name__ == "__main__":
    unittest.main()
