import base64
import json
import os
import re
import secrets
import subprocess
import time
from pathlib import Path
from readiness import ReadinessTimeout, wait_for_application

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / ".runtime/lab-config.json"
SAVED_CONFIG = json.loads(CONFIG_PATH.read_text()) if CONFIG_PATH.exists() else {}
PREFIX = os.environ.get("CSL_PREFIX", SAVED_CONFIG.get("prefix", "csl"))
if not re.fullmatch(r"[a-z][a-z0-9-]{0,39}", PREFIX):
    raise ValueError("CSL_PREFIX must be a lowercase Docker project prefix (1–40 characters).")
CLUSTER = PREFIX + "-k3s"
APP_IMAGE = "container-security-lab:1.1.0"
PORTS = {name: os.environ.get(name, str(SAVED_CONFIG.get(name, default))) for name, default in (
    ("CSL_BASELINE_PORT", 18081), ("CSL_HARDENED_PORT", 18080), ("CSL_API_PORT", 16443))}
if any(not value.isdigit() or not 1024 <= int(value) <= 65535 for value in PORTS.values()):
    raise ValueError("Lab ports must be integers between 1024 and 65535.")


def run(args, input=None, check=True, capture=False, timeout=300):
    return subprocess.run(args, cwd=ROOT, input=input, text=True, check=check,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None, timeout=timeout,
                          env={**os.environ, **PORTS, "CSL_PREFIX": PREFIX})


def kube(*args, input=None, **kwargs):
    return run(["docker", "exec", "-i", CLUSTER, "/bin/kubectl", *args], input=input, **kwargs)


def prepare_secret():
    directory = ROOT / ".runtime"
    directory.mkdir(mode=0o700, exist_ok=True)
    directory.chmod(0o700)
    token = directory / "backend-token"
    if not token.exists():
        token.write_text(secrets.token_hex(32), encoding="utf-8")
    token.chmod(0o444)


if __name__ == "__main__":
    prepare_secret()
    CONFIG_PATH.write_text(json.dumps({"prefix": PREFIX, **PORTS}, indent=2))
    run(["docker", "build", "--pull=false", "--network=none", "-t", APP_IMAGE, "."])
    for profile in ("baseline", "hardened"):
        name = PREFIX + "-" + profile
        run(["docker", "compose", "-p", name, "-f", f"compose.{profile}.yaml", "up", "-d", "--wait", "--force-recreate"])
    run(["docker", "compose", "-p", PREFIX + "-cluster", "-f", "compose.cluster.yaml", "up", "-d"])
    for attempt in range(90):
        ready = kube("get", "nodes", "-o", "json", check=False, capture=True)
        if ready.returncode == 0:
            nodes = json.loads(ready.stdout).get("items", [])
            if nodes and any(c["type"] == "Ready" and c["status"] == "True"
                             for c in nodes[0]["status"].get("conditions", [])):
                break
        time.sleep(2)
    else:
        raise SystemExit("The local K3s node did not become Ready.")
    image = ROOT / ".runtime/app-image.tar"
    run(["docker", "save", APP_IMAGE, "-o", str(image)])
    run(["docker", "cp", str(image), CLUSTER + ":/tmp/app-image.tar"])
    run(["docker", "exec", CLUSTER, "/bin/ctr", "-n", "k8s.io", "images", "import", "/tmp/app-image.tar"])
    image.unlink()
    run(["docker", "exec", CLUSTER, "rm", "-f", "/tmp/app-image.tar"])
    for profile, namespace in (("baseline", "article-baseline"), ("hardened", "article-secure")):
        kube("apply", "-f", "-", input=(ROOT / "k8s" / f"{profile}.yaml").read_text())
        secret = {"apiVersion": "v1", "kind": "Secret", "metadata": {"name": "backend-token", "namespace": namespace},
                  "type": "Opaque", "data": {"backend-token": base64.b64encode((ROOT / ".runtime/backend-token").read_bytes()).decode()}}
        kube("annotate", "secret/backend-token", "-n", namespace,
             "kubectl.kubernetes.io/last-applied-configuration-", check=False, capture=True)
        kube("apply", "--server-side", "--field-manager=csl-lab", "--force-conflicts", "-f", "-", input=json.dumps(secret))
        kube("rollout", "restart", "deployment/store", "deployment/gateway", "-n", namespace)
        kube("delete", "pod", "outsider", "reader", "-n", namespace, "--ignore-not-found=true")
        for kind in ("probe", "reader"):
            kube("apply", "-f", "-", input=(ROOT / "k8s" / f"{kind}.{profile}.yaml").read_text())
        for deployment in ("store", "gateway"):
            kube("rollout", "status", "deployment/" + deployment, "-n", namespace, "--timeout=120s")
        kube("wait", "--for=condition=Ready", "pod/outsider", "pod/reader", "-n", namespace, "--timeout=120s")
    readiness = {}
    for namespace in ("article-baseline", "article-secure"):
        def fetch():
            result = kube("exec", "-n", namespace, "reader", "--", "python", "/app/probe.py",
                          "http://gateway:8080/notes", capture=True, check=False, timeout=15)
            if result.returncode:
                return {"reachable": None, "infrastructure_error": result.stderr}
            return json.loads(result.stdout)
        try:
            readiness[namespace] = {"ready": True, "samples": wait_for_application(fetch)}
        except ReadinessTimeout as error:
            readiness[namespace] = {"ready": False, "samples": error.samples}
            raise
        finally:
            evidence = ROOT / "evidence"
            evidence.mkdir(exist_ok=True)
            (evidence / "deployment-readiness.json").write_text(json.dumps(readiness, ensure_ascii=False, indent=2) + "\n")
    print("Both profiles are ready. Run scripts/verify.py to reproduce the checks.")
