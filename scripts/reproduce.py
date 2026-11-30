"""Collect a fresh run in an isolated copy without overwriting publication data."""
import argparse
import datetime
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 20:
        parser.error("--repeats must be between 1 and 20")
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    identifier = "csl-repro-" + uuid.uuid4().hex[:8]
    runtime = ROOT / ".runtime"
    runtime.mkdir(mode=0o700, exist_ok=True)
    destination = runtime / "reproductions" / (stamp + "-" + identifier)
    ignored = shutil.ignore_patterns(".git", ".runtime", "__pycache__", "evidence", "docs", "publication", "MANIFEST.sha256")
    shutil.copytree(ROOT, destination, ignore=ignored)
    sockets = []
    try:
        for _ in range(3):
            handle = socket.socket()
            handle.bind(("127.0.0.1", 0))
            sockets.append(handle)
        ports = [handle.getsockname()[1] for handle in sockets]
    finally:
        for handle in sockets:
            handle.close()
    environment = {**os.environ, "CSL_PREFIX": identifier,
        **dict(zip(("CSL_BASELINE_PORT", "CSL_HARDENED_PORT", "CSL_API_PORT"), map(str, ports)))}
    (destination / "reproduction.json").write_text(json.dumps({
        "prefix": identifier, "ports": ports, "source_root": str(ROOT),
        "repeats": args.repeats, "created_utc": stamp}, indent=2))
    print("Fresh run directory:", destination, flush=True)
    evidence = destination / "evidence"
    initial = evidence / "validation-before-research"
    verify = [sys.executable, "scripts/verify.py", "--output-dir"]
    try:
        subprocess.run([sys.executable, "scripts/deploy.py"], cwd=destination,
                       env=environment, check=True)
        subprocess.run([*verify, str(initial)], cwd=destination, env=environment, check=True)
        for command in (
                        [sys.executable, "scripts/research.py", "--repeats", str(args.repeats)],
                        [sys.executable, "scripts/validate_controls.py", "--repeats", str(args.repeats)],
                        [*verify, str(evidence)],
                        [sys.executable, "scripts/check_evidence.py", "--require-controls"]):
            subprocess.run(command, cwd=destination, env=environment, check=True)
    finally:
        subprocess.run([sys.executable, "scripts/stop.py", "--remove-containers"], cwd=destination,
                       env=environment, check=False)
    print("Fresh evidence retained in", destination / "evidence", flush=True)


if __name__ == "__main__":
    main()
