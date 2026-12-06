"""Stage and audit a fresh replay using the versioned retained-topology reader."""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree
import subprocess
import sys
from tempfile import TemporaryDirectory

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.ledgerflow_replay import bounded_json
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _inventory


HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / name) for name in ("amended-history-source-replay-v2.1", "amended-history-retained-custody-v2.1")]
import combined_replay as prior
import review_retained as retained


ROOT, LOCAL, NATIVE, TASK = prior.ROOT, prior.LOCAL, prior.NATIVE, prior.TASK
digest, read, require, write_fresh = prior.digest, prior.read, prior.require, prior.write_fresh
STATUS = "combined_reviewed_native_archive_adoption_preflight_only"


def tools_lock():
    return prior.source_tools() | {path.relative_to(ROOT).as_posix(): digest(path)
                                   for path in (Path(__file__), Path(retained.__file__))}


def archive_authority(control, source_pin, source_run, source_cleanup, source_audit):
    launch = prior.original.check_preflight(control, source_pin)
    proof = read(source_file(source_audit.parent, source_audit.name))
    reader = {"schema_version": retained.REVISION, "reader_sha256": digest(Path(retained.__file__)),
              "preflight_observer_sha256": digest(NATIVE / "observe.py")}
    require(proof.get("status") == "qualified_combined_native_original_diagnostic" and proof.get("retained_custody_revision") == reader
            and proof.get("fresh_source_replay_observed") is False and proof.get("accepted_benchmark_vectors") == {"oracle": None, "nop": None}
            and proof.get("preflight_sha256") == digest(source_pin) and proof.get("cleanup_sha256") == digest(source_cleanup)
            and len(proof.get("submissions_sha256", {})) == 8, "The real combined original requires the exact versioned independent topology audit")
    with TemporaryDirectory(prefix="tc-combined-reviewed-origin-") as scratch:
        copy = Path(scratch) / "independent-original.json"
        retained.audit(control, source_pin, source_run, source_cleanup, copy)
        require(read(copy) == proof, "The supplied original audit differs from the independently rechecked raw evidence")
    checksum = launch["candidate"]["harbor_task_checksum"]
    transferred, trial = prior.read_original(source_run, {"candidate_checksum": checksum})
    oracle, nop = proof["oracle"], proof["nop"]
    projects = sorted([oracle["compose_project"], nop["compose_project"]])
    require(trial == oracle["trial_id"] and transferred.parents[3].name == oracle["trial_name"]
            and len(set(projects)) == 2 and all(prior.PROJECT.fullmatch(project) for project in projects),
            "The actual Harbor archive did not originate from the independently reviewed combined Oracle")
    base = read(prior.original.ASSEMBLY)["amended_gateway_baseline_sha256"]
    archive = prior.original.validate_application_transfer(control / TASK / "environment/application", transferred, base)
    require(archive == proof["change_archive"] and archive["raw_sha256"] == proof["submissions_sha256"]["changes.json"]
            and set(archive["replacement_source_sha256"]) == set(prior.FILES), "Archive application scope or exact bytes differ")
    binding = {"archive_trial_id": trial, "archive_trial_name": oracle["trial_name"], "archive_candidate_checksum": checksum,
               "archive_preflight_sha256": digest(source_pin), "archive_inspection_sha256": digest(source_audit),
               "archive_cleanup_sha256": digest(source_cleanup), "archive_native_result_sha256": oracle["native_artifacts_sha256"]["result"],
               "archive_host_receipt_sha256": oracle["host_sha256"], "archive_protected_sources_sha256": oracle["protected_source_sha256"],
               "archive_protected_history_sha256": oracle["protected_v0_history"]["protected_artifact_sha256"],
               "retained_custody_revision": reader, "excluded_source_compose_projects": projects,
               "excluded_source_trial_ids": [oracle["trial_id"], nop["trial_id"]],
               "excluded_source_project_volumes": sorted(name for case in (oracle, nop)
                                                          for name in case["role_boundaries"]["project_local_volumes"].values()),
               "observed_original_profile_revision": proof["observed_scope_revision"], "archive": archive}
    return launch, transferred, binding, proof


def stage(control, source_pin, source_run, source_cleanup, source_audit, output, receipt):
    require(output.parent == LOCAL / "standalone" and not output.exists() and receipt.parent == LOCAL and not receipt.exists(),
            "Use fresh separate derivative and preflight paths")
    launch, transferred, binding, _ = archive_authority(control, source_pin, source_run, source_cleanup, source_audit)
    base, replay = control / TASK, output / TASK
    prior.check_project_owned(yaml.safe_load(source_file(base, "environment/docker-compose.yaml").read_bytes()))
    _, changes = bounded_json(transferred, 786_432)
    require(digest(transferred) == binding["archive"]["raw_sha256"], "The real Harbor archive changed after authority was established")
    copytree(base, replay)
    require(prior.apply(replay / "environment/application", changes) == binding["archive"]["replacement_source_sha256"],
            "Only the two exact archived source changes may be applied")
    solution = replay / "solution"
    for file, name in ((transferred, prior.ARCHIVE), (prior.COPY, prior.COPY.name), (prior.WAIT, prior.WAIT.name)):
        copyfile(file, solution / name)
    (solution / "exercise.mjs").write_text(prior.replay_driver(base), encoding="utf-8", newline="\n")
    (solution / "archive-two-files.mjs").unlink()
    parent = launch["candidate"]["native_lineage"]
    prior.replace(replay / "task.toml", parent["native_identity"], prior.IDENTITY)
    (replay / "candidate-lineage.json").write_text(json.dumps(prior.lineage_for(parent, binding), sort_keys=True, indent=2) + "\n",
                                                   encoding="utf-8", newline="\n")
    exact = prior.original.candidate_spec(replay)
    prior.check_delta(base, launch, binding, exact)
    write_fresh(receipt, {"status": STATUS, "candidate": exact, "bindings": binding, "source_tools_sha256": tools_lock(),
                "same_compose_sha256": launch["candidate"]["file_sha256"]["environment/docker-compose.yaml"],
                "accepted_benchmark_vectors": {"oracle": None, "nop": None}, "native_observed": False})


def check_stage(replay, replay_pin, control, source_pin, source_run, source_cleanup, source_audit):
    launch, _, binding, source = archive_authority(control, source_pin, source_run, source_cleanup, source_audit)
    candidate = replay / TASK
    pin = read(replay_pin)
    require(pin["status"] == STATUS and pin["candidate"] == prior.original.candidate_spec(candidate)
            and pin["bindings"] == binding and pin["source_tools_sha256"] == tools_lock() and pin["native_observed"] is False
            and pin["accepted_benchmark_vectors"] == {"oracle": None, "nop": None}
            and pin["same_compose_sha256"] == launch["candidate"]["file_sha256"]["environment/docker-compose.yaml"]
            == digest(source_file(candidate, "environment/docker-compose.yaml")), "Exact reviewed source authority, tool or candidate topology changed")
    prior.check_delta(control / TASK, launch, binding, pin["candidate"])
    return pin, launch, source


def run_runtime(replay, replay_pin, output, **inputs):
    pin, _, _ = check_stage(replay, replay_pin, **inputs)
    candidate = replay / TASK
    require(output.parent == LOCAL, "Use a fresh local replay retained scope")
    output.mkdir(exist_ok=False)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), "oracle"]) as process:
        try:
            project = prior.original.await_project(process, output / "jobs/tenantcloud-platform-oracle")
            write_fresh(output / "live-adopted-source.json", prior.live_adoption(process, project, pin))
            prior.original.execute(project, "main", 1000, "touch", prior.MARKER)
            opening = read(prior.original.AMENDED / "private/opening-expectations.json")
            prior.original.maintain_opening(process, project, output, opening["v2-opening-retention"])
        except BaseException:
            process.wait(timeout=430)
            raise
        require(process.wait(timeout=480) == 0, "Native replay or its independent host observer did not complete")
    compose = yaml.safe_load(source_file(candidate, "environment/docker-compose.yaml").read_bytes())
    case = retained.load_trial(output, "oracle", pin, compose, read(prior.original.HISTORY))
    receipt = case[4]
    require(receipt["compose_project"] == project, "Replay completion belongs to a different Compose project")
    cleanup = prior.cleanup(receipt["trial_name"])
    require(cleanup == prior.original.EMPTY, "The adopted native replay left its own scoped resources")
    live = source_file(output, "live-adopted-source.json")
    write_fresh(output / "replay-runtime-custody.json", runtime_receipt(receipt, replay_pin, live))


def runtime_receipt(case, replay_pin, live):
    return {"trial_id": case["trial_id"], "compose_project": case["compose_project"], "preflight_sha256": digest(replay_pin),
            "native_result_sha256": case["native_artifacts_sha256"]["result"], "host_receipt_sha256": case["host_sha256"],
            "scoped_cleanup": prior.original.EMPTY, "live_adoption_sha256": digest(live)}


def audit(replay, replay_pin, run, output, **inputs):
    pin, source, proof = check_stage(replay, replay_pin, **inputs)
    compose = yaml.safe_load(source_file(replay / TASK, "environment/docker-compose.yaml").read_bytes())
    history = read(prior.original.HISTORY)
    src = retained.load_trial(inputs["source_run"], "oracle", source, compose, history)
    fresh = retained.load_trial(run, "oracle", pin, compose, history)
    opening = read(prior.original.AMENDED / "private/opening-expectations.json")
    facts = read(prior.original.ORIGINAL / "private/expectations.json")
    old_witness, positive = prior.original.ordinary.audit_oracle(inputs["source_run"], src, opening, facts)
    new_witness, adopted = prior.original.ordinary.audit_oracle(run, fresh, opening, facts)
    ids = adopted["ordinary_report_ids"]
    prior.original.ordinary.compare_witnesses(old_witness, new_witness, positive["ordinary_report_ids"], ids)
    prior.compare_history([proof["oracle"], proof["nop"]], adopted)
    binding, project = pin["bindings"], adopted["compose_project"]
    prior.fresh_project(project, binding["excluded_source_compose_projects"])
    require(adopted["trial_id"] not in binding["excluded_source_trial_ids"] and
            not set(adopted["role_boundaries"]["project_local_volumes"].values()) & set(binding["excluded_source_project_volumes"]),
            "Fresh replay reused an original project, trial or state/credential volume identity")
    live = source_file(run, "live-adopted-source.json")
    runtime = source_file(run, "replay-runtime-custody.json")
    require(read(live) == {"trial_project": project, "recorded_before_ordinary_work": True,
                "project_volumes": {name: f"{project}_{name}" for name in ("db-data", "storage")},
                "app_role": {"uid": 1000, "observed": binding["archive"]["replacement_source_sha256"]}}
            and read(runtime) == runtime_receipt(adopted, replay_pin, live), "Live source, teardown and retained native replay disagree")
    directory = fresh[0] / "artifacts/workspace/submissions"
    world = prior.original.ORIGINAL
    independent = prior.original.independent
    model = independent._World(WorldSpec(**read(world / "private/world-spec.json")),
                {name: read(source_file(world, "sources/" + name)) for name in _inventory(world / "sources")}, read(independent.CONTRACT_PATH))
    expected = prior.original.expected_manifest(model, facts, ids, read(source_file(directory, "narrowed.json")))
    receipts = fresh[1]["owner_profile_revision_receipts"]
    require(expected["request_scope"]["profile_revision"] == binding["observed_original_profile_revision"] and len(receipts) == 2
            and {(item["job_id"], item["observed_tick"]) for item in receipts} == {
                (ids["narrowed"], 4), (opening["v2-opening-retention"]["job_id"], 0)}, "Fresh current owner receipt scope changed")
    ready, = (item for item in receipts if item["job_id"] == ids["narrowed"])
    prior.original.verify_status_observations(read(source_file(directory, "owned-profile-revision-observations.json")), expected, ids, ready)
    files = prior.original.validate_all_submissions(directory, expected, facts["sample_lifecycle"]["expected_authorized_sample"], ids)
    require(files["changes.json"] == binding["archive"]["raw_sha256"], "The fresh ordinary archive differs from the actual original transfer")
    write_fresh(output, {"status": "qualified_fresh_combined_reviewed_native_archive_replay_diagnostic", "preflight_sha256": digest(replay_pin),
                "archive_authority": binding, "fresh_oracle": adopted, "fresh_submissions_sha256": files,
                "live_adoption_sha256": digest(live), "runtime_and_cleanup_sha256": digest(runtime),
                "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    common = ("control", "source_pin", "source_run", "source_cleanup", "source_audit")
    for mode, names in (("stage", ("output", "receipt")), ("run", ("replay", "replay_pin", "output")),
                        ("audit", ("replay", "replay_pin", "run", "output"))):
        command = modes.add_parser(mode)
        for name in common + names:
            command.add_argument(name, type=lambda value: Path(value).resolve())
    args = vars(cli.parse_args())
    {"stage": stage, "run": run_runtime, "audit": audit}[args.pop("mode")](**args)
