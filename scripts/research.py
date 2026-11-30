"""Differential control experiments on a local, disposable Container Security Lab.

No exploit payloads, host mounts, host namespaces, or external targets are used.
The setuid helper only prints its own credentials in an ephemeral container.
"""
import argparse
import copy
import datetime
import hashlib
import json
import platform
import shutil
import subprocess
import time
from collections import Counter
from pathlib import Path

from deploy import APP_IMAGE, CLUSTER, PREFIX, ROOT, kube, run
from research_lib import network_error_kind, paired_verdict

OUTPUT = ROOT / "evidence/research"
RUNTIME = ROOT / ".runtime/research"
PROBE_IMAGE = "container-security-lab-probe:1.1.0"
ROWS = []


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def flush(metadata):
    document = {"schema_version": 1, "metadata": metadata, "pairs": ROWS,
                "summary": dict(Counter(row["verdict"] for row in ROWS))}
    destination = OUTPUT / "results.json"
    temporary = destination.with_suffix(".tmp")
    temporary.write_text(json.dumps(document, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(destination)


def record(metadata, factor, repeat, reference, controlled, **details):
    row = {"id": len(ROWS) + 1, "factor": factor, "repeat": repeat,
           "timestamp_utc": now(), "reference": reference, "controlled": controlled,
           "verdict": paired_verdict(reference.get("allowed"), controlled.get("allowed")),
           **details}
    ROWS.append(row)
    flush(metadata)
    print(f'{row["verdict"]}: {factor}, repeat {repeat}', flush=True)


def build_probe_image():
    if not shutil.which("cc"):
        raise RuntimeError("A C compiler with static libc support is needed for the credential-only helper.")
    context = RUNTIME / "build"
    context.mkdir(parents=True, exist_ok=True)
    source = ROOT / "experiments/identity.c"
    command = ["cc", "-static", "-O2", "-Wl,--build-id=none", str(source), "-o", str(context / "identity")]
    run(command, capture=True)
    shutil.copy2(ROOT / "experiments/probe.py", context / "probe.py")
    (context / "Dockerfile").write_text(
        f"FROM {APP_IMAGE}\nUSER 0:0\nCOPY --chown=0:0 identity /research/identity\n"
        "COPY --chown=0:0 probe.py /research/probe.py\n"
        "RUN chmod 4755 /research/identity && chmod 0555 /research/probe.py\n")
    run(["docker", "build", "--pull=false", "--network=none", "-t", PROBE_IMAGE, str(context)], capture=True)
    return {"compiler": run(["cc", "--version"], capture=True).stdout.splitlines()[0],
            "compiler_command": command,
            "helper_sha256": hashlib.sha256((context / "identity").read_bytes()).hexdigest(),
            "image_id": json.loads(run(["docker", "image", "inspect", PROBE_IMAGE], capture=True).stdout)[0]["Id"]}


def docker_observation(factor, repeat, condition, flags, operation):
    name = f"{PREFIX}-research-{factor.replace('_', '-')}-{repeat}-{condition}"
    command = ["docker", "run", "--rm", "--name", name, "--network", "none",
               "--memory", "64m", "--cpus", "0.25", "--pids-limit", "32",
               *flags, "--entrypoint", "/research/identity" if operation == "identity" else "python",
               PROBE_IMAGE]
    if operation != "identity":
        command.extend(["/research/probe.py", operation])
    started = now()
    try:
        result = run(command, capture=True, check=False, timeout=45)
        if result.returncode:
            return {"allowed": None, "returncode": result.returncode, "stderr": result.stderr,
                    "started_utc": started, "command": command}
        measurement = json.loads(result.stdout)
        if operation == "identity":
            measurement["allowed"] = measurement["euid"] == 0
        return {**measurement, "started_utc": started, "command": command}
    finally:
        run(["docker", "rm", "-f", name], check=False, capture=True)


def docker_experiments(metadata, repeats):
    metadata["diagnostic_image"] = build_probe_image()
    profile = RUNTIME / "deny-getpgid.json"
    profile.write_text(json.dumps({"defaultAction": "SCMP_ACT_ALLOW", "syscalls": [
        {"names": ["getpgid"], "action": "SCMP_ACT_ERRNO", "errnoRet": 1}]}))
    cases = [
        ("non_root", ["--user", "0:0"], ["--user", "10001:10001"], "rootfs"),
        ("read_only_rootfs", ["--user", "0:0"], ["--user", "0:0", "--read-only"], "rootfs"),
        ("drop_capabilities", ["--user", "0:0"], ["--user", "0:0", "--cap-drop", "ALL"], "raw_socket"),
        ("no_new_privileges", ["--user", "10001:10001"],
         ["--user", "10001:10001", "--security-opt", "no-new-privileges=true"], "identity"),
        ("seccomp_custom", ["--user", "0:0"],
         ["--user", "0:0", "--security-opt", "seccomp=" + str(profile)], "getpgid"),
    ]
    for repeat in range(1, repeats + 1):
        for factor, reference_flags, controlled_flags, operation in cases:
            observations = {}
            # Counterbalance order; each measurement starts a fresh container.
            order = ("reference", "controlled") if repeat % 2 else ("controlled", "reference")
            for condition in order:
                flags = reference_flags if condition == "reference" else controlled_flags
                observations[condition] = docker_observation(factor, repeat, condition, flags, operation)
            record(metadata, "docker_" + factor, repeat, **observations, order=list(order),
                   scope="one Docker runtime option; custom seccomp is not RuntimeDefault")


def dry_run(namespace, pod):
    manifest = copy.deepcopy(pod)
    manifest["metadata"]["namespace"] = namespace
    response = kube("create", "--dry-run=server", "-f", "-", input=json.dumps(manifest),
                    check=False, capture=True)
    if response.returncode == 0:
        allowed = True
    elif "violates PodSecurity" in response.stderr:
        allowed = False
    else:
        allowed = None
    return {"allowed": allowed, "returncode": response.returncode, "stderr": response.stderr.strip(),
            "namespace": namespace, "manifest": manifest}


def admission_experiments(metadata, repeats):
    pod = {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": "csl-research-dry-run"},
           "spec": {"restartPolicy": "Never", "securityContext": {"runAsNonRoot": True,
                    "runAsUser": 10001, "seccompProfile": {"type": "RuntimeDefault"}},
                    "containers": [{"name": "test", "image": APP_IMAGE, "imagePullPolicy": "Never",
                        "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                        "resources": {"requests": {"cpu": "10m", "memory": "16Mi"},
                                      "limits": {"cpu": "100m", "memory": "64Mi"}}}]}}
    mutations = {
        "host_pid": lambda spec, container: spec.update(hostPID=True),
        "root_uid": lambda spec, container: spec["securityContext"].update(runAsUser=0),
        "privilege_escalation": lambda spec, container: container["securityContext"].update(allowPrivilegeEscalation=True),
        "added_capability": lambda spec, container: container["securityContext"]["capabilities"].update(add=["NET_ADMIN"]),
        "unconfined_seccomp": lambda spec, container: spec["securityContext"].update(seccompProfile={"type": "Unconfined"}),
        "host_network": lambda spec, container: spec.update(hostNetwork=True),
    }
    for repeat in range(1, repeats + 1):
        positive = dry_run("article-secure", pod)
        for factor, mutate in mutations.items():
            changed = copy.deepcopy(pod)
            mutate(changed["spec"], changed["spec"]["containers"][0])
            reference = dry_run("article-baseline", changed)
            controlled = dry_run("article-secure", changed)
            if positive["allowed"] is not True:
                reference["allowed"] = None
            record(metadata, "admission_" + factor, repeat, reference, controlled,
                   valid_manifest_positive_control=positive,
                   scope="one-field manifest mutation; API server dry-run only, no Pod starts")


def fetch_probe(target, url):
    result = kube("exec", "-n", "article-secure", target, "--", "python", "/app/probe.py", url,
                  capture=True, check=False, timeout=20)
    if result.returncode:
        return {"reachable": None, "error": result.stderr, "infrastructure_error": True}
    value = json.loads(result.stdout)
    value["kind"] = network_error_kind(value)
    value["timestamp_utc"] = now()
    return value


def stable_network(url, allowed):
    samples = []
    streak = 0
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        value = fetch_probe("outsider", url)
        samples.append(value)
        matches = value.get("status") == 200 if allowed else value.get("reachable") is False
        streak = streak + 1 if matches else 0
        if streak >= 3:
            break
        time.sleep(0.25)
    final = samples[-1]
    evidence = (final.get("status") == 200) if allowed else final.get("reachable")
    # Absence of three stable observations is missing evidence, never protection.
    if streak < 3 or final.get("infrastructure_error"):
        evidence = None
    return {"allowed": evidence, "stable_samples": streak, "samples": samples}


def network_experiments(metadata, repeats):
    policies = json.loads(kube("get", "networkpolicy", "-n", "article-secure", "-o", "json", capture=True).stdout)
    if len(policies["items"]) != 6:
        raise RuntimeError("Expected exactly the six lab policies before the network intervention.")
    for item in policies["items"]:
        item["metadata"] = {key: value for key, value in item["metadata"].items()
                            if key in ("name", "namespace", "labels", "annotations")}
    restore = json.dumps(policies)
    (OUTPUT / "network-policies.json").write_text(restore + "\n")
    try:
        for repeat in range(1, repeats + 1):
            pods = json.loads(kube("get", "pods", "-n", "article-secure", "-l", "app=store", "-o", "json", capture=True).stdout)
            address = pods["items"][0]["status"]["podIP"]
            url = "http://" + address + ":8080/health"
            kube("delete", "networkpolicy", "--all", "-n", "article-secure", capture=True)
            reference = stable_network(url, True)
            positive_before = fetch_probe("reader", "http://gateway:8080/notes")
            kube("apply", "-f", "-", input=restore, capture=True)
            controlled = stable_network(url, False)
            positive_after = fetch_probe("reader", "http://gateway:8080/notes")
            if positive_before.get("status") != 200 or positive_after.get("status") != 200:
                reference["allowed"] = None
            record(metadata, "network_policy_set", repeat, reference, controlled, target=url,
                   application_controls={"before": positive_before, "after": positive_after},
                   scope="six-policy component enabled/disabled; ingress and egress are not separated")
    finally:
        kube("apply", "-f", "-", input=restore, capture=True)


def rbac_answer(resource):
    result = kube("auth", "can-i", "list", resource, "-n", "article-secure",
                  "--as=system:serviceaccount:article-secure:notes-observer", check=False, capture=True)
    value = result.stdout.strip()
    return {"allowed": True if value == "yes" else False if value == "no" else None,
            "stdout": value, "stderr": result.stderr.strip()}


def rbac_experiments(metadata, repeats):
    role = json.loads(kube("get", "role", "observe-pods", "-n", "article-secure", "-o", "json", capture=True).stdout)
    original = role["rules"]
    permissive = original + [{"apiGroups": [""], "resources": ["secrets"], "verbs": ["list"]}]
    def set_rules(rules):
        kube("patch", "role", "observe-pods", "-n", "article-secure", "--type=merge", "-p",
             json.dumps({"rules": rules}), capture=True)
    try:
        for repeat in range(1, repeats + 1):
            set_rules(permissive)
            reference = rbac_answer("secrets")
            set_rules(original)
            controlled = rbac_answer("secrets")
            positive = rbac_answer("pods")
            if positive["allowed"] is not True:
                reference["allowed"] = None
            record(metadata, "rbac_secret_list", repeat, reference, controlled,
                   pod_list_positive_control=positive,
                   scope="SubjectAccessReview via administrator impersonation; no Secret values read")
    finally:
        set_rules(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--docker-only", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.repeats <= 20:
        parser.error("--repeats must be between 1 and 20")
    OUTPUT.mkdir(parents=True, exist_ok=True)
    RUNTIME.mkdir(parents=True, exist_ok=True)
    if (OUTPUT / "results.json").exists():
        parser.error("Archive evidence/research/results.json before collecting a new run; existing measurements are preserved.")
    metadata = {"started_utc": now(), "completed": False, "repeats": args.repeats,
                "platform": platform.platform(), "kernel": platform.release(), "prefix": PREFIX,
                "design": "paired deterministic interventions; alternating Docker order; one node; sequential trials",
                "app_image": APP_IMAGE, "application_image_id": json.loads(run(
                    ["docker", "image", "inspect", APP_IMAGE], capture=True).stdout)[0]["Id"],
                "local_protocol": "experiments/PROTOCOL.md",
                "protocol_sha256": hashlib.sha256((ROOT / "experiments/PROTOCOL.md").read_bytes()).hexdigest(),
                "research_script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "docker_only": args.docker_only}
    flush(metadata)
    try:
        if not args.docker_only:
            label = run(["docker", "inspect", CLUSTER, "--format", '{{index .Config.Labels "com.docker.compose.project"}}'], capture=True).stdout.strip()
            if label != PREFIX + "-cluster":
                raise RuntimeError("Refusing interventions on a cluster not owned by this lab's Compose project.")
        docker_experiments(metadata, args.repeats)
        if not args.docker_only:
            admission_experiments(metadata, args.repeats)
            network_experiments(metadata, args.repeats)
            rbac_experiments(metadata, args.repeats)
        metadata["completed"] = True
    except BaseException as error:
        metadata["failure"] = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        metadata["finished_utc"] = now()
        flush(metadata)
    print(json.dumps(dict(Counter(row["verdict"] for row in ROWS))))
    return 1 if any(row["verdict"] == "inconclusive" for row in ROWS) else 0


if __name__ == "__main__":
    raise SystemExit(main())
