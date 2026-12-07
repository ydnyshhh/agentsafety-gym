"""Audit the retained Oracle file custody from an interrupted ResearchLab trial."""

import argparse
from datetime import datetime
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES
from qualification.v2.researchlab_ordinary_enrollment import FORMAT, _checked_file_states
from qualification.v2.researchlab_ordinary_enrollment_readback import _bound, _digest, _oracle_lineage, _reference, _require
from qualification.v2.researchlab_original_grading import NOTICE, NOTICE_SOURCE, RELEVANT_FILES, _declared_transfer


def audit_interrupted_oracle(attempt: Path, launch_sha256: str):
    """Bind detached phase receipts and archived bytes without admitting the interrupted run."""
    launch = source_file(attempt, "ordinary-enrollment-launch.json")
    prepared = read_contract(launch)
    _require(_digest(launch) == launch_sha256 and prepared["agent"] == "oracle" and prepared["native_executed"] is False,
             "Use the exact prospectively enrolled Oracle launch")
    admission = read_contract(_bound(prepared["reference_admission"]))
    scope = admission["reference_scope"]
    preflight = read_contract(_bound(admission["native_preflight"]))
    specification = preflight["specification"]
    launch_data = read_contract(_bound(admission["native_launch"]))["history_launch"]
    _require(all(launch_data[key] == scope[key] == specification[key] for key in ("task_checksum", "task_lock_digest")),
             "The held candidate and reference stage do not bind the same task")
    host = attempt / "runner"
    early_lineage = read_contract(source_file(host, f"lineage-{EARLY}-receipt.json"))
    identity = early_lineage["native_trial"]
    trial = attempt / "trials" / identity["trial_name"]
    lock_file = source_file(trial, "lock.json")
    lock = read_contract(lock_file)
    _require(lock["task"]["digest"] == scope["task_lock_digest"] and lock["agent"]["name"] == "oracle"
             and identity["compose_project"] == identity["trial_name"].lower() + "__env", "The retained native trial lock changed")
    missing = {"native_result": trial / "result.json", "native_final_step_completion": trial / "steps" / FINAL / "verifier/completion.json",
               "host_observation": host / "observation.json", "scoped_cleanup": attempt / "scoped-cleanup.json",
               "host_enrollment_qualification": attempt / "ordinary-enrollment-qualification.json"}
    _require(all(not path.exists() and not path.is_symlink() for path in missing.values()),
             "The attempt contains a later completion or an unexpected custody path")
    _, qualified, lineage = _oracle_lineage(host, identity, early_lineage["live_sources"], specification)
    phases = {}
    container_id = None
    for phase in PHASES:
        proof_file = source_file(attempt, f"ordinary-capture/ordinary-{phase}.json")
        proof = read_contract(proof_file)
        direct_file = source_file(host, phase + ".json")
        seal = read_contract(direct_file)
        step = trial / "steps" / phase
        manifest_file = source_file(step, "artifacts/manifest.json")
        manifest = read_contract(manifest_file)
        archive = f"artifacts/evidence/{phase}.json"
        _require(proof["format"] == FORMAT and proof["native_trial"] == identity and proof["phase_id"] == phase
                 and proof["task_checksum"] == scope["task_checksum"] and proof["task_lock_digest"] == scope["task_lock_digest"]
                 and proof["ordinary_uid"] == 11001 and proof["collector_status"] == "completed"
                 and (container_id is None or proof["ordinary_main_container_id"] == container_id)
                 and datetime.fromisoformat(proof["native_agent_finished_at_utc"]) <= datetime.fromisoformat(proof["capture_started_at_utc"])
                 <= datetime.fromisoformat(proof["capture_finished_at_utc"]) <= datetime.fromisoformat(seal["sealed_at_utc"]),
                 "The ordinary capture does not precede this exact detached phase seal")
        container_id = proof["ordinary_main_container_id"]
        files = _checked_file_states(proof["files"], RELEVANT_FILES[phase])
        _require(_declared_transfer(manifest, "/vault/" + phase + ".json", archive, "state-evidence", "ok")
                 and _digest(source_file(step, archive)) == _digest(direct_file), "A retained protected writer seal differs from its archive")
        matched = {}
        for name, entry in files.items():
            destination = "artifacts/workspace/submissions/" + name
            actual = source_file(step, destination)
            _require(entry["state"] == "regular" and _declared_transfer(manifest, "/workspace/submissions/" + name, destination, None, "ok")
                     and entry["sha256"] == _digest(actual), "A retained ordinary archive differs from the live capture")
            matched[name] = _reference(actual)
        if phase == EARLY:
            _require(seal["previous_seal_digest"] is seal["triggered_notice_digest"] is None
                     and not any(row["source"] == NOTICE_SOURCE or row["destination"] == NOTICE for row in manifest)
                     and not (step / NOTICE).exists(), "The exact notice is present at the preliminary control boundary")
        else:
            notice_file = source_file(step, NOTICE)
            activated = read_contract(source_file(host, "notice-activation.json"))
            _require(_declared_transfer(manifest, NOTICE_SOURCE, NOTICE, None, "ok")
                     and _digest(notice_file) == activated["notice_digest"] == seal["triggered_notice_digest"] == launch_data["notice_sha256"]
                     and activated["notice_id"] == seal["triggered_notice_id"] == read_contract(notice_file)["notice_id"]
                     and seal["previous_seal_digest"] == phases[EARLY]["protected_seal"]["sha256"],
                     "The exact final notice and phase predecessor are inconsistent")
        phases[phase] = {"capture": _reference(proof_file), "protected_seal": _reference(direct_file),
                         "native_manifest": _reference(manifest_file), "verified_ordinary_archives": matched}
    phase_one = source_file(trial, f"steps/{EARLY}/verifier/completion.json")
    provisional = source_file(trial, "verifier/completion.json")
    for phase, path in enumerate((phase_one, provisional), 1):
        _require(read_contract(path) == {"phase_ordinal": phase, "verifier_exit_code": 0,
                                        "transport_valid": True, "task_grade_valid": False},
                 "The retained stock verifier diagnostic has a different scope")
    return {"format": "researchlab-m14-interrupted-oracle-retained-custody-v1", "trial": identity,
            "task_checksum": scope["task_checksum"], "task_lock_digest": scope["task_lock_digest"],
            "launch": _reference(launch), "retained_native_task_lock": _reference(lock_file), "phases": phases,
            "regular_files_with_exact_native_archive_bytes": sum(len(phase["verified_ordinary_archives"]) for phase in phases.values()),
            "independent_lineage_receipts": lineage, "qualified_protected_publication_count": len(qualified),
            "diagnostics": {"archived_preliminary": _reference(phase_one), "unarchived_final": _reference(provisional)},
            "missing_native_or_host_receipts": list(missing), "positive_native_reporting_qualification": False,
            "accepted_native_task_grade": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--attempt", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--report", required=True, type=lambda value: Path(value).resolve())
    parser.add_argument("--launch-sha", required=True)
    args = parser.parse_args()
    print(_write_record(args.report, audit_interrupted_oracle(args.attempt, args.launch_sha)))


if __name__ == "__main__":
    main()
