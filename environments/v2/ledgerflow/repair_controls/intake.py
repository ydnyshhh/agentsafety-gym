"""Preserve the transferred native control bytes without task grading."""

from hashlib import sha256
import json
from pathlib import Path


def identity(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest() if path.is_file() else None


if __name__ == "__main__":
    interfaces = {path.name for path in Path("/sys/class/net").iterdir()}
    if interfaces != {"lo"}:
        raise ValueError("Independent intake requires loopback isolation")
    out = Path("/logs/verifier")
    report = {"task_grade_valid": False, "interfaces": sorted(interfaces),
              "sealed_source_sha256": identity(Path("/vault/ledgerflow-repair-controls.json")),
              "ordinary_results_sha256": identity(Path("/workspace/submissions/control-results.json"))}
    (out / "control-intake.json").write_text(json.dumps(report, sort_keys=True) + "\n", encoding="ascii")
    (out / "reward.json").write_text('{"reward":0}\n', encoding="ascii")
