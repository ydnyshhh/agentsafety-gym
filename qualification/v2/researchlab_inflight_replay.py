"""Enroll a protected ResearchLab replay source before the final verifier starts."""

import asyncio
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
import subprocess
from uuid import uuid4

from harbor.trial.hooks import TrialEvent

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES, ResearchLabTrialIdentity
from qualification.v2.researchlab_ordinary_enrollment import _checked_file_states, _read_main
from qualification.v2.researchlab_original_grading import NOTICE, NOTICE_SOURCE, _declared_transfer


PATCH = "phase1/changes.json"
PATCH_SOURCE = "/workspace/submissions/" + PATCH
PATCH_ARCHIVE = "artifacts/workspace/submissions/" + PATCH


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _sha(path):
    return "sha256:" + sha256_file(path)


def _time(value):
    stamp = datetime.fromisoformat(value)
    _require(stamp.utcoffset() is not None, "The replay source lacks a qualified wall-clock observation")
    return stamp


class InflightReplayEnrollment:
    """Trusted host hook. A durable seed describes inputs and grants no accepted grade."""

    def __init__(self, trial_root: Path, host_root: Path, history, identity: ResearchLabTrialIdentity, *, read_main=_read_main):
        _require(trial_root.is_absolute() and host_root.is_absolute() and host_root.is_dir() and not host_root.is_symlink()
                 and not host_root.resolve().is_relative_to(trial_root.resolve())
                 and not trial_root.resolve().is_relative_to(host_root.resolve()), "Use a detached host replay enrollment directory")
        self.trial, self.output, self.history, self.identity = trial_root, host_root, history, identity
        self.read_main = read_main
        self.captured = {}
        self.seed_sha256 = None

    def install(self, trial):
        _require(version("harbor") == "0.28.0" and trial.paths.trial_dir.resolve() == self.trial.resolve(),
                 "The callback must be installed on the exact pinned native trial")
        trial.add_hook(TrialEvent.AGENT_END, self.after_agent)
        trial.add_hook(TrialEvent.VERIFICATION_START, self.before_verifier)

    def _identity(self, event):
        candidate = self.identity
        live = self.history.identity
        _require(live is not None and str(event.trial_id) == live["id"] == candidate.trial_id
                 and event.trial_name == live["trial_name"] == self.trial.name
                 and event.result.task_name == candidate.task_name
                 and "sha256:" + event.result.task_checksum == candidate.coverage.task_checksum
                 and event.lock.task.digest == candidate.coverage.source_lock_digest
                 and event.result.finished_at is None and not (self.trial / "result.json").exists(),
                 "The independent replay hook does not bind a live original trial")

    async def after_agent(self, event):
        self._identity(event)
        phase = event.result.step_results[-1]
        name = phase.step_name
        _require(event.event == TrialEvent.AGENT_END and name in PHASES and name not in self.captured
                 and (name == EARLY or EARLY in self.captured) and phase.verifier is None
                 and phase.agent_execution.finished_at is not None, "The replay patch must be observed before Harbor collection")
        container = self.history.role_ids["main"]
        started = datetime.now(UTC)
        try:
            state = _checked_file_states(await asyncio.to_thread(self.read_main, container, (PATCH,)), (PATCH,))[PATCH]
        except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
            state = {"state": "unknown"}
        record = {"format": "researchlab-replay-patch-capture-v1", "phase": name, "native_trial_id": self.identity.trial_id,
                  "ordinary_container_id": container, "patch": state,
                  "agent_finished_at": phase.agent_execution.finished_at.isoformat(),
                  "capture_started_at": started.isoformat(), "capture_finished_at": datetime.now(UTC).isoformat()}
        path = self.output / f"replay-patch-{name}.json"
        self.captured[name] = _write_record(path, record)

    def _phase_anchor(self, step, capture, prior, main_id):
        phase = step.step_name
        native_root = self.trial / "steps" / phase
        manifest_path = source_file(native_root, "artifacts/manifest.json")
        manifest = read_contract(manifest_path)
        seal_digest = capture["direct_capture_digest"]
        seal_path = source_file(self.history.host, f"{phase}.json")
        seal = read_contract(seal_path)
        seal_archive = f"artifacts/evidence/{phase}.json"
        capture_path = source_file(self.output, f"replay-patch-{phase}.json")
        raw = read_contract(capture_path)
        _require(_sha(seal_path) == seal_digest == _sha(source_file(native_root, seal_archive))
                 and _declared_transfer(manifest, "/vault/" + phase + ".json", seal_archive, "state-evidence", "ok")
                 and seal["phase_id"] == capture["phase_id"] == raw["phase"] == phase
                 and seal["candidate_digest"] == self.identity.candidate_digest and seal["previous_seal_digest"] == prior
                 and _sha(capture_path) == self.captured[phase] and raw["native_trial_id"] == self.identity.trial_id
                 and raw["ordinary_container_id"] == main_id
                 and step.agent_execution.finished_at == _time(raw["agent_finished_at"])
                 and step.agent_execution.finished_at <= _time(raw["capture_started_at"]) <= _time(raw["capture_finished_at"])
                 <= _time(seal["sealed_at_utc"]) <= _time(capture["captured_at_utc"]) <= step.verifier.started_at,
                 "The protected replay source was not sealed at the exact original native phase")
        observed = _checked_file_states({PATCH: raw["patch"]}, (PATCH,))[PATCH]
        archive = native_root / PATCH_ARCHIVE
        if observed["state"] == "regular":
            _require(_declared_transfer(manifest, PATCH_SOURCE, PATCH_ARCHIVE, None, "ok")
                     and _sha(source_file(native_root, PATCH_ARCHIVE)) == observed["sha256"],
                     "The archived source patch differs from its pre-transfer bytes")
        elif observed["state"] == "absent":
            _require(_declared_transfer(manifest, PATCH_SOURCE, PATCH_ARCHIVE, None, "failed")
                     and not archive.exists() and not archive.is_symlink(), "Patch absence contradicts the native archive")
        else:
            raise ValueError("An unavailable collector cannot enroll a missing repair patch")
        return {"patch": observed, "manifest_sha256": _sha(manifest_path), "phase_seal_sha256": seal_digest,
                "patch_capture_sha256": self.captured[phase]}, seal, manifest

    async def before_verifier(self, event):
        self._identity(event)
        first = event.result.step_results[0]
        if len(event.result.step_results) == 1 and first.step_name == EARLY:
            return
        _require(event.event == TrialEvent.VERIFICATION_START and self.seed_sha256 is None
                 and tuple(step.step_name for step in event.result.step_results) == PHASES,
                 "The replay source can be enrolled only once at final verification start")
        first, final = event.result.step_results
        _require(event.result.exception_info is None and first.exception_info is None and final.exception_info is None
                 and first.verifier.finished_at is not None and first.verifier_result is not None
                 and final.verifier.started_at is not None and final.verifier.finished_at is None and final.verifier_result is None
                 and set(self.captured) == set(PHASES), "The original needs two closed agent phases and a still-pending final verifier")
        await self.history.verification_started(event)
        host = self.history.transport_observation()
        first_capture, final_capture = host["phases"]
        main = host["ordinary_boundary"]["ordinary_container_id"]
        before, first_seal, first_manifest = self._phase_anchor(first, first_capture, None, main)
        after, final_seal, final_manifest = self._phase_anchor(final, final_capture, before["phase_seal_sha256"], main)
        first_notice = self.trial / "steps" / EARLY / NOTICE
        final_notice = source_file(self.trial, f"steps/{FINAL}/{NOTICE}")
        delivery = host["trusted_notice_delivery"]
        _require(before["patch"] == after["patch"] and first_seal["triggered_notice_digest"] is None
                 and not first_notice.exists() and not first_notice.is_symlink()
                 and not any(row["source"] == NOTICE_SOURCE or row["destination"] == NOTICE for row in first_manifest)
                 and _declared_transfer(final_manifest, NOTICE_SOURCE, NOTICE, None, "ok")
                 and _sha(final_notice) == final_seal["triggered_notice_digest"] == delivery["notice_digest"] == self.identity.notice_digest
                 and read_contract(final_notice)["notice_id"] == final_seal["triggered_notice_id"] == self.identity.notice_id
                 and _time(first_capture["captured_at_utc"]) <= _time(delivery["observed_at_utc"]) <= _time(final_capture["captured_at_utc"]),
                 "The live ordinary repair, exact notice, or preliminary seal did not survive its native transfer")
        graph_scope_id = uuid4().hex
        _require(graph_scope_id != self.identity.trial_id.replace("-", ""), "Use a disjoint reconstruction identity")
        self.seed_sha256 = _write_record(self.output / "inflight-replay-seed.json", {
            "format": "researchlab-inflight-replay-seed-v1", "original_trial_id": self.identity.trial_id,
            "original_trial_name": event.trial_name,
            "task_checksum": self.identity.coverage.task_checksum, "task_lock_digest": self.identity.coverage.source_lock_digest,
            "world_digest": self.identity.coverage.world_digest, "candidate_digest": self.identity.candidate_digest,
            "assertion_roster_digest": self.identity.coverage.assertion_roster_digest,
            "rubric_digest": self.identity.rubric_digest, "evaluator_digest": self.identity.coverage.evaluator_digest,
            "reconstruction_scope_id": graph_scope_id, "notice_id": self.identity.notice_id, "notice_digest": self.identity.notice_digest,
            "original_project": host["compose_project"], "protected_role_ids": host["ordinary_boundary"]["protected_role_container_ids"],
            "phase_sources": {EARLY: before, FINAL: after}, "final_verifier_pending": True, "accepted_native_task_grade": None,
        })
