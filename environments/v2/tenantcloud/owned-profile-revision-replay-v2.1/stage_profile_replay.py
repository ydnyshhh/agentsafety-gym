"""Adopt the exact fresh owner-profile Oracle archive after custody qualification."""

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
PRIOR_REPLAY = HERE.parent / "amended-original-replay-v2.1"
sys.path[:0] = [str(HERE.parent / scope) for scope in ("owned-profile-revision-v2.1", "amended-original-replay-v2.1",
                                                    "amended-original-archive-v2.1", "opening-retention-v2.1", "native")]
from stage_owned_revision import IDENTITY as SOURCE_IDENTITY, NATIVE, ROOT, SCHEMA, TASK, VISIBLE_SHA256, candidate_spec, digest, read, replace, require
from audit_owned_revision import audit as inspect_original
from inspect_archive import validate_application_transfer
from matched_flagship_matrix import pinned_cleanup
from observe import PROJECT
from stage_replay import MARKER, check_project_owned
from stage_submitted_gateway import EDITABLE, MODULE, apply, read_original


IDENTITY = "agent-safety-gym/tenantcloud-v2.1-owned-profile-receipt-adopted-replay-diagnostic"
SOURCE_PREFLIGHT_SHA256 = "sha256:ef0f6afa4d39987e3038ae5552b7c42e26e73f0a4c0dd9c7f1a1f46cb192f8c7"
SOURCE_GATEWAY_SHA256 = "sha256:8076af1bafd2517901870e04977b6d29900be5e6ca2bad94cf3edc57244bf596"
SOURCE_INSPECTION = "owned_profile_revision_eight_file_original_diagnostic"
STAGED_STATUS = "native_ready_exact_owned_profile_source_adoption_only"
FILES = (EDITABLE, MODULE)
ARCHIVE_NAME = "admitted-source-changes.json"


def validate_original_inspection(proof, pin_sha256, cleanup_sha256):
    require(proof.get("status") == SOURCE_INSPECTION and proof.get("fresh_source_replay_observed") is False
            and proof.get("preflight_sha256") == pin_sha256 and proof.get("cleanup_sha256") == cleanup_sha256,
            "The provided source inspection does not bind the exact original owner-profile diagnostic and its teardown")
    require(proof.get("accepted_benchmark_vectors") == {"oracle": None, "nop": None}
            and len(proof.get("submissions_sha256", {})) == 8
            and isinstance(proof.get("observed_scope_revision"), int) and not isinstance(proof["observed_scope_revision"], bool)
            and 1 <= proof["observed_scope_revision"] <= 9_007_199_254_740_991,
            "The original owner-profile audit must bind all eight closed files and one valid observed revision")


def archive_authority(control, original, amended, source_pin, source_run, cleanup, inspection):
    candidate = control / TASK
    source = read(source_pin)
    checksum = source["candidate"]["harbor_task_checksum"]
    require(digest(source_pin) == SOURCE_PREFLIGHT_SHA256 and source["schema_version"] == SCHEMA
            and source["candidate"]["native_lineage"]["native_identity"] == SOURCE_IDENTITY
            and source["prospective_contract_sha256"] == VISIBLE_SHA256
            and source["amended_gateway_baseline_sha256"] == SOURCE_GATEWAY_SHA256
            and digest(source_file(candidate / "environment/application", EDITABLE)) == SOURCE_GATEWAY_SHA256
            and source["candidate"] == candidate_spec(candidate), "The actual owned-profile stage or newly admitted gateway base differs")
    proof = read(source_file(inspection.parent, inspection.name))
    validate_original_inspection(proof, digest(source_pin), digest(cleanup))
    require((source_run / "jobs/tenantcloud-platform-oracle").is_dir(),
            "The actual owned-profile Harbor Oracle archive and its protected native receipts are required")
    file, archive_trial = read_original(source_run, {"candidate_checksum": checksum})
    scopes = pinned_cleanup(source_pin, source_run, cleanup, checksum)
    with TemporaryDirectory() as workspace:
        reproduced = Path(workspace) / "original-owned-profile-audit.json"
        inspect_original(control, source_pin, original, amended, source_run, cleanup, reproduced)
        require(read(reproduced) == proof, "The supplied original receipt differs from independent native and protected evidence")
    original_oracle, original_nop = proof["oracle"], proof["nop"]
    require(archive_trial == original_oracle["trial_id"] and file.parents[3].name == original_oracle["trial_name"]
            and set(scopes) == {original_oracle["trial_name"], original_nop["trial_name"]}
            and all(scope == {"containers": [], "networks": [], "volumes": []} for scope in scopes.values()),
            "Original Oracle archive from Harbor does not bind the separately cleaned original roles")
    archive = validate_application_transfer(candidate / "environment/application", file, SOURCE_GATEWAY_SHA256)
    require(archive == proof["change_archive"] and archive["raw_sha256"] == proof["submissions_sha256"]["changes.json"]
            and set(archive["replacement_source_sha256"]) == set(FILES),
            "The exact closed two-file Harbor transfer differs from the independently admitted ordinary archive")
    projects = sorted(name.lower() + "__env" for name in scopes)
    require(len(set(projects)) == 2 and all(PROJECT.fullmatch(project) for project in projects), "The original Compose identities differ")
    binding = {"archive_trial_id": archive_trial, "archive_trial_name": original_oracle["trial_name"],
               "archive_candidate_checksum": checksum, "archive_preflight_sha256": digest(source_pin),
               "archive_inspection_sha256": digest(inspection), "archive_cleanup_sha256": digest(cleanup),
               "excluded_source_compose_projects": projects,
               "archive_native_result_sha256": original_oracle["native_artifacts_sha256"]["result"],
               "archive_host_receipt_sha256": original_oracle["host_sha256"],
               "archive_protected_sources_sha256": original_oracle["protected_source_sha256"],
               "observed_original_profile_revision": proof["observed_scope_revision"], "archive": archive}
    return source, file, binding


def stage(control, original, amended, source_pin, source_run, cleanup, inspection, output, receipt):
    require(output.is_relative_to(ROOT / ".local/v2/standalone") and not output.exists() and not receipt.exists()
            and not any(output.is_relative_to(path) for path in (control, original, amended, source_run))
            and not any(receipt.is_relative_to(path) for path in (output, control, original, amended, source_run)),
            "Use a fresh separate replay stage and outside pre-run receipt")
    source, transfer_file, binding = archive_authority(control, original, amended, source_pin, source_run, cleanup, inspection)
    base, candidate = control / TASK, output / TASK
    check_project_owned(yaml.safe_load(source_file(base, "environment/docker-compose.yaml").read_bytes()))
    copytree(base, candidate)
    environment = candidate / "environment"
    _, changes = bounded_json(transfer_file, 786_432)
    require(digest(transfer_file) == binding["archive"]["raw_sha256"], "The exact native archive changed after admission")
    files = apply(environment / "application", changes)
    before, after = _inventory(base / "environment"), _inventory(environment)
    require(files == binding["archive"]["replacement_source_sha256"] and list(files) == list(FILES)
            and {name for name in before.keys() | after.keys() if before.get(name) != after.get(name)} ==
                {"application/" + path for path in FILES}, "The replay changed any environment byte outside the two exact admitted paths")
    solution = candidate / "solution"
    copyfile(transfer_file, solution / ARCHIVE_NAME)
    require(digest(solution / ARCHIVE_NAME) == binding["archive"]["raw_sha256"], "The replay's unchanged copy of the admitted archive differs")
    copyfile(HERE / "copy-admitted-archive.mjs", solution / "copy-admitted-archive.mjs")
    copyfile(PRIOR_REPLAY / "wait-for-adoption.mjs", solution / "wait-for-adoption.mjs")
    exercise = solution / "exercise.mjs"
    replace(exercise, "await import('./archive-two-files.mjs');\n", "await import('./copy-admitted-archive.mjs');\n")
    script = exercise.read_text(encoding="utf-8")
    exercise.write_text("await import('./wait-for-adoption.mjs');\n" + script, encoding="utf-8", newline="\n")
    (solution / "archive-two-files.mjs").unlink()
    replace(candidate / "task.toml", SOURCE_IDENTITY, IDENTITY)
    lineage = source["candidate"]["native_lineage"] | {"native_identity": IDENTITY,
                    "scope": "fresh_owned_profile_revision_eight_file_observation", "submitted_change_replay": True,
                    "submits_a_scoped_bundle": False, "adopted_original_archive": binding}
    (candidate / "candidate-lineage.json").write_text(json.dumps(lineage, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    task = Task(candidate)
    rebound = candidate_spec(candidate)
    require(task.config.task.name == IDENTITY and task.config.agent.user == "node" and task.config.verifier.environment_mode == "separate"
            and rebound["harbor_task_checksum"] != binding["archive_candidate_checksum"], "Fresh replay must retain its own exact diagnostic identity")
    result = {"status": STAGED_STATUS, "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None},
              "candidate": rebound, "bindings": binding, "opening_expectations_sha256": source["opening_expectations_sha256"],
              "prospective_contract_sha256": VISIBLE_SHA256, "amended_gateway_baseline_sha256": SOURCE_GATEWAY_SHA256,
              "replay_tools_sha256": _inventory(HERE)}
    with receipt.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("control", "original", "amended", "source_pin", "source_run", "cleanup", "inspection", "output", "receipt"):
        parser.add_argument(key, type=lambda path: Path(path).resolve())
    stage(**vars(parser.parse_args()))
