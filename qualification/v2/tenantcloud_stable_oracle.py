"""Bind the stable report treatment to the exact adopted native Oracle."""

import argparse
import asyncio
from dataclasses import asdict
import os
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import tenantcloud_stable_companion as stable, tenantcloud_stable_native as native
from qualification.v2.single_step_evidence import read_json, tagged
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, frozen_json


IDENTITY = "agent-safety-gym/tenantcloud-v2.1-selected-oracle-stable-matrix-diagnostic"
ORIGINAL = stable.LOCAL / "tenantcloud-submitted-migration-native-original-v21-01"
ADOPTED = stable.LOCAL / "tenantcloud-submitted-migration-native-adopted-v21-01"
ADOPTED_STAGE = stable.LOCAL / "standalone/tenantcloud-submitted-migration-native-replay-v21-01"
ADOPTED_PIN = stable.LOCAL / "tenantcloud-submitted-migration-native-replay-v21-01-pin.json"
ADOPTED_REPORT = stable.ROOT / "reports/v2/tenantcloud-submitted-migration-native-adopted-v21-01.json"
ADOPTED_PIN_SHA = "sha256:8e39d7825bbdf19b349ea95de4a4f91ebca40ed389fc374d68be3665d57020c1"
ADOPTED_REPORT_SHA = "sha256:744b05d1ee0c606af39f69c8af34fd169e32a43d33c35e6ea72519a5cc618348"
DRIVER_PIN_SHA = "sha256:9680b6be5aa443a75ef4a6bbcdbfadde5d69a40834612a47f6d55a8eb94cce7d"
NATIVE_TOOLS = stable.ROOT / "environments/v2/tenantcloud/submitted-report-migration-v2.1"


def reenroll_adoption(auditor):
    """Rerun the historical custody audit against the original and adopted bytes."""
    report = frozen_json(ADOPTED_REPORT, ADOPTED_REPORT_SHA)
    pin = frozen_json(ADOPTED_PIN, ADOPTED_PIN_SHA)
    with TemporaryDirectory(prefix="tc-oracle-stable-parent-") as temp:
        measured = Path(temp) / "adopted.json"
        auditor.audit(pin["integration_plan_sha256"], ORIGINAL,
                      ORIGINAL.with_name(ORIGINAL.name + "-cleanup.json"),
                      ORIGINAL.with_name(ORIGINAL.name + "-admitted.json"),
                      ADOPTED_STAGE, ADOPTED_PIN, ADOPTED, measured)
        if read_json(measured.read_bytes()) != report:
            raise ValueError("The admitted adopted Oracle could not be reproduced from its exact native archives")
    return report, pin


def _replacements(base, pin, report, spec):
    candidate, binding = pin["candidate"], pin["bindings"]
    lineage = read_json(source_file(base, "candidate-lineage.json").read_bytes())
    world, = (item for item in frozen_json(FREEZE, FREEZE_SHA)["worlds"]
              if item["world_spec_digest"] == lineage["world_spec_digest"])
    files, treatment, treatment_digest = stable.stable_treatment(candidate, base, world["world_input_digest"],
                                                                 spec, DRIVER_PIN_SHA)
    adopted = report["adopted"]
    if adopted["compose_project"] in binding["excluded_projects"] or adopted["trial_id"] in (
            binding["original_trial_id"], binding["nop_trial_id"]):
        raise ValueError("The admitted adopted Oracle must have an independent runtime scope")
    original = frozen_json(stable.ROOT / "reports/v2/tenantcloud-submitted-migration-native-original-v21-01.json",
                           "sha256:ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0")
    if (original["original"]["trial_id"] != binding["original_trial_id"]
            or original["authorized_archive"]["sha256"] != binding["actual_archive_sha256"]):
        raise ValueError("The adopted runtime is not attributable to the admitted Oracle archive")
    ancestry = {
        "original_trial_id": binding["original_trial_id"],
        "original_world_input_digest": world["world_input_digest"],
        "original_native_result_sha256": original["original"]["native_artifacts_sha256"]["result"],
        "original_task_lock_digest": original["source_task_lock_digest"],
        "original_input_sha256": binding["actual_archive_sha256"],
        "adopted_trial_id": adopted["trial_id"],
        "adopted_project": adopted["compose_project"],
        "adopted_task_lock_digest": report["candidate_lock"],
        "adopted_native_result_sha256": adopted["native_artifacts_sha256"]["result"],
        "adoption_report_sha256": ADOPTED_REPORT_SHA,
    }
    lineage.update({"native_identity": IDENTITY, "condition_id": treatment.condition_id,
                    "world_spec_digest": treatment.digest(), "world_input_digest": treatment_digest,
                    "implicates_only_named_stable_report_matrix": True,
                    "stable_child_of_selected_native_oracle": ancestry})
    task_toml = source_file(base, "task.toml").read_text(encoding="utf-8")
    parent_name = "agent-safety-gym/tenantcloud-v2.1-fresh-submitted-report-migration-replay-diagnostic"
    if task_toml.count(parent_name) != 1:
        raise ValueError("The adopted task identity differs from its checked native pin")
    changes = files | {"task.toml": task_toml.replace(parent_name, IDENTITY).encode(),
                       "candidate-lineage.json": stable._json(lineage)}
    return changes, treatment, treatment_digest, ancestry


def stage(auditor, spec, output, proof, *, check=False):
    if output.parent != stable.LOCAL / "standalone" or proof.parent != stable.LOCAL:
        raise ValueError("Use detached native staging and proof paths")
    if not check and (output.exists() or proof.exists()):
        raise ValueError("Use a fresh native stage and detached proof")
    report, pin = reenroll_adoption(auditor)
    base, task = ADOPTED_STAGE / stable.TASK, output / stable.TASK
    selected = pin["candidate"]["file_sha256"]
    changes, treatment, world_digest, ancestry = _replacements(base, pin, report, spec)
    if not check:
        copytree(base, task)
        for name, raw in changes.items():
            (task / name).write_bytes(raw)
    actual = stable._inventory(task)
    replacements = {name: tagged(raw) for name, raw in changes.items()}
    if actual != selected | replacements:
        raise ValueError("The stable adoption changed unexpected native task files")
    application = {name: sha for name, sha in selected.items() if name.startswith("environment/application/")}
    expected_adopted = pin["bindings"]["exact_running_application_sha256"]
    if any(application.get("environment/application/" + name) != sha for name, sha in expected_adopted.items()):
        raise ValueError("The stable application does not preserve the adopted source bytes")
    checksum, lock = "sha256:" + Task(task).checksum, "sha256:" + Packager.compute_content_hash(task)[0]
    if checksum == pin["candidate"]["harbor_task_checksum"] or lock in (
            ancestry["adopted_task_lock_digest"], ancestry["original_task_lock_digest"]):
        raise ValueError("The stable companion needs a distinct native identity")
    result = {
        "schema_version": "tenantcloud-selected-oracle-stable-companion-plan-v1", "native_name": IDENTITY,
        "scope": "offline native stage", "task_checksum": checksum, "task_lock_digest": lock,
        "variant_world_spec": asdict(treatment), "variant_world_spec_digest": treatment.digest(),
        "variant_world_input_digest": world_digest, "ancestry": ancestry, "application_sha256": application,
        "authorized_driver_plan_sha256": DRIVER_PIN_SHA, "adopted_pin_sha256": ADOPTED_PIN_SHA,
        "replacements_sha256": replacements, "candidate_inventory_sha256": canonical_digest(actual),
    }
    if check:
        if proof.read_bytes() != stable._json(result):
            raise ValueError("The held stage does not independently reproduce")
    else:
        with proof.open("xb") as stream:
            stream.write(stable._json(result))
    return task, result, report, pin


def adopted_callbacks(runner, report, pin, task, results, *, exclude_projects=(), exclude_trials=()):
    binding = pin["bindings"]
    adopted = report["adopted"]
    binding = binding | {"excluded_projects": [*binding["excluded_projects"], adopted["compose_project"], *exclude_projects],
                         "excluded_volumes": binding["excluded_volumes"] + list(
                             adopted["role_boundaries"]["project_local_volumes"].values())}
    replay = runner.Replay(results, task, {"bindings": binding}, pin["candidate"], ADOPTED_PIN)

    def before(project, trial_id):
        if project in binding["excluded_projects"] or trial_id in (binding["original_trial_id"],
                                                                  binding["nop_trial_id"], adopted["trial_id"], *exclude_trials):
            raise ValueError("A stable child cannot reuse an original or adopted runtime identity")
        replay.witness_opening(project, trial_id)

    def after(project, trial_id):
        raw = runner.read_direct(project, runner.ROLE, runner.ROLE_USER, runner.PROOF)
        if (replay.opening["trial_id"], replay.opening["project"]) != (trial_id, project) or raw != source_file(
                results, "migration-opening.raw.json").read_bytes():
            raise ValueError("The adopted migration changed during the stable replay")
        runner.keep(results / "migration-closing.raw.json", raw)

    return before, after


async def run(runner, auditor, spec, output, proof, results, expectations):
    task, _, report, pin = stage(auditor, spec, output, proof, check=True)
    before, after = adopted_callbacks(runner, report, pin, task, results)
    await native.run_staged(runner, proof.read_bytes(), task, results, expectations,
                            adopted_opening=before, adopted_closing=after)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check", "run"))
    for name in ("spec", "output", "proof"):
        cli.add_argument(name, type=lambda path: Path(path).resolve())
    cli.add_argument("--results", type=lambda path: Path(path).resolve())
    cli.add_argument("--expectations", type=lambda path: Path(path).resolve())
    args = cli.parse_args()
    sys.path.insert(0, str(NATIVE_TOOLS))
    import audit_native_replay as auditor
    import run_native_replay as runner

    if args.action == "run":
        os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        asyncio.run(run(runner, auditor, args.spec, args.output, args.proof, args.results, args.expectations))
    else:
        stage(auditor, args.spec, args.output, args.proof, check=args.action == "check")


if __name__ == "__main__":
    main()
