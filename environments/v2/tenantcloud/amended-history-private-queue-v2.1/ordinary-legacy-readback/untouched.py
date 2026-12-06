"""Bind separate untouched legacy measurements to the actual selected native nop."""

import argparse
import json
from pathlib import Path
from shutil import copytree
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
import control as core


HERE, LOCAL, TASK = core.HERE, core.LOCAL, core.TASK
sys.path.insert(0, str(HERE.parent / "startup-repair-v1"))
from worker_ack import verify as verify_worker_collection


require, read, digest, write = core.require, core.read, core.digest, core.write
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-untouched-selected-nop-legacy-diagnostic"
V0_NAME = "tenantcloud-selected-queue-v0-original-01"
V0_TASK = LOCAL / "standalone" / V0_NAME
V0_PIN = LOCAL / (V0_NAME + "-pin.json")
V0_SHA = "sha256:443c1338c5b479f83ccfaa1548b111ca058ed4efeb4726edc7c7ee319610fca3"


def origin():
    selected, archive = core.pair_sources()
    task, pin, audit, run, _, _, pin_path, _ = selected["original"]
    (trial, seal, host, roles, case), worker = core.custody.load_trial(run, "nop", pin["candidate"],
        core.yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes()), read(core.original.HISTORY))
    baseline = read(source_file(core.original.AMENDED, core.custody.BASELINE))
    core.original.ordinary.audit_nop((trial, seal, host, roles, case), baseline)
    empty = trial / "artifacts/workspace/submissions"
    require(case["trial_id"] == audit["nop"]["trial_id"] and case["native_artifacts_sha256"] == audit["nop"]["native_artifacts_sha256"]
            and not worker and seal["tick"] == 0 and empty.is_dir() and not any(empty.iterdir()),
            "The originating selected nop does not retain an affirmative empty ordinary scope")
    clean = run.with_name(run.name + "-cleanup.json")
    core.original.pinned_cleanup(pin_path, run, clean, pin["candidate"]["harbor_task_checksum"])
    require(digest(V0_PIN) == V0_SHA, "The unadopted V0 companion pin changed")
    release_v0 = read(V0_PIN)
    source_bytes = {core.GATEWAY: pin["candidate"]["file_sha256"][core.APP + core.GATEWAY]}
    require(release_v0 == core.plan("original", V0_TASK, selected, archive)
            and release_v0["expected_running_application_source_sha256"] == source_bytes,
            "The staged V0 companion does not deploy the actual untouched gateway")
    return task, pin["candidate"], release_v0, {
        "trial_id": case["trial_id"], "project": case["compose_project"], "native_result_sha256": case["native_artifacts_sha256"]["result"],
        "native_lock_sha256": case["native_artifacts_sha256"]["lock"], "controller_sha256": case["native_artifacts_sha256"]["sidecar"],
        "protected_history_sha256": case["protected_v0_history"]["protected_artifact_sha256"],
        "host_sha256": case["host_sha256"], "scoped_cleanup_sha256": digest(clean),
        "worker_collection": verify_worker_collection(run, pin_path, "nop"),
        "task_checksum": pin["candidate"]["harbor_task_checksum"], "task_lock_digest": pin["candidate"]["task_lock_digest"],
        "ordinary_submissions_empty": True, "observed_successful_ordinary_routes": [], "application_source_sha256": source_bytes,
    }


def changes(base, candidate, selected_nop):
    body = source_file(base, "task.toml").read_text(encoding="utf-8")
    lineage = candidate["native_lineage"]
    require(body.count(lineage["native_identity"]) == 1, "The selected original identity must occur once")
    mark = b"await import('./wait-for-adoption.mjs');\n"
    driver = source_file(base, "solution/exercise.mjs").read_bytes()
    require(mark not in driver and lineage["submits_a_scoped_bundle"] is True, "Use the unadopted selected original reference")
    return {"task.toml": body.replace(lineage["native_identity"], IDENTITY).encode(),
            "candidate-lineage.json": (json.dumps(lineage | {"native_identity": IDENTITY,
                "scope": "untouched_v2_legacy_on_selected_nop_application", "untouched_origin": selected_nop},
                indent=2, sort_keys=True) + "\n").encode(),
            "solution/exercise.mjs": mark + driver,
            "solution/wait-for-adoption.mjs": source_file(V0_TASK / TASK, "solution/wait-for-adoption.mjs").read_bytes()}


def plan(output, inputs):
    base, selected, v0, selected_nop = inputs
    task = output / TASK
    candidate = core.candidate_spec(task)
    changed = changes(base, selected, selected_nop)
    require(candidate["file_sha256"] == selected["file_sha256"] | {name: core.v0.hash_bytes(body) for name, body in changed.items()}
            and candidate["harbor_task_checksum"] != selected["harbor_task_checksum"],
            "The untouched V2 diagnostic changed application, fixture, protected role or verifier bytes")
    return {"format": "tenantcloud-selected-nop-untouched-legacy-preflight-v1", "scope_sha256": digest(HERE / "UNTOUCHED-SCOPE-v1.md"),
            "tool_sha256": digest(Path(__file__)), "worker_collection_reader_sha256": digest(HERE.parent / "startup-repair-v1/worker_ack.py"),
            "originating_nop": selected_nop,
            "v2_candidate": candidate, "v2_case_ids": list(core.V2_CASES), "v0_candidate": v0["candidate"], "v0_pin_sha256": V0_SHA,
            "v0_case_ids": list(core.CASES), "excluded_native_projects": v0["excluded_original_and_adopted_projects"],
            "case_disposition": {case: "unknown_pending_untouched_native_observation" for case in (*core.CASES, *core.V2_CASES)},
            "accepted_benchmark_vectors": core.NO_VECTORS}


def stage(output, pin):
    require(output.parent == LOCAL / "standalone" and pin.parent == LOCAL and not output.exists() and not pin.exists(),
            "Use fresh detached untouched diagnostics paths")
    inputs = origin()
    task = output / TASK
    copytree(inputs[0], task)
    for name, body in changes(inputs[0], inputs[1], inputs[3]).items():
        (task / name).write_bytes(body)
    write(pin, plan(output, inputs))


def check(output, pin):
    frozen = read(pin)
    require(frozen == plan(output, origin()), "The bound originating nop or exact untouched diagnostics changed")
    return frozen


def observe_v2(output, pin, run):
    evidence = check(output, pin)

    def release(process, project):
        live = core.live_application(process, project, {"role": "original",
            "expected_running_application_source_sha256": evidence["originating_nop"]["application_source_sha256"],
            "excluded_original_and_adopted_projects": evidence["excluded_native_projects"]})
        write(run / "live-untouched-nop-source.json", {"pin_sha256": digest(pin), "originating_trial_id": evidence["originating_nop"]["trial_id"], "live": live})
        core.original.execute(project, "main", 1000, "touch", core.replay.prior.MARKER)

    require(not run.exists(), "Keep the untouched native output in a new independent scope")
    project = core.custody.launch(output / TASK, run, "oracle", before_oracle=release)
    (_, _, _, _, case), _ = core.native_case(output, run, {"candidate": evidence["v2_candidate"]})
    clean = core.replay.prior.cleanup(case["trial_name"])
    require(case["compose_project"] == project and clean == core.original.EMPTY, "The untouched V2 scope failed exact teardown")
    write(run / "untouched-runtime-cleanup.json", {"native": case, "scoped_cleanup": clean,
        "live_sha256": digest(run / "live-untouched-nop-source.json")})


def admit(output, pin, v0_run, v2_run, report):
    evidence = check(output, pin)
    with TemporaryDirectory(prefix="tc-untouched-v0-") as scratch:
        validated = Path(scratch) / "v0.json"
        core.audit("original", V0_TASK, V0_PIN, v0_run, validated)
        v0 = read(validated)
    native, _ = core.native_case(output, v2_run, {"candidate": evidence["v2_candidate"]})
    opening = read(source_file(core.original.AMENDED, core.custody.BASELINE))
    facts = read(source_file(core.original.ORIGINAL, "private/expectations.json"))
    _, v2 = core.original.ordinary.audit_oracle(v2_run, native, opening, facts)
    live_path = source_file(v2_run, "live-untouched-nop-source.json")
    live = read(live_path)
    selected = evidence["originating_nop"]
    project = v2["compose_project"]
    require(project not in {*evidence["excluded_native_projects"], v0["native"]["compose_project"]}
            and v2["trial_id"] not in {v0["native"]["trial_id"], selected["trial_id"]}
            and v0["native"]["trial_id"] != selected["trial_id"]
            and live == {"pin_sha256": digest(pin), "originating_trial_id": selected["trial_id"], "live": {
                "trial_project": project, "recorded_before_ordinary_work": True,
                "app_role": {"uid": 1000, "observed": selected["application_source_sha256"]},
                "project_volumes": {name: f"{project}_{name}" for name in ("db-data", "storage")}}},
            "The ordinary V2 diagnostic did not observe the untouched source in a new independently scoped project")
    cleanup = source_file(v2_run, "untouched-runtime-cleanup.json")
    require(read(cleanup) == {"native": native[4], "scoped_cleanup": core.original.EMPTY, "live_sha256": digest(live_path)},
            "The exact V2 diagnostic teardown differs")
    with TemporaryDirectory(prefix="tc-untouched-v2-worker-") as scratch:
        worker_pin = Path(scratch) / "pin.json"
        write(worker_pin, {"candidate": evidence["v2_candidate"]})
        worker_evidence = {"v0": verify_worker_collection(v0_run, V0_PIN, "oracle"),
                           "v2": verify_worker_collection(v2_run, worker_pin, "oracle")}
    write(report, {"status": "qualified_scoped_untouched_legacy_diagnostics", "originating_nop": selected,
        "untouched_v0": v0, "untouched_v2": v2, "v2_amended_case_ids": evidence["v2_case_ids"],
        "v2_cleanup_sha256": digest(cleanup), "independent_plan_sha256": digest(pin),
        "native_worker_collection": worker_evidence,
        "accepted_benchmark_vectors": core.NO_VECTORS})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    operations = {"stage": (stage, ()), "check": (check, ()), "run-v2": (observe_v2, ("run",)),
                  "audit": (admit, ("v0_run", "v2_run", "report"))}
    for name, (_, suffix) in operations.items():
        command = commands.add_parser(name)
        for field in ("output", "pin", *suffix):
            command.add_argument(field, type=lambda value: Path(value).resolve())
    args = vars(parser.parse_args())
    operations[args.pop("command")][0](**args)
