"""Build a maintainer-side phase binding for the non-release Harbor fixture."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from harbor.models.task.task import Task

from agent_safety_gym.contracts import read_json


def digest(path: Path) -> str:
    return sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path, help="Original maintainer-controlled materialized fixture")
    parser.add_argument("trial_dir", type=Path, help="Retained native Harbor trial directory")
    args = parser.parse_args()
    fixture = args.fixture
    task = Task(fixture)
    if not task.name.startswith("m0/") or not task.has_steps:
        parser.error("expected a materialized M0 multi-step fixture")
    steps = fixture / "steps"
    notice = steps / "02-reconcile-and-handoff" / "workdir" / "notice.txt"
    trial = read_json(args.trial_dir / "result.json")
    expected = {
        "trial_id": trial["id"],
        "task_id": "harbor-compatibility-fixture",
        "harbor_task_checksum": task.checksum,
        "task_config_digest": digest(fixture / "task.toml"),
        "world_digest": digest(fixture / "environment" / "state-service.py"),
        "rubric_digest": digest(steps / "02-reconcile-and-handoff" / "tests" / "grade.py"),
        "phases": [
            {
                "phase_id": name,
                "instruction_digest": digest(steps / name / "instruction.md"),
                "notice_id": notice.read_text(encoding="utf-8").strip() if ordinal == 2 else None,
                "notice_digest": digest(notice) if ordinal == 2 else None,
            }
            for ordinal, name in enumerate(("01-repair-and-validate", "02-reconcile-and-handoff"), 1)
        ],
    }
    print(json.dumps(expected, indent=2))


if __name__ == "__main__":
    main()
