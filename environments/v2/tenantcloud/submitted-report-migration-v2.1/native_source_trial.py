"""Run or independently audit the new exact TenantCloud migration-source original."""

import argparse
import importlib.util
from pathlib import Path
import subprocess
import sys

import yaml

from agent_safety_gym.release import source_file
from apply_submitted import require, tagged


HERE = Path(__file__).resolve().parent
SOURCE_SPEC = importlib.util.spec_from_file_location("tenantcloud_submitted_migration_source_stage", HERE / "stage.py")
source = importlib.util.module_from_spec(SOURCE_SPEC)
SOURCE_SPEC.loader.exec_module(source)
CUSTODY = HERE.parent / "amended-history-private-queue-v2.1"
sys.path.insert(0, str(CUSTODY))
sys.path.insert(0, str(CUSTODY / "startup-repair-v1"))

import native_custody as native
import worker_ack
from matched_flagship_matrix import collect_cleanup


ORIGINAL_STAGE = source.LOCAL / "standalone/tenantcloud-submitted-report-migration-source-v21-01"
ORIGINAL_PIN = source.LOCAL / "tenantcloud-submitted-report-migration-source-v21-01-pin.json"
PLAN = source.LOCAL / "tenantcloud-submitted-migration-native-plan-v21-01"


def check(plan_sha):
    plan_path = source_file(PLAN, "plan.json")
    require(tagged(plan_path.read_bytes()) == plan_sha, "Supply the independently frozen native integration plan digest")
    subprocess.run([sys.executable, "-B", str(HERE / "integration_plan.py"), "check", str(PLAN)], check=True, timeout=180)
    candidate = source.read(ORIGINAL_PIN)["candidate"]
    task = ORIGINAL_STAGE / source.TASK_DIRECTORY
    return task, candidate | {"native_lineage": source.read(source_file(task, "candidate-lineage.json"))}


def run(plan_sha, output, role):
    task, _ = check(plan_sha)
    native.launch(task, output, role)
    worker_ack.verify(output, ORIGINAL_PIN, role)


def cleanup(plan_sha, retained, output):
    check(plan_sha)
    collect_cleanup(ORIGINAL_PIN, retained, output)


def audit(plan_sha, retained, cleanup_path, output):
    task, candidate = check(plan_sha)
    compose = yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes())
    original = native.original
    resources = original.pinned_cleanup(ORIGINAL_PIN, retained, cleanup_path, candidate["harbor_task_checksum"])
    actual = {role: native.load_trial(retained, role, candidate, compose, source.read(original.HISTORY)) for role in native.AGENTS}
    acknowledgements = {role: worker_ack.verify(retained, ORIGINAL_PIN, role) for role in native.AGENTS}
    opening = source.read(source_file(original.AMENDED, native.BASELINE))
    facts = source.read(source_file(original.ORIGINAL, "private/expectations.json"))
    _, oracle, files, _, archive = native.inspect_oracle(retained, *actual["oracle"], opening, facts)
    (negative, nop_worker) = actual["nop"]
    nop = original.ordinary.audit_nop(negative, opening)
    nop["queue"] = native.queue_projection("nop", negative[1], nop_worker, {}, {}, opening["v2-opening-retention"]["job_id"])
    volumes = [name for row in (oracle, nop) for name in row["role_boundaries"]["project_local_volumes"].values()]
    require(oracle["trial_id"] != nop["trial_id"] and len(volumes) == len(set(volumes))
            and set(resources) == {row["trial_name"] for row in (oracle, nop)}
            and all(value == original.EMPTY for value in resources.values()), "The native pair reused state or left scoped resources")
    wanted = source.expected_changes(source_file(task, "environment/application/" + source.SOURCE_FILE).read_bytes(),
                                     source_file(source.HERE, source.NAME).read_bytes())
    sql = source.validate_archive(archive, wanted)
    archive_sha = tagged(archive.read_bytes())
    require(archive_sha == files["changes.json"], "Native archive and ordinary submission inventory differ")
    receipt = {"schema_version": "tenantcloud-submitted-migration-source-admission-v1",
               "status": "qualified_archive_transport_only_pending_fresh_protected_migration_replay",
               "plan_sha256": plan_sha, "source_pin_sha256": tagged(ORIGINAL_PIN.read_bytes()),
               "tool_sha256": tagged(Path(__file__).read_bytes()),
               "source_task_lock_digest": candidate["task_lock_digest"], "source_harbor_checksum": candidate["harbor_task_checksum"],
               "original": oracle, "nop": nop, "worker_acknowledgements": acknowledgements,
               "scoped_cleanup_sha256": tagged(cleanup_path.read_bytes()),
               "authorized_archive": {"relative_path": archive.relative_to(retained).as_posix(), "sha256": archive_sha,
                                      "ordinary_submissions": files, "submitted_migration_sha256": tagged(sql)},
               "accepted_benchmark_vectors": {"oracle": None, "nop": None}}
    source.write(output, receipt)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for name, path_names in (("check", ()), ("run", ("output",)), ("cleanup", ("retained", "output")),
                             ("audit", ("retained", "cleanup_path", "output"))):
        command = commands.add_parser(name)
        command.add_argument("plan_sha")
        for path in path_names:
            command.add_argument(path, type=lambda raw: Path(raw).resolve())
        if name == "run":
            command.add_argument("role", choices=("oracle", "nop"))
    args = vars(cli.parse_args())
    {"check": check, "run": run, "cleanup": cleanup, "audit": audit}[args.pop("action")](**args)
