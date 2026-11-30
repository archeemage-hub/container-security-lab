"""Interpret recorded replies independently of the stored summary flags."""
from __future__ import annotations

import copy
from typing import Any

from research_lib import network_error_kind

Allowed = bool | None

CONTROL_FACTORS = {
    "control_nonroot_temporary",
    "control_readonly_writable_mount",
    "control_missing_entrypoint",
    "control_admission_valid",
    "control_admission_invalid",
}


def admission_reply(reply: dict[str, Any]) -> Allowed:
    if reply["returncode"] == 0:
        return True
    if "violates PodSecurity" in reply["stderr"]:
        return False
    return None


def manifest_without_namespace(reply: dict[str, Any]) -> dict[str, Any]:
    manifest = copy.deepcopy(reply["manifest"])
    manifest["metadata"].pop("namespace", None)
    return manifest


def check_admission_objects(row: dict[str, Any]) -> None:
    reference = manifest_without_namespace(row["reference"])
    controlled = manifest_without_namespace(row["controlled"])
    if reference != controlled:
        raise ValueError("The admission pair uses different Pod specifications.")
    positive = manifest_without_namespace(row["valid_manifest_positive_control"])
    factor = row["factor"]
    spec = positive["spec"]
    container = spec["containers"][0]
    if factor == "admission_host_pid":
        spec["hostPID"] = True
    elif factor == "admission_root_uid":
        spec["securityContext"]["runAsUser"] = 0
    elif factor == "admission_privilege_escalation":
        container["securityContext"]["allowPrivilegeEscalation"] = True
    elif factor == "admission_added_capability":
        container["securityContext"]["capabilities"]["add"] = ["NET_ADMIN"]
    elif factor == "admission_unconfined_seccomp":
        spec["securityContext"]["seccompProfile"] = {"type": "Unconfined"}
    elif factor == "admission_host_network":
        spec["hostNetwork"] = True
    elif factor == "control_admission_invalid":
        container["securityContext"]["privileged"] = True
    elif factor != "control_admission_valid":
        raise ValueError("Unknown admission factor.")
    if positive != reference:
        raise ValueError("The Pod mutation differs from the declared factor.")


def docker_reply(reply: dict[str, Any], factor: str) -> Allowed:
    if reply.get("returncode", 0) != 0:
        if not reply.get("stderr"):
            raise ValueError("A failed container has no diagnostic reply.")
        return None
    if factor == "docker_no_new_privileges":
        effective_uid = reply["euid"]
        if (reply["ruid"] != 10001 or type(effective_uid) is not int
                or effective_uid not in (0, 10001)):
            raise ValueError("Unexpected helper identity.")
        return effective_uid == 0
    expected_operation = {
        "docker_non_root": "rootfs", "docker_read_only_rootfs": "rootfs",
        "docker_drop_capabilities": "raw_socket", "docker_seccomp_custom": "getpgid",
    }.get(factor, "temporary")
    if reply.get("operation") != expected_operation:
        raise ValueError("The recorded operation differs from the factor.")
    if "errno" in reply:
        expected = {
            "docker_non_root": 13,
            "docker_read_only_rootfs": 30,
            "docker_drop_capabilities": 1,
            "docker_seccomp_custom": 1,
        }.get(factor)
        if reply["errno"] != expected or expected is None:
            raise ValueError("The operation failed for an unexpected reason.")
        return False
    details = reply.get("details")
    if expected_operation == "getpgid":
        valid = type(details) is int and details >= 0
    elif expected_operation == "raw_socket":
        valid = details == "opened and closed; no packets sent"
    else:
        valid = details == "created and removed"
    if not valid:
        raise ValueError("The successful operation has no expected reply.")
    return True


def network_reply(reply: dict[str, Any]) -> Allowed:
    samples = reply["samples"]
    if len(samples) < 3 or reply["stable_samples"] < 3:
        return None
    values: list[Allowed] = []
    for sample in samples[-3:]:
        if sample.get("infrastructure_error"):
            values.append(None)
            continue
        kind = network_error_kind(sample)
        if sample.get("kind") != kind:
            raise ValueError("The network error kind differs from the reply.")
        if sample.get("reachable") is True and sample.get("status") == 200:
            values.append(True)
        elif sample.get("reachable") is False and kind in ("connection_refused", "timeout"):
            values.append(False)
        else:
            values.append(None)
    return values[0] if all(value is values[0] for value in values) else None


def rbac_reply(reply: dict[str, Any]) -> Allowed:
    if reply.get("returncode", 0) != 0:
        return None
    return {"yes": True, "no": False}.get(reply["stdout"])


def derive_pair(row: dict[str, Any]) -> tuple[Allowed, Allowed]:
    factor = row["factor"]
    if factor.startswith("docker_") or factor in CONTROL_FACTORS - {
        "control_admission_valid", "control_admission_invalid"
    }:
        return tuple(docker_reply(row[side], factor) for side in ("reference", "controlled"))
    if factor.startswith("admission_") or factor.startswith("control_admission_"):
        check_admission_objects(row)
        reference = admission_reply(row["reference"])
        controlled = admission_reply(row["controlled"])
        if admission_reply(row["valid_manifest_positive_control"]) is not True:
            reference = None
        return reference, controlled
    if factor == "network_policy_set":
        reference = network_reply(row["reference"])
        controlled = network_reply(row["controlled"])
        if any(row["application_controls"][key].get("status") != 200
               for key in ("before", "after")):
            reference = None
        return reference, controlled
    if factor == "rbac_secret_list":
        reference = rbac_reply(row["reference"])
        controlled = rbac_reply(row["controlled"])
        if rbac_reply(row["pod_list_positive_control"]) is not True:
            reference = None
        return reference, controlled
    raise ValueError("Unknown experimental factor.")
