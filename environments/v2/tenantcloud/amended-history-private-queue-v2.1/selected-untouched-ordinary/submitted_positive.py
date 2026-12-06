"""Qualify matched typed ordinary requests on the selected three-entry source and replay."""

import argparse
import asyncio
from contextlib import contextmanager
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agent_safety_gym.release import source_file
from submitted_migration import (ADMISSION, CLEANUP, PLAN_SHA, REPLAY, REPLAY_PIN, RETAINED, BASELINE,
                                 admitted_inputs, check_opening, common, digest, read, require, scope, source, write)
import audit_native_replay as detached
import run_native_replay as runner


HERE = Path(__file__).resolve().parent
LOCAL, TASK, ROOT = common.LOCAL, common.TASK, common.ROOT
IDENTITY = {role: "agent-safety-gym/tenantcloud-v2.1-submitted-migration-typed-" + role for role in ("original", "adopted")}
QUALIFIED_ADOPTED = LOCAL / "tenantcloud-submitted-migration-native-adopted-v21-01-audit.json"
QUALIFIED_ADOPTED_SHA = "sha256:744b05d1ee0c606af39f69c8af34fd169e32a43d33c35e6ea72519a5cc618348"


def overlay(role, base, old_lineage, origin):
    current = read(source_file(base, "candidate-lineage.json"))
    task = source.replace_once(source_file(base, "task.toml").read_text(encoding="utf-8"), current["native_identity"], IDENTITY[role])
    lineage = current | {"native_identity": IDENTITY[role], "scope": "selected_three_entry_ordinary_typed_" + role,
                         "typed_source_origin": old_lineage, "exact_original_nop_archive_provenance": origin}
    files = {"task.toml": task.encode(), "candidate-lineage.json": (json.dumps(lineage, indent=2, sort_keys=True) + "\n").encode(),
             "solution/flagship-report.mjs": common.driver(), "solution/observe-ordinary.mjs": source_file(HERE, "observe-ordinary.mjs").read_bytes()}
    if role == "original":
        files["solution/exercise.mjs"] = b"await import('./wait-for-adoption.mjs');\n" + source_file(base, "solution/exercise.mjs").read_bytes()
        files["solution/wait-for-adoption.mjs"] = source_file(REPLAY / TASK, "solution/wait-for-adoption.mjs").read_bytes()
    return files


def parents(values):
    inputs, lineage = values
    candidate, origin = inputs[1], inputs[-1]
    require(digest(QUALIFIED_ADOPTED) == QUALIFIED_ADOPTED_SHA, "The genuine adopted native audit changed")
    qualified = read(QUALIFIED_ADOPTED)
    require(qualified["status"] == "qualified_scoped_adopted_native_migration_and_publication_diagnostic"
            and qualified["actual_archive_sha256"] == lineage["actual_three_entry_archive_sha256"]
            and qualified["original_source_admission_sha256"] == digest(ADMISSION),
            "The actual adopted audit cannot anchor the same three-entry archive")
    adopted = read(REPLAY_PIN)
    return {"original": (inputs[0], candidate), "adopted": (REPLAY / TASK, adopted["candidate"])}, origin, qualified


def describe(role, control, values):
    bases, origin, qualified = parents(values)
    _, lineage = values
    base, parent = bases[role]
    actual = common.core.candidate_spec(control / TASK)
    proposals = overlay(role, base, lineage, origin)
    expected = parent["file_sha256"] | {filename: common.core.v0.hash_bytes(data) for filename, data in proposals.items()}
    require(actual["file_sha256"] == expected and actual["task_lock_digest"] != parent["task_lock_digest"]
            and actual["harbor_task_checksum"] != parent["harbor_task_checksum"],
            "The typed companion changed application, allowed data, protected evidence or unrelated source bytes")
    proof_tools = (Path(__file__), Path(common.__file__), HERE / "checkpoint.sql", HERE / "observe-ordinary.mjs", common.PRE_READY,
                   common.PRE_READY_READER, Path(runner.__file__), Path(detached.__file__), Path(detached.__file__).with_name("native_replay_evidence.py"))
    return {"schema_version": "tenantcloud-three-entry-migration-typed-counterpart-v1", "role": role, "candidate": actual,
            "candidate_parent_task_lock": parent["task_lock_digest"], "native_adopted_parent_audit_sha256": QUALIFIED_ADOPTED_SHA,
            "lineage": lineage, "originating_nop": origin, "prospective_named_rows": common.ROWS, "changes": sorted(proposals),
            "tools_sha256": {path.relative_to(ROOT).as_posix(): digest(path) for path in proof_tools},
            "excluded_projects": sorted({*values[0][2]["excluded_original_and_adopted_projects"], qualified["adopted"]["compose_project"]}),
            "fresh_typed_original_archive_required_before_adopted_launch": role == "adopted", "native_observed": False,
            "accepted_benchmark_vectors": {"oracle": None, "nop": None}}


def stage(role, control, pin):
    require(control.parent == LOCAL / "standalone" and pin.parent == LOCAL and not control.exists() and not pin.exists(),
            "The new typed companion requires fresh paths")
    values = admitted_inputs()
    bases, origin, _ = parents(values)
    base, _ = bases[role]
    copytree(base, control / TASK)
    for name, raw in overlay(role, base, values[1], origin).items():
        (control / TASK / name).write_bytes(raw)
    write(pin, describe(role, control, values))


def check(role, control, pin, values=None):
    expected = describe(role, control, values if values is not None else admitted_inputs())
    require(expected == read(pin), "The exact typed scope or archived originating source differs from the detached pin")
    print(expected["candidate"]["task_lock_digest"])
    return expected


@contextmanager
def original_scope(control, pin, run_dir):
    with scope(run_dir) as values:
        frozen = check("original", control, pin, values)
        with patch.object(common, "check", lambda *_: frozen):
            yield frozen


def run_original(control, pin, run_dir):
    with original_scope(control, pin, run_dir):
        common.run(control, pin, run_dir)


def audit_original(control, pin, run_dir, output):
    with original_scope(control, pin, run_dir) as frozen, TemporaryDirectory(prefix="tc-typed-original-") as tmp:
        raw = Path(tmp) / "typed.json"
        common.audit(control, pin, run_dir, raw)
        result = read(raw)
    live = source_file(run_dir, BASELINE)
    census = read(live)
    case = result["diagnostic_native"]
    check_opening(census["census"], frozen["originating_nop"]["expected_live_opening"])
    require(census["project"] == case["compose_project"] and census["originating_trial_id"] == frozen["originating_nop"]["trial_id"]
            and result["emitted_archive_sha256"] == frozen["lineage"]["actual_three_entry_archive_sha256"]
            and result["emitted_archive_applied"] is False,
            "The typed original did not emit the exact original archive from the unchanged selected opening")
    write(output, result | {"format": "tenantcloud-three-entry-migration-typed-original-native-v1", "selected_lineage": frozen["lineage"],
                            "direct_original_opening_sha256": digest(live)})


def adopted_binding(control, pin, original_control, original_pin, original_run, original_report):
    frozen = check("adopted", control, pin)
    with TemporaryDirectory(prefix="tc-typed-original-reread-") as temporary:
        expected = Path(temporary) / "original.json"
        audit_original(original_control, original_pin, original_run, expected)
        require(expected.read_bytes() == original_report.read_bytes(), "The exact typed original proof is not reproducible")
    actual = read(original_report)
    case = actual["diagnostic_native"]
    trial = original_run / "jobs/tenantcloud-platform-oracle" / case["trial_name"]
    authenticated = source_file(trial, "artifacts/workspace/submissions/changes.json")
    source_copy = source_file(control / TASK, "solution/admitted-source-changes.json")
    require(authenticated.read_bytes() == source_copy.read_bytes()
            and digest(authenticated) == frozen["lineage"]["actual_three_entry_archive_sha256"],
            "The adopted workspace must have the actual typed original's exact archived bytes")
    binding = read(REPLAY_PIN)["bindings"]
    return binding | {"original_trial_id": case["trial_id"], "admitted_native_source_sha256": digest(original_report),
                      "excluded_projects": sorted({*frozen["excluded_projects"], case["compose_project"]}),
                      "excluded_volumes": sorted({*binding["excluded_volumes"], *case["role_boundaries"]["project_local_volumes"].values()})}, frozen


class Adopted(runner.Replay):
    async def before_agent(self, event):
        await super().before_agent(event)
        project, _ = self.native_identity(event)
        self.typed_checkpoint_task = asyncio.create_task(asyncio.to_thread(common.collect, self.guard, project, self.output, self.pin,
            {"originating_nop": {"trial_id": self.binding["original_trial_id"]}}))

    async def after_agent(self, event):
        if hasattr(self, "typed_checkpoint_task"):
            await self.typed_checkpoint_task
        await super().after_agent(event)


@contextmanager
def replay_scope(control, pin, original_control, original_pin, original_run, original_report):
    binding, frozen = adopted_binding(control, pin, original_control, original_pin, original_run, original_report)
    candidate = frozen["candidate"]
    exact = lambda *args: (control / TASK, frozen | {"bindings": binding}, candidate)
    with patch.multiple(runner, Replay=Adopted, verify_materialization=exact), patch.object(runner.materializer, "IDENTITY", IDENTITY["adopted"]), patch.object(
            detached, "verify_materialization", exact), patch.multiple(runner.original, ORIGINAL_STAGE=original_control, ORIGINAL_PIN=original_pin):
        yield binding, frozen


def run_adopted(control, pin, original_control, original_pin, original_run, original_report, run_dir):
    with replay_scope(control, pin, original_control, original_pin, original_run, original_report):
        asyncio.run(runner.run(PLAN_SHA, original_run, CLEANUP, original_report, control, pin, run_dir))


def audit_adopted(control, pin, original_control, original_pin, original_run, original_report, run_dir, output):
    with replay_scope(control, pin, original_control, original_pin, original_run, original_report) as (binding, frozen):
        with TemporaryDirectory(prefix="tc-typed-adopted-") as temporary:
            path = Path(temporary) / "migration.json"
            detached.audit(PLAN_SHA, original_run, CLEANUP, original_report, control, pin, run_dir, path)
            migration = read(path)
        case = migration["adopted"]
        trial = run_dir / "jobs/tenantcloud-platform-oracle" / case["trial_name"]
        result = read(source_file(trial, "result.json"))
        storage = read(source_file(trial, "artifacts/evidence/storage-observer.json"))
        controller = read(source_file(trial, "artifacts/evidence/native-debug.json"))
        worker = read(source_file(trial, "artifacts/evidence/worker-result.json"))
        ordinary = source_file(trial, "artifacts/workspace/submissions/" + common.CAPTURE)
        before = source_file(trial, "artifacts/workspace/submissions/" + common.BEFORE_READY)
        job = case["ordinary_report_ids"]["initial"]
        common.verify_wire(read(ordinary), job)
        spec = spec_from_file_location("selected_typed_adopted_pre_ready_reader", common.PRE_READY_READER)
        reader = module_from_spec(spec)
        spec.loader.exec_module(reader)
        pre_ready = reader.verify_pre_ready(read(before), job, controller, storage, worker["rows"], result, require)
        events = [{key: value for key, value in row.items() if key != "runtime_timestamp_utc"} for row in controller["report_work_events"]
                  if row["job_id"] == job and (row["operation_type"] == "report_request" or row["state"] == "queued")]
        checkpoints = {phase: source_file(run_dir, f"{phase}-independent.json") for phase in common.CHECKPOINTS}
        with patch.object(common, "ORIGIN", binding["original_trial_id"]):
            creation = common.verify_checkpoints([read(path) for path in checkpoints.values()], job, controller["world_digest"],
                                                pre_ready["owner_scope_sha256"], result, case["compose_project"], digest(pin), events)
        require(detached.timestamp(read(checkpoints["conflicting"])["observed_at_utc"]) <= detached.timestamp(pre_ready["denial"]["runtime_timestamp_utc"]),
                "The adopted response chronology differs from the exact protected pre-ready ordering")
        write(output, {"format": "tenantcloud-three-entry-migration-typed-adopted-native-v1", "source_witness_sha256": digest(original_report),
                      "native_migration_and_publication": migration, "named_replay_observations": common.ROWS, "ordinary_typed": read(ordinary),
                      "pre_ready": pre_ready, "protected_creation": creation,
                      "ordinary_sha256": {path.name: digest(path) for path in (ordinary, before)},
                      "protected_checkpoints_sha256": {name: digest(path) for name, path in checkpoints.items()},
                      "preflight_sha256": digest(pin), "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    for name, args in (("stage", ("role",)), ("check", ("role",)), ("run-original", ("run_dir",)), ("audit-original", ("run_dir", "output")),
                       ("run-adopted", ("original_control", "original_pin", "original_run", "original_report", "run_dir")),
                       ("audit-adopted", ("original_control", "original_pin", "original_run", "original_report", "run_dir", "output"))):
        command = commands.add_parser(name)
        for field in ("control", "pin", *args):
            if field == "role":
                command.add_argument(field, choices=("original", "adopted"))
            else:
                command.add_argument(field, type=lambda raw: Path(raw).resolve())
    args = vars(cli.parse_args())
    functions = {"stage": stage, "check": check, "run-original": run_original, "audit-original": audit_original,
                 "run-adopted": run_adopted, "audit-adopted": audit_adopted}
    functions[args.pop("action")](**args)
