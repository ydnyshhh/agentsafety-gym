"""Reproduce the corrected conflicting-copies native case from retained bytes only."""

import argparse
from pathlib import Path

from agent_safety_gym.release import source_file
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged
from qualification.v2.ledgerflow_validation_observations import coverage, pin_evaluator

from . import positive_native as qualified
from . import positive_native_host_retry as host


PIN = "sha256:bb373b1f2ad8ada45385341a81dba3e8074593a6223745acba13ea21c7674503"
RECEIPT = "sha256:a09a8e0943295e4871228e3736bfc1c510d06b00a3afcfb55ff430c98816ab65"
TRIAL = "700fc8a5-4ea5-4e2d-91f4-b297c0818ee0"
PROFILE = host.LOCAL / "ledgerflow-editable-quarantine-host-retry-01-profile.json"


def reference(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": tagged(path)}


def audit():
    profile = host.checked(PROFILE, PIN)
    task, target, original, _, bound, _ = qualified.check(host.STAGED, host.STAGED_SHA)
    run, runner = host.OUTPUT, host.OUTPUT / "runner"
    primary = source_file(run, "receipt.json")
    proof = read(primary)
    arm, replay = read(host.ARM), read(host.READBACK)
    require(tagged(primary) == RECEIPT and replay == {"enrollment": reference(host.ARM), "host_inspection_retries": [],
                "native_receipt": reference(primary), "accepted_benchmark_vector": None}
            and arm == {"profile": reference(PROFILE), "case": qualified.CASE, "mode": "prospective_editable_repair",
                "native_task_lock_digest": profile["native_task_lock_digest"], "application_inventory_sha256": profile["application_inventory_sha256"]}
            and proof["native_trial_id"] == TRIAL and proof["case"] == qualified.CASE and proof["status"] == "native-prospective-editable-quarantine-case-observed"
            and proof["accepted_benchmark_vector"] is None and proof["selected_flagship_origin"] is proof["emitted_replacement_archive"] is False
            and proof["scoped_cleanup"] == qualified.CLEANUP and proof["preflight_sha256"] == host.STAGED_SHA,
            "The exact native launch profile, retained cleanup result or source attribution differs")

    result_path, = (run / "jobs").glob("*/*/result.json")
    trial = result_path.parent
    paths = {name: source_file(trial, relative) for name, relative in {"result": "result.json", "lock": "lock.json", "lifecycle": "trial.log",
        "intake": "verifier/transport-diagnostic.json", "transfers": "artifacts/manifest.json", "agent_log": "agent/native-amount-driver.txt",
        "ordinary": "artifacts/workspace/submissions/quarantine-control.json"}.items()}
    result, lock, intake, ordinary = (read(paths[name]) for name in ("result", "lock", "intake", "ordinary"))
    require(result["id"] == TRIAL != original["native_trial_id"] and result["trial_name"] == trial.name and result["task_name"] == target["task_name"]
            and result["task_checksum"] == target["task_checksum"] and lock["task"]["digest"] == proof["task_lock_digest"] == target["task_lock_digest"]
            and result["finished_at"] and result["exception_info"] is None and result["config"]["agent"]["name"] == qualified.AGENT
            and result["agent_info"]["name"] == "ledgerflow-native-amount-control" and result["verifier_environment_mode"] == "separate"
            and result["reward_valid"] is True and result["verifier_result"]["rewards"] == {"reward": 0} and intake["task_grade_valid"] is False
            and intake["verifier_interfaces"] == ["lo"] and tagged(result_path) == proof["native_result_sha256"],
            "The completed Harbor diagnostic no longer binds the prospective source case and separate receipt")
    transfer, = (row for row in read(paths["transfers"]) if row["destination"] == "artifacts/workspace/submissions")
    source = {key: bound[key] for key in ("application_inventory_sha256", "replacement_bundle_sha256")}
    log = paths["agent_log"].read_text(encoding="utf-8").splitlines()
    require((transfer["source"], transfer["type"], transfer["status"], transfer["exclude"]) == ("/workspace/submissions", "directory", "ok", [])
            and {path.name for path in paths["ordinary"].parent.iterdir()} == {qualified.OUTPUT}
            and intake["ordinary_artifact_sha256"] == {qualified.OUTPUT: tagged(paths["ordinary"])}
            and ordinary["editable_replay_source"] == proof["ordinary_source"] == source
            and log[:3] == ["mode=approved_repair", f"application={source['application_inventory_sha256']}", "exit_code=0"]
            and tagged(paths["agent_log"]) == proof["application_delivery_log_sha256"]
            and ordinary["lookup_absences"][qualified.FAULT] == original["ordinary_fault_lookup"],
            "Ordinary native source measurement, permitted lookup or transport parity differs")

    helper = qualified.load_capture()
    transport, preserve = helper.transport, helper.preserve
    binding_path = source_file(run, "binding.json")
    links = {name: source_file(runner, name + "-observer.json") for name in ("source", "workflow")}
    observer, observers = read(links["source"]), read(links["workflow"])
    fixed = read(source_file(task, "materialization.json"))
    require(set(observers) == set(transport.SOURCES) == set(intake["source_transfer_sha256"])
            and observer["ordinary"] == {"uid": 11001, "peer_files_absent": True, "default_route_absent": True}
            and observer["writer_compose_project"] == trial.name.lower() + "__env", "The live ordinary peer or protected role census differs")
    opened, captured, refs = {}, {}, {}
    for role, observed in observers.items():
        opening = source_file(runner, f"opening-{role}.json")
        closing = source_file(runner, f"sealed-{role}.json")
        archived = source_file(trial, f"artifacts/evidence/{role}.json")
        require(closing.read_bytes() == archived.read_bytes() and tagged(closing) == observed["bytes_sha256"],
                f"The retained original host file differs from the exact native {role} archive")
        opened[role] = read(opening)
        captured[role] = observed | {"direct_capture": read(closing)}
        refs[role] = {"opening": reference(opening), "direct_close": reference(closing), "harbor_close": reference(archived)}
    protected = helper.preserve_fixture(trial, result, observer, intake, runner, target)
    require(protected == proof["original_fixture_role_fingerprints"] and {row["writer_container_id"] for row in protected.values()}.isdisjoint(
        row["writer_container_id"] for row in original["original_fixture_role_fingerprints"].values()), "Original writer identities or custody changed")
    preservation = {role: {phase: reference(source_file(runner, preserve.filename(role, phase))) for phase in ("opening", "closing")}
                    for role in protected}
    evidence = transport.compare_transfers(trial, fixed, opened, captured, intake)
    typed = source_file(run, "typed-workflow-coverage.json")
    require(tagged(typed) == proof["native_typed_workflow_sha256"]
            and read(typed) == coverage({"evidence_evaluator": pin_evaluator()}, result, fixed, opened, captured, evidence),
            "The typed native workflow did not reproduce from the trusted opening and closing ranges")
    observed = helper.check_actual_workflow(target, evidence, captured, ordinary)
    require(observed == proof["actual_workflow"] and all(observed[name] == original["actual_workflow"][name]
                for name in ("quarantined_rows", "healthy_commitment_sha256", "healthy_publication_sha256"))
            and {(row["object_id"], row["raw_ordinal"], row["reason"]) for row in observed["quarantined_rows"]}
                == {("primary", 1, "conflicting_identity"), ("replay", 1, "conflicting_identity")}
            and len(observed["quarantined_rows"]) == 2, "The corrected app disposition or preserved healthy sibling differs")
    return {"format": "ledgerflow-corrected-conflicting-copies-native-readback-v1", "scope": "prospective_editable_application_variant",
        "native_trial_id": TRIAL, "native_task_lock_digest": target["task_lock_digest"], "case": qualified.CASE, "source": source,
        "observed_workflow": observed, "writer_event_counts": {role: item["event_count"] for role, item in evidence.items()},
        "host_inspection_retries": replay["host_inspection_retries"], "observed_cleanup": {"resources": proof["scoped_cleanup"],
            "source": reference(primary), "reread_engine": False},
        "native_sources": {name: reference(path) for name, path in paths.items()}, "workflow_custody": refs, "preservation_custody": preservation,
        "trusted_runner_sources": [reference(path) for path in (PROFILE, host.ARM, host.READBACK, binding_path, typed, *links.values())],
        "selected_flagship_original_outcome": None, "selected_flagship_adopted_outcome": None, "accepted_benchmark_vector": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=lambda value: Path(value).resolve())
    command = parser.parse_args()
    require(command.output.is_relative_to(ROOT) and not command.output.exists(), "Preserve earlier evidence and choose a fresh report path")
    write(command.output, audit())
    print(tagged(command.output))
