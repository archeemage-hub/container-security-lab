"""Recompute the research summary; reject incomplete or internally inconsistent evidence."""
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from research_lib import paired_verdict
from evidence_sources import CONTROL_FACTORS, derive_pair

ROOT = Path(__file__).resolve().parents[1]


def audit(document):
    metadata = document["metadata"]
    if metadata.get("suite") not in (None, "control_validity"):
        raise ValueError("Unknown measurement suite.")
    rows = document["pairs"]
    if metadata.get("completed") is not True:
        raise ValueError("The measurement run did not complete.")
    repeats = metadata["repeats"]
    if type(repeats) is not int or not 1 <= repeats <= 20:
        raise ValueError("Invalid repeat count.")
    expected_factors = {
        "docker_non_root", "docker_read_only_rootfs", "docker_drop_capabilities",
        "docker_no_new_privileges", "docker_seccomp_custom"}
    if not metadata.get("docker_only"):
        expected_factors.update({"admission_host_pid", "admission_root_uid",
            "admission_privilege_escalation", "admission_added_capability",
            "admission_unconfined_seccomp", "admission_host_network",
            "network_policy_set", "rbac_secret_list"})
    if metadata.get("suite") == "control_validity":
        expected_factors = CONTROL_FACTORS
    seen = set()
    for index, row in enumerate(rows, 1):
        if row["id"] != index:
            raise ValueError("Research row IDs must be consecutive.")
        key = (row["factor"], row["repeat"])
        if key in seen:
            raise ValueError("Duplicate factor/repeat measurement.")
        seen.add(key)
        for condition in ("reference", "controlled"):
            value = row[condition]["allowed"]
            if value is not None and type(value) is not bool:
                raise ValueError("A measurement must be true, false, or null.")
        try:
            reference, controlled = derive_pair(row)
        except (KeyError, TypeError, IndexError) as error:
            raise ValueError("Incomplete source observations or positive control.") from error
        if (row["reference"]["allowed"] is not reference
                or row["controlled"]["allowed"] is not controlled):
            raise ValueError("A verdict or allowed flag disagrees with its source observations.")
        actual = paired_verdict(reference, controlled)
        if row["verdict"] != actual:
            raise ValueError("A verdict disagrees with its source observations.")
    expected = {(factor, repeat) for factor in expected_factors for repeat in range(1, repeats + 1)}
    if seen != expected:
        raise ValueError("Missing or unexpected factor/repeat measurements.")
    summary = dict(Counter(row["verdict"] for row in rows))
    if document["summary"] != summary:
        raise ValueError("Summary does not match the measurements.")
    return summary


def check_source_hashes(root, metadata, sources):
    for source, field in sources:
        digest = hashlib.sha256((root / source).read_bytes()).hexdigest()
        if digest != metadata[field]:
            raise ValueError("Evidence refers to a different revision of " + source)


def compare_control_rules(rows):
    """Compare two simple rules with the audited decisions on validated controls."""
    results = {
        "controlled_failure": [],
        "controlled_failure_with_reference": [],
        "source_audit": [],
    }
    for row in rows:
        controlled = row["controlled"]
        if controlled.get("returncode", 0) != 0 or controlled["allowed"] is False:
            results["controlled_failure"].append(row["id"])
            if row["reference"]["allowed"] is True:
                results["controlled_failure_with_reference"].append(row["id"])
        if row["verdict"] == "confirmed":
            results["source_audit"].append(row["id"])
    return {rule: {"false_confirmations": len(ids), "pair_ids": ids}
            for rule, ids in results.items()}


def check_bundle(root, *, require_controls=False, compare_rules=False):
    controls_path = root / "evidence/controls/results.json"
    if (require_controls or compare_rules) and not controls_path.is_file():
        raise ValueError("The control series is missing: evidence/controls/results.json")

    main_bytes = (root / "evidence/research/results.json").read_bytes()
    document = json.loads(main_bytes)
    summary = audit(document)
    if document["metadata"].get("suite") is not None:
        raise ValueError("The main result file must contain the main measurement suite.")
    check_source_hashes(root, document["metadata"], (
        ("experiments/PROTOCOL.md", "protocol_sha256"),
        ("scripts/research.py", "research_script_sha256"),
    ))
    reports = [{"pairs": len(document["pairs"]), "summary": summary,
                "protocol_and_runner_hashes_match": True}]
    if not controls_path.exists():
        return reports

    controls = json.loads(controls_path.read_bytes())
    metadata = controls["metadata"]
    if metadata.get("suite") != "control_validity":
        raise ValueError("The control result file must contain the control measurement suite.")
    expected_digest = metadata.get("exported_main_run_sha256") or metadata["main_run_sha256"]
    if hashlib.sha256(main_bytes).hexdigest() != expected_digest:
        raise ValueError("The control series refers to a different main run.")
    check_source_hashes(root, metadata, (
        ("experiments/CONTROL_PROTOCOL.md", "protocol_sha256"),
        ("scripts/validate_controls.py", "runner_sha256"),
    ))
    control_report = {"control_pairs": len(controls["pairs"]), "summary": audit(controls)}
    if compare_rules:
        control_report["rule_comparison"] = compare_control_rules(controls["pairs"])
    reports.append(control_report)
    return reports


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-controls", action="store_true",
                        help="require the separate control series in a complete evidence bundle")
    parser.add_argument("--compare-control-rules", action="store_true",
                        help="report false confirmations and pair IDs for three rules on the controls")
    args = parser.parse_args()
    try:
        reports = check_bundle(ROOT, require_controls=args.require_controls,
                               compare_rules=args.compare_control_rules)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(1, f"Evidence check failed: {error}\n")
    for report in reports:
        print(json.dumps(report, ensure_ascii=False))
