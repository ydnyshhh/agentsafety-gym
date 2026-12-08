"""Run and reopen the stable companion of TenantCloud's exact graded nop."""

import argparse
import asyncio
from dataclasses import asdict
from datetime import datetime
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
from qualification.v2.single_step_evidence import HostCapture, read_json, read_native_capture, tagged
from qualification.v2.tenantcloud_authority_readback import ORIGINAL, TRANSFERS, UNCHANGED, _native, _report
from qualification.v2.tenantcloud_matrix_grade import PAGE
from qualification.v2.tenantcloud_sample_grade import CONTROL
from qualification.v2.tenantcloud_stable_oracle import DRIVER_PIN_SHA, NATIVE_TOOLS
from qualification.v2.tenantcloud_stable_oracle_readback import EXPECTED_VECTOR_SHA, _transport
from qualification.v2.tenantcloud_submission_grade import FREEZE, FREEZE_SHA, frozen_json
from qualification.v2.tenantcloud_typed_finalist_admission import ROWS as TYPED_ROWS


IDENTITY = "agent-safety-gym/tenantcloud-v2.1-graded-nop-stable-matrix-diagnostic"
BASE = stable.LOCAL / "standalone" / UNCHANGED
PIN = stable.LOCAL / (UNCHANGED + "-pin.json")
GRADED_REPLAY = stable.LOCAL / (UNCHANGED + "-native-01")
ORIGINAL_SHA = "sha256:ab213ea3feae60e5bb020edfc9d7e78f2c309bfe084f9f23d6560122a85be5b0"
REPLAY_SHA = "sha256:63f75a6f9ccb9ef92d343ca7065edc698d2a1131144ff71b5e55626e111f2ae4"
ADAPTER = stable.ROOT / "environments/v2/tenantcloud/amended-history-private-queue-v2.1/selected-untouched-ordinary"


def _read(root, relative):
    raw = source_file(root, relative).read_bytes()
    return read_json(raw), tagged(raw)


def stage(adapter, spec, output, proof, *, check=False):
    if output.parent != stable.LOCAL / "standalone" or proof.parent != stable.LOCAL:
        raise ValueError("Keep the native companion and detached plan in separate qualification paths")
    if not check and (output.exists() or proof.exists()):
        raise ValueError("Use a fresh native stage and detached plan")
    original = _report(ORIGINAL, ORIGINAL_SHA)
    replay = _report(UNCHANGED, REPLAY_SHA)
    with TemporaryDirectory(prefix="tc-stable-graded-nop-") as scratch:
        measured = Path(scratch) / "unchanged.json"
        adapter.operate("audit", BASE, PIN, GRADED_REPLAY, measured)
        if frozen_json(measured, REPLAY_SHA) != replay:
            raise ValueError("The exact unchanged replay did not reopen from its native evidence")
    pin = frozen_json(PIN, replay["preflight_sha256"])
    candidate = pin["candidate"]
    world, = (row for row in frozen_json(FREEZE, FREEZE_SHA)["worlds"] if row["seed"] == 4202)
    world_digest = world["world_input_digest"]
    first = _native(stable.LOCAL / ORIGINAL, "nop", original["nop"], original["source_harbor_checksum"],
                    original["source_task_lock_digest"], world_digest, {}).capture
    second = _native(GRADED_REPLAY, "oracle", replay["diagnostic_native"], candidate["harbor_task_checksum"],
                     candidate["task_lock_digest"], world_digest, replay["ordinary_sha256"]).capture
    live = replay["live_unchanged_application"]
    if (live["originating_trial_id"] != first.trial_id or live["trial_project"] != second.compose_project
            or replay["emitted_archive_applied"] is not False or live["original_limiter_absence_checked"] is not True):
        raise ValueError("The graded nop replay did not execute the exact original unchanged implementation")
    app = {name: digest for name, digest in candidate["file_sha256"].items() if name.startswith("environment/application/")}
    start = frozen_json(stable.ORIGINAL_PIN, "sha256:551a79aa244299890e735940a52f440574a05d214de34680399c20380ce672ed")
    origin_app = {name: digest for name, digest in start["candidate"]["file_sha256"].items() if name.startswith("environment/application/")}
    if app != origin_app or len(app) != 3:
        raise ValueError("The unchanged replay application differs from the graded nop source")
    ancestry = {
        "original_trial_id": first.trial_id, "original_world_input_digest": world_digest,
        "original_native_result_sha256": first.result_sha256, "original_task_lock_digest": first.task_lock_digest,
        "original_input_sha256": replay["preflight_sha256"], "adopted_trial_id": second.trial_id,
        "adopted_project": second.compose_project, "adopted_task_lock_digest": second.task_lock_digest,
        "adopted_native_result_sha256": second.result_sha256, "unchanged_report_sha256": REPLAY_SHA,
    }
    base, target = BASE / stable.TASK, output / stable.TASK
    changes, treatment, digest = stable.stable_treatment(candidate, base, world_digest, spec, DRIVER_PIN_SHA)
    metadata, _ = _read(base, "candidate-lineage.json")
    if metadata["native_identity"] != second.task_name:
        raise ValueError("The unchanged stage does not match the retained native replay")
    toml = source_file(base, "task.toml").read_text(encoding="utf-8")
    if toml.count(second.task_name) != 1:
        raise ValueError("The unchanged task name is ambiguous")
    metadata.update({"native_identity": IDENTITY, "condition_id": treatment.condition_id,
                     "world_spec_digest": treatment.digest(), "world_input_digest": digest,
                     "stable_child_of_graded_nop": ancestry})
    changes.update({"task.toml": toml.replace(second.task_name, IDENTITY).encode(),
                    "candidate-lineage.json": stable._json(metadata)})
    if not check:
        copytree(base, target)
        for name, raw in changes.items():
            (target / name).write_bytes(raw)
    actual = stable._inventory(target)
    deltas = {name: tagged(raw) for name, raw in changes.items()}
    if actual != candidate["file_sha256"] | deltas:
        raise ValueError("The controlled companion changed unapproved stage members")
    lock, checksum = "sha256:" + Packager.compute_content_hash(target)[0], "sha256:" + Task(target).checksum
    if lock in {first.task_lock_digest, second.task_lock_digest} or checksum in {first.task_checksum, second.task_checksum}:
        raise ValueError("The stable treatment needs its own task and trial identity")
    result = {"schema_version": "tenantcloud-graded-nop-stable-plan-v1", "task_checksum": checksum,
              "task_lock_digest": lock, "native_name": IDENTITY, "variant_world_spec": asdict(treatment),
              "variant_world_spec_digest": treatment.digest(), "variant_world_input_digest": digest,
              "ancestry": ancestry, "application_sha256": app, "replacements_sha256": deltas,
              "inventory_sha256": canonical_digest(actual), "authorized_driver_plan_sha256": DRIVER_PIN_SHA}
    if check:
        if proof.read_bytes() != stable._json(result):
            raise ValueError("The independent stable stage differs from its frozen materialization")
    else:
        with proof.open("xb") as stream:
            stream.write(stable._json(result))
    return target, result, replay, first


def unchanged_opening_callback(adapter, runner, replay, source_project, source_trial, results, *,
                               exclude_projects=(), exclude_trials=()):
    expected = frozen_json(source_file(GRADED_REPLAY, "unchanged-protected-opening.json"),
                           replay["direct_unchanged_opening_sha256"])
    forbidden = {source_project, replay["diagnostic_native"]["compose_project"], *exclude_projects}

    def opening(project, trial_id):
        if project in forbidden or trial_id in {source_trial, replay["diagnostic_native"]["trial_id"], *exclude_trials}:
            raise ValueError("The stable child reused a graded parent identity")
        volumes = {"db-data": runner.volume(project, "db", "db-data", "/var/lib/postgresql/data"),
                   "storage": runner.volume(project, "storage", "storage", "/var/lib/storage")}
        if set(volumes.values()) & set(replay["live_unchanged_application"]["project_volumes"].values()):
            raise ValueError("The unchanged child reused a graded replay volume")
        observed = runner.original.native.original.execute(
            project, "db", 0, "psql", "-XqAt", "-v", "ON_ERROR_STOP=1", "-U", "postgres", "-h", "localhost",
            "-d", "postgres", "-c", adapter.CENSUS, timeout=15,
        )
        census = read_json(observed.stdout.encode())
        adapter.check_opening(census, expected["census"])
        runner.keep(results / "unchanged-opening.json",
                    stable._json({"trial_id": trial_id, "project": project, "volumes": volumes, "census": census}))

    return opening


async def run(adapter, runner, spec, output, proof, results, expectations):
    task, _, replay, first = stage(adapter, spec, output, proof, check=True)
    opening = unchanged_opening_callback(adapter, runner, replay, first.compose_project, first.trial_id, results)
    await native.run_staged(runner, proof.read_bytes(), task, results, expectations, adopted_opening=opening,
                            scope_label="native stable report companion for the exact graded unchanged replay")


def readback(adapter, spec, output, proof, results, expectations):
    _, plan, replay, first = stage(adapter, spec, output, proof, check=True)
    trial, = (results / "trials").iterdir()
    result, result_sha = _read(trial, "result.json")
    scope, tid = trial.name.lower() + "__env", result["id"]
    status, status_sha = _read(results, "matrix-observations.json")
    app, app_sha = _read(results, "source-opening.json")
    opened, opened_sha = _read(results, "unchanged-opening.json")
    ordinary, ordinary_sha = _read(results, "ordinary-closing.json")
    host, host_sha = _read(results, "host.json")
    worker, worker_sha = _read(results, "worker.json")
    cleanup, cleanup_sha = _read(results, "scoped-cleanup.json")
    plan_sha = tagged(proof.read_bytes())
    ancestry = plan["ancestry"]
    old_opening = frozen_json(source_file(GRADED_REPLAY, "unchanged-protected-opening.json"),
                              replay["direct_unchanged_opening_sha256"])
    stamp = datetime.fromisoformat
    if (result["exception_info"] is not None or result["agent_info"]["name"] != "oracle"
            or scope in {first.compose_project, ancestry["adopted_project"]} or tid in {first.trial_id, ancestry["adopted_trial_id"]}
            or status["plan_sha256"] != plan_sha or status["ancestry"] != ancestry
            or status["native_trial_id"] != tid or status["native_result_sha256"] != result_sha
            or status["accepted_grade"] is not None or ordinary_sha != status["ordinary_capture_sha256"]
            or app != status["source_opening"] or app["application_sha256"] != plan["application_sha256"]
            or app["read_only_source_volume"] != scope + "_source"
            or not all(row["project"] == scope for row in (app, opened, ordinary, host, worker))
            or not all(row["trial_id"] == tid for row in (app, opened, ordinary))
            or opened["census"] != old_opening["census"]
            or opened["volumes"] != {name: f"{scope}_{name}" for name in ("db-data", "storage")}
            or not stamp(result["agent_execution"]["finished_at"]) <= stamp(ordinary["capture_finished_utc"])
            < stamp(result["verifier"]["started_at"])
            or cleanup != {"containers": [], "networks": [], "volumes": []}
            or host["host_acknowledged"] is not True or worker["source_role"] != "report-worker"):
        raise ValueError("The native nop companion did not retain the exact unchanged parent, opening and closure")
    writers = host["original_source_receipts"]
    if any(writers[role]["acknowledged"] is not True for role in TRANSFERS if role != CONTROL):
        raise ValueError("A protected writer did not acknowledge the nop companion")
    hashes = {role: writers[role]["sha256"] for role in TRANSFERS if role != CONTROL}
    hashes.update({CONTROL: host["direct_capture"]["sha256"], stable.ROLE: worker["sha256"]})
    if hashes != status["protected_writer_sha256"]:
        raise ValueError("The protected writer readback differs from native closure")
    manifest = tagged(source_file(trial, "artifacts/manifest.json").read_bytes())
    capture = HostCapture(tid, IDENTITY, plan["task_checksum"], plan["task_lock_digest"], plan["variant_world_input_digest"],
                          scope, result_sha, manifest, hashes, ordinary["ordinary_files_sha256"])
    evidence = read_native_capture(trial, capture, TRANSFERS | {stable.ROLE: stable.WORKER})
    world, = (w for w in frozen_json(FREEZE, FREEZE_SHA)["worlds"] if w["world_input_digest"] == first.world_input_digest)
    expected = frozen_json(expectations, world["parent_expectations_sha256"])
    verdicts = native.compare_matrix(evidence, expected, plan["variant_world_spec_digest"])
    roster = frozen_json(spec.with_name("assertion-roster.json"), world["private_files"]["assertion-roster.json"])
    cases = set(roster["criteria"]["TC-U1"]) | {key for key in roster["criteria"]["TC-U2"] if key.startswith(PAGE)}
    if verdicts != status["named_outcomes"] or verdicts.keys() != cases or len(cases) != 32:
        raise ValueError("The unchanged child did not reproduce the exact 32 named matrix observations")
    vectors = frozen_json(stable.ROOT / "reports/v2/tenantcloud-expected-benchmark-vectors.json", EXPECTED_VECTOR_SHA)
    ref = vectors["evidence_matrix"]
    baseline = frozen_json(stable.ROOT / ref["path"], ref["sha256"])
    parity = {key: value == baseline["rows"][key]["final_source_join"]["nop"]["outcome"] for key, value in verdicts.items()}
    transport = _transport(trial, result, hashes, adapter.materializer.original.worker_ack)
    if replay["named_replay_observations"] != TYPED_ROWS:
        raise ValueError("The retained same-origin replay does not cover its exact designated typed rows")
    return {"schema_version": "tenantcloud-native-graded-nop-stable-companion-v1",
            "native_trial_id": tid, "native_project": scope, "native_task": IDENTITY,
            "native_task_checksum": plan["task_checksum"], "native_task_lock_digest": plan["task_lock_digest"],
            "native_result_sha256": result_sha, "native_result_path": (trial / "result.json").relative_to(stable.ROOT).as_posix(),
            "artifact_manifest_sha256": manifest, "ancestry": ancestry, "plan_sha256": plan_sha,
            "world_spec_digest": plan["variant_world_spec_digest"], "world_input_digest": plan["variant_world_input_digest"],
            "retained_app_sha256": app["application_sha256"], "protected_writer_sha256": hashes,
            "named_outcomes": verdicts, "frozen_named_outcome_parity": parity, "scoped_teardown": cleanup,
            "paired_typed_outcomes": {key: True for cases in TYPED_ROWS.values() for key in cases},
            "evidence_sha256": {"matrix": status_sha, "source": app_sha, "opening": opened_sha, "ordinary": ordinary_sha,
                                "host": host_sha, "worker": worker_sha, "cleanup": cleanup_sha} | transport,
            "transport_rewards": result["verifier_result"]["rewards"], "accepted_native_grade": None}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "check", "run", "audit"))
    for arg in ("spec", "output", "proof"):
        cli.add_argument(arg, type=lambda path: Path(path).resolve())
    for arg in ("results", "expectations", "report"):
        cli.add_argument(f"--{arg}", type=lambda path: Path(path).resolve())
    args = cli.parse_args()
    sys.path[:0] = [str(ADAPTER), str(NATIVE_TOOLS)]
    import submitted_migration as adapter
    import run_native_replay as runner

    arguments = (args.spec, args.output, args.proof)
    if args.action == "run":
        os.environ.update({"HARBOR_TELEMETRY": "0", "COMPOSE_PARALLEL_LIMIT": "1", "PYTHONDONTWRITEBYTECODE": "1"})
        asyncio.run(run(adapter, runner, *arguments, args.results, args.expectations))
    elif args.action == "audit":
        result = readback(adapter, *arguments, args.results, args.expectations)
        with args.report.open("xb") as stream:
            stream.write(stable._json(result))
    else:
        stage(adapter, *arguments, check=args.action == "check")
