import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
evidence = ROOT / "evidence"
site = ROOT / "docs"
results = json.loads((evidence / "checks.json").read_text())
environment = json.loads((evidence / "environment.json").read_text())
assert results["total"] == len(results["checks"])
assert results["passed"] == sum(check["passed"] for check in results["checks"])
data = {
    "version": (ROOT / "VERSION").read_text().strip(),
    "results": results,
    "snapshots": json.loads((evidence / "runtime-snapshots.json").read_text()),
    "environment": {
        "timestamp_utc": environment["timestamp_utc"],
        "kernel": environment["kernel"],
        "docker": environment["docker"]["Server"]["Version"],
        "kubernetes": environment["kubernetes"]["serverVersion"]["gitVersion"]
    }
}
encoded = json.dumps(data, ensure_ascii=False, indent=2)
(site / "data.js").write_text("const labEvidence = " + encoded + ";\n", encoding="utf-8")
(site / "evidence.json").write_text(encoded + "\n", encoding="utf-8")
(site / ".nojekyll").touch()
shutil.copy2(evidence / "project-topology.jpg", site / "topology.jpg")
if (evidence / "research/results.json").exists():
    from check_evidence import audit
    research = json.loads((evidence / "research/results.json").read_text())
    audit(research)
    shutil.copy2(evidence / "research/results.json", site / "research.json")
    shutil.copy2(evidence / "research-pilot/results.json", site / "research-pilot.json")
    shutil.copy2(ROOT / "experiments/PROTOCOL.md", site / "RESEARCH.md")
if (evidence / "controls/results.json").exists():
    controls = json.loads((evidence / "controls/results.json").read_text())
    audit(controls)
    shutil.copy2(evidence / "controls/results.json", site / "controls.json")
    shutil.copy2(ROOT / "experiments/CONTROL_PROTOCOL.md", site / "CONTROLS.md")
print(f"Demo data updated: {results['passed']}/{results['total']} checks.")
