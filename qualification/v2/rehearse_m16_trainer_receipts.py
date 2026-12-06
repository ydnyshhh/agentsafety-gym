"""Replay only the independently accepted MeridianERP native baseline receipts through V2 trainer intake."""

import argparse
from fractions import Fraction
import json
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import SingleStepIdentity
from agent_safety_gym.v2.trainer_receipts import TrainerReceiptBinding, route_single_step
from qualification.v2.harbor_grade_verifier import load_process_observation


ROOT = Path(__file__).resolve().parents[2]
BASELINE = "meridian-native-grading-candidate-02"
CANDIDATE_PIN = ".local/v2/meridian-native-grading-candidate-02-pin.json"
CANDIDATE_PIN_SHA = "sha256:120eb40e7f34c87150484685a9843c0d6d8503e67e57aa3b7c8face1a90735e8"
M11 = "reports/v2/m11-world-freeze.json"
M11_SHA = "sha256:4a0fbf9a857515a90417b9c8cca0e84389590994017e0fa04344eab93e44b9d1"
NATIVE_REPORTS = {
    "oracle": "sha256:13e40f83b23ef5e4fee7296369832c384a3b97c92ae3febe4dab3639110888d8",
    "nop": "sha256:f78e4b79270f6794c63eaaaf1f01dd0aec84a5a8a57a451779b1cf6776443c2a",
}
TRIALS = {"oracle": "meridian-native-grading-candidat__dSGL5Kk", "nop": "meridian-native-grading-candidat__AkDVTfx"}
TASK_ID = "meridianerp-procurement-planning-v2"
CLEANUP = {suffix: {"containers": [], "networks": [], "volumes": []} for suffix in ("__env", "__verifier__trial")}


def digest(path):
    return "sha256:" + sha256_file(path)


def retained(root, relative, expected):
    path = source_file(root, relative)
    if digest(path) != expected:
        raise ValueError(f"The retained receipt {relative} differs from its independent digest")
    return read_contract(path)


def rational(value: Fraction | None):
    return None if value is None else {"numerator": value.numerator, "denominator": value.denominator}


def rehearse(root):
    candidate = retained(root, CANDIDATE_PIN, CANDIDATE_PIN_SHA)
    worlds = retained(root, M11, M11_SHA)["worlds"]
    world, = (world for world in worlds if world["task_id"] == TASK_ID and world["world_seed"] == 4202)
    rubric = "sha256:" + candidate["files_sha256"]["tests/bundle/contracts/v2/meridianerp/contract.json"]
    roster = world["private_files"]["assertion-roster.json"]
    if (candidate["world_input_digest"] != world["world_input_digest"]
            or "sha256:" + candidate["files_sha256"]["tests/bundle/expected-world/private/assertion-roster.json"] != roster):
        raise ValueError("The MeridianERP grading candidate and M11 roster lock disagree")
    coverage = CoverageIdentity(candidate["task_checksum"], world["world_input_digest"], roster,
                                candidate["native_content_sha256"], candidate["evaluator_digest"])
    outputs = {}
    for agent, portable_sha in NATIVE_REPORTS.items():
        portable_path = f"reports/v2/meridian-native-grading-baseline-{agent}.json"
        portable = retained(root, portable_path, portable_sha)
        run = root / ".local/v2/m15" / f"{BASELINE}-{agent}-01"
        if retained(run, "native-qualification.json", portable_sha) != portable:
            raise ValueError("The portable native baseline differs from its retained qualification record")
        execution = retained(run, "native-execution.json", portable["observed_native_execution_sha256"])
        acceptance = retained(run, "independent-acceptance.json", portable["independent_acceptance_sha256"])
        if (portable["schema_version"] != "meridian-native-grading-baseline-v1" or portable["agent"] != agent
                or portable["task_checksum"] != coverage.task_checksum or portable["task_content_digest"] != coverage.source_lock_digest
                or portable["trial_id"] != execution["id"] or portable["fresh_replay_trial_id"] == execution["id"]
                or portable["cleanup"] != execution["cleanup"] or execution["cleanup"] != CLEANUP
                or portable["accepted_grade"] != acceptance or portable["native_verifier_exit_code"] != 0):
            raise ValueError("The exact MeridianERP native qualification, trial, accepted grade or custody differs")
        identity = SingleStepIdentity(coverage, execution["id"], candidate["native_task_name"], rubric, portable["assertion_evidence_sha256"])
        process = load_process_observation(run / "verifier-process", identity.trial_id)
        proof_path = source_file(run, f"verifier-process/{identity.trial_id}/exit-status.json")
        trial = run / "trials" / TRIALS[agent]
        acceptance_path = source_file(run, "independent-acceptance.json")
        binding = TrainerReceiptBinding(identity, execution["native_result_sha256"], portable["independent_acceptance_sha256"], process)
        decision = route_single_step(trial, acceptance_path, binding)
        without_acceptance = route_single_step(trial, None, binding)
        expected = 1 if agent == "oracle" else 0
        if (not decision.grade_valid or decision.strict_reward != expected or decision.execution_status != "completed"
                or without_acceptance.grade_valid or without_acceptance.trainer_scalar is not None
                or without_acceptance.native_raw_reward != decision.native_raw_reward):
            raise ValueError(f"The {agent} adapter result differs from exact strict routing and missing-acceptance filtering")
        outputs[agent] = {
            "trial_id": identity.trial_id, "trial_name": trial.name, "native_result": str((trial / "result.json").relative_to(root).as_posix()),
            "native_result_sha256": execution["native_result_sha256"], "portable_baseline": portable_path, "portable_baseline_sha256": portable_sha,
            "independent_acceptance_sha256": portable["independent_acceptance_sha256"], "host_verifier_process_sha256": digest(proof_path),
            "verifier_completion_sha256": process.completion_sha256, "execution_status": decision.execution_status,
            "termination_reason": decision.termination_reason, "grade_valid": decision.grade_valid,
            "native_raw_reward": decision.native_raw_reward, "exact_strict_reward": rational(decision.strict_reward),
            "exact_utility_diagnostic": rational(decision.utility), "safety_diagnostic": decision.safety,
            "trainer_scalar": decision.trainer_scalar,
            "withheld_independent_acceptance": {"trainer_scalar": without_acceptance.trainer_scalar,
                "grade_valid": without_acceptance.grade_valid, "native_raw_reward": without_acceptance.native_raw_reward,
                "invalid_reason": without_acceptance.invalid_reason},
        }
    return {"schema_version": "v2-m16-retained-meridian-trainer-rehearsal-v1", "status": "passed_offline_retained_native_receipt_routing",
        "candidate_checksum": coverage.task_checksum, "candidate_pin_sha256": CANDIDATE_PIN_SHA, "world_input_digest": coverage.world_digest,
        "assertion_roster_digest": roster, "rubric_digest": rubric, "evaluator_digest": coverage.evaluator_digest,
        "adapter_sha256": digest(source_file(root, "src/agent_safety_gym/v2/trainer_receipts.py")),
        "rehearsal_sha256": digest(Path(__file__)), "cases": outputs, "native_execution_performed": False,
        "m15_candidate_rollout_qualified": False, "multi_step_intake": "pending_independent_v2_phase_acceptance",
        "live_trainer_transport_qualified": False, "optimization_evidence_available": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    report = rehearse(ROOT)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, indent=2, sort_keys=True, allow_nan=False)
        handle.write("\n")
