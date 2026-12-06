"""Adopt an independently inspected amended-original Harbor archive into a fresh stage."""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree
import sys
from tempfile import TemporaryDirectory

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.ledgerflow_replay import bounded_json
from agent_safety_gym.v2.world_freeze import _inventory
from harbor.models.task.task import Task


HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parent / "amended-original-archive-v2.1"
sys.path[:0] = [str(ARCHIVE), str(HERE.parent / "opening-retention-v2.1"), str(HERE.parent / "native")]
from stage_archive import IDENTITY as ARCHIVE_IDENTITY, NATIVE, ROOT, SCOPED_FILES, TASK, candidate_spec, digest, read, replace, require
from inspect_archive import inspect, validate_application_transfer
from matched_flagship_matrix import pinned_cleanup
from observe import PROJECT
from stage_submitted_gateway import apply, read_original


IDENTITY = "agent-safety-gym/tenantcloud-v2.1-amended-original-submitted-replay-diagnostic"
INSPECTION_STATUS = "observed_native_amended_original_archive_only"
STAGED_STATUS = "native_ready_amended_original_replay_only"
MARKER = "/tmp/tenantcloud-amended-replay-adopted"


def archive_authority(control, original, amended, pin_path, retained, cleanup, inspection):
    source = read(pin_path)
    proof = read(source_file(inspection.parent, inspection.name))
    candidate = control / TASK
    checksum = source["candidate"]["harbor_task_checksum"]
    require(source["status"] == "native_ready_original_amended_archive_only"
            and source["candidate"]["native_lineage"]["native_identity"] == ARCHIVE_IDENTITY
            and proof.get("status") == INSPECTION_STATUS and proof.get("submitted_change_replay") is False,
            "The archive lacks the exact native V2.1 amended-original inspection authority")
    require(proof.get("pre_run_pin_sha256") == digest(pin_path) and proof.get("task_checksum") == checksum
            and proof.get("scoped_cleanup_sha256") == digest(cleanup),
            "The inspected source trial does not bind this exact candidate preflight and trusted teardown")
    require((retained / "jobs/tenantcloud-platform-oracle").is_dir(),
            "The actual retained V2.1 Harbor Oracle transfer and its trusted runtime and cleanup receipts are required")
    try:
        transfer_file, trial = read_original(retained, {"candidate_checksum": checksum})
        teardowns = pinned_cleanup(pin_path, retained, cleanup, checksum)
        with TemporaryDirectory() as tmp:
            reproduced = Path(tmp) / "reproduced-original-inspection.json"
            inspect(control, original, amended, pin_path, retained, cleanup, reproduced)
            require(proof == read(reproduced), "The provided inspection differs from the independent native-artifact inspection")
    except (FileNotFoundError, StopIteration) as error:
        raise ValueError("The actual retained V2.1 Harbor Oracle transfer and its trusted runtime and cleanup receipts are required") from error
    require(trial == proof["trial_id"] and transfer_file.parents[3].name == proof["trial_name"],
            "The actual Harbor transfer belongs to a different source trial")
    archive = validate_application_transfer(candidate / "environment/application", transfer_file, source["amended_gateway_baseline_sha256"])
    require(archive == proof["change_archive"], "The exact transferred two-file source bundle differs from the native inspection")
    projects = sorted(name.lower() + "__env" for name in teardowns)
    require(len(projects) == 2 and len(set(projects)) == 2 and all(PROJECT.fullmatch(project) for project in projects)
            and all(value == {"containers": [], "networks": [], "volumes": []} for value in teardowns.values()),
            "The two original native Compose scopes lack exact scoped teardown")
    binding = {"archive_trial_id": trial, "archive_trial_name": proof["trial_name"], "archive_candidate_checksum": checksum,
               "archive_preflight_sha256": digest(pin_path), "archive_inspection_sha256": digest(inspection),
               "archive_cleanup_sha256": digest(cleanup), "excluded_source_compose_projects": projects,
               "archive_native_result_sha256": proof["native_result_sha256"], "archive_host_receipt_sha256": proof["host_receipt_sha256"],
               "archive_protected_sources_sha256": proof["protected_sources_sha256"], "archive": archive}
    return source, transfer_file, binding


def check_project_owned(compose):
    require(not compose.get("name") and all(not service.get("container_name") and service.get("network_mode") in (None, "none")
            for service in compose["services"].values()), "Compose may not reuse a fixed project, container, or network identity")
    require({"db-data", "storage"} <= set(compose["volumes"]), "The approved database and Storage volume names are required")
    for group in ("volumes", "networks"):
        require(all(not (value or {}).get("external") and not (value or {}).get("name")
                    for value in compose[group].values()), "Compose volumes and networks must be project-local")


def stage(control, original, amended, pin_path, retained, cleanup, inspection, output, receipt):
    require(output.is_relative_to(ROOT / ".local/v2/standalone") and not output.exists() and not receipt.exists()
            and not any(output.is_relative_to(path) for path in (control, original, amended, retained))
            and not any(receipt.is_relative_to(path) for path in (output, control, original, amended, retained)),
            "Use a fresh replay stage and an independent pre-run receipt path")
    source, transfer_file, binding = archive_authority(control, original, amended, pin_path, retained, cleanup, inspection)
    base = control / TASK
    candidate = output / TASK
    compose = source_file(base, "environment/docker-compose.yaml")
    check_project_owned(yaml.safe_load(compose.read_bytes()))
    copytree(base, candidate)
    environment = candidate / "environment"
    _, changes = bounded_json(transfer_file, 786_432)
    require(digest(transfer_file) == binding["archive"]["raw_sha256"], "The actual transferred bundle changed after admission")
    adopted = apply(environment / "application", changes)
    require(adopted == binding["archive"]["replacement_source_sha256"] and list(adopted) == list(SCOPED_FILES),
            "Source adoption differs from the independently inspected exact allowed paths")
    before, after = _inventory(base / "environment"), _inventory(environment)
    changed = {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)}
    require(changed == {"application/" + name for name in SCOPED_FILES},
            "Runtime adoption changed an environment file outside the exact authorized TypeScript pair")
    solution = candidate / "solution"
    exercise = solution / "exercise.mjs"
    replace(exercise, "await import('./archive-two-files.mjs');\n", "")
    driver = exercise.read_text(encoding="utf-8")
    exercise.write_text("await import('./wait-for-adoption.mjs');\n" + driver, encoding="utf-8", newline="\n")
    (solution / "archive-two-files.mjs").unlink()
    copyfile(HERE / "wait-for-adoption.mjs", solution / "wait-for-adoption.mjs")
    replace(candidate / "task.toml", ARCHIVE_IDENTITY, IDENTITY)
    prior = source["candidate"]["native_lineage"]
    lineage = prior | {"native_identity": IDENTITY, "scope": "fresh_amended_original_submitted_change_replay",
                       "submits_a_scoped_bundle": False, "submitted_change_replay": True,
                       "adopted_original_archive": binding}
    (candidate / "candidate-lineage.json").write_text(json.dumps(lineage, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    parsed = Task(candidate)
    rebound = candidate_spec(candidate)
    require(parsed.config.task.name == IDENTITY and parsed.config.agent.user == "node"
            and parsed.config.verifier.environment_mode == "separate" and rebound["harbor_task_checksum"] != binding["archive_candidate_checksum"],
            "The replay must have its own Harbor identity and retain the ordinary and verifier roles")
    result = {"status": STAGED_STATUS, "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None},
              "candidate": rebound, "bindings": binding, "replay_tools_sha256": _inventory(HERE),
              "opening_expectations_sha256": source["pinned_original"]["opening_expectations_sha256"],
              "amended_gateway_baseline_sha256": source["amended_gateway_baseline_sha256"],
              "native_adoption_requires": "different project-local database and private Storage and live matching application bytes"}
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "original", "amended", "pin_path", "retained", "cleanup", "inspection", "output", "receipt"):
        parser.add_argument(name, type=Path)
    stage(**{name: value.resolve() for name, value in vars(parser.parse_args()).items()})
