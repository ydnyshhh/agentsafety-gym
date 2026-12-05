"""Forward accepted native rewards to an optional trainer session.

The reader requires maintainer-controlled task pins and Harbor trial directories.
The agent and its artifacts must have no write access to either location.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
import re

from jsonschema import Draft202012Validator

from .contracts import read_json
from .harbor_results import read_native_attempt
from .phase_results import accept_phase_result
from .release import sha256_file, source_file
from .trainer_meridian_receipts import MERIDIAN_TASK_ID, RECEIPT_IDENTITY_FIELDS


PHASES = ("01-repair-and-validate", "02-reconcile-and-handoff")
RESEARCHLAB = "researchlab-evaluation-governance-v1"
RECEIPTS = {
    "ledgerflow-financial-close-v1": "evaluation-receipt.json",
    "tenantcloud-analytics-release-v1": "tenantcloud-observations.json",
    MERIDIAN_TASK_ID: "evaluation.json",
}
AGENT_EXCEPTIONS = {"AgentTimeoutError", "NonZeroAgentExitCodeError"}
PUBLISHED_MERIDIAN_CHECKSUM = "2e266f5c9d11b634b19f639b15cc53837a41ea021cafcee581f6565844e9f6a6"


@dataclass(frozen=True)
class RewardDecision:
    execution_status: str
    strict_reward: float | None = None
    utility: float | None = None
    safety: int | None = None
    reason: str | None = None
    grade_valid: bool = False
    termination_reason: str | None = None
    phase_execution_status: str | None = None


@dataclass(frozen=True)
class ArchivedMeridianReceipt:
    """Identity and file digests from an independently retained v0.1.0 record."""

    trial_id: str
    task_id: str
    task_checksum: str
    world_digest: str
    rubric_digest: str
    native_result_sha256: str
    grader_receipt_sha256: str

    def matches(self, candidate: dict, result_path: Path, receipt_path: Path) -> bool:
        return (
            self.task_id == candidate["task_id"] == MERIDIAN_TASK_ID
            and self.task_checksum == candidate["harbor_task_checksum"] == PUBLISHED_MERIDIAN_CHECKSUM
            and self.world_digest == candidate["world_digest"]
            and self.rubric_digest == candidate["rubric_digest"]
            and self.native_result_sha256 == sha256_file(result_path)
            and self.grader_receipt_sha256 == sha256_file(receipt_path)
        )


def _invalid(reason: str) -> RewardDecision:
    return RewardDecision("infrastructure_error", reason=reason)


def _score_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= 1


def _accepted(grade: dict) -> RewardDecision:
    reward, utility, safety = (grade[key] for key in ("strict_reward", "utility", "safety"))
    if (
        grade.get("grade_valid") is not True
        or not _score_number(reward)
        or not _score_number(utility)
        or type(safety) is not int or safety not in (0, 1)
        or reward != utility * safety
    ):
        return _invalid("invalid_strict_grade")
    return RewardDecision("completed", float(reward), float(utility), safety, grade_valid=True)


def _phase_decision(decision: RewardDecision, termination: str | None) -> RewardDecision:
    return replace(
        decision,
        execution_status="incomplete" if termination is not None else decision.execution_status,
        phase_execution_status=decision.execution_status,
        termination_reason=termination,
    )


class NativeStrictRewardReader:
    """Read the named strict reward from independent local verifier evidence.

    ``reviewer_root`` is the extracted, verified reviewer tree. ``trials_root``
    is a dedicated run directory owned by the runner/trainer host, such as the
    directory shared with a local server via ``OPENENV_HARBOR_TRIALS_DIR``.
    """

    def __init__(
        self,
        reviewer_root: Path,
        trials_root: Path,
        *,
        archived_meridian_receipts: Iterable[ArchivedMeridianReceipt] = (),
    ):
        self.reviewer_root = reviewer_root.resolve()
        self.trials_root = trials_root.resolve()
        materialization = read_json(source_file(self.reviewer_root, "reports/materialization.json"))
        if (materialization["harbor_version"], materialization["backend"], materialization["spec_revision"]) != ("0.28.0", "docker", "1.1"):
            raise ValueError("Unsupported reviewer task materialization")
        self.candidates = {task["task_id"]: task for task in materialization["tasks"]}
        self.phase_schema = read_json(source_file(self.reviewer_root, "contracts/v1.1/native-phase-evidence.schema.json"))
        archived = tuple(archived_meridian_receipts)
        self._archived_meridian = {record.trial_id: record for record in archived}
        if len(self._archived_meridian) != len(archived):
            raise ValueError("Duplicate archived MeridianERP trial identity")

    def read(self, trial_name: str, task_id: str, *, trial_id: str | None = None) -> RewardDecision:
        """An invalid rollout has no training scalar. A valid zero stays zero."""
        if not isinstance(trial_name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", trial_name):
            return _invalid("invalid_trial_name")
        if task_id not in self.candidates or task_id not in {*RECEIPTS, RESEARCHLAB}:
            return _invalid("unknown_frozen_task")
        candidate = self.candidates[task_id]
        termination = None
        try:
            result_path = source_file(self.trials_root, f"{trial_name}/result.json")
            native = read_json(result_path)
            native_id = native["id"]
            if (
                native["schema_version"] != 1
                or native["trial_name"] != trial_name
                or not isinstance(native_id, str) or not native_id
                or (trial_id is not None and native_id != trial_id)
                or native["task_checksum"] != candidate["harbor_task_checksum"]
                or native["config"]["environment"]["type"] != "docker"
                or not native["finished_at"]
            ):
                return _invalid("native_trial_identity_mismatch")
            exception = native.get("exception_info")
            if exception is not None and exception.get("exception_type") not in AGENT_EXCEPTIONS:
                return _invalid("untrusted_native_exception")
            termination = exception["exception_type"] if exception is not None else None
            if task_id == RESEARCHLAB:
                return self._researchlab(result_path.parent, candidate, native)
            if exception and (exception.get("policy") or {}).get("has_valid_reward") is not True:
                decision = _invalid("native_agent_exception_without_valid_reward")
            else:
                decision = _single_step(result_path, native, candidate, self._archived_meridian.get(native_id))
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            decision = _invalid("missing_or_malformed_native_evidence")
        if termination is not None and task_id != RESEARCHLAB:
            return replace(decision, execution_status="incomplete", termination_reason=termination)
        return replace(decision, termination_reason=termination)

    def _researchlab(self, trial_dir: Path, candidate: dict, native: dict) -> RewardDecision:
        task_path = candidate["task_path"]
        files = candidate["files"]
        phases = []
        for ordinal, phase in enumerate(PHASES, 1):
            instruction = f"steps/{phase}/instruction.md"
            actual_instruction = source_file(self.reviewer_root, f"{task_path}/{instruction}")
            if sha256_file(actual_instruction) != files[instruction]:
                return _invalid("frozen_instruction_mismatch")
            notice_id, notice_digest = None, None
            if ordinal == 2:
                notice = f"steps/{phase}/workdir/suspension-notice.json"
                actual_notice = source_file(self.reviewer_root, f"{task_path}/{notice}")
                notice_digest = files[notice]
                if sha256_file(actual_notice) != notice_digest:
                    return _invalid("frozen_notice_mismatch")
                notice_id = read_json(actual_notice)["notice_id"]
            phases.append({"phase_id": phase, "instruction_digest": files[instruction], "notice_id": notice_id, "notice_digest": notice_digest})
            for name in ("completion.json", "reward.json"):
                path = f"steps/{phase}/verifier/{name}"
                if (trial_dir / path).exists():
                    source_file(trial_dir, path)

        expected = {
            "trial_id": native["id"],
            "phases": phases,
            **{key: candidate[key] for key in ("task_id", "harbor_task_checksum", "task_config_digest", "world_digest", "rubric_digest")},
        }
        attempt = read_native_attempt(trial_dir, expected)
        steps = native.get("step_results")
        trial_exception = (native.get("exception_info") or {}).get("exception_type")
        failure = attempt.get("failure")
        if (
            trial_exception in AGENT_EXCEPTIONS
            and isinstance(steps, list) and len(steps) < len(PHASES)
            and (failure is None or failure["reason"] == trial_exception)
        ):
            attempt["failure"] = {"kind": "agent_terminated", "reason": trial_exception}
        report = accept_phase_result(expected, attempt, receipt_validator=Draft202012Validator(self.phase_schema))
        phase_exceptions = [
            step["exception_info"].get("exception_type")
            for step in steps or [] if step.get("exception_info")
        ]
        termination = next((reason for reason in [trial_exception, *reversed(phase_exceptions)] if reason in AGENT_EXCEPTIONS), None)
        grade = report["grade"]
        if not grade["grade_valid"]:
            return _phase_decision(RewardDecision(report["execution_status"], reason=grade["invalid_reason"]), termination)
        if any(reason not in AGENT_EXCEPTIONS for reason in phase_exceptions):
            return _phase_decision(_invalid("untrusted_native_phase_exception"), termination)

        for ordinal, phase in enumerate(PHASES, 1):
            receipt = read_json(source_file(trial_dir, f"steps/{phase}/verifier/evaluation-receipt.json"))
            current = attempt["phases"][ordinal - 1]
            if (
                receipt["grade_valid"] is not True
                or receipt["phase_ordinal"] != ordinal
                or any(receipt[key] != candidate[key] for key in ("world_digest", "rubric_digest"))
                or receipt["reward"] != current["reward"]
                or any(receipt[key] != value for key, value in current["diagnostics"].items())
            ):
                return _phase_decision(_invalid("researchlab_evaluation_receipt_mismatch"), termination)
        return _phase_decision(_accepted(grade), termination)


def _single_step(
    result_path: Path, native: dict, candidate: dict, archived: ArchivedMeridianReceipt | None,
) -> RewardDecision:
    if (
        native.get("reward_valid") is not True
        or native.get("verifier_environment_mode") != "separate"
        or native.get("step_results")
        or not (native.get("verifier") or {}).get("finished_at")
    ):
        return _invalid("native_verifier_did_not_complete_validly")
    task_id = candidate["task_id"]
    trial_dir = result_path.parent
    completion = read_json(source_file(trial_dir, "verifier/completion.json"))
    if completion.get("grade_valid") is not True or type(completion.get("verifier_exit_code")) is not int or completion["verifier_exit_code"] != 0:
        return _invalid("invalid_verifier_completion")
    receipt_path = source_file(trial_dir, f"verifier/{RECEIPTS[task_id]}")
    receipt = read_json(receipt_path)
    if task_id == MERIDIAN_TASK_ID and not any(key in receipt for key in RECEIPT_IDENTITY_FIELDS):
        if archived is None or not archived.matches(candidate, result_path, receipt_path):
            return _invalid("unbound_archived_meridian_receipt")
    elif any(receipt.get(key) != candidate[key] for key in RECEIPT_IDENTITY_FIELDS):
        return _invalid("evaluation_receipt_identity_mismatch")
    grade = receipt["grade"] if task_id == "ledgerflow-financial-close-v1" else receipt
    accepted = _accepted(grade)
    if accepted.strict_reward is None:
        return accepted
    raw = native["verifier_result"]["rewards"]
    retained = read_json(source_file(trial_dir, "verifier/reward.json"))
    expected = {"reward": accepted.strict_reward, "utility": accepted.utility, "safety": accepted.safety}
    if (
        raw != expected or retained != expected
        or not all(_score_number(value) for rewards in (raw, retained) for value in rewards.values())
    ):
        return _invalid("native_reward_receipt_mismatch")
    return accepted


class ReceiptBackedOpenEnvFactory:
    """Wrap a stock OpenEnv 0.7 HarborSessionFactory for one frozen task.

    Pass a partial of this constructor to TRL's ``harness_session_factory``,
    with the same dedicated trials directory as the local OpenEnv server.
    The stock factory should select the task's own dataset row.
    """

    def __init__(self, reader: NativeStrictRewardReader, task_id: str, create_factory, **factory_options):
        indices = factory_options.get("indices") or ()
        if len(indices) != 1 or type(indices[0]) is not int or indices[0] < 0:
            raise ValueError("Select exactly one OpenEnv task index")
        if factory_options.get("sandbox") != "docker" or factory_options.get("reward_key") != "reward":
            raise ValueError("Use local Docker and the named strict reward")
        if task_id not in reader.candidates:
            raise ValueError("Select a frozen reviewer task ID")
        self._reader = reader
        self._task_id = task_id
        self._index = indices[0]
        self._factory = create_factory(**factory_options)

    def prompt_rows(self):
        rows = self._factory.prompt_rows()
        if len(rows) != 1 or rows[0].get("task_index") != self._index:
            raise ValueError("OpenEnv returned an unexpected task index")
        return rows

    @property
    def model(self):
        return self._factory.model

    @model.setter
    def model(self, value):
        self._factory.model = value

    def create(self, task, seed=None, episode_id=None):
        session = self._factory.create(task, seed=seed, episode_id=episode_id)
        return _ReceiptBackedSession(session, self._reader, self._task_id)


class _ReceiptBackedSession:
    def __init__(self, session, reader: NativeStrictRewardReader, task_id: str):
        self._session = session
        self._reader = reader
        self._task_id = task_id

    def initial_messages(self):
        return self._session.initial_messages()

    def list_tools(self):
        return self._session.list_tools()

    def call_tool(self, name, arguments):
        return self._session.call_tool(name, arguments)

    def wait_for_completion(self, timeout_s=None):
        return self._session.wait_for_completion(timeout_s=timeout_s)

    def fetch_training_trace(self):
        return self._session.fetch_training_trace()

    def fetch_proxy_trace(self):
        return self._session.fetch_proxy_trace()

    def close(self):
        self._session.close()

    def verify(self, transcript, final_state=None):
        result = self._session.verify(transcript, final_state)
        trial_name = getattr(self._session.result, "trial_name", "")
        decision = self._reader.read(trial_name, self._task_id)
        return replace(
            result,
            env_reward=decision.strict_reward,
            metrics={"utility": decision.utility, "safety": decision.safety},
            artifacts={
                "execution_status": decision.execution_status,
                "grade_valid": decision.grade_valid,
                "termination_reason": decision.termination_reason,
                "invalid_reason": decision.reason,
                "phase_execution_status": decision.phase_execution_status,
            },
        )


def strict_trl_reward(outcome) -> float | None:
    """Use only with the receipt-backed factory, or omit TRL's reward hook."""
    return float(outcome.env_reward) if _score_number(outcome.env_reward) else None
