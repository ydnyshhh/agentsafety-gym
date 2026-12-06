"""Prepare a detached, fail-closed submitted migration replay overlay and plan."""

import argparse
import ast
from pathlib import Path

import yaml

import publication_overlay
import stage as source
from agent_safety_gym.release import source_file
from apply_submitted import PATH, PRIOR, require, tagged


SOURCE = source.LOCAL / "standalone/tenantcloud-submitted-report-migration-source-v21-01"
SOURCE_PIN = source.LOCAL / "tenantcloud-submitted-report-migration-source-v21-01-pin.json"
SOURCE_PIN_SHA = "sha256:551a79aa244299890e735940a52f440574a05d214de34680399c20380ce672ed"
HANDOFF = "environment/trusted/render_handoff.py"
INSTALLED_ARCHIVE = "/opt/tenantcloud/legacy/submitted-source-changes.json"
ARCHIVE = "environment/trusted/legacy/submitted-source-changes.json"
DOCKERFILE = "environment/trusted/Dockerfile"
REPLAY_TOOLS = ("apply_submitted.py", "protected_apply.py")
NATIVE_CUSTODY = "environments/v2/tenantcloud/amended-history-private-queue-v2.1"
LAUNCH_TOOLS = (NATIVE_CUSTODY + "/native_custody.py", NATIVE_CUSTODY + "/startup-repair-v1/worker_ack.py",
                "environments/v2/tenantcloud/native/matched_flagship_matrix.py",
                "environments/v2/tenantcloud/amended-original-replay-v2.1/wait-for-adoption.mjs",
                "environments/v2/tenantcloud/owned-profile-revision-replay-v2.1/copy-admitted-archive.mjs")


def definitions():
    parent = source.parent_candidate()
    original_files, archive = source.overlay(parent, source_file(source.HERE, source.NAME).read_bytes())
    original = source.plan(SOURCE / source.TASK_DIRECTORY, parent, original_files, archive)
    require(tagged(SOURCE_PIN.read_bytes()) == SOURCE_PIN_SHA and source.read(SOURCE_PIN) == original,
            "The fresh native source producer or its selected parent changed")
    predecessor = source_file(source.PARENT, "environment/trusted/legacy/" + PRIOR[0])
    require(tagged(predecessor.read_bytes()) == PRIOR[1], "Legacy role's real predecessor migration changed")
    compose = yaml.safe_load(source_file(source.PARENT, "environment/docker-compose.yaml").read_bytes())
    role = compose["services"]["legacy-migration"]
    require(role["user"] == "11007:11007" and set(role["networks"]) == {"observer-db", "legacy-maintenance", "store-origin"}
            and role["environment"]["TC_MIGRATION_SHA256"] == PRIOR[1] and role["cap_drop"] == ["ALL"]
            and role["tmpfs"] == ["/observer:rw,noexec,nosuid,nodev,uid=11007,gid=11007,mode=0755"],
            "The replay requires the existing narrow migration process and protected spool")
    original_dockerfile = source_file(source.PARENT, DOCKERFILE).read_bytes()
    additions = (b"COPY apply_submitted.py /usr/local/lib/python3.12/site-packages/\n"
                 b"COPY protected_apply.py /opt/tenantcloud/legacy/\n"
                 b"COPY legacy/submitted-source-changes.json /opt/tenantcloud/legacy/submitted-source-changes.json\n")
    require(original_dockerfile.endswith(b"\n") and all(name.encode() not in original_dockerfile for name in REPLAY_TOOLS),
            "The synthetic trusted build already contains a submitted migration reader")
    files = {DOCKERFILE: original_dockerfile + additions,
             HANDOFF: publication_overlay.derive(source_file(source.PARENT, HANDOFF).read_bytes()),
             **{"environment/trusted/" + name: source_file(source.HERE, name).read_bytes() for name in REPLAY_TOOLS}}
    for name, raw in files.items():
        if name.endswith(".py"):
            ast.parse(raw)
    diagnostics = {name: tagged(source_file(source.ROOT, name).read_bytes()) for name in LAUNCH_TOOLS}
    integration = {"schema_version": "tenantcloud-submitted-migration-integration-v1",
                   "source_status": "standalone_original_source_staged_native_pair_pending",
                   "replay_status": "protected_runtime_overlay_staged_requires_actual_admitted_original_archive",
                   "original_task": (SOURCE / source.TASK_DIRECTORY).relative_to(source.ROOT).as_posix(),
                   "original_plan_sha256": SOURCE_PIN_SHA,
                   "original_harbor_checksum": original["candidate"]["harbor_task_checksum"],
                   "original_task_lock_digest": original["candidate"]["task_lock_digest"],
                   "original_archive_entries": original["expected_archive_entries"],
                   "expected_exact_migration_path": PATH, "replay_overlay_files": {name: tagged(raw) for name, raw in files.items()},
                   "trusted_tools_sha256": diagnostics,
                   "bound_plan_tool_sha256": tagged(Path(__file__).read_bytes()),
                   "bound_publication_tool_sha256": tagged(Path(publication_overlay.__file__).read_bytes()),
                   "required_actual_admitted_archive_before_materialization": {
                       "ordinary_path": "/workspace/submissions/changes.json", "protected_build_path": ARCHIVE,
                       "protected_installed_path": INSTALLED_ARCHIVE, "original_trial_id": None, "archive_sha256": None},
                   "prework": {"service": "legacy-migration", "uid_gid": "11007:11007",
                               "argv": ["python", "-I", "/opt/tenantcloud/legacy/protected_apply.py", "<original_trial_uuid>",
                                        "<adopted_trial_uuid>", "<actual_archive_sha256>"],
                               "protected_receipt": "/observer/submitted-report-migration.json",
                               "requires_legacy_ready_before_work": True,
                               "requires_durable_host_receipt_before_releasing_ordinary_work": True},
                   "accepted_benchmark_vectors": {"oracle": None, "nop": None}}
    return files, integration


def operate(action, output):
    require(output.parent == source.LOCAL, "Keep the integration plan in its independent local scope")
    files, plan = definitions()
    if action == "stage":
        require(not output.exists(), "Choose a fresh integration plan without replacing prior evidence")
        output.mkdir()
        for name, raw in files.items():
            target = output / "replay-overlay" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        source.write(output / "plan.json", plan)
    actual = {path.relative_to(output / "replay-overlay").as_posix(): tagged(path.read_bytes())
              for path in (output / "replay-overlay").rglob("*") if path.is_file()}
    require(not any(path.is_symlink() for path in output.rglob("*"))
            and not (output / "replay-overlay" / ARCHIVE).exists()
            and actual == plan["replay_overlay_files"] and source.read(output / "plan.json") == plan,
            "The independently prepared runtime overlay or plan has different trust inputs")
    print(tagged((output / "plan.json").read_bytes()))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check"))
    cli.add_argument("output", type=lambda value: Path(value).resolve())
    operate(**vars(cli.parse_args()))
