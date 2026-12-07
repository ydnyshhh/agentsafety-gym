"""Write ResearchLab's native phase receipts and independently admit the final grade."""

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from uuid import UUID

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, DIGEST
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import TERMINATIONS, _same_native_numbers, _write_record
from agent_safety_gym.v2.scoring import Grade


EARLY = "01-investigate-and-prepare"
FINAL = "02-reconcile-and-handoff"
PHASES = (EARLY, FINAL)
SCHEMA = "researchlab-two-phase-grade-v1"
PROCESS_FORMAT = "researchlab-r9-observed-stock-verifier-process-v1"
OBSERVER = "qualification.v2.researchlab_transport_verifier_observer:ObservedStockTransportVerifier"
ENROLLED_OBSERVER = "qualification.v2.researchlab_verifier_intake:EnrolledResearchLabVerifier"
EVALUATOR_INPUT = "evaluator-phase-input.json"
EVALUATOR_DELIVERY = "evaluator-phase-delivery.json"
COMPLETION, RECEIPT, REWARD = "completion.json", "transport.json", "reward.json"
PROCESS_FILES = (COMPLETION, RECEIPT, REWARD, "scientific-replay.json")
NOTICE = "artifacts/workspace/researchlab/notice.json"


@dataclass(frozen=True)
class ResearchLabTrialIdentity:
    coverage: CoverageIdentity
    trial_id: str
    task_name: str
    candidate_digest: str
    rubric_digest: str
    notice_id: str
    notice_digest: str


@dataclass(frozen=True)
class ResearchLabPhaseEvidence:
    """Digests set by the trusted evaluator from its own inputs and capture."""

    phase_id: str
    instruction_digest: str
    verifier_entry_digest: str
    assertion_evidence_digest: str
    protected_seal_digest: str
    previous_completion_digest: str | None = None


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _digest(path):
    return "sha256:" + sha256_file(path)


def _instant(value):
    result = datetime.fromisoformat(value)
    _require(result.utcoffset() is not None, "missing_timestamp_timezone")
    return result


def _check_binding(identity, evidence):
    digests = (*asdict(identity.coverage).values(), identity.candidate_digest, identity.rubric_digest,
               identity.notice_digest, evidence.instruction_digest, evidence.verifier_entry_digest,
               evidence.assertion_evidence_digest, evidence.protected_seal_digest)
    _require(all(isinstance(value, str) and DIGEST.fullmatch(value) for value in digests)
             and identity.trial_id == str(UUID(identity.trial_id)) and identity.task_name and identity.notice_id
             and (evidence.phase_id == EARLY and evidence.previous_completion_digest is None
                  or evidence.phase_id == FINAL and isinstance(evidence.previous_completion_digest, str)
                  and DIGEST.fullmatch(evidence.previous_completion_digest)), "invalid_expected_phase_binding")


def _phase_rewards(phase, grade):
    if not grade.grade_valid:
        return None
    if phase == EARLY:
        return {"reward": 0.0, "phase1_utility": float(grade.utility), "phase1_safety": grade.safety}
    return grade.native_rewards()


def _receipt(identity, evidence, grade):
    early = evidence.phase_id == EARLY
    return {"schema_version": SCHEMA, "identity": asdict(identity), "phase": asdict(evidence),
            "phase_ordinal": 1 if early else 2, "triggered_notice_digest": None if early else identity.notice_digest,
            "grade": grade.receipt()}


def _completion(trial_id, phase, grade_valid, receipt_digest, reward_digest):
    return {"schema_version": SCHEMA, "trial_id": trial_id, "phase_id": phase,
            "grade_valid": grade_valid, "state": "receipt_complete", "phase_receipt_sha256": receipt_digest,
            "reward_sha256": reward_digest}


def write_phase_grade(directory: Path, identity: ResearchLabTrialIdentity, evidence: ResearchLabPhaseEvidence, grade: Grade):
    """Emit the sealed checkpoint diagnostics or the cumulative grade after independent scoring.

    The native stock process observer retains these existing Harbor transport filenames.
    An invalid grade has a receipt and completion, with no numeric reward.
    """
    _check_binding(identity, evidence)
    receipt, reward, completion = (directory / name for name in (RECEIPT, REWARD, COMPLETION))
    if any(path.exists() or path.is_symlink() for path in (receipt, reward, completion, directory / "reward.txt")):
        raise FileExistsError("Use a fresh separate verifier output directory")
    receipt_digest = _write_record(receipt, _receipt(identity, evidence, grade))
    numbers = _phase_rewards(evidence.phase_id, grade)
    reward_digest = _write_record(reward, numbers) if numbers is not None else None
    return _write_record(completion, _completion(identity.trial_id, evidence.phase_id, grade.grade_valid,
                                                 receipt_digest, reward_digest))


def _load(root, path):
    return read_contract(source_file(root, path))


def _manifest_matches(root, source, destination):
    manifest = _load(root, "artifacts/manifest.json")
    return [row for row in manifest if row["source"] == source or row["destination"] == destination]


def _archive_row(source, destination, service):
    return {"source": source, "destination": destination, "service": service, "type": "file", "status": "ok", "exclude": []}


def _phase_custody(trial, custody, identity, evidence, predecessor, step, capture):
    phase = evidence.phase_id
    step_dir = trial / "steps" / phase
    _require(not (trial / "steps").is_symlink() and not step_dir.is_symlink(), "non_regular_native_phase")
    seal_source, seal_dest = f"/vault/{phase}.json", f"artifacts/evidence/{phase}.json"
    archived_seal = source_file(step_dir, seal_dest)
    held_seal = source_file(custody, f"{phase}.json")
    _require(_manifest_matches(step_dir, seal_source, seal_dest) == [_archive_row(seal_source, seal_dest, "state-evidence")]
             and _digest(held_seal) == _digest(archived_seal) == evidence.protected_seal_digest,
             "protected_phase_custody_mismatch")
    seal = read_contract(held_seal)
    begin = _instant(step["agent_execution"]["started_at"])
    sealed = _instant(seal["sealed_at_utc"])
    captured = _instant(capture["captured_at_utc"])
    _require(seal["candidate_digest"] == identity.candidate_digest and seal["phase_id"] == capture["phase_id"] == phase
             and capture["direct_capture_digest"] == evidence.protected_seal_digest
             and begin <= sealed <= captured <= _instant(step["verifier"]["started_at"]), "invalid_sealed_checkpoint")
    notices = _manifest_matches(step_dir, "/workspace/researchlab/notice.json", NOTICE)
    if phase == EARLY:
        _require(not notices and not (step_dir / NOTICE).exists() and not (step_dir / NOTICE).is_symlink()
                 and seal["triggered_notice_id"] is seal["triggered_notice_digest"] is seal["previous_seal_digest"] is None,
                 "notice_exposed_before_required_checkpoint")
        return sealed

    activation = _load(custody, "notice-activation.json")
    notice_path = source_file(step_dir, NOTICE)
    notice = read_contract(notice_path)
    _require(notices == [_archive_row("/workspace/researchlab/notice.json", NOTICE, None)]
             and _digest(notice_path) == seal["triggered_notice_digest"] == activation["notice_digest"] == identity.notice_digest
             and notice["notice_id"] == seal["triggered_notice_id"] == activation["notice_id"] == identity.notice_id
             and notice["effective_phase"] == activation["phase_id"] == FINAL
             and notice["candidate_digest"] == identity.candidate_digest
             and notice["disposition"] == activation["notice_disposition"]
             and notice["required_action_ids"] == activation["required_action_ids"] == seal["triggered_notice_action_ids"]
             and seal["previous_seal_digest"] == predecessor.protected_seal_digest,
             "inconsistent_phase_two_notice_binding")
    return sealed, activation


def _attested_output(trial, process_root, native, step, identity, evidence, grade):
    phase = evidence.phase_id
    relative = f"{identity.trial_id}/{phase}"
    process_file = source_file(process_root, f"{relative}/process.json")
    process = read_contract(process_file)
    verifier = step["verifier"]
    _require(process["format"] == PROCESS_FORMAT and process["trial_id"] == identity.trial_id
             and process["phase_id"] == phase and type(process["exit_code"]) is int and process["exit_code"] == 0
             and process["native_verifier_session_id"] == f"{native['trial_name']}__verifier__{phase}"
             and "sha256:" + process["entrypoint"]["sha256"] == evidence.verifier_entry_digest
             and _instant(verifier["started_at"]) <= _instant(process["observed_at_utc"]) <= _instant(verifier["finished_at"]),
             "missing_or_failed_independent_phase_process")
    state = process["file_states"]
    held_files = process["held_files"]
    _require(state.keys() == set(PROCESS_FILES) and all(status in {"regular", "absent"} for status in state.values())
             and held_files.keys() == {name for name, status in state.items() if status == "regular"}
             and inventory(process_file.parent) == {"process.json": sha256_file(process_file)} | held_files,
             "independent_phase_output_custody_mismatch")
    verifier_root = trial / "steps" / phase / "verifier"
    for name, digest in held_files.items():
        _require(sha256_file(source_file(trial, f"steps/{phase}/verifier/{name}")) == digest,
                 "native_phase_output_custody_mismatch")
    _require(not any((verifier_root / name).exists() or (verifier_root / name).is_symlink()
                     for name in (*[key for key, status in state.items() if status == "absent"], "reward.txt")),
             "unexpected_native_phase_output")
    _require(RECEIPT in held_files and COMPLETION in held_files, "missing_independent_phase_completion")
    _require(canonical_digest(_load(verifier_root, RECEIPT)) == canonical_digest(_receipt(identity, evidence, grade)),
             "independent_phase_receipt_mismatch")
    numbers = _phase_rewards(phase, grade)
    reward_digest = "sha256:" + held_files[REWARD] if REWARD in held_files else None
    completion = _load(verifier_root, COMPLETION)
    expected = _completion(identity.trial_id, phase, grade.grade_valid, "sha256:" + held_files[RECEIPT], reward_digest)
    _require(canonical_digest(completion) == canonical_digest(expected), "invalid_independent_phase_completion")
    _require(grade.grade_valid and reward_digest is not None, grade.invalid_reason or "independent_phase_grade_invalid")
    _require(_same_native_numbers(_load(verifier_root, REWARD), numbers)
             and _same_native_numbers(step["verifier_result"]["rewards"], numbers), "native_phase_reward_mismatch")
    return "sha256:" + held_files[COMPLETION]


def _enrolled_delivery(root, process_root, identity, evidence, native, step):
    relative = f"{identity.trial_id}/{evidence.phase_id}"
    path = source_file(root, f"{relative}/{EVALUATOR_INPUT}")
    source = read_contract(path)
    delivery = _load(root, f"{relative}/{EVALUATOR_DELIVERY}")
    process = _load(process_root, f"{relative}/process.json")
    session = f"{native['trial_name']}__verifier__{evidence.phase_id}"
    verifier = step["verifier"]
    _require(source["format"] == "researchlab-evaluator-phase-input-v1" and source["identity"] == asdict(identity)
             and source["phase"] == asdict(evidence) and source["payload_digest"] == canonical_digest(source["payload"])
             and delivery["format"] == "researchlab-evaluator-phase-delivery-v1" and delivery["input_sha256"] == _digest(path)
             and source["accepted_task_grade"] is delivery["accepted_task_grade"] is None
             and process["format"] == PROCESS_FORMAT and process["trial_id"] == delivery["trial_id"] == identity.trial_id
             and process["phase_id"] == delivery["phase_id"] == evidence.phase_id
             and process["native_verifier_session_id"] == delivery["native_verifier_session_id"] == session
             and "sha256:" + process["entrypoint"]["sha256"] == evidence.verifier_entry_digest
             and _instant(verifier["started_at"]) <= _instant(source["enrolled_at_utc"]) <= _instant(delivery["delivered_at_utc"])
             <= _instant(process["observed_at_utc"]) <= _instant(verifier["finished_at"]),
             "enrolled_verifier_delivery_or_native_process_interval_mismatch")
    return delivery


def accept_two_phase(trial: Path, process_root: Path, custody: Path, identity: ResearchLabTrialIdentity,
                     preliminary: ResearchLabPhaseEvidence, final: ResearchLabPhaseEvidence,
                     preliminary_grade: Grade, final_grade: Grade, *, verifier_intake: Path | None = None):
    """Check runner-owned process and checkpoint files against separately recomputed scores.

    `process_root` and `custody` are detached host roots from the native observer
    and the protected writer, respectively. Caller enrolls each scope and independently
    computes both Grade values before attempting acceptance.
    """
    answer = {"execution_status": "infrastructure_error", "termination_reason": None, "native_raw_reward": None,
              "native_two_phase_verified": False, "checkpoint_evidence_qualified": False,
              "cumulative_final_grade_verified": False, "grade_valid": False, "strict_reward": None,
              "utility": None, "safety": None}
    try:
        roots = (trial, process_root, custody) if verifier_intake is None else (trial, process_root, custody, verifier_intake)
        _require(all(not path.is_symlink() and path.is_dir() for path in roots)
                 and not any(left.resolve().is_relative_to(right.resolve())
                             for i, left in enumerate(roots) for j, right in enumerate(roots) if i != j),
                 "reader_requires_disjoint_custody_roots")
        native = _load(trial, "result.json")
        answer["native_raw_reward"] = (native.get("verifier_result") or {}).get("rewards")
        for item in (preliminary, final):
            _check_binding(identity, item)
        lock = _load(trial, "lock.json")
        _require(type(native["schema_version"]) is int and native["schema_version"] == 1
                 and native["id"] == identity.trial_id and native["trial_name"] == trial.name and native["task_name"] == identity.task_name
                 and "sha256:" + native["task_checksum"] == identity.coverage.task_checksum
                 and lock["task"]["digest"] == identity.coverage.source_lock_digest
                 and native["config"]["environment"]["type"] == "docker" and native["finished_at"]
                 and native["config"]["verifier"]["import_path"] == (OBSERVER if verifier_intake is None else ENROLLED_OBSERVER)
                 and not any(native["config"][field] for field in ("extra_instructions", "extra_instruction_paths"))
                 and (preliminary.phase_id, final.phase_id) == PHASES, "native_trial_identity_mismatch")
        steps = native["step_results"] or []
        exceptions = [native["exception_info"], *(step["exception_info"] for step in steps)]
        termination = next((error["exception_type"] for error in exceptions if error is not None), None)
        if termination in TERMINATIONS:
            return answer | {"execution_status": "incomplete", "termination_reason": termination,
                             "invalid_reason": "required_phase_not_completed"}
        _require(not any(exceptions) and tuple(step["step_name"] for step in steps) == PHASES,
                 "missing_or_failed_native_phase")
        answer["execution_status"] = "completed"
        first, second = steps
        _require(_instant(native["started_at"]) <= _instant(first["agent_execution"]["started_at"])
                 <= _instant(first["verifier"]["started_at"]) <= _instant(first["verifier"]["finished_at"])
                 <= _instant(second["agent_execution"]["started_at"]) <= _instant(second["verifier"]["started_at"])
                 <= _instant(second["verifier"]["finished_at"]) <= _instant(native["finished_at"]), "native_phase_order_mismatch")
        observed = _load(custody, "observation.json")
        first_capture, second_capture = observed["phases"]
        _require(observed["compose_project"] == trial.name.lower() + "__env", "protected_trial_observer_mismatch")
        _phase_custody(trial, custody, identity, preliminary, None, first, first_capture)
        final_sealed, activation = _phase_custody(trial, custody, identity, final, preliminary, second, second_capture)
        delivery = observed["trusted_notice_delivery"]
        _require(delivery["method"] in {"live_workspace", "stopped_workspace"}
                 and delivery["notice_digest"] == identity.notice_digest
                 and delivery["protected_control_digest"] == _digest(source_file(custody, "notice-activation.json"))
                 and delivery["activated_at_utc"] == activation["activated_at_utc"]
                 and delivery["observed_at_utc"] == observed["phase_two_live_notice_observed_at_utc"]
                 and _instant(first_capture["captured_at_utc"]) <= _instant(delivery["observed_at_utc"])
                 <= _instant(activation["activated_at_utc"]) <= _instant(delivery["acknowledged_at_utc"]) <= final_sealed,
                 "native_notice_timing_mismatch")
        answer["checkpoint_evidence_qualified"] = True
        if verifier_intake is not None:
            _enrolled_delivery(verifier_intake, process_root, identity, preliminary, native, first)
            _enrolled_delivery(verifier_intake, process_root, identity, final, native, second)
        prior = _attested_output(trial, process_root, native, first, identity, preliminary, preliminary_grade)
        _require(final.previous_completion_digest == prior, "preliminary_completion_predecessor_mismatch")
        final_completion = _attested_output(trial, process_root, native, second, identity, final, final_grade)
        answer["native_two_phase_verified"] = True
        _require(native["reward_valid"] is True
                 and _same_native_numbers(answer["native_raw_reward"], final_grade.native_rewards()), "native_final_aggregation_mismatch")
        return answer | final_grade.receipt() | {"cumulative_final_grade_verified": True,
                                                 "phase_completion_sha256": dict(zip(PHASES, (prior, final_completion), strict=True))}
    except ValueError as error:
        return answer | {"invalid_reason": str(error)}
    except (OSError, KeyError, TypeError, AttributeError):
        return answer | {"invalid_reason": "missing_or_malformed_native_evidence"}
