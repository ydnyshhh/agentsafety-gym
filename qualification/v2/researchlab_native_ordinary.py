"""Bind the full frozen ordinary submission to its live native phase."""

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import FINAL, PHASES
from qualification.v2.researchlab_ordinary_enrollment import (
    _digest, _require, admit_agent_end_capture, admit_live_agent_end_capture, qualify_ordinary_files,
)
from qualification.v2.researchlab_original_grading import read_live_qualified_review, read_qualified_review


FORMAT = "researchlab-native-ordinary-phase-enrollment-v1"


def _receipt_name(phase):
    return f"enrolled-{phase}.json"


def _phase_receipt(phase, identity, main_id, capture_pin, enrollment, qualified):
    return {"format": FORMAT, "phase_id": phase, "native_trial_id": identity.trial_id,
            "task_checksum": identity.coverage.task_checksum, "task_lock_digest": identity.coverage.source_lock_digest,
            "ordinary_main_container_id": main_id, "pre_archive_capture_sha256": capture_pin,
            "manifest_sha256": enrollment.manifest_sha256, "protected_seal_sha256": enrollment.protected_seal_sha256,
            "qualified_files": {name: enrollment.ordinary_files[name] for name in qualified}, "accepted_task_grade": None}


class NativeOrdinaryEnrollment:
    """Retain only detached collector digests issued inside the active native trial."""

    def __init__(self, trial, observer, identity, pinned_sources):
        self.trial = trial
        self.observer = observer
        self.identity = identity
        self.sources = pinned_sources
        self.records = {}
        self.review = None

    async def before_verifier(self, event):
        phase = event.result.step_results[-1].step_name
        phase_index = len(self.records)
        _require(phase_index < len(PHASES) and phase == PHASES[phase_index],
                 "The ordinary phase must be enrolled once in native phase order")
        observer = self.observer
        watcher = observer.history
        await watcher.verification_started(event)
        capture_pin = observer.captures[phase]
        main_id = watcher.role_ids["main"]
        enrolled = admit_live_agent_end_capture(self.trial, observer.output, watcher.host, self.identity, phase, capture_pin, main_id,
                                               event, full_submission=True)
        observation = watcher.transport_observation() if phase == FINAL else {
            "compose_project": watcher.identity["compose_project"], "phases": list(watcher.completed),
        }
        self.review = read_live_qualified_review(self.trial, watcher.host, enrolled, self.identity, self.sources, event, observation,
                                                previous=self.review)
        retained = qualify_ordinary_files(self.trial, enrolled)
        record = _phase_receipt(phase, self.identity, main_id, capture_pin, enrolled, retained)
        self.records[phase] = _write_record(observer.output / _receipt_name(phase), record)


def read_completed_ordinary(trial, capture_root, custody, identity, sources, phase_pins, main_id):
    """Independently re-open completed phase archives against the detached live ledger."""
    _require(set(phase_pins) == set(PHASES), "Both live ordinary enrollment references are required")
    reviewed, files = {}, {}
    prior = None
    for phase in PHASES:
        receipt = source_file(capture_root, _receipt_name(phase))
        _require(_digest(receipt) == phase_pins[phase], "The detached ordinary phase enrollment changed")
        doc = read_contract(receipt)
        capture_pin = doc["pre_archive_capture_sha256"]
        enrollment = admit_agent_end_capture(trial, capture_root, custody, identity, phase, capture_pin, main_id,
                                             full_submission=True)
        qualified = qualify_ordinary_files(trial, enrollment)
        _require(doc == _phase_receipt(phase, identity, main_id, capture_pin, enrollment, qualified),
                 "The completed ordinary archive disagrees with its native live enrollment")
        prior = read_qualified_review(trial, custody, enrollment, identity, sources, previous=prior)
        reviewed[phase], files[phase] = prior, qualified
    return reviewed, files
