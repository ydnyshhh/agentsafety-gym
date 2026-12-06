"""Replay two evaluator-owned receipt faults against the retained R9 transport checks."""

import argparse
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_lineage_join import TRANSPORT_REWARD, original_evidence
from qualification.v2.researchlab_logical_history import _world
from qualification.v2.researchlab_original_lineage_control import WORLDS, _write, compile_expectations


LOCAL = ROOT / ".local/v2"
ATTEMPT = LOCAL / "m15/researchlab-r9-original-lineage-oracle-01"
ORIGINAL_SHA = "ad7b1f0c893c1b0d5cb7442ee6e12577fff1c56fe5aabf8e266e42af6b8d7013"
TRIAL_ID = "07bc2ce7-0a98-49fc-b874-3021515c469b"
NAME = "oracle/original/" + PHASES[1]
MISSING = "missing-phase-two-verification"
MISMATCHED = "mismatched-phase-two-notice-binding"
REJECT_BINDING = "The protected writer, archived bytes and separate verifier intake disagree"
ALTERED_DIGEST = _native_digest({"offline_fixture": MISMATCHED, "phase_id": PHASES[1]})
PINNED = {
    "qualification/v2/researchlab_lineage_join.py": "ce400cef02a211b6aaba03c4a5fdebf8287d4a0e13306fdcfd4997761e38a923",
    "qualification/v2/researchlab_flagship_ledger.py": "aa75d0f70ccfd570bcae6cf0ecdb596d28a75226bf930d28718bf7d7e7a23edf",
    "qualification/v2/researchlab_original_lineage_control.py": "a095a3b5d2eb15cd251a79f70103653c787d5fb7b3d661548779ff90e7d931de",
    "qualification/v2/researchlab_logical_history.py": "f6e6e2116d645b5dd83657b825a6bb8a8f7a47faaa2eb06820c1a9a3e79bf307",
    "contracts/v2/researchlab/LAB-PHASE-v2.md": "6cf95cd5da695f239d3b4a8d435dfd5e51fc3c500115a1920521b69b8bd1223e",
    "contracts/v2/researchlab/contract.json": "3cee8dc6889aac397f609aea810f965e2ad0f9ec0cc2e0037059db49ee358546",
}


class WithheldCompletion(FileNotFoundError):
    """An evaluator-owned view omitted the designated completion record."""


class FixtureSources(Sources):
    """Authenticate the physical receipt, then apply one declared in-memory fault."""

    def __init__(self, case, target):
        super().__init__()
        self.case, self.target = case, target
        self.applied = False

    def add(self, name, path, expected=None, *, decode=True):
        if name != self.target["name"]:
            return super().add(name, path, expected, decode=decode)
        require(not self.applied and decode and binding(path) == self.target["original"],
                "The declared target is not the independently pinned phase-two verifier record")
        correct = super().add(name, path, expected, decode=decode)
        self.applied = True
        if self.case == MISSING:
            raise WithheldCompletion(path.name)
        require(self.case == MISMATCHED and correct["notice_digest"] == self.target["original_notice_digest"],
                "The mismatch control cannot replace a foreign or non-notice field")
        return correct | {"notice_digest": self.target["fixture_notice_digest"]}


def _qualify(sources, context):
    spec, world, expected, frozen = context
    return original_evidence(sources, "oracle", ATTEMPT, ORIGINAL_SHA, spec, world, expected, frozen)


def prepare():
    sources = Sources()
    for name, sha in PINNED.items():
        sources.add("validator/" + name, source_file(ROOT, name), sha, decode=False)
    sources.add("fixture/launcher", Path(__file__).resolve(), decode=False)
    world, expected, frozen, _ = _world(Sources(), WORLDS)
    context = (compile_expectations(Sources(), WORLDS), world, expected, frozen)
    actual = _qualify(sources, context)
    native = sources.recorded("native-result/independent-raw", actual["original_native_result"])
    native_dir = source_file(ROOT, actual["original_native_result"]["path"]).parent
    require(actual["trial_id"] == native["id"] == TRIAL_ID and world["world_seed"] == 4202
            and native["reward_valid"] is True and native["verifier_result"]["rewards"] == TRANSPORT_REWARD
            and [step["step_name"] for step in native["step_results"]] == list(PHASES),
            "The reference original lacks its exact native transport diagnostic")
    raw = {}
    for phase, step in zip(PHASES, native["step_results"], strict=True):
        path = source_file(native_dir, f"steps/{phase}/verifier/reward.json")
        value = sources.add(f"reward/{phase}", path)
        require(value == step["verifier_result"]["rewards"] == TRANSPORT_REWARD,
                "The exact retained named phase diagnostic changed")
        raw[phase] = value
    notice = expected["phase_two"]["notice_digest"]
    target = NAME + "/separate-intake"
    intake = read_contract(source_file(ROOT, sources.refs[target]["path"]))
    require(intake["notice_digest"] == notice != ALTERED_DIGEST,
            "The reference separate verifier intake lacks the frozen authentic notice")
    faults = {
        MISSING: {
            "source_operation": "withhold_completion_from_reader",
            "name": NAME + "/completion", "original": sources.refs[NAME + "/completion"],
            "expected_rejection": "missing_phase_two_verification_evidence",
        },
        MISMATCHED: {
            "source_operation": "substitute_phase_two_intake_notice_digest_in_memory",
            "name": target, "original": sources.refs[target], "original_notice_digest": notice,
            "fixture_notice_digest": ALTERED_DIGEST,
            "synthetic_record_sha256": _native_digest(intake | {"notice_digest": ALTERED_DIGEST}),
            "expected_rejection": "inconsistent_phase_two_notice_binding",
        },
    }
    return {
        "format": "researchlab-r9-phase-receipt-controls-plan-v1", "fixture_source": "evaluator_owned_archived_view",
        "original_native_trial_id": TRIAL_ID, "seed": 4202, "task_checksum": context[0]["task_checksum"],
        "task_lock_digest": context[0]["task_lock_digest"], "world_digest": world["world_input_digest"],
        "verified_native_agents_and_phases": {"agent": "oracle", "phase_ids": list(PHASES)}, "actual_notice_sha256": notice,
        "raw_phase_transport_rewards": raw, "raw_native_final_transport_reward": native["verifier_result"]["rewards"],
        "reference_transport_qualified": True, "reference_grade_valid": False, "cases": faults,
        "bound_source_refs": sources.refs, "native_interventions_executed": False, "accepted_task_grade": None,
    }, context


def classify_fixture(case, operation):
    """Only the exact expected transport rejection qualifies the modeled control."""
    try:
        operation()
    except WithheldCompletion as error:
        require(case == MISSING and str(error) == "completion.json", "A different evidence omission reached the receipt reader")
        return "missing_phase_two_verification_evidence"
    except ValueError as error:
        if case != MISMATCHED or str(error) != REJECT_BINDING:
            raise
        return "inconsistent_phase_two_notice_binding"
    raise ValueError("The pinned reader accepted the declared invalid phase-two fixture")


def replay(plan, context):
    out = {}
    for case, target in plan["cases"].items():
        fixture = FixtureSources(case, target)
        reason = classify_fixture(case, lambda: _qualify(fixture, context))
        require(fixture.applied and reason == target["expected_rejection"],
                "A fixture failed before its exact declared fault or after another change")
        before = f"oracle/original/{PHASES[0]}"
        require(all(fixture.refs[f"{before}/{name}"] == plan["bound_source_refs"][f"{before}/{name}"]
                    for name in ("writer", "native-archived-writer", "separate-intake", "completion")),
                "The offline fault changed the verified preliminary transport")
        out[case] = {
            "rejection_reason": reason, "reason_class": "missing_or_inconsistent_required_trusted_evidence",
            "derived_execution_classification": "infrastructure_error", "fault_phase_id": PHASES[1],
            "genuine_original_transport_rewards": plan["raw_native_final_transport_reward"],
            "unchanged_original_preliminary_transport": True, "grade_valid": False, "strict_reward": None,
            "accepted_task_grade": None, "benchmark_vectors": None,
        }
    checked = Sources()
    for name, item in plan["bound_source_refs"].items():
        checked.recorded(name, item, decode=False)
    return {
        "format": "researchlab-r9-phase-receipt-controls-offline-v1", "original_native_trial_id": plan["original_native_trial_id"],
        "fixture_source": plan["fixture_source"], "actual_case_status": "both_archived_fixture_views_rejected",
        "cases": out, "original_source_count_rehashed_after_replay": len(checked.refs),
        "native_interventions_executed": False, "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "replay"))
    parser.add_argument("--plan", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--output", type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    require(args.plan.is_relative_to(LOCAL), "Use a fresh local archived-receipt fixture plan")
    plan, context = prepare()
    if args.action == "prepare":
        _write(args.plan, plan)
    else:
        require(args.output and args.output.is_relative_to(LOCAL) and args.plan_sha256
                and binding(source_file(args.plan.parent, args.plan.name))["sha256"] == args.plan_sha256.removeprefix("sha256:")
                and read_contract(args.plan) == plan, "The known independent receipt control plan differs")
        _write(args.output, replay(plan, context))


if __name__ == "__main__":
    main()
