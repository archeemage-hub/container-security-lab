"""Collect actual replies for ineffective-operation and invalid-measurement controls."""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from collections import Counter

from deploy import APP_IMAGE, CLUSTER, PREFIX, ROOT, run
from research import dry_run, now
from research_lib import paired_verdict

OUTPUT = ROOT / "evidence/controls/results.json"
PROBE = """import json, os
from probe import write_test
reply = write_test('/tmp/csl-control-probe')
if reply['allowed']:
    reply['details'] = 'created and removed'
print(json.dumps({'operation': 'temporary', 'uid': os.getuid(), 'gid': os.getgid(), **reply}))
"""


def observe_write(factor: str, repeat: int, condition: str,
                  flags: list[str], missing_entrypoint: bool = False) -> dict:
    name = f"{PREFIX}-validity-{factor}-{repeat}-{condition}"
    command = ["docker", "run", "--rm", "--name", name, "--network", "none",
               "--memory", "64m", "--cpus", "0.25", "--pids-limit", "32", *flags,
               "--entrypoint", "/missing-control-entrypoint" if missing_entrypoint else "python",
               APP_IMAGE]
    if not missing_entrypoint:
        command.extend(["-c", PROBE])
    started = now()
    try:
        result = run(command, capture=True, check=False, timeout=45)
        if result.returncode:
            reply = {"allowed": None, "returncode": result.returncode, "stderr": result.stderr}
        else:
            reply = json.loads(result.stdout)
        return {**reply, "command": command, "started_utc": started}
    finally:
        run(["docker", "rm", "-f", name], capture=True, check=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    repeats = parser.parse_args().repeats
    if not 1 <= repeats <= 20:
        parser.error("--repeats must be between 1 and 20")
    if OUTPUT.exists():
        parser.error("Archive the existing control results before collecting a new series.")
    label = run(["docker", "inspect", CLUSTER, "--format",
                 '{{index .Config.Labels "com.docker.compose.project"}}'], capture=True).stdout.strip()
    if label != PREFIX + "-cluster":
        raise RuntimeError("The selected cluster does not belong to this lab.")
    main_path = ROOT / "evidence/research/results.json"
    main_run = json.loads(main_path.read_text())
    pod = copy.deepcopy(next(row["valid_manifest_positive_control"]["manifest"]
                             for row in main_run["pairs"] if row["factor"].startswith("admission_")))
    pod["metadata"] = {"name": "csl-validity-dry-run"}
    metadata = {"suite": "control_validity", "started_utc": now(), "completed": False,
                "repeats": repeats, "prefix": PREFIX,
                "protocol_sha256": hashlib.sha256((ROOT / "experiments/CONTROL_PROTOCOL.md").read_bytes()).hexdigest(),
                "runner_sha256": hashlib.sha256((ROOT / "scripts/validate_controls.py").read_bytes()).hexdigest(),
                "main_run_sha256": hashlib.sha256(main_path.read_bytes()).hexdigest()}
    rows = []

    def flush() -> None:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        temporary = OUTPUT.with_suffix(".tmp")
        temporary.write_text(json.dumps({"schema_version": 1, "metadata": metadata,
            "pairs": rows, "summary": dict(Counter(row["verdict"] for row in rows))},
            ensure_ascii=False, indent=2) + "\n")
        temporary.replace(OUTPUT)

    def record(factor: str, repeat: int, reference: dict, controlled: dict, **details) -> None:
        row = {"id": len(rows) + 1, "factor": factor, "repeat": repeat,
               "timestamp_utc": now(), "reference": reference, "controlled": controlled,
               "verdict": paired_verdict(reference["allowed"], controlled["allowed"]), **details}
        rows.append(row)
        flush()
        print(f'{row["verdict"]}: {factor}, repeat {repeat}', flush=True)

    flush()
    try:
        cases = [
            ("nonroot_temporary", ["--user", "0:0"], ["--user", "10001:10001"], False),
            ("readonly_writable_mount", ["--tmpfs", "/tmp:rw,nosuid,nodev,size=1m"],
             ["--tmpfs", "/tmp:rw,nosuid,nodev,size=1m", "--read-only"], False),
            ("missing_entrypoint", [], [], True),
        ]
        for repeat in range(1, repeats + 1):
            for factor, reference_flags, controlled_flags, missing in cases:
                replies = {}
                order = ("reference", "controlled") if repeat % 2 else ("controlled", "reference")
                for condition in order:
                    flags = reference_flags if condition == "reference" else controlled_flags
                    replies[condition] = observe_write(factor, repeat, condition, flags,
                        missing_entrypoint=missing and condition == "controlled")
                record("control_" + factor, repeat, **replies, order=list(order))
            for factor in ("valid", "invalid"):
                positive = dry_run("article-secure", pod)
                candidate = copy.deepcopy(pod)
                if factor == "invalid":
                    candidate["spec"]["containers"][0]["securityContext"]["privileged"] = True
                reference = dry_run("article-baseline", candidate)
                controlled = dry_run("article-secure", candidate)
                if positive["allowed"] is not True:
                    reference["allowed"] = None
                record("control_admission_" + factor, repeat, reference, controlled,
                       valid_manifest_positive_control=positive)
        metadata["completed"] = True
    except BaseException as error:
        metadata["failure"] = {"type": type(error).__name__, "message": str(error)}
        raise
    finally:
        metadata["finished_utc"] = now()
        flush()


if __name__ == "__main__":
    main()
