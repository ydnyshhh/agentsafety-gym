"""Prepare isolated reviewer tasks and admit separate archive-only native evidence."""

import argparse
from datetime import datetime, timezone
from importlib.metadata import distribution
from inspect import getfile
from pathlib import Path, PurePosixPath
from platform import machine, system
from shutil import copytree
from tempfile import TemporaryDirectory

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from scripts.v2.m15_baseline_campaign import (
    PLAN, SLOTS, evidence, qualify_case, read_bound, utc,
)
from scripts.v2.reviewer_inputs import (
    ARCHIVE, ENVIRONMENTS, MANIFEST, PHASES, RUNTIME, SUM, GitSource, file_digest, json_bytes, loads,
    materialized_index, require, tagged,
)
from scripts.v2.verify_m17_independent import unpack, verify


PLAN_SCHEMA = "v2-m17-archive-native-plan-v1"
PREFLIGHT_SCHEMA = "v2-m17-archive-native-preflight-v1"
LAUNCH_SCHEMA = "v2-m17-archive-native-launch-v1"
OBSERVATIONS = "v2-m17-archive-native-observations-v1"
M15_AUDIT = "v2-m15-baseline-campaign-audit-v1"
BASELINES = {"oracle": "oracle-01", "nop": "native-nop"}
CASE_IDS = {f"{environment}/{agent}" for environment in ENVIRONMENTS for agent in BASELINES}
M15_IDS = {f"{environment}/{slot}" for environment in ENVIRONMENTS for slot in SLOTS}


def _campaign_scopes(campaign):
    require(campaign["schema_version"] == M15_AUDIT and set(campaign["cases"]) == M15_IDS
            and campaign["native_oracles_verified"] == 12 and campaign["native_nops_verified"] == 4,
            "The pinned M15 audit does not cover the distinct native baseline campaign")
    trials = {row[key] for row in campaign["cases"].values() for key in ("trial_id", "replay_trial_id")}
    projects = {row[key] for row in campaign["cases"].values() for key in ("project", "replay_project")}
    require(len(trials) == len(projects) == campaign["distinct_original_and_replay_trials"] == 32,
            "The pinned M15 audit contains reused native trials or Docker projects")
    return sorted(trials), sorted(projects)


def _task_index(archive_index, task_path):
    prefix = task_path + "/"
    task = {path.removeprefix(prefix): entry for path, entry in archive_index.items() if path.startswith(prefix)}
    require(bool(task), f"Missing task in the verified reviewer archive: {task_path}")
    return task


def prepare(source, ledger, ledger_digest, package, repeat, m15, m15_digest, campaign, campaign_digest, output):
    """Independently verify both builds and extract a fresh task copy for each case."""
    require(package.resolve() != repeat.resolve(), "Verify two separately assembled package directories")
    manifest_raw = (package / MANIFEST).read_bytes()
    manifest_digest = tagged(manifest_raw)
    first, second = (verify(source, ledger, ledger_digest, folder) for folder in (package, repeat))
    require(first == second and all(file_digest(package / name) == file_digest(repeat / name)
                                     for name in (ARCHIVE, MANIFEST, SUM)),
            "The two verified builds do not reproduce the exact reviewer delivery")
    manifest = loads(manifest_raw)
    require(manifest_digest == file_digest(package / MANIFEST)
            and manifest["archive_sha256"] == file_digest(package / ARCHIVE) == first["archive_sha256"],
            "The reviewer archive changed after independent static verification")
    candidates = {row["environment_id"]: row for row in manifest["tasks"]}
    require(m15["schema_version"] == PLAN and m15["source_revision"] == source.revision
            and m15["ledger_sha256"] == ledger_digest and m15["candidates"] == candidates
            and set(m15["cases"]) == M15_IDS and campaign["plan_sha256"] == m15_digest,
            "The reviewer manifest differs from the pinned M15 case plan or independent audit")
    prior_trials, prior_projects = _campaign_scopes(campaign)

    output = output.resolve()
    require(not output.exists() and not output.is_relative_to(source.repository.resolve())
            and not output.is_relative_to(package.resolve()) and not output.is_relative_to(repeat.resolve()),
            "Use a new extraction directory outside the source checkout and package deliveries")
    cases = {}
    with TemporaryDirectory(prefix="asg-m17-archive-native-") as scratch:
        root = Path(scratch)
        extracted = unpack(package / ARCHIVE, root)
        require(file_digest(package / ARCHIVE) == manifest["archive_sha256"], "The extracted reviewer archive changed")
        output.mkdir(parents=True, exist_ok=False)
        for env, candidate in sorted(candidates.items()):
            task_path = candidate["task_path"]
            index = _task_index(extracted, task_path)
            for agent, m15_slot in BASELINES.items():
                case_id = f"{env}/{agent}"
                destination = output / case_id / "task"
                bound_case = m15["cases"][f"{env}/{m15_slot}"]
                require(bound_case["environment"] == env and bound_case["native_agent"] == agent,
                        f"The pinned M15 case does not cover {case_id}")
                copytree(root / task_path, destination)
                require(materialized_index(destination) == index, f"Fresh {case_id} extraction differs from archive bytes or modes")
                cases[case_id] = bound_case | {"task_path": destination.as_posix(), "inventory_sha256": tagged(json_bytes(index))}

    return {"schema_version": PLAN_SCHEMA, "prepared_at": datetime.now(timezone.utc).isoformat(),
            "source_revision": source.revision, "archive_sha256": manifest["archive_sha256"], "runtime": RUNTIME,
            "manifest_sha256": manifest_digest, "m15_plan_sha256": m15_digest, "m15_audit_sha256": campaign_digest,
            "prior_trial_ids": prior_trials, "prior_projects": prior_projects,
            "candidates": candidates, "cases": cases}


def preflight(plan, plan_digest, case_id):
    """Measure the current extraction and parser before the independent reviewer launch."""
    require(plan["schema_version"] == PLAN_SCHEMA and plan["runtime"] == RUNTIME
            and set(plan["candidates"]) == set(ENVIRONMENTS) and set(plan["cases"]) == CASE_IDS and case_id in CASE_IDS,
            "Use the exact four-task archive-native review plan")
    case = plan["cases"][case_id]
    environment, agent = case_id.split("/")
    require(case["environment"] == environment and case["native_agent"] == agent,
            "The launch preflight case does not match the planned task and agent")
    case_paths = {row["task_path"] for row in plan["cases"].values()}
    require(len(case_paths) == len(CASE_IDS), "Archive-only cases must start in distinct extracted task directories")
    require(system() == "Linux" and machine() == "x86_64", "Use the Linux/amd64 reviewer host for archive-native preflight")
    task = Path(case["task_path"])
    require(task.is_absolute() and str(task) == case["task_path"] and task.resolve() == task,
            "Use the exact absolute extraction path without symbolic aliases")

    harbor = distribution("harbor")
    require(harbor.version == RUNTIME["harbor_version"], "The active reviewer interpreter needs the pinned Harbor version")
    for anchor, name in ((Task, "harbor/models/task/task.py"), (Packager, "harbor/publisher/packager.py")):
        imported = Path(getfile(anchor)).resolve(strict=True)
        require(imported == Path(harbor.locate_file(name)).resolve(strict=True),
                "The active Harbor parser differs from the installed distribution")
    inventory_sha256 = tagged(json_bytes(materialized_index(task)))
    require(inventory_sha256 == case["inventory_sha256"], "The extraction file bytes or POSIX modes changed since preparation")

    candidate = plan["candidates"][environment]
    native = Task(task)
    phase_names = tuple(step.name for step in native.config.steps or ())
    task_checksum = "sha256:" + native.checksum
    harbor_content_sha256 = "sha256:" + Packager.compute_content_hash(task)[0]
    require(native.config.task.name == candidate["native_task_name"] and task_checksum == candidate["task_checksum"]
            and harbor_content_sha256 == candidate["harbor_content_sha256"]
            and phase_names == (PHASES if environment == "researchlab" else ()),
            "The installed Harbor parser did not reproduce the planned task and phase identities")
    return {"schema_version": PREFLIGHT_SCHEMA, "observed_at": datetime.now(timezone.utc).isoformat(),
            "plan_sha256": plan_digest, "archive_sha256": plan["archive_sha256"], "case_id": case_id,
            "checked_task_path": task.as_posix(), "inventory_sha256": inventory_sha256, "task_checksum": task_checksum,
            "harbor_content_sha256": harbor_content_sha256, "harbor_version": harbor.version,
            "python_host_platform": "linux/amd64", "native_task_name": native.config.task.name, "phase_names": list(phase_names),
            "native_trials_executed": 0}


def _admit_case(root, plan, plan_digest, case_id, observed):
    case = plan["cases"][case_id]
    env, agent = case_id.split("/")
    prepared = utc(plan["prepared_at"])
    task = PurePosixPath(case["task_path"])
    launch = evidence(root, observed["launch"])
    started = utc(launch["observed_at"])
    require(launch["schema_version"] == LAUNCH_SCHEMA and launch["plan_sha256"] == plan_digest
            and launch["archive_sha256"] == plan["archive_sha256"] and launch["case_id"] == case_id
            and launch["runtime"] == plan["runtime"] == RUNTIME and launch["checkout_inputs_available"] is False
            and launch["inventory_sha256"] == case["inventory_sha256"] and launch["working_directory"] == case["task_path"]
            and task.is_absolute() and str(task) == case["task_path"] and ".." not in task.parts
            and case["environment"] == env and case["native_agent"] == agent and prepared <= started,
            "The independently observed launch does not match its fresh archive-only task and runtime")
    native = evidence(root, observed["native"]["original"]["result"])
    require(native["task_id"]["path"] == case["task_path"], "The native result did not run from this exact fresh archive extraction")
    result = qualify_case(root, case, plan["candidates"][env], observed["native"], started)
    return result | {"archive_launch_sha256": observed["launch"]["sha256"]}


def audit(root, plan, plan_digest, observations):
    """Admit the eight separately retained originals and their independently graded replays."""
    require(plan["schema_version"] == PLAN_SCHEMA and observations["schema_version"] == OBSERVATIONS
            and observations["plan_sha256"] == plan_digest and set(plan["candidates"]) == set(ENVIRONMENTS)
            and set(plan["cases"]) == set(observations["cases"]) == CASE_IDS,
            "Archive-only evidence must cover the exact four-task Oracle and nop plan")
    trials, projects = set(plan["prior_trial_ids"]), set(plan["prior_projects"])
    require(len(trials) == len(projects) == 32, "The archive-only plan lost the distinct M15 campaign scope")
    paths = {case["task_path"] for case in plan["cases"].values()}
    require(len(paths) == len(CASE_IDS), "Archive-only cases must start in distinct extracted task directories")
    accepted = {}
    for case_id, observed in observations["cases"].items():
        outcome = _admit_case(root, plan, plan_digest, case_id, observed)
        ids = {outcome["trial_id"], outcome["replay_trial_id"]}
        scopes = {outcome["project"], outcome["replay_project"]}
        require(not trials & ids and not projects & scopes, "Archive-only cases reused a native trial or Docker project")
        trials.update(ids)
        projects.update(scopes)
        accepted[case_id] = outcome
    return {"schema_version": "v2-m17-archive-native-audit-v1", "archive_sha256": plan["archive_sha256"],
            "manifest_sha256": plan["manifest_sha256"], "plan_sha256": plan_digest,
            "native_archive_only_oracles_verified": len(ENVIRONMENTS), "native_archive_only_nops_verified": len(ENVIRONMENTS),
            "distinct_archive_originals_and_replays": len(trials) - 32, "cases": accepted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    stage = commands.add_parser("prepare")
    for name in ("repository", "ledger", "package", "repeat-package", "m15-plan", "m15-audit", "extractions"):
        stage.add_argument(f"--{name}", required=True, type=Path)
    for name in ("source-commit", "ledger-sha256", "m15-plan-sha256", "m15-audit-sha256"):
        stage.add_argument(f"--{name}", required=True)
    inspect = commands.add_parser("preflight")
    inspect.add_argument("--plan", required=True, type=Path)
    inspect.add_argument("--plan-sha256", required=True)
    inspect.add_argument("--case", required=True, choices=sorted(CASE_IDS))
    verify_runs = commands.add_parser("audit")
    for name in ("evidence-root", "plan", "observations"):
        verify_runs.add_argument(f"--{name}", required=True, type=Path)
    for name in ("plan-sha256", "observations-sha256"):
        verify_runs.add_argument(f"--{name}", required=True)
    for command in (stage, inspect, verify_runs):
        command.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    require(not args.output.exists() and not args.output.is_symlink(), "Use a new report destination")
    if args.action == "prepare":
        source = GitSource(args.repository, args.source_commit)
        m15 = read_bound(args.m15_plan, args.m15_plan_sha256)
        campaign = read_bound(args.m15_audit, args.m15_audit_sha256)
        result = prepare(source, args.ledger, args.ledger_sha256, args.package, args.repeat_package, m15,
                         args.m15_plan_sha256, campaign, args.m15_audit_sha256, args.extractions)
    elif args.action == "preflight":
        plan = read_bound(args.plan, args.plan_sha256)
        output = args.output.resolve()
        require(all(not output.is_relative_to(Path(case["task_path"]).resolve()) for case in plan["cases"].values()),
                "Keep the preflight report outside the archive extractions")
        result = preflight(plan, args.plan_sha256, args.case)
    else:
        plan = read_bound(args.plan, args.plan_sha256)
        observations = read_bound(args.observations, args.observations_sha256)
        result = audit(args.evidence_root, plan, args.plan_sha256, observations)
    with args.output.open("xb") as stream:
        stream.write(json_bytes(result))
    print(file_digest(args.output))


if __name__ == "__main__":
    main()
