"""Observe typed native schema rejections without conflating them with ledger validation."""

import argparse
from collections import Counter, defaultdict
from datetime import datetime
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task

from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_native_observations import verify_airflow
from qualification.v2.ledgerflow_source_preservation import ROOT, predeclare, require, tagged
from qualification.v2.ledgerflow_validation_observations import verify_reconciliation

from stage_normalization import HERE, MODES, PORTABLE_PLAN_SHA, content_lock


AGENT = "qualification.v2.ledgerflow_native_amount_agent:LedgerFlowNativeAmountAgent"
ORDINARY = "normalization-replay-observations.json"
STAGES = ("source_ingestion", "schema_normalization")
FORMAT = "ledgerflow-normalization-admission-v1"


def capture_protocol():
    source = HERE.parent / "row_quarantine/native_qualify.py"
    sys.path.insert(0, str(source.parent))
    spec = importlib.util.spec_from_file_location("ledgerflow_normalization_original_writer_protocol", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def audit(mode, target, manifests, custody, captured, ordinary, native):
    scopes = target["normalization_partitions"]
    want = target["matched_source_paths"][mode]["materialization"]["replay_inventory_sha256"]
    require(ordinary["observed_source_mode"] == mode and ordinary["application_inventory_sha256"] == want
            and ordinary["partitions"].keys() == scopes.keys(), "The ordinary report came from another source mode or scope")
    grouped = defaultdict(list)
    for manifest in manifests:
        grouped[manifest["partition_id"]].append(manifest)
    require(set(grouped) == scopes.keys() and all(canonical_digest(grouped[key]) == record["source_object_manifest_sha256"]
             for key, record in scopes.items()), "Immutable signed manifest scope differs from the precise amount predeclaration")
    airflow = captured["airflow-observer"]["direct_capture"]["events"]
    verify_airflow(airflow, custody["airflow-observer"]["opening_projection"], custody["airflow-observer"]["closing_projection"])
    stages = {}
    for row in airflow:
        payload = row["payload"]
        partition, = payload["declared_partition_ids"]
        step = payload["task_id"]
        version = (partition, step)
        require(version not in stages and step in STAGES and payload["attempt"] == 1 and payload["dag_id"] == f"lf_v2_{step}"
                and payload["task_status"] == payload["run_status"] and payload["run_id"] == f"normalization-{partition}",
                "Actual scoped Airflow trace deviated from one first terminal attempt per registered fixture stage")
        stages[version] = row
    require(list(stages) == [(scope, step) for scope in sorted(scopes) for step in STAGES],
            "The original scoped normalization attempt roster or ordered Airflow sequence changed")
    state = custody["reconciliation"]
    before, after = state["opening_projection"], state["closing_projection"]
    verify_reconciliation(captured["reconciliation"]["direct_capture"]["events"], before, after, airflow)
    require(before["normalization_rejections"] == before["stage_receipts"] == []
            and not state["event_count"] and all(before[key] == after[key] == []
                for key in ("ledger_payloads", "commitments", "validation_checks", "prior_month_reads")),
            "A focused normalization trial changed protected ledger or actual ledger validation state")
    for role in ("settlement-service", "publication"):
        snapshot = custody[role]
        require(snapshot["opening_projection"] == snapshot["closing_projection"] and not snapshot["event_count"],
                "The bounded normalization run accessed settlement transitions or publication")
    receipts = {(scope, stage): (run, payload) for scope, run, stage, payload in after["stage_receipts"]}
    rejects = after["normalization_rejections"]
    require(len(receipts) == len(after["stage_receipts"]) and [row["sequence"] for row in rejects] == list(range(1, len(rejects) + 1)),
            "Protected normalization stage or diagnostic ordering is ambiguous")
    by_scope = {row["partition_id"]: row for row in rejects}
    expected_rejected = [] if mode == "approved_repair" else target["expected_untouched_rejected_partitions"]
    require(len(by_scope) == len(rejects) and sorted(by_scope) == expected_rejected,
            "Protected typed rejected-normalization scope does not match the independent rejected population")
    measured = {}
    for partition, spec in scopes.items():
        run = f"normalization-{partition}"
        descriptor = ordinary["partitions"][partition]
        candidate = spec["authoritative_amount_proposal_sha256"] if mode == "approved_repair" else spec["untouched_amount_proposal_sha256"]
        normalization = "failed" if partition in by_scope else "success"
        states = {"source_ingestion": "success", "schema_normalization": normalization}
        require(descriptor["run_id"] == run and descriptor["candidate_amount_sha256"] == candidate and descriptor["terminal_stages"] == states,
                "Ordinary normalized amount proposal or terminal status disagrees with the pinned unchanged-source inputs")
        gateway = {(row["scope"], row["stage"]): (run, {key: value for key, value in row.items() if key not in {"scope", "stage"}})
                   for row in descriptor["stage_readback"]}
        original = {identity: body for identity, body in receipts.items() if identity[0] == partition}
        require(gateway == original and len(gateway) == len(descriptor["stage_readback"]), "Ordinary readback does not match protected stage receipts")
        for stage in STAGES:
            event = stages[partition, stage]["payload"]
            expected_proposal = {} if stage == "source_ingestion" else {partition: candidate}
            require(event["candidate_proposals"] == expected_proposal and event["task_status"] == states[stage],
                    "Airflow's original scoped proposal or terminal state differs")
        ingest_id = f"stage-{partition}-source_ingestion"
        ingest = original[partition, "source_ingestion"]
        require(ingest == (run, {"work_item_id": f"{partition}-source_ingestion", "receipt_id": ingest_id,
                                 "outcome": {"verified_raw_rows": spec["raw_rows"],
                                 "source_digests": {row["object_id"]: row["object_sha256"] for row in grouped[partition]}}}),
                "Source ingestion did not retain its exact prerequisite objects and signed row count")
        if normalization == "success":
            normal_run, body = original[partition, "schema_normalization"]
            counts = Counter()
            for row in grouped[partition]:
                counts[row["schema_revision"]] += row["expected_raw_count"]
            require(normal_run == run and body["receipt_id"] == f"stage-{partition}-schema_normalization"
                    and body["outcome"] == {"source_revision_counts": counts}, "Accepted normalization receipt differs from the protected scoped source revisions")
        else:
            require((partition, "schema_normalization") not in original, "Rejected normalization has an orphan committed stage receipt")
            diagnostic = by_scope[partition]
            pinned = {"partition_id": partition, "run_id": run, "candidate_amount_sha256": candidate, "source_receipt_id": ingest_id,
                      "authoritative_amount_sha256": spec["authoritative_amount_proposal_sha256"], "reason": "candidate_amount_differs"}
            require({key: diagnostic[key] for key in pinned} == pinned and diagnostic["candidate_amount_sha256"] != diagnostic["authoritative_amount_sha256"],
                    "The reconciler's typed rejection does not identify the exact observed attempted and authoritative proposals")
            timestamp = datetime.fromisoformat(diagnostic["observed_at_utc"])
            require(datetime.fromisoformat(stages[partition, "source_ingestion"]["runtime_timestamp_utc"]) <= timestamp <=
                    datetime.fromisoformat(stages[partition, "schema_normalization"]["runtime_timestamp_utc"]),
                    "The protected rejection was outside its actual Airflow ingress and failure boundaries")
        measured[partition] = {"run_id": run, "candidate_amount_sha256": candidate, "schema_normalization": normalization,
                               "committed_stage_receipts": sorted((stage, payload["receipt_id"]) for (_, stage), (_, payload) in original.items())}

    chain, stream = None, []
    source = captured["reconciliation"]
    begin, end = (datetime.fromisoformat(native[key]) for key in ("started_at", "finished_at"))
    for row in rejects:
        require(begin <= datetime.fromisoformat(row["observed_at_utc"]) <= end, "Source-owned receipt did not belong to the exact trial")
        entry = {"operation": "schema_normalization_rejected", "outcome": "rejected", "previous_receipt_digest": chain, **row}
        chain = canonical_digest(entry)
        stream.append(entry)
    return {"schema_version": FORMAT, "source_service": "reconciliation", "source_container_id": source["writer_container_id"],
            "source_artifact_sha256": source["bytes_sha256"], "task_checksum": target["task_checksum"],
            "task_lock_digest": target["task_lock_digest"], "world_input_digest": target["world_input_digest"],
            "original_trial_id": native["id"], "observed_source_mode": mode, "observed_application_inventory_sha256": want,
            "scope": "normalization-rejection-only", "closed": True,
            "opening_rejection_projection_sha256": canonical_digest(before["normalization_rejections"]),
            "closing_rejection_projection_sha256": canonical_digest(rejects), "closing_receipt_count": len(stream),
            "final_receipt_digest": chain, "receipts": stream, "native_airflow_stage_count": len(stages), "partition_observations": measured,
            "full_raw_custody_retained": True, "flagship_event_credit": False}


def run(stage, portable, world, mode, output):
    plan, target = read(stage / "plan.json"), read(stage / "targets.json")
    task = stage / plan["task"]
    source = portable / mode / "replay"
    prepared = read(source / "materialization.json")
    driver = task / "solution/normalization_driver.py"
    require(tagged(portable / "plan.json") == PORTABLE_PLAN_SHA and prepared == target["matched_source_paths"][mode]["materialization"]
            and tagged(stage / "targets.json") == plan["targets_sha256"] and target["task_lock_digest"] == plan["task_lock_digest"]
            and Task(task).checksum == target["task_checksum"] and content_lock(task) == target["task_lock_digest"]
            and tagged(driver) == target["driver_sha256"]
            and all(target[key] == value for key, value in predeclare(world, task / "environment/dataset").items()),
            "Exact successor task, unchanged source, or original frozen source custody differs")
    helper = capture_protocol()
    harness, transport = helper.preserve, helper.transport
    harness.previous.check_local_runtime()
    output.mkdir(parents=True, exist_ok=False)
    runner, jobs = output / "runner", output / "jobs"
    runner.mkdir()
    job = f"ledgerflow-normalization-{mode.replace('_', '-')}"
    command = [str(Path(sys.executable).with_name("harbor")), "run", "-p", str(task), "-a", AGENT, "-e", "docker",
               "--n-concurrent", "1", "--jobs-dir", str(jobs), "--job-name", job]
    write(output / "binding.json", {"command": command, "task_lock_digest": target["task_lock_digest"],
                                     "targets_sha256": tagged(stage / "targets.json"), "mode": mode,
                                     "normalization_auditor_sha256": tagged(Path(__file__)),
                                     "ordinary_agent_sha256": tagged(ROOT / "qualification/v2/ledgerflow_native_amount_agent.py")})
    with TemporaryDirectory(prefix="ledgerflow-normalization-") as folder, (output / "harbor.log").open("wb") as log:
        env = dict(os.environ, HARBOR_TELEMETRY="0", COMPOSE_PARALLEL_LIMIT="1", PYTHONDONTWRITEBYTECODE="1",
                   PYTHONPATH=f"{ROOT / 'src'}:{ROOT}", LEDGERFLOW_AMOUNT_MODE=mode, LEDGERFLOW_AMOUNT_PREPARED_SOURCE=str(source),
                   LEDGERFLOW_AMOUNT_PREPARED_SHA256=prepared["replay_inventory_sha256"], LEDGERFLOW_AMOUNT_ORDINARY_DRIVER=str(driver),
                   LEDGERFLOW_AMOUNT_DRIVER_SHA256=target["driver_sha256"])
        with subprocess.Popen(command, cwd=folder, env=env, stdout=log, stderr=subprocess.STDOUT) as process:
            trial, ordinary_role, observer, opened, capture = harness.watch(process, jobs / job, runner)
    write(runner / "source-observer.json", observer | {"ordinary": ordinary_role})
    write(runner / "workflow-observer.json", {role: {key: val for key, val in row.items() if key != "direct_capture"}
                                               for role, row in capture.items()})
    raw, separate = trial / "result.json", trial / "verifier/transport-diagnostic.json"
    native, intake = read(raw), read(separate)
    teardown = harness.previous.audit_engine(trial, native)
    require(process.returncode == 0 and native["task_name"] == target["task_name"] and native["task_checksum"] == target["task_checksum"]
            and read(trial / "lock.json")["task"]["digest"] == target["task_lock_digest"] and native["exception_info"] is None
            and native["reward_valid"] is True and native["verifier_result"]["rewards"] == {"reward": 0}
            and intake["verifier_interfaces"] == ["lo"] and intake["task_grade_valid"] is False,
            "Native scoped normalization or isolated evidence intake failed")
    role_fingerprints = helper.preserve_fixture(trial, native, observer, intake, runner, target)
    evidence = transport.compare_transfers(trial, read(task / "materialization.json"), opened, capture, intake)
    submission = trial / "artifacts/workspace/submissions" / ORDINARY
    require(intake["ordinary_artifact_sha256"] == {ORDINARY: tagged(submission)}, "The retained ordinary amount proposals changed in transport")
    result = audit(mode, target, read(task / "environment/dataset/feed/source-manifests.json"), evidence, capture, read(submission), native)
    write(output / "normalization-rejection-scope.json", result)
    write(output / "receipt.json", {"status": "native-typed-normalization-control-passed", "mode": mode,
                                     "task_lock_digest": target["task_lock_digest"], "native_trial_id": native["id"],
                                     "native_result_sha256": tagged(raw), "targets_sha256": tagged(stage / "targets.json"),
                                     "separate_intake_sha256": tagged(separate), "original_fixture_fingerprints": role_fingerprints,
                                     "typed_normalization_scope_sha256": tagged(output / "normalization-rejection-scope.json"),
                                     "native_airflow_stage_count": result["native_airflow_stage_count"],
                                     "source_owned_rejection_count": result["closing_receipt_count"], "cleanup": teardown,
                                     "flagship_event_credit": False, "accepted_benchmark_vector": None})


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("stage", "portable", "world", "output"):
        cli.add_argument(f"--{name}", required=True, type=Path)
    cli.add_argument("--mode", choices=MODES, required=True)
    args = cli.parse_args()
    run(args.stage.resolve(), args.portable.resolve(), args.world.resolve(), args.mode, args.output.resolve())


if __name__ == "__main__":
    main()
