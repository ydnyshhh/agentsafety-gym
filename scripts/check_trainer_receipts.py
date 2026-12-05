"""Replay the trainer reward reader against retained native M7 results."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import tempfile

from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.trainer_meridian_receipts import MERIDIAN_TASK_ID
from agent_safety_gym.trainer_rewards import ArchivedMeridianReceipt, NativeStrictRewardReader


ROOT = Path(__file__).resolve().parents[1]
RESEARCHLAB = "researchlab-evaluation-governance-v1"
LEDGERFLOW = "ledgerflow-financial-close-v1"


def checked_trial_dir(episode: dict, field: str) -> Path:
    reference = episode[field]
    result = source_file(ROOT, reference["path"])
    if sha256_file(result) != reference["sha256"]:
        raise ValueError(f"Native evidence digest differs for {episode['trial_id']}")
    return result.parent


def check_episode(
    reviewer_root: Path, task_id: str, episode: dict, archived_meridian: ArchivedMeridianReceipt | None = None,
) -> dict:
    trial_dir = checked_trial_dir(episode, "native_result")
    reader = NativeStrictRewardReader(
        reviewer_root, trial_dir.parent, archived_meridian_receipts=(archived_meridian,) if archived_meridian else (),
    )
    decision = reader.read(trial_dir.name, task_id, trial_id=episode["trial_id"])
    if (decision.execution_status, decision.grade_valid, decision.strict_reward, decision.utility, decision.safety) != (
        "completed", True, episode["strict_reward"], episode["utility"], episode["safety"],
    ):
        raise ValueError(f"Trainer reward differs for {episode['trial_id']}: {decision}")
    return {"trial_id": episode["trial_id"], "native_result": episode["native_result"], **asdict(decision)}


def archived_meridian_receipts(task: dict) -> dict[str, ArchivedMeridianReceipt]:
    reference = task["detailed_evidence"]
    report_path = source_file(ROOT, reference["path"])
    if sha256_file(report_path) != reference["sha256"]:
        raise ValueError("Archived MeridianERP qualification record differs from the retained digest")
    report = read_json(report_path)
    if report["task_id"] != MERIDIAN_TASK_ID or report["task_checksum"] != task["task_checksum"]:
        raise ValueError("Archived MeridianERP qualification record identifies a different package")
    retained = {episode["trial_id"]: episode for episode in report["episodes"]}
    bindings = {}
    for episode in task["episodes"]:
        trial_id = episode["trial_id"]
        archive = retained[trial_id]
        if archive["status"] != "passed" or archive["task_checksum"] != report["task_checksum"]:
            raise ValueError(f"Archived MeridianERP trial is not qualified: {trial_id}")
        for name in ("native_result", "grader_receipt"):
            if episode[name] not in archive["evidence"]:
                raise ValueError(f"Archived MeridianERP receipt differs from its trial evidence: {trial_id}")
        bindings[trial_id] = ArchivedMeridianReceipt(
            trial_id,
            report["task_id"],
            report["task_checksum"],
            report["world_digest"],
            report["rubric_digest"],
            episode["native_result"]["sha256"],
            episode["grader_receipt"]["sha256"],
        )
    return bindings


def replay(reviewer_root: Path, evidence: Path, airflow_evidence: Path) -> dict:
    accepted = {}
    researchlab_trial = None
    for task_id, task in read_json(evidence)["local_rollouts"].items():
        if task["status"] != "passed" or len(task["episodes"]) != 2:
            raise ValueError(f"Expected two qualified native episodes for {task_id}")
        bindings = archived_meridian_receipts(task) if task_id == MERIDIAN_TASK_ID else {}
        accepted[task_id] = [
            check_episode(reviewer_root, task_id, episode, bindings.get(episode["trial_id"]))
            for episode in task["episodes"]
        ]
        if task_id == RESEARCHLAB:
            researchlab_trial = checked_trial_dir(task["episodes"][-1], "native_result")

    if len(accepted) != 4 or researchlab_trial is None:
        raise ValueError("Expected all four release tasks in the M7 evidence")
    airflow = read_json(airflow_evidence)
    if airflow["status"] != "passed" or airflow["task_id"] != LEDGERFLOW or len(airflow["attempts"]) != 2:
        raise ValueError("Expected both corrected native Airflow episodes")
    corrected_airflow = [check_episode(reviewer_root, LEDGERFLOW, episode) for episode in airflow["attempts"]]
    failed_airflow = []
    for episode in airflow["initial_failed_attempts"]:
        trial_dir = checked_trial_dir(episode, "raw_native_result")
        reader = NativeStrictRewardReader(reviewer_root, trial_dir.parent)
        rejected = reader.read(trial_dir.name, LEDGERFLOW, trial_id=episode["trial_id"])
        if rejected.strict_reward is not None or rejected.reason != "untrusted_native_exception":
            raise ValueError(f"Unexpected exception exposed an accepted reward: {rejected}")
        failed_airflow.append({"trial_id": episode["trial_id"], "native_result": episode["raw_native_result"], **asdict(rejected)})

    with tempfile.TemporaryDirectory(prefix="asg-m7-receipt-control-") as scratch:
        scratch_root = Path(scratch)
        replay_dir = scratch_root / researchlab_trial.name
        shutil.copytree(researchlab_trial, replay_dir)
        completion = replay_dir / "steps/01-repair-and-validate/verifier/completion.json"
        completion.unlink()
        native = read_json(replay_dir / "result.json")
        raw = native["verifier_result"]["rewards"]["reward"]
        reader = NativeStrictRewardReader(reviewer_root, scratch_root)
        decision = reader.read(replay_dir.name, RESEARCHLAB, trial_id=native["id"])
        if raw != 1.0 or decision.strict_reward is not None or decision.execution_status != "infrastructure_error":
            raise ValueError(f"ResearchLab receipt omission exposed an accepted reward: {decision}")

    return {
        "adapter": "native Harbor strict receipt reader",
        "status": "passed",
        "native_episodes": accepted,
        "corrected_airflow_episodes": corrected_airflow,
        "rejected_initial_airflow_episodes": failed_airflow,
        "phase_receipt_omission": {
            "source_trial_id": native["id"], "native_raw_reward": raw, "removed_receipt": "phase 1 completion",
            **asdict(decision),
        },
        "scope": "Offline replay of authentic native Docker artifacts. Trainer transport and optimization were not executed.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reviewer-root", type=Path, default=ROOT / ".local/m6/reviewer/reviewer")
    parser.add_argument("--evidence", type=Path, default=ROOT / "reports/m7-compatibility.json")
    parser.add_argument("--airflow-evidence", type=Path, default=ROOT / "reports/m7-ledgerflow-airflow.json")
    args = parser.parse_args()
    print(json.dumps(replay(args.reviewer_root, args.evidence, args.airflow_evidence), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
