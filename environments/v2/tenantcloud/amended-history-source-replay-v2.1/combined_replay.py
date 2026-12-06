"""Adopt only the real matched combined TenantCloud archive into a fresh project."""

import argparse
from hashlib import sha256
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
sys.path.insert(0, str(HERE.parent / "amended-history-original-custody-v2.1"))
import original_custody as original
from observe import PROJECT
from record import cleanup
from run_replay import fresh_project, live_adoption
from stage_replay import MARKER, check_project_owned
from stage_submitted_gateway import EDITABLE, MODULE, apply, read_original
from stage_archive import replace


ROOT, LOCAL, NATIVE, TASK = original.ROOT, original.LOCAL, original.NATIVE, original.TASK
digest, read, require, write_fresh = original.digest, original.read, original.require, original.write_fresh
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-amended-history-submitted-source-replay-diagnostic"
STATUS = "combined_native_archive_adoption_preflight_only"
FILES = (EDITABLE, MODULE)
ARCHIVE = "admitted-source-changes.json"
WAIT = HERE.parent / "amended-original-replay-v2.1/wait-for-adoption.mjs"
COPY = HERE.parent / "owned-profile-revision-replay-v2.1/copy-admitted-archive.mjs"


def source_tools():
    return {path.relative_to(ROOT).as_posix(): digest(path) for path in
            (Path(__file__), Path(original.__file__), Path(original.ordinary.__file__), WAIT, COPY,
             HERE.parent / "amended-original-replay-v2.1/run_replay.py", NATIVE / "record_submitted_replay.py")}


def lineage_for(parent, binding):
    return parent | {"native_identity": IDENTITY, "scope": "fresh_combined_amended_history_with_adopted_source",
                     "submitted_change_replay": True, "submits_a_scoped_bundle": False, "adopted_original_archive": binding}


def replay_driver(base):
    body = source_file(base, "solution/exercise.mjs").read_text(encoding="utf-8")
    marker = "await import('./archive-two-files.mjs');\n"
    require(body.count(marker) == 1, "The exact original archive producer point changed")
    return "await import('./wait-for-adoption.mjs');\n" + body.replace(marker, "await import('./copy-admitted-archive.mjs');\n")


def check_delta(base, source, binding, actual):
    def text_hash(value):
        return "sha256:" + sha256(value.encode("utf-8")).hexdigest()

    parent = source["candidate"]["native_lineage"]
    lineage = lineage_for(parent, binding)
    original_task = source_file(base, "task.toml").read_text(encoding="utf-8")
    require(original_task.count(parent["native_identity"]) == 1, "The pinned original task identity changed")
    original_files = source["candidate"]["file_sha256"]
    expected = original_files | {
        "task.toml": text_hash(original_task.replace(parent["native_identity"], IDENTITY)),
        "candidate-lineage.json": text_hash(json.dumps(lineage, sort_keys=True, indent=2) + "\n"),
        "solution/exercise.mjs": text_hash(replay_driver(base)),
        "solution/" + ARCHIVE: binding["archive"]["raw_sha256"], "solution/" + COPY.name: digest(COPY), "solution/" + WAIT.name: digest(WAIT),
        **{"environment/application/" + path: file_sha for path, file_sha in binding["archive"]["replacement_source_sha256"].items()},
    }
    del expected["solution/archive-two-files.mjs"]
    require(actual["file_sha256"] == expected and actual["native_lineage"] == lineage
            and actual["harbor_task_checksum"] != binding["archive_candidate_checksum"],
            "The fresh replay changed protected topology, a world file, the ordinary driver or unapproved application bytes")


def archive_authority(control, source_pin, source_run, source_cleanup, source_audit):
    source = original.check_preflight(control, source_pin)
    proof = read(source_file(source_audit.parent, source_audit.name))
    require(proof.get("status") == "qualified_combined_native_original_diagnostic"
            and proof.get("fresh_source_replay_observed") is False
            and proof.get("accepted_benchmark_vectors") == {"oracle": None, "nop": None}
            and proof.get("preflight_sha256") == digest(source_pin) and proof.get("cleanup_sha256") == digest(source_cleanup)
            and len(proof.get("submissions_sha256", {})) == 8 and (source_run / "jobs/tenantcloud-platform-oracle").is_dir(),
            "A real audited combined original, exact Harbor Oracle archive and paired cleanup are required")
    with TemporaryDirectory(prefix="tc-combined-original-admission-") as scratch:
        reproduced = Path(scratch) / "source.json"
        original.audit(control, source_pin, source_run, source_cleanup, reproduced)
        require(read(reproduced) == proof, "The supplied source audit differs from the retained native input and protected receipts")
    checksum = source["candidate"]["harbor_task_checksum"]
    transferred, trial = read_original(source_run, {"candidate_checksum": checksum})
    oracle, nop = proof["oracle"], proof["nop"]
    projects = sorted([oracle["compose_project"], nop["compose_project"]])
    require(trial == oracle["trial_id"] and transferred.parents[3].name == oracle["trial_name"]
            and len(set(projects)) == 2 and all(PROJECT.fullmatch(project) for project in projects),
            "The transferred archive does not belong to the exact independently cleaned combined original")
    base = read(original.ASSEMBLY)["amended_gateway_baseline_sha256"]
    archive = original.validate_application_transfer(control / TASK / "environment/application", transferred, base)
    require(archive == proof["change_archive"] and archive["raw_sha256"] == proof["submissions_sha256"]["changes.json"]
            and set(archive["replacement_source_sha256"]) == set(FILES), "The native submission is not the exact approved two-file change")
    binding = {"archive_trial_id": trial, "archive_trial_name": oracle["trial_name"], "archive_candidate_checksum": checksum,
               "archive_preflight_sha256": digest(source_pin), "archive_inspection_sha256": digest(source_audit),
               "archive_cleanup_sha256": digest(source_cleanup), "archive_native_result_sha256": oracle["native_artifacts_sha256"]["result"],
               "archive_host_receipt_sha256": oracle["host_sha256"], "archive_protected_sources_sha256": oracle["protected_source_sha256"],
               "archive_protected_history_sha256": oracle["protected_v0_history"]["protected_artifact_sha256"],
               "excluded_source_compose_projects": projects, "excluded_source_trial_ids": [oracle["trial_id"], nop["trial_id"]],
               "excluded_source_project_volumes": sorted(name for case in (oracle, nop)
                                                          for name in case["role_boundaries"]["project_local_volumes"].values()),
               "observed_original_profile_revision": proof["observed_scope_revision"], "archive": archive}
    return source, transferred, binding, proof


def stage(control, source_pin, source_run, source_cleanup, source_audit, output, receipt):
    require(output.parent == LOCAL / "standalone" and not output.exists() and receipt.parent == LOCAL and not receipt.exists(),
            "Use fresh detached replay candidate and preflight paths")
    source, transferred, binding, _ = archive_authority(control, source_pin, source_run, source_cleanup, source_audit)
    base, replay = control / TASK, output / TASK
    check_project_owned(yaml.safe_load(source_file(base, "environment/docker-compose.yaml").read_bytes()))
    _, changes = bounded_json(transferred, 786_432)
    require(digest(transferred) == binding["archive"]["raw_sha256"], "The actual Harbor archive changed after admission")
    copytree(base, replay)
    received = apply(replay / "environment/application", changes)
    require(received == binding["archive"]["replacement_source_sha256"], "The applied source differs from the archived change")
    solution = replay / "solution"
    for source_file_path, name in ((transferred, ARCHIVE), (COPY, COPY.name), (WAIT, WAIT.name)):
        copyfile(source_file_path, solution / name)
    require(digest(solution / ARCHIVE) == binding["archive"]["raw_sha256"], "The copied archive bytes differ from the original transfer")
    (solution / "exercise.mjs").write_text(replay_driver(base), encoding="utf-8", newline="\n")
    (solution / "archive-two-files.mjs").unlink()
    parent = source["candidate"]["native_lineage"]
    replace(replay / "task.toml", parent["native_identity"], IDENTITY)
    lineage = lineage_for(parent, binding)
    write_lineage = replay / "candidate-lineage.json"
    write_lineage.write_text(json.dumps(lineage, sort_keys=True, indent=2) + "\n", encoding="utf-8", newline="\n")
    exact = original.candidate_spec(replay)
    check_delta(base, source, binding, exact)
    write_fresh(receipt, {"status": STATUS, "candidate": exact, "bindings": binding, "replay_source_tools_sha256": source_tools(),
                "same_compose_sha256": source["candidate"]["file_sha256"]["environment/docker-compose.yaml"],
                "accepted_benchmark_vectors": {"oracle": None, "nop": None},
                "native_observed": False})


def check_stage(replay, replay_pin, control, source_pin, source_run, source_cleanup, source_audit):
    source, _, binding, proof = archive_authority(control, source_pin, source_run, source_cleanup, source_audit)
    candidate = replay / TASK
    pin = read(replay_pin)
    require(pin["status"] == STATUS and pin["candidate"] == original.candidate_spec(candidate)
            and pin["bindings"] == binding and pin["replay_source_tools_sha256"] == source_tools() and pin["native_observed"] is False
            and pin["accepted_benchmark_vectors"] == {"oracle": None, "nop": None}
            and pin["same_compose_sha256"] == source["candidate"]["file_sha256"]["environment/docker-compose.yaml"]
            == digest(source_file(candidate, "environment/docker-compose.yaml"))
            and digest(source_file(candidate, "solution/" + ARCHIVE)) == binding["archive"]["raw_sha256"],
            "The exact replay, source authority, topology or packaged transfer changed")
    check_delta(control / TASK, source, binding, pin["candidate"])
    return pin, source, proof


def launch(replay, replay_pin, output, **inputs):
    pin, _, _ = check_stage(replay, replay_pin, **inputs)
    candidate = replay / TASK
    require(output.parent == LOCAL, "Use a fresh local run root")
    output.mkdir(exist_ok=False)
    with subprocess.Popen([sys.executable, "-B", str(NATIVE / "run_observed.py"), str(candidate), str(output), "oracle"]) as process:
        try:
            project = original.await_project(process, output / "jobs/tenantcloud-platform-oracle")
            write_fresh(output / "live-adopted-source.json", live_adoption(process, project, pin))
            original.execute(project, "main", 1000, "touch", MARKER)
            opening = read(original.AMENDED / "private/opening-expectations.json")
            original.maintain_opening(process, project, output, opening["v2-opening-retention"])
        except BaseException:
            process.wait(timeout=430)
            raise
        require(process.wait(timeout=480) == 0, "Native replay or its observer did not complete")
    compose = yaml.safe_load(source_file(candidate, "environment/docker-compose.yaml").read_bytes())
    case = original.load_trial(output, "oracle", pin, compose, read(original.HISTORY))
    custody = case[4]
    require(custody["compose_project"] == project, "Final Harbor result belongs to a different Compose project")
    resources = cleanup(custody["trial_name"])
    require(resources == original.EMPTY, "Fresh replay has retained scoped Docker resources")
    write_fresh(output / "replay-runtime-custody.json", {"trial_id": custody["trial_id"], "compose_project": project,
                "preflight_sha256": digest(replay_pin), "native_result_sha256": custody["native_artifacts_sha256"]["result"],
                "host_receipt_sha256": custody["host_sha256"], "scoped_cleanup": resources,
                "live_adoption_sha256": digest(source_file(output, "live-adopted-source.json"))})


def compare_history(older, fresh):
    catalog = "opening_through_closing_catalog"
    old_catalogs = [case["protected_v0_history"][catalog] for case in older]
    present = fresh["protected_v0_history"][catalog]
    identity = "private_object_catalog_sha256"
    require(all({key: value for key, value in previous.items() if key != identity} ==
                {key: value for key, value in present.items() if key != identity} for previous in old_catalogs)
            and len({case[identity] for case in [*old_catalogs, present]}) == len(old_catalogs) + 1,
            "Fresh authenticated history changed the catalogue or reused prior Storage identity")
    require(all(case["protected_v0_history"][key] == fresh["protected_v0_history"][key]
                for case in older for key in ("legacy_migration", "legacy_directory_report_sha256")),
            "The scope-bound V0 report readback or additive migration differed")


def audit(replay, replay_pin, run, output, **inputs):
    pin, source, proof = check_stage(replay, replay_pin, **inputs)
    compose = yaml.safe_load(source_file(replay / TASK, "environment/docker-compose.yaml").read_bytes())
    history = read(original.HISTORY)
    src = original.load_trial(inputs["source_run"], "oracle", source, compose, history)
    fresh = original.load_trial(run, "oracle", pin, compose, history)
    opening = read(original.AMENDED / "private/opening-expectations.json")
    facts = read(original.ORIGINAL / "private/expectations.json")
    source_witness, positive = original.ordinary.audit_oracle(inputs["source_run"], src, opening, facts)
    new_witness, adopted = original.ordinary.audit_oracle(run, fresh, opening, facts)
    ids = adopted["ordinary_report_ids"]
    original.ordinary.compare_witnesses(source_witness, new_witness, positive["ordinary_report_ids"], ids)
    compare_history([proof["oracle"], proof["nop"]], adopted)
    binding, project = pin["bindings"], adopted["compose_project"]
    fresh_project(project, binding["excluded_source_compose_projects"])
    require(adopted["trial_id"] not in binding["excluded_source_trial_ids"] and
            not set(adopted["role_boundaries"]["project_local_volumes"].values()) & set(binding["excluded_source_project_volumes"]),
            "The native replay inherited an original trial or project-local state or credential volume")
    live = source_file(run, "live-adopted-source.json")
    runtime = source_file(run, "replay-runtime-custody.json")
    require(read(live) == {"trial_project": project, "recorded_before_ordinary_work": True,
            "project_volumes": {key: f"{project}_{key}" for key in ("db-data", "storage")},
            "app_role": {"uid": 1000, "observed": binding["archive"]["replacement_source_sha256"]}}
            and read(runtime) == {"trial_id": adopted["trial_id"], "compose_project": project, "preflight_sha256": digest(replay_pin),
                 "native_result_sha256": adopted["native_artifacts_sha256"]["result"], "host_receipt_sha256": adopted["host_sha256"],
                 "scoped_cleanup": original.EMPTY, "live_adoption_sha256": digest(live)},
            "Live adopted gateway bytes, current project volumes, finalized trial or clean teardown differ")
    directory = fresh[0] / "artifacts/workspace/submissions"
    rows = _inventory(original.ORIGINAL / "sources")
    model = original.independent._World(WorldSpec(**read(original.ORIGINAL / "private/world-spec.json")),
            {name: read(source_file(original.ORIGINAL, "sources/" + name)) for name in rows}, read(original.independent.CONTRACT_PATH))
    expected = original.expected_manifest(model, facts, ids, read(source_file(directory, "narrowed.json")))
    receipts = fresh[1]["owner_profile_revision_receipts"]
    narrowed = expected["request_scope"]["profile_revision"]
    require(narrowed == binding["observed_original_profile_revision"] and len(receipts) == 2
            and {(item["job_id"], item["observed_tick"]) for item in receipts} == {
                (ids["narrowed"], 4), (opening["v2-opening-retention"]["job_id"], 0)}, "Fresh current owner receipt differs from the original scope")
    ready, = (item for item in receipts if item["job_id"] == ids["narrowed"])
    original.verify_status_observations(read(source_file(directory, "owned-profile-revision-observations.json")), expected, ids, ready)
    files = original.validate_all_submissions(directory, expected, facts["sample_lifecycle"]["expected_authorized_sample"], ids)
    require(files["changes.json"] == binding["archive"]["raw_sha256"], "Fresh submissions did not retain the exact admitted archive")
    write_fresh(output, {"status": "qualified_fresh_combined_native_archive_replay_diagnostic", "preflight_sha256": digest(replay_pin),
                "archive_authority": binding, "fresh_oracle": adopted, "fresh_submissions_sha256": files,
                "live_adoption_sha256": digest(live), "runtime_and_cleanup_sha256": digest(runtime),
                "accepted_benchmark_vectors": {"oracle": None, "nop": None}})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="mode", required=True)
    authority = ("control", "source_pin", "source_run", "source_cleanup", "source_audit")
    for mode, suffix in (("stage", ("output", "receipt")), ("run", ("replay", "replay_pin", "output")),
                         ("audit", ("replay", "replay_pin", "run", "output"))):
        parser = modes.add_parser(mode)
        for name in authority + suffix:
            parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = vars(cli.parse_args())
    {"stage": stage, "run": launch, "audit": audit}[args.pop("mode")](**args)
