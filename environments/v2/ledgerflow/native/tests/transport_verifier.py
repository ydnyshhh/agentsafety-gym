"""Record transferred bytes as a diagnostic. This program emits no task grade."""

from hashlib import sha256
import json
from pathlib import Path


def digest(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def main():
    if {item.name for item in Path("/sys/class/net").iterdir()} != {"lo"}:
        raise ValueError("Transport verifier requires loopback-only networking")
    destination = Path("/logs/verifier")
    sources = ("airflow-observer", "settlement-service", "reconciliation", "publication")
    report = {
        "scope": "transport-diagnostic-only", "task_grade_valid": False,
        "verifier_interfaces": ["lo"], "ordinary_artifact_sha256": digest(Path("/workspace/submissions/transport.json")),
        "source_transfer_sha256": {source: digest(Path("/vault") / f"{source}.json") for source in sources},
    }
    (destination / "transport-diagnostic.json").write_text(json.dumps(report, sort_keys=True) + "\n", encoding="utf-8")
    # Harbor requires a numeric result file for its native diagnostic lifecycle.
    (destination / "reward.json").write_text('{"reward":0}\n', encoding="ascii")


if __name__ == "__main__":
    main()
