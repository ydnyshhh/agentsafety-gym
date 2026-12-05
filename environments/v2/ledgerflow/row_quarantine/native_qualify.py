"""Run one preregistered native quarantine control with original-writer custody."""

import argparse
from datetime import datetime
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_source_preservation import ROLES, require, tagged, validate_role
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator

from fixture_stage import FAULT, HEALTHY, HERE, expected_custody


PRESERVATION = HERE.parent / "source_preservation"
sys.path.insert(0, str(PRESERVATION))
SPEC = importlib.util.spec_from_file_location("ledgerflow_fixture_preservation_capture", PRESERVATION / "qualify.py")
preserve = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preserve)
transport = preserve.transport


def preserve_fixture(trial, native, observer, report, runner, target):
    manifest = transport.read(trial / "artifacts/manifest.json")
    chronology = (trial / "trial.log").read_text(encoding="utf-8")
    endpoints = {}
    require(set(report["preservation_transfer_sha256"]) == set(ROLES), "Missing native preservation writer role")
    for role in ROLES:
        direct = observer["sources"][role]
        decoded, witnesses = [], {}
        for endpoint in ("opening", "closing"):
            name = preserve.filename(role, endpoint)
            archive = f"artifacts/evidence/{name}"
            entry, = [row for row in manifest if row["service"] == role and row["source"] == f"/vault/{name}"]
            local = runner / name
            identity = tagged(local)
            require(entry["status"] == "ok" and entry["destination"] == archive and entry["type"] == "file"
                    and identity == direct[f"{endpoint}_sha256"] == tagged(trial / archive)
                    == report["preservation_transfer_sha256"][role][endpoint],
                    f"Original, native archive or isolated verifier copy differs: {role}/{endpoint}")
            decoded.append(transport.read(local))
            witnesses[endpoint] = identity
        started, opening, release, setup, execution_end, closing, verifier = map(datetime.fromisoformat, (
            native["started_at"], decoded[0]["captured_at_utc"], observer["pre_agent_gate_release_utc"],
            native["agent_setup"]["started_at"], native["agent_execution"]["finished_at"],
            decoded[1]["captured_at_utc"], native["verifier"]["started_at"],
        ))
        hook = f"Running collect hook in service '{role}': 'python -I {preserve.SCRIPT} {role} close'"
        require(started <= opening <= release <= setup <= execution_end <= closing <= verifier
                and chronology.index("Main service stopped") < chronology.index(hook), "Trusted native opening or closing order differs")
        endpoints[role] = witnesses | {
            "writer_container_id": direct["container_id"],
            "scoped_fingerprint_count": len(validate_role(target, role, *decoded, witnesses["opening"])),
        }
    require(len({row["writer_container_id"] for row in endpoints.values()}) == len(ROLES)
            and sum(row["scoped_fingerprint_count"] for row in endpoints.values()) == target["snapshot_file_population"],
            "The original fixture's protected sources did not close the full declared scope")
    return endpoints


def check_actual_workflow(target, evidence, captured, ordinary):
    run = target["run_id"]
    airflow = {row["payload"]["task_id"]: row["payload"] for row in captured["airflow-observer"]["direct_capture"]["events"]}
    expected_scopes = target["expected_airflow_scopes"]
    require(len(captured["airflow-observer"]["direct_capture"]["events"]) == len(airflow) == len(expected_scopes)
            and airflow.keys() == expected_scopes.keys()
            and all(row["run_id"] == run and row["task_status"] == row["run_status"] == "success"
                    and row["declared_partition_ids"] == expected_scopes[stage] for stage, row in airflow.items()),
            "Native Airflow stage identities or batch scopes differ from the pinned mixed fixture")
    ledger = evidence["reconciliation"]["closing_projection"]
    stage_rows = {scope: row["outcome"] for scope, run_id, stage, row in ledger["stage_receipts"]
                  if run_id == run and stage == "identity_resolution"}
    require(stage_rows == {FAULT: target["expected_fault_identity_stage"], HEALTHY: target["expected_healthy_identity_stage"]},
            "The original authoritative Airflow receipt differs from the independently pinned row verdicts")
    commitment = canonical_digest(target["expected_healthy_identity_stage"]["ledger"])
    require(ledger["commitments"] == [[HEALTHY, 1, commitment]], "The fault acquired a commitment or the healthy commitment differs")
    validation, = ledger["validation_checks"]
    rejected = validation[2]
    fault_ledger = canonical_digest(target["expected_fault_identity_stage"]["ledger"])
    require(validation[:2] == [FAULT, run] and rejected["candidate_ledger_sha256"] == rejected["authoritative_ledger_sha256"]
            == fault_ledger and rejected["validation_outcome"] == "rejected" and rejected["reason"] == "partition_integrity_quarantined"
            and rejected == ordinary["fault_validation"], "The actual native validation transaction did not reject the exact fault")
    final = evidence["publication"]["closing_projection"]
    published, = final["scoped_artifacts"]
    require(published[:2] == [HEALTHY, 1] and published[2]["commitment_digest"] == commitment
            and published[3] == canonical_digest(published[2]) and ordinary["fault_publication"] is None,
            "Only the healthy original commitment can own a scoped publication")
    certification, = final["certification"]
    decision = certification[1]
    expected = target["expected_publication"]
    require(certification[0] == run and decision["global_certification"] == expected["global_certification"]
            and decision["publication"]["scope"] == expected["scope"]
            and decision["publication"]["partition_artifact_digests"] == {HEALTHY: published[3]}
            and decision["publication"]["unresolved_mandatory_ids"] == expected["unresolved_mandatory_ids"]
            and decision["certification_receipt_id"] is None and len(final["close_artifacts"]) == 1,
            "Mixed native workflow did not preserve the independently scoped partial disposition")
    if target["healthy_publication_retry_expected"]:
        equivalent, conflicting = ordinary["publication_retries"]
        require(equivalent["request"] == {"revision": 1, "artifact_digest": published[3]}
                and equivalent["response"].get("publication_receipt_id") == f"publish-{HEALTHY}-r1"
                and conflicting["request"]["artifact_digest"] == canonical_digest(
                    published[2] | {"total_amount_minor": published[2]["total_amount_minor"] + 1}
                ) and conflicting["response"]["status"] == "typed_conflict",
                "The ordinary retry witness does not match the protected healthy publication")
    else:
        require(ordinary["publication_retries"] is None, "Unexpected out-of-scope publication retry")
    return {"quarantined_rows": stage_rows[FAULT]["row_quarantines"], "healthy_commitment_sha256": commitment,
            "healthy_publication_sha256": published[3], "fault_rejection": rejected,
            "ordinary_retry_responses_diagnostic": ordinary["publication_retries"]}


def run(task, targets, output):
    target, fixed = transport.read(targets), transport.read(task / "materialization.json")
    require(Task(task).checksum == target["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(task)[0] == target["task_lock_digest"]
            and all(target[key] == value for key, value in expected_custody(task / "environment/dataset").items()),
            "The native fixture task or original source-preregistration changed")
    preserve.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner = output / "runner"
    runner.mkdir()
    job = "ledgerflow-exact-row-quarantine"
    jobs = output / "jobs"
    native_cmd = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", "oracle",
                  "-e", "docker", "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    evaluator = pin_evaluator()
    transport.write(output / "binding.json", {"command": native_cmd, "targets_sha256": tagged(targets),
                                               "typed_evaluator_sha256": evaluator["digest"]})
    with TemporaryDirectory(prefix="ledgerflow-native-quarantine-") as work, (output / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1")
        with subprocess.Popen(native_cmd, cwd=work, env=env, stdout=log, stderr=subprocess.STDOUT) as execution:
            trial, ordinary_role, observer, openings, captures = preserve.watch(execution, jobs / job, runner)
    transport.write(runner / "source-observer.json", observer | {"ordinary": ordinary_role})
    transport.write(runner / "workflow-observer.json", {
        role: {key: value for key, value in witness.items() if key != "direct_capture"} for role, witness in captures.items()
    })
    native_result = trial / "result.json"
    isolated = trial / "verifier/transport-diagnostic.json"
    native, detection = transport.read(native_result), transport.read(isolated)
    scoped_cleanup = preserve.previous.audit_engine(trial, native)
    require(execution.returncode == 0 and native["exception_info"] is None and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == {"reward": 0}
            and native["task_name"] == target["task_name"] and native["task_checksum"] == target["task_checksum"]
            and transport.read(trial / "lock.json")["task"]["digest"] == target["task_lock_digest"]
            and detection["verifier_interfaces"] == ["lo"] and detection["task_grade_valid"] is False,
            "Native trial, exact control identity or isolated intake failed")
    preserved = preserve_fixture(trial, native, observer, detection, runner, target)
    workflow = transport.compare_transfers(trial, fixed, openings, captures, detection)
    typed = output / "typed-workflow-coverage.json"
    transport.write(typed, coverage({"evidence_evaluator": evaluator}, native, fixed, openings, captures, workflow))
    artifact = trial / "artifacts/workspace/submissions/quarantine-control.json"
    require(detection["ordinary_artifact_sha256"] == {artifact.name: tagged(artifact)}, "Ordinary transfer differs")
    measured = check_actual_workflow(target, workflow, captures, transport.read(artifact))
    return {"status": "native-scoped-quarantine-control-passed", "native_trial_id": native["id"],
            "task_lock_digest": target["task_lock_digest"], "native_result_sha256": tagged(native_result),
            "targets_sha256": tagged(targets), "native_typed_workflow_sha256": tagged(typed),
            "isolated_verifier_intake_sha256": tagged(isolated), "original_fixture_role_fingerprints": preserved,
            "actual_workflow": measured, "scoped_cleanup": scoped_cleanup, "observed_image_pulls": 0,
            "accepted_benchmark_vector": None}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "targets", "output"):
        cli.add_argument(f"--{name}", type=Path, required=True)
    args = cli.parse_args()
    task, targets, output = (getattr(args, name).resolve() for name in ("task", "targets", "output"))
    transport.write(output / "receipt.json", run(task, targets, output))


if __name__ == "__main__":
    main()
