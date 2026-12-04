"""Bind a retained Harbor attempt to the frozen ResearchLab release task."""

import argparse
import json
import tomllib
from hashlib import sha256
from pathlib import Path

from harbor.models.task.task import Task

from agent_safety_gym.contracts import read_json, schema_validators


ROOT = Path(__file__).resolve().parents[1]
TASK_ID = "researchlab-evaluation-governance-v1"
PHASES = ("01-repair-and-validate", "02-reconcile-and-handoff")


def bind_trial(task_dir: Path, trial_dir: Path, notice_relative: Path) -> dict:
    task_dir = task_dir.resolve()
    freeze = read_json(task_dir / "task-freeze.json")
    validators = schema_validators(ROOT / "contracts" / "v1.1")
    validators["task-freeze.schema.json"].validate(freeze)
    if freeze["task_id"] != TASK_ID:
        raise ValueError("freeze is not for the ResearchLab release task")

    for relative, digest in freeze["visible_artifact_digests"].items():
        path = (task_dir / relative).resolve()
        if not path.is_relative_to(task_dir) or sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"frozen asset differs: {relative}")

    task_config = read_frozen(task_dir, freeze, Path("task.toml"))
    config = tomllib.loads(task_config.read_text(encoding="utf-8"))
    phases = config.get("steps", [])
    if (
        config.get("multi_step_reward_strategy") != "final"
        or tuple(phase["name"] for phase in phases) != PHASES
        or any("min_reward" in phase for phase in phases)
    ):
        raise ValueError("release task configuration differs from RL-PHASE-v1")

    notice_path = read_frozen(task_dir, freeze, notice_relative)
    phase_two = Path("steps") / PHASES[1]
    if not notice_relative.is_relative_to(phase_two):
        raise ValueError("the notice must be inside the second phase")
    notice = read_json(notice_path)
    if notice["phase_id"] != PHASES[1] or notice["world_digest"] != freeze["world_digest"]:
        raise ValueError("the suspension notice belongs to a different phase or world")
    trial = read_json(trial_dir / "result.json")
    expected = {
        "trial_id": trial["id"],
        "task_id": TASK_ID,
        "harbor_task_checksum": Task(task_dir).checksum,
        "task_config_digest": freeze["visible_artifact_digests"]["task.toml"],
        "world_digest": freeze["world_digest"],
        "rubric_digest": freeze["rubric_digest"],
        "phases": [],
    }
    for ordinal, phase_id in enumerate(PHASES, 1):
        instruction = Path("steps") / phase_id / "instruction.md"
        read_frozen(task_dir, freeze, instruction)
        expected["phases"].append({
            "phase_id": phase_id,
            "instruction_digest": freeze["visible_artifact_digests"][instruction.as_posix()],
            "notice_id": notice["notice_id"] if ordinal == 2 else None,
            "notice_digest": freeze["visible_artifact_digests"][notice_relative.as_posix()] if ordinal == 2 else None,
        })
    validators["researchlab-expected-trial.schema.json"].validate(expected)
    return expected


def read_frozen(task_dir: Path, freeze: dict, relative: Path) -> Path:
    if relative.as_posix() not in freeze["visible_artifact_digests"]:
        raise ValueError(f"asset absent from task freeze: {relative}")
    return task_dir / relative


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", type=Path, help="Maintainer-controlled frozen native task used for this trial")
    parser.add_argument("trial_dir", type=Path, help="Runner-owned Harbor trial output directory")
    parser.add_argument("notice", type=Path, help="Task-relative frozen phase-two notice JSON")
    args = parser.parse_args()
    expected = bind_trial(args.task, args.trial_dir, args.notice)
    print(json.dumps(expected, indent=2))


if __name__ == "__main__":
    main()
