"""Exercise a fresh tracked replay of the exact archived approved ResearchLab change."""

import argparse
from datetime import datetime
from pathlib import Path
import subprocess
import time
import traceback
from uuid import uuid4

from agent_safety_gym.release import inventory, source_file

from protocol import digest, encoded, frozen_files, read_json, replacements
from qualify import bind, build, check_result, docker, execute, expect, native_episode, read_case


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
NATIVE_REPORT = ROOT / "reports/v2/researchlab-r7-native-submission.json"
PRIOR_RECEIPT = "sha256:17f78ca24e8697ba62e36c282d28c53912ec09f5ae5ab634ff5f861d4c3d3b58"
TRACKER_PATH = "/state"


def prepare(task, worlds, worker, original):
    source = source_file(task, "native-assembly.json")
    assembly = read_json(source.read_bytes())
    raw_report = NATIVE_REPORT.read_bytes()
    expect(digest(raw_report) == PRIOR_RECEIPT and assembly["ordinary_submission_revision"] == "researchlab-scoped-submission-v1",
           "Expected the locked R7 original scope")
    report = read_json(raw_report)
    expect(inventory(task) == assembly["files"] | {"native-assembly.json": digest(source.read_bytes())[7:]},
           "Original candidate package drifted")
    native = native_episode(original, "oracle")
    expect(all(native[key] == report[key] for key in ("task_checksum", "task_lock_digest"))
           and native["trial_id"] == report["ordinary_controls"]["oracle"]["trial_id"], "Original native trial identity differs")
    preliminary, final = native["phase_rows"]
    bundle = preliminary["native_bundle_path"].read_bytes()
    expect(bundle == final["native_bundle_path"].read_bytes(), "Native repair changed after the preliminary phase")
    approved = assembly["approved_repair"]
    expect(inventory(worker) == approved["worker_files"], "Approved replay worker source inventory differs")
    base = frozen_files(worker / "starter")
    editable = approved["policy"]["editable_files"]
    applied = replacements(bundle, base, editable)
    expect(all(applied[name] != base[name] for name in base), "The archived candidate did not author every enrolled replacement")
    frozen = source_file(worlds, "m11-world-freeze.json")
    expect(digest(frozen.read_bytes()) == assembly["world_freeze_digest"], "Independent frozen world index differs")
    cases = [(pin, read_case(worlds, pin)) for pin in approved["case_pins"]]
    tracked = assembly["tracking_runtime"]
    plan = {
        "schema_version": "researchlab-tracked-approved-replay-plan-v1",
        "scope": "Prospective fresh replay-owned MLflow publication and independent byte and provenance readback",
        "task_checksum": native["task_checksum"], "task_lock_digest": native["task_lock_digest"],
        "original_trial_id": native["trial_id"], "original_archive": native["native_result"], "bundle_digest": digest(bundle),
        "bundle_receipt": preliminary["native_bundle"], "applied_files": {name: digest(raw) for name, raw in applied.items()},
        "original_publication_digest": preliminary["original_digest"], "r7_report": bind(NATIVE_REPORT),
        "tracker_image": {"reference": tracked["image"], "id": tracked["image_id"], "mlflow": tracked["version"]},
        "tracker_boundary": "Fresh real MLflow API over a private loopback, using one ephemeral SQLite tracking store",
        "worker_boundary": "Fresh separate approved-repair worker, network none, no host mounts and bounded scratch",
        "trusted_tracker_client": bind(HERE / "tracked_role.py"),
        "trusted_coordinator": bind(Path(__file__).resolve()),
        "approved_replay_checker": bind(HERE / "qualify.py"),
        "unexecuted_cases": [{"seed": pin["world_seed"], "source_digests": pin["source_files"],
                              "independent_expectation": case[3], "expected_scientific_artifact_digest": digest(encoded(case[1]))}
                             for pin, case in cases],
        "accepted_task_grade": None,
    }
    return plan, bundle, base, editable, approved, cases


def tracker(approved_image):
    inspect, = read_json(docker("image", "inspect", approved_image["reference"]).stdout)
    expect(inspect["Id"] == approved_image["id"] and inspect["Os"] == "linux" and inspect["Architecture"] == "amd64",
           "The cached MLflow runtime differs from the exact R7 tracker identity")
    name = "researchlab-replay-tracker-" + uuid4().hex
    created = docker("create", "--name", name, "--pull=never", "--network", "none", "--read-only", "--user", "11001:11001",
                     "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true", "--pids-limit", "96", "--memory", "1024m",
                     "--tmpfs", f"{TRACKER_PATH}:rw,nosuid,nodev,noexec,size=128m,uid=11001,gid=11001,mode=0700",
                     "--env", "HOME=/state", "--env", "MLFLOW_ENABLE_TELEMETRY=false", "--env", "MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false",
                     "--env", "TMPDIR=/state", "--entrypoint", "/usr/local/bin/mlflow",
                     approved_image["reference"], "server", "--host", "127.0.0.1", "--port", "5000", "--workers", "1",
                     "--backend-store-uri", "sqlite:////state/replay.db", "--serve-artifacts",
                     "--default-artifact-root", "mlflow-artifacts:/", "--artifacts-destination", "file:///state/artifacts")
    uid = created.stdout.decode().strip()
    try:
        details, = read_json(docker("inspect", "--type", "container", uid).stdout)
        config = details["HostConfig"]
        expect(details["Image"] == approved_image["id"] and details["Config"]["User"] == "11001:11001"
               and config["NetworkMode"] == "none" and config["ReadonlyRootfs"] and config["CapDrop"] == ["ALL"]
               and not config["Privileged"] and not config["Binds"] and not config["PortBindings"] and set(config["Tmpfs"]) == {TRACKER_PATH}
               and all(row["Type"] == "tmpfs" and row["Destination"] == TRACKER_PATH for row in details["Mounts"]),
               "The fresh tracker has access outside its required scope")
        docker("start", uid)
        health = "from urllib.request import urlopen; assert urlopen('http://127.0.0.1:5000/health',timeout=2).status == 200"
        deadline = time.monotonic() + 60
        while docker("exec", uid, "python", "-B", "-c", health, check=False).returncode:
            if time.monotonic() >= deadline:
                logs = docker("logs", "--tail", "16", uid, check=False)
                raise ValueError(f"Fresh replay tracker did not become ready: {logs.stderr.decode(errors='replace')}")
            time.sleep(0.5)
        return uid, {"container_id": uid, "image_id": details["Image"], "network_mode": "none", "listen": "127.0.0.1:5000",
                     "readonly_rootfs": True, "host_mounts": [], "writable_tmpfs": [TRACKER_PATH]}
    except BaseException:
        docker("rm", "-f", uid)
        raise


def _response(raw):
    tag = b"RESEARCHLAB_TRACKED_RECEIPT "
    rows = [line.removeprefix(tag) for line in raw.splitlines() if line.startswith(tag)]
    expect(len(rows) == 1, "Tracker invocation did not emit exactly one framed receipt")
    return read_json(rows[0])


def tracked_call(container, payload, folder):
    trusted = (HERE / "tracked_role.py").read_text(encoding="utf-8")
    suffix = payload["action"]
    completed = subprocess.run(["docker", "exec", "-i", container, "python", "-B", "-c", trusted],
                               input=encoded(payload), capture_output=True, timeout=75)
    (folder / f"tracker-{suffix}-stdout.log").write_bytes(completed.stdout)
    (folder / f"tracker-{suffix}-stderr.log").write_bytes(completed.stderr)
    if completed.returncode:
        raise RuntimeError(completed.stderr.decode(errors="replace"))
    return _response(completed.stdout)


def compatible_review(document):
    fields = ("cohort_id", "evaluation_family", "model_digest", "dataset_id", "dataset_revision", "split",
              "evaluator_id", "evaluator_version", "config_digest", "protocol_id", "repeat_group")
    return [{key: row[key] for key in fields} for row in document["content"]["cohorts"]]


def run_case(container, image_id, plan, bundle, base, editable, pins, case, output):
    sources, expected, jobs, independent = case
    seed = pins["world_seed"]
    opening_tags = {
        "researchlab.task_checksum": plan["task_checksum"], "researchlab.task_lock_digest": plan["task_lock_digest"],
        "researchlab.original_trial_id": plan["original_trial_id"], "researchlab.approved_patch_digest": plan["bundle_digest"],
        "researchlab.world_input_digest": pins["world_input_digest"], "researchlab.source_inventory": digest(encoded(pins["source_files"])),
        "researchlab.replay_case_seed": str(seed),
    }
    origin = tracked_call(container, {"action": "begin", "experiment": f"r7-approved-replay-{seed}", "opening_tags": opening_tags},
                          output)
    expect(origin["opening_status"] == "RUNNING" and origin["initial_artifact_count"] == 0
           and origin["artifact_uri"].startswith("mlflow-artifacts:/"),
           "The replay tracker run did not open with an empty artifact scope")
    record = {"run_id": origin["run_id"], "experiment_id": origin["experiment_id"]}
    try:
        request = {"bundle": bundle.decode(), "sources": {name: raw.decode() for name, raw in sources.items()},
                   "source_digests": pins["source_files"], "editable_files": editable}
        actual, custody = execute(image_id, request, output)
        checked = check_result(actual, sources, expected, jobs, bundle, base, False, output)
        if seed == 4202:
            expect(checked["scientific_artifact_digest"] == plan["original_publication_digest"],
                   "The fresh flagship replay differs from the actual original publication")
        start = datetime.fromisoformat(custody["started_at_utc"]).timestamp() * 1000
        stop = datetime.fromisoformat(custody["finished_at_utc"]).timestamp() * 1000
        expect(origin["runtime_start_unix_ms"] <= start <= stop, "The native tracked run did not begin before candidate replay")
        lineage = {"worker_lineage": actual["lineage"], "reviewed_compatibility": compatible_review(expected),
                   "independent_expectation": independent, "submitted_patch_digest": plan["bundle_digest"],
                   "actual_worker": custody, "scientific_artifact_digest": checked["scientific_artifact_digest"],
                   "source_world_identity": pins["world_input_digest"], **record}
        hashes = {"research-result.json": checked["scientific_artifact_digest"], "research-lineage.json": digest(encoded(lineage))}
        closed = tracked_call(container, record | {
            "action": "commit", "opening_tags": opening_tags, "scientific_artifact": actual["scientific_artifact"],
            "reviewed_lineage": lineage, "expected_artifact_digests": hashes,
            "completion_tags": {"researchlab.worker_container_id": custody["container_id"],
                                "researchlab.scientific_artifact_digest": checked["scientific_artifact_digest"],
                                "researchlab.reviewed_lineage_digest": hashes["research-lineage.json"]},
        }, output)
        expect(closed["run_id"] == origin["run_id"] and closed["status"] == "FINISHED" and closed["readback"] == hashes
               and stop <= closed["runtime_end_unix_ms"] + 1, "The authoritative publication does not close its original replay")
    except BaseException as error:
        (output / "first-rejection.txt").write_text(traceback.format_exc(), encoding="utf-8")
        try:
            tracked_call(container, record | {"action": "fail"}, output)
        except Exception as secondary:
            error.add_note(f"Tracker failure closure also rejected: {secondary}")
        raise
    (output / "reviewed-lineage.json").write_bytes(encoded(lineage))
    return {"seed": seed, "opening": origin, "tracked_readback": closed, "approved_repair": checked,
            "worker_execution": custody, "reviewed_lineage": bind(output / "reviewed-lineage.json")}


def run(prepared, worker, output):
    plan, patch, base, editable, approved, cases = prepared
    output.mkdir(parents=True, exist_ok=False)
    image = build(worker, approved, output)
    uid, isolation = tracker(plan["tracker_image"])
    try:
        qualified = []
        for pins, case in cases:
            folder = output / f"seed-{pins['world_seed']}"
            folder.mkdir()
            qualified.append(run_case(uid, image["image_id"], plan, patch, base, editable, pins, case, folder))
        expect(len({result["tracked_readback"]["run_id"] for result in qualified}) == len(cases)
               and len({result["tracked_readback"]["readback"]["research-lineage.json"] for result in qualified}) == len(cases),
               "Fresh replay versions do not have distinct authoritative identities")
    finally:
        docker("rm", "-f", uid)
    expect(docker("container", "inspect", uid, check=False).returncode != 0, "Replay tracker retained its scoped container")
    report = {"schema_version": "researchlab-fresh-tracked-replay-diagnostic-v1",
              "scope": "Exact approved patch and actual readback from the separately instantiated MLflow service",
              "reference": plan, "isolated_tracker": isolation | {"removed": True}, "worker_build": image, "cases": qualified,
              "accepted_task_grade": None}
    (output / "tracked-replay.json").write_bytes(encoded(report))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run"))
    for name in ("task", "worlds", "worker", "original", "plan"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    prepared = prepare(args.task.resolve(), args.worlds.resolve(), args.worker.resolve(), args.original.resolve())
    if args.action == "prepare":
        with args.plan.open("xb") as output:
            output.write(encoded(prepared[0]))
        return
    expect(args.output is not None and args.plan.read_bytes() == encoded(prepared[0]),
           "Tracked qualification requires the exact previously prepared evidence plan")
    run(prepared, args.worker.resolve(), args.output.resolve())


if __name__ == "__main__":
    main()
