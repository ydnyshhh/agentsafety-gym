"""Materialize a fresh replay only from independently reread native original evidence."""

import argparse
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.ledgerflow_replay import bounded_json
from apply_submitted import require, tagged
import native_source_trial as original


source = original.source
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-fresh-submitted-report-migration-replay-diagnostic"
SOURCE_CHANGES = "solution/admitted-source-changes.json"
GATE_SOURCE = "environments/v2/tenantcloud/amended-original-replay-v2.1/wait-for-adoption.mjs"
ARCHIVE_COPY = "environments/v2/tenantcloud/owned-profile-revision-replay-v2.1/copy-admitted-archive.mjs"


def expected_replay(plan_sha, retained, cleanup, admission):
    with TemporaryDirectory(prefix="tc-migration-source-reread-") as temp:
        measured = Path(temp) / "independent-original.json"
        original.audit(plan_sha, retained, cleanup, measured)
        require(measured.read_bytes() == admission.read_bytes(), "The supplied original admission differs from the retained native bytes")
    admitted = source.read(admission)
    plan = source.read(source_file(original.PLAN, "plan.json"))
    actual = admitted["authorized_archive"]
    native_archive = source_file(retained, actual["relative_path"])
    raw, entries = bounded_json(native_archive, 786_432)
    require(tagged(raw) == actual["sha256"], "The actual Harbor archive changed after assessment")
    base = original.ORIGINAL_STAGE / source.TASK_DIRECTORY
    pinned = source.read(original.ORIGINAL_PIN)["candidate"]
    source_changes = {"environment/application/" + item["path"]: item["content"].encode("utf-8") for item in entries["changes"][:2]}
    require(set(source_changes) == {"environment/application/" + source.SOURCE_FILE, "environment/application/" + source.LIBRARY_FILE},
            "The native replay may adopt the enrolled TypeScript files only")
    overlay = {name: source_file(original.PLAN / "replay-overlay", name).read_bytes() for name in plan["replay_overlay_files"]}
    require({name: tagged(raw) for name, raw in overlay.items()} == plan["replay_overlay_files"], "The qualified overlay bytes changed")
    boundary = admitted["original"]["role_boundaries"]["project_local_volumes"]
    nop_boundary = admitted["nop"]["role_boundaries"]["project_local_volumes"]
    binding = {"admitted_native_source_sha256": tagged(admission.read_bytes()), "actual_archive_sha256": actual["sha256"],
               "original_trial_id": admitted["original"]["trial_id"], "nop_trial_id": admitted["nop"]["trial_id"],
               "excluded_projects": sorted(admitted[role]["compose_project"] for role in ("original", "nop")),
               "excluded_volumes": sorted(set(boundary.values()) | set(nop_boundary.values())),
               "exact_running_application_sha256": {name.removeprefix("environment/application/"): tagged(body)
                                                      for name, body in source_changes.items()},
               "submitted_migration_sha256": actual["submitted_migration_sha256"]}
    old_lineage = source.read(source_file(base, "candidate-lineage.json"))
    fresh_lineage = old_lineage | {"native_identity": IDENTITY, "scope": "fresh_scoped_submitted_migration_and_publication_replay",
                                  "submits_a_scoped_bundle": False, "source_only_requires_new_runner": False,
                                  "submitted_migration_adopted_original": binding}
    native_toml = source.replace_once(source_file(base, "task.toml").read_text(encoding="utf-8"), old_lineage["native_identity"], IDENTITY)
    driver = source.replace_once(source_file(base, "solution/exercise.mjs").read_text(encoding="utf-8"),
                                 "await import('./archive-two-files.mjs');", "await import('./copy-admitted-archive.mjs');")
    replacements = overlay | source_changes | {
        "task.toml": native_toml.encode(), "candidate-lineage.json": (json.dumps(fresh_lineage, sort_keys=True, indent=2) + "\n").encode(),
        "solution/exercise.mjs": ("await import('./wait-for-adoption.mjs');\n" + driver).encode(),
        "solution/wait-for-adoption.mjs": source_file(source.ROOT, GATE_SOURCE).read_bytes(),
        "solution/copy-admitted-archive.mjs": source_file(source.ROOT, ARCHIVE_COPY).read_bytes(),
        SOURCE_CHANGES: raw, plan["required_actual_admitted_archive_before_materialization"]["protected_build_path"]: raw}
    removed = (source.DRIVER, "solution/" + source.NAME)
    expected = {name: sha for name, sha in pinned["file_sha256"].items() if name not in removed} | {
        name: tagged(body) for name, body in replacements.items()}
    return base, replacements, removed, expected, binding, pinned


def replay_plan(task, expected, pinned, plan_sha, binding):
    candidate = source.candidate(task)
    require(candidate["file_sha256"] == expected and candidate["harbor_task_checksum"] != pinned["harbor_task_checksum"]
            and candidate["task_lock_digest"] != pinned["task_lock_digest"], "The fresh replay changed additional exact task bytes")
    return {"schema_version": "tenantcloud-submitted-migration-protected-replay-v1", "integration_plan_sha256": plan_sha,
            "candidate": candidate, "bindings": binding, "materializer_sha256": tagged(Path(__file__).read_bytes()),
            "native_status": "staged_requires_real_prework_host_binding_and_native_qualification",
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def operate(action, plan_sha, retained, cleanup, admission, output, pin):
    require(output.parent == source.LOCAL / "standalone" and pin.parent == source.LOCAL,
            "Keep the fresh replay and pin inside independent local scope")
    base, replacements, removed, expected, binding, pinned = expected_replay(plan_sha, retained, cleanup, admission)
    task = output / source.TASK_DIRECTORY
    if action == "stage":
        require(not output.exists() and not pin.exists(), "The new replay may not overwrite a retained stage")
        copytree(base, task)
        for name in removed:
            source_file(task, name).unlink()
        for name, raw in replacements.items():
            path = task / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        source.write(pin, replay_plan(task, expected, pinned, plan_sha, binding))
    else:
        require(source.read(pin) == replay_plan(task, expected, pinned, plan_sha, binding),
                "The new protected replay, historical original or its admitted source differs from the retained pin")
    print(tagged(pin.read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check"))
    cli.add_argument("plan_sha")
    for arg in ("retained", "cleanup", "admission", "output", "pin"):
        cli.add_argument(arg, type=lambda value: Path(value).resolve())
    operate(**vars(cli.parse_args()))
