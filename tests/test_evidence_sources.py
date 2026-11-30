import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_evidence import audit
from evidence_sources import network_reply


class SourceReplies:
    def setUp(self):
        self.document = json.loads((ROOT / "evidence/research/results.json").read_text())

    def row(self, factor):
        return next(row for row in self.document["pairs"] if row["factor"] == factor)


class SourceConsistencyTest(SourceReplies, unittest.TestCase):
    """The eight cases recorded in the experiment."""

    def test_rejects_wrong_errno_with_unchanged_success_flags(self):
        self.row("docker_non_root")["controlled"]["errno"] = 5
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_forged_identity(self):
        self.row("docker_no_new_privileges")["controlled"]["euid"] = 0
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_invalid_api_object_counted_as_policy_rejection(self):
        self.row("admission_host_pid")["controlled"]["stderr"] = "The Pod is invalid"
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_requires_positive_admission_control(self):
        self.row("admission_host_pid").pop("valid_manifest_positive_control")
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_different_objects_in_admission_pair(self):
        self.row("admission_host_pid")["controlled"]["manifest"]["spec"]["hostNetwork"] = True
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_missing_stable_network_samples(self):
        self.row("network_policy_set")["controlled"]["samples"].pop()
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_failed_application_control(self):
        self.row("network_policy_set")["application_controls"]["after"]["status"] = 503
        with self.assertRaises(ValueError):
            audit(self.document)

    def test_rejects_forged_rbac_answer(self):
        self.row("rbac_secret_list")["controlled"]["stdout"] = "yes"
        with self.assertRaises(ValueError):
            audit(self.document)


class AdditionalSourceConsistencyTest(SourceReplies, unittest.TestCase):
    def test_rejects_unexpected_non_root_effective_uid(self):
        self.row("docker_no_new_privileges")["controlled"]["euid"] = 10002
        with self.assertRaisesRegex(ValueError, "Unexpected helper identity"):
            audit(self.document)

    def test_unknown_network_error_does_not_confirm_a_restriction(self):
        controlled = self.row("network_policy_set")["controlled"]
        for sample in controlled["samples"][-3:]:
            sample.update(error="unexpected networking failure", kind="other_error")
        self.assertIsNone(network_reply(controlled))
        with self.assertRaisesRegex(ValueError, "disagrees with its source observations"):
            audit(self.document)

    def test_infrastructure_failure_does_not_need_a_network_error_kind(self):
        reply = {"stable_samples": 3, "samples": [{"infrastructure_error": True}] * 3}
        self.assertIsNone(network_reply(reply))


if __name__ == "__main__":
    unittest.main()
