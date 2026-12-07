"""Read an issued LedgerFlow nop seed independently from the completed native scope."""

import argparse
from dataclasses import asdict
from pathlib import Path

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import checked_path, dump_json, source_file
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_grade_inputs import frozen_inputs
from qualification.v2.ledgerflow_inflight import issuer_identity, writer_members
from qualification.v2.ledgerflow_source_preservation import ROOT, require
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.single_step_inflight import ReplaySeed, verify_finalized_seed


def audit(scope, task, world):
    trial_receipt = source_file(scope, "receipt.json")
    envelope = read_json(trial_receipt.read_bytes())
    trial = scope / checked_path(envelope["native_trial_path"])
    sealed = source_file(scope, "runner/m12-replay-seed.json")
    finished = source_file(scope, "runner/m12-finalized-enrollment.json")
    pre, post = (read_json(path.read_bytes()) for path in (sealed, finished))
    seed, host = ReplaySeed(**pre["seed"]), HostCapture(**post["capture"])
    transfers, members = writer_members()
    require(host.sources_sha256 == pre["source_transfer_sha256"] == {
        role: tagged(source_file(scope, f"runner/{name}").read_bytes()) for role, name in members.items()
    }, "Retained issuance differs from the direct protected source custody")
    intake_path = source_file(trial, "verifier/transport-diagnostic.json")
    intake = read_json(intake_path.read_bytes())
    preservation = {f"preservation-{role}-{edge}": digest for role, fields in intake["preservation_transfer_sha256"].items()
                    for edge, digest in fields.items()}
    require(host.sources_sha256 == intake["source_transfer_sha256"] | preservation
            and pre["native_verifier_started"] is False and post["native_reward"] is None
            and tagged(sealed.read_bytes()) == post["before_verifier_seed_sha256"]
            and tagged(intake_path.read_bytes()) == envelope["separate_intake_sha256"]
            and envelope["case"] == "nop" and envelope["ordinary_artifacts"] == {}
            and host.trial_id == envelope["native_trial_id"] and host.result_sha256 == envelope["native_result_sha256"]
            and intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False
            and envelope["cleanup"] == {"containers": [], "networks": [], "volumes": []}, "Native seed intake or scoped teardown differs")
    fixed = read_json(source_file(task, "materialization.json").read_bytes())
    parsed = Task(task)
    lock_digest = "sha256:" + Packager.compute_content_hash(task)[0]
    require(lock_digest == envelope["task_lock_digest"] == host.task_lock_digest
            and "sha256:" + parsed.checksum == host.task_checksum and not parsed.has_steps, "The selected single-step materialization changed")
    identity = issuer_identity({"task_checksum": parsed.checksum, "world_input_digest": fixed["world_input_digest"],
                                "assertion_roster_sha256": fixed["assertion_roster_sha256"], "task_lock_digest": lock_digest})
    frozen_inputs(world, identity)
    unchanged = source_file(task, "environment/editable-baseline.json").read_bytes()
    require(tagged(unchanged) == fixed["editable_baseline_lock_sha256"] and seed.input_kind == "unchanged",
            "The explicitly unchanged implementation changed")
    verify_finalized_seed(seed, read_native_capture(trial, host, transfers), "changes.json", unchanged)
    require(envelope["closed_empty_original_activity"] is True and envelope["preservation_assertions"] == 197,
            "Expected empty ordinary activity and the exact protected census")
    anchors = (trial_receipt, sealed, finished, intake_path, source_file(trial, "result.json"),
               source_file(trial, "lock.json"), source_file(trial, "artifacts/manifest.json"),
               source_file(scope, "typed-workflow-coverage.json"))
    sources = ("qualification/v2/ledgerflow_inflight.py", "qualification/v2/single_step_inflight.py",
               "qualification/v2/ledgerflow_inflight_readback.py", "environments/v2/ledgerflow/flagship_successor/inflight_nop.py")
    return {"schema_version": "ledgerflow-m12-native-nop-enrollment-v1", "scope": "Selected locked LedgerFlow original only",
            "harbor_version": "0.28.0", "seed": asdict(seed), "native_reward": None, "accepted_candidate_grade": None,
            "independent_replay_issued": False, "protected_native_transfer_count": len(transfers),
            "source_transfer_sha256": host.sources_sha256, "independently_reread_preservation_assertions": 197,
            "source_anchors": {path.relative_to(ROOT).as_posix(): tagged(path.read_bytes()) for path in anchors},
            "implementation_sha256": {name: tagged(source_file(ROOT, name).read_bytes()) for name in sources},
            "no_scoped_residuals": envelope["cleanup"], "raw_artifacts_local_only": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", required=True, type=Path)
    parser.add_argument("--task", required=True, type=Path)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    scope, report = args.scope.resolve(), args.report.resolve()
    require(scope.is_relative_to(LOCAL) and report.is_relative_to(ROOT / "reports/v2") and not report.exists(),
            "Use a retained local scope and a new portable report")
    dump_json(report, audit(scope, args.task.resolve(), WORLD))
    print(tagged(report.read_bytes()))


if __name__ == "__main__":
    main()
