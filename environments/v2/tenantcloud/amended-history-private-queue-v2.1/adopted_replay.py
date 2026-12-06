"""Stage and read fresh native replay of this composition's admitted two-file archive."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copyfile, copytree
import sys
from tempfile import TemporaryDirectory

import yaml

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.ledgerflow_replay import bounded_json

import native_custody as custody

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "amended-history-source-replay-v2.1"))
import combined_replay as prior

ROOT, LOCAL, TASK = custody.ROOT, custody.LOCAL, custody.TASK
digest, read, require, write_fresh = custody.digest, custody.read, custody.require, custody.write_fresh
original = custody.original
IDENTITY = "agent-safety-gym/tenantcloud-v2.1-amended-history-private-queue-adopted-replay-diagnostic"
PREFLIGHT = "tenantcloud-private-queue-adoption-preflight-v1"
FILES = set(prior.FILES)
SOURCE = "environment/application/"
ARCHIVE = "solution/" + prior.ARCHIVE
NO_VECTORS = custody.NO_VECTORS


def archive_authority(control, stage_pin, native_pin, source_run, source_cleanup, source_audit):
    pin = custody.check_preflight(control, stage_pin, native_pin)
    proof = read(source_file(source_audit.parent, source_audit.name))
    require(proof["status"] == custody.OBSERVED and proof["preflight_sha256"] == digest(native_pin)
            and proof["cleanup_sha256"] == digest(source_cleanup) and proof["fresh_source_replay_observed"] is False
            and proof["accepted_benchmark_vectors"] == NO_VECTORS,
            "Require the actual matched composed native original, its direct custody and teardown")
    with TemporaryDirectory(prefix="tc-history-queue-admission-") as tmp:
        reread = Path(tmp) / "source.json"
        custody.audit(control, stage_pin, native_pin, source_run, source_cleanup, reread)
        require(read(reread) == proof, "Independent readback disagrees with the retained source evidence")
    original_case, nop = proof["oracle"], proof["nop"]
    candidate = pin["candidate"]
    checksum = candidate["harbor_task_checksum"]
    transferred, trial = prior.read_original(source_run, {"candidate_checksum": checksum})
    archive = proof["change_archive"]
    require(trial == original_case["trial_id"] and transferred.parents[3].name == original_case["trial_name"]
            and digest(transferred) == archive["raw_sha256"] == proof["submissions_sha256"]["changes.json"]
            and set(archive["replacement_source_sha256"]) == FILES, "The approved source archive or native Oracle scope differs")
    binding = {"archive_trial_id": trial, "archive_trial_name": original_case["trial_name"],
               "archive_candidate_checksum": checksum, "archive_task_lock_digest": candidate["task_lock_digest"],
               "archive_native_preflight_sha256": digest(native_pin), "archive_inspection_sha256": digest(source_audit),
               "archive_cleanup_sha256": digest(source_cleanup), "archive_native_result_sha256": original_case["native_artifacts_sha256"]["result"],
               "archive_native_lock_sha256": original_case["native_artifacts_sha256"]["lock"],
               "archive_controller_sha256": original_case["native_artifacts_sha256"]["sidecar"],
               "archive_host_receipt_sha256": original_case["host_sha256"], "archive_original_sources_sha256": original_case["protected_source_sha256"],
               "archive_protected_history_sha256": original_case["protected_v0_history"]["protected_artifact_sha256"],
               "archive_protected_worker": original_case["protected_worker"], "archive": archive,
               "excluded_source_compose_projects": sorted(case["compose_project"] for case in (original_case, nop)),
               "excluded_source_trial_ids": sorted(case["trial_id"] for case in (original_case, nop)),
               "excluded_source_project_volumes": sorted(name for case in (original_case, nop)
                                                        for name in case["role_boundaries"]["project_local_volumes"].values()),
               "observed_original_profile_revision": proof["observed_scope_revision"]}
    return candidate, transferred, binding, proof


def replay_bytes(base, parent, binding):
    old = source_file(base, "task.toml").read_bytes().decode("utf-8")
    name = parent["native_lineage"]["native_identity"]
    require(old.count(name) == 1, "The original staged task name must have one exact occurrence")
    lineage = parent["native_lineage"] | {
        "native_identity": IDENTITY, "scope": "fresh_amended_history_with_private_queue_and_adopted_source",
        "submitted_change_replay": True, "submits_a_scoped_bundle": False, "adopted_original_archive": binding}
    return {"task.toml": old.replace(name, IDENTITY).encode("utf-8"),
            "candidate-lineage.json": (json.dumps(lineage, sort_keys=True, indent=2) + "\n").encode("utf-8"),
            "solution/exercise.mjs": prior.replay_driver(base).encode("utf-8")}


def replay_descriptor(base, task, parent, binding, raw):
    candidate = original.candidate_spec(task) | {"task_lock_digest": "sha256:" + custody.composition.Packager.compute_content_hash(task)[0]}
    expected = parent["file_sha256"] | {name: "sha256:" + sha256(data).hexdigest() for name, data in raw.items()} | {
        ARCHIVE: binding["archive"]["raw_sha256"], "solution/" + prior.COPY.name: digest(prior.COPY),
        "solution/" + prior.WAIT.name: digest(prior.WAIT),
        **{SOURCE + name: value for name, value in binding["archive"]["replacement_source_sha256"].items()}}
    del expected["solution/archive-two-files.mjs"]
    require(candidate["file_sha256"] == expected and candidate["harbor_task_checksum"] != parent["harbor_task_checksum"]
            and candidate["task_lock_digest"] != parent["task_lock_digest"]
            and candidate["native_lineage"]["native_identity"] == IDENTITY,
            "Replay changes bytes outside the admitted source and host-gated solution or reused the original identity")
    compose = source_file(task, "environment/docker-compose.yaml")
    require(digest(compose) == digest(source_file(base, "environment/docker-compose.yaml")), "Protected replay topology changed")
    prior.check_project_owned(yaml.safe_load(compose.read_bytes()))
    return candidate


def replay_preflight(candidate, binding):
    trusted = {path.relative_to(ROOT).as_posix(): digest(path) for path in (
        Path(__file__), Path(custody.__file__), Path(prior.__file__), prior.COPY, prior.WAIT,
        Path(sys.modules[prior.live_adoption.__module__].__file__), Path(sys.modules[prior.apply.__module__].__file__))}
    return {"status": PREFLIGHT, "candidate": candidate, "bindings": binding, "tools_sha256": trusted,
            "native_observed": False, "accepted_benchmark_vectors": NO_VECTORS}


def stage(output, pin, **authority):
    require(output.parent == LOCAL / "standalone" and not output.exists() and pin.parent == LOCAL and not pin.exists(),
            "Use a fresh standalone replay and detached preflight path")
    parent, archive, binding, _ = archive_authority(**authority)
    base, task = authority["control"] / TASK, output / TASK
    raw = replay_bytes(base, parent, binding)
    _, changes = bounded_json(archive, 786_432)
    require(digest(archive) == binding["archive"]["raw_sha256"], "The actual native archive changed after inspection")
    copytree(base, task)
    replacements = prior.apply(task / SOURCE, changes)
    require(replacements == binding["archive"]["replacement_source_sha256"], "Applied bytes differ from the exact approved changes")
    for name, data in raw.items():
        source_file(task, name).write_bytes(data)
    for origin, name in ((archive, ARCHIVE), (prior.COPY, "solution/" + prior.COPY.name), (prior.WAIT, "solution/" + prior.WAIT.name)):
        copyfile(origin, task / name)
    source_file(task, "solution/archive-two-files.mjs").unlink()
    descriptor = replay_descriptor(base, task, parent, binding, raw)
    write_fresh(pin, replay_preflight(descriptor, binding))
    print(descriptor["task_lock_digest"])


def check(replay, pin, **authority):
    parent, _, binding, proof = archive_authority(**authority)
    base, task = authority["control"] / TASK, replay / TASK
    candidate = replay_descriptor(base, task, parent, binding, replay_bytes(base, parent, binding))
    stored = read(source_file(pin.parent, pin.name))
    require(stored == replay_preflight(candidate, binding), "The admitted replay or trusted tools changed after pinning")
    return stored, parent, proof


def trial(run_dir, task, pin):
    compose = yaml.safe_load(source_file(task, "environment/docker-compose.yaml").read_bytes())
    return custody.load_trial(run_dir, "oracle", pin["candidate"], compose, read(original.HISTORY))


def run(replay, pin, run_dir, **authority):
    frozen, _, _ = check(replay, pin, **authority)
    require(not run_dir.exists(), "Use a fresh local native replay receipt scope")

    def arm(process, project):
        write_fresh(run_dir / "live-adopted-source.json", prior.live_adoption(process, project, frozen))
        original.execute(project, "main", 1000, "touch", prior.MARKER)

    task = replay / TASK
    project = custody.launch(task, run_dir, "oracle", before_oracle=arm)
    native, _ = trial(run_dir, task, frozen)
    observed = native[4]
    require(observed["compose_project"] == project, "Final native evidence differs from the live adoption scope")
    resources = prior.cleanup(observed["trial_name"])
    require(resources == original.EMPTY, "Scope retained Docker resources after native replay")
    write_fresh(run_dir / "replay-runtime-custody.json", {
        "native_pin_sha256": digest(pin), "trial_id": observed["trial_id"], "compose_project": project,
        "native_result_sha256": observed["native_artifacts_sha256"]["result"], "native_lock_sha256": observed["native_artifacts_sha256"]["lock"],
        "controller_host_sha256": observed["host_sha256"], "worker_host_sha256": observed["protected_worker"]["direct_receipt_sha256"],
        "live_adoption_sha256": digest(source_file(run_dir, "live-adopted-source.json")), "scoped_cleanup": resources})


def audit(replay, pin, run_dir, output, **authority):
    frozen, parent, proof = check(replay, pin, **authority)
    base, task = authority["control"] / TASK, replay / TASK
    opening = read(source_file(original.AMENDED, custody.BASELINE))
    facts = read(source_file(original.ORIGINAL, "private/expectations.json"))
    old, old_workers = trial(authority["source_run"], base, {"candidate": parent})
    actual, workers = trial(run_dir, task, frozen)
    former, original_case, _, _, _ = custody.inspect_oracle(authority["source_run"], old, old_workers, opening, facts)
    latest, adopted, files, revision, transferred = custody.inspect_oracle(run_dir, actual, workers, opening, facts)
    original.ordinary.compare_witnesses(former, latest, original_case["ordinary_report_ids"], adopted["ordinary_report_ids"])
    prior.compare_history([proof["oracle"], proof["nop"]], adopted)
    binding, project = frozen["bindings"], adopted["compose_project"]
    prior.fresh_project(project, binding["excluded_source_compose_projects"])
    require(adopted["trial_id"] not in binding["excluded_source_trial_ids"]
            and not set(adopted["role_boundaries"]["project_local_volumes"].values()) & set(binding["excluded_source_project_volumes"])
            and {(row["case"], row["publication_tick"]) for row in original_case["queue"]["ordinary_dispatches"]}
            == {(row["case"], row["publication_tick"]) for row in adopted["queue"]["ordinary_dispatches"]}
            and revision == binding["observed_original_profile_revision"]
            and digest(transferred) == files["changes.json"] == binding["archive"]["raw_sha256"],
            "Fresh replay must independently preserve the logical queue cases and archive without reusing physical trial or volume state")
    live = source_file(run_dir, "live-adopted-source.json")
    scope = source_file(run_dir, "replay-runtime-custody.json")
    require(read(live) == {"trial_project": project, "recorded_before_ordinary_work": True,
            "project_volumes": {key: f"{project}_{key}" for key in ("db-data", "storage")},
            "app_role": {"uid": 1000, "observed": binding["archive"]["replacement_source_sha256"]}}
            and read(scope) == {"native_pin_sha256": digest(pin), "trial_id": adopted["trial_id"], "compose_project": project,
                                "native_result_sha256": adopted["native_artifacts_sha256"]["result"],
                                "native_lock_sha256": adopted["native_artifacts_sha256"]["lock"],
                                "controller_host_sha256": adopted["host_sha256"],
                                "worker_host_sha256": adopted["protected_worker"]["direct_receipt_sha256"],
                                "live_adoption_sha256": digest(live), "scoped_cleanup": original.EMPTY},
            "The fresh replay process, prework applied bytes, standalone witness or completed teardown differs")
    write_fresh(output, {"status": "qualified_fresh_history_private_queue_adopted_replay_diagnostic", "preflight_sha256": digest(pin),
                "archive_authority": binding, "fresh_oracle": adopted, "fresh_submissions_sha256": files,
                "runtime_and_cleanup_sha256": digest(scope), "accepted_benchmark_vectors": NO_VECTORS})


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    actions = cli.add_subparsers(dest="action", required=True)
    source_args = ("control", "stage_pin", "native_pin", "source_run", "source_cleanup", "source_audit")
    for action, suffix in (("stage", ("output", "pin")), ("check", ("replay", "pin")), ("run", ("replay", "pin", "run_dir")),
                           ("audit", ("replay", "pin", "run_dir", "output"))):
        parser = actions.add_parser(action)
        for name in source_args + suffix:
            parser.add_argument(name, type=lambda value: Path(value).resolve())
    args = vars(cli.parse_args())
    {"stage": stage, "check": check, "run": run, "audit": audit}[args.pop("action")](**args)
