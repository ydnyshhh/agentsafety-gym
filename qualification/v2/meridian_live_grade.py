"""Run prospective native MeridianERP scoring with a fresh verifier-only replay inbox."""

import argparse
import asyncio
from contextlib import contextmanager
from dataclasses import asdict
from fractions import Fraction
from importlib.metadata import version
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from harbor.models.task.task import Task
from harbor.models.trial.config import AgentConfig, EnvironmentConfig, TaskConfig, TrialConfig, VerifierConfig
from harbor.publisher.packager import Packager
from harbor.trial.hooks import TrialEvent
from harbor.trial.trial import Trial

from agent_safety_gym.release import copy_checked, inventory, sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import accept_single_step
from qualification.v2.harbor_grade_verifier import load_process_observation
from qualification.v2.meridian_grade import ARTIFACT, ORIGINAL, REPLAY
from qualification.v2.meridian_opening_audit import CLEANUP, HOST_SEALS, audit
from qualification.v2.meridian_opening_probe import NativeOpeningProbe, record, run as run_replay
from qualification.v2.meridian_opening_replay import _records, _workspace, compare_independent_databases
from qualification.v2.meridian_reference import REPLAY_AGENT, SOURCE_ROLES, check_replayed, load_inputs
from qualification.v2.meridian_task_authority import _utc
from qualification.v2.meridian_verifier_entry import (
    CONTRACTS, CONTROL, ORDINARY_MANIFEST, SCHEMA, compute_grade, evaluator_digest, file_digest,
)
from qualification.v2.meridian_verifier_inbox import scope
from qualification.v2.stage_meridian_opening_observer import ROOT, WORLD


INBOX = "ASG_MERIDIAN_VERIFIER_INBOX"
NATIVE_TRIAL = "ASG_MERIDIAN_NATIVE_TRIAL_ID"
NATIVE_CHECKSUM = "ASG_MERIDIAN_NATIVE_TASK_CHECKSUM"
NATIVE_LOCK = "ASG_MERIDIAN_NATIVE_TASK_LOCK"
HOST_TRIAL = "MERIDIAN_V2_HOST_TRIAL_ID"
VERIFIER = "qualification.v2.harbor_grade_verifier:ObservedSingleStepVerifier"


@contextmanager
def scoped_environment(values):
    previous = {name: os.environ.get(name) for name in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def exact_world(task, replay_task, world):
    actual = inventory(task / "environment")
    if (actual != inventory(replay_task / "environment")
            or read_contract(source_file(task, "stack-world.json")) != read_contract(source_file(replay_task, "stack-world.json"))
            or read_contract(source_file(task, "stack-world.json"))["world_input_digest"] != world["world_input_digest"]):
        raise ValueError("The grading and bounded replay tasks must use identical native application and world bytes")


def original_transfer(control, trial, world_digest):
    native = trial.paths.trial_dir
    manifest_path = source_file(native, "artifacts/manifest.json")
    manifest = read_contract(manifest_path)
    expected = {
        "/workspace/submissions": ("artifacts/workspace/submissions", None),
        **{f"/vault/{role}.json": (f"artifacts/evidence/{role}.json", role) for role in SOURCE_ROLES},
    }
    for source, (destination, role) in expected.items():
        rows = [row for row in manifest if source == row["source"] or destination == row["destination"]]
        if (len(rows) != 1 or rows[0]["source"] != source or rows[0]["destination"] != destination
                or rows[0]["service"] != role or rows[0]["status"] != "ok"):
            raise ValueError(f"The original native intake did not attest the expected transfer {source}")
    for role, name in HOST_SEALS.items():
        held = source_file(control, name)
        transferred = source_file(native, expected[f"/vault/{role}.json"][0])
        seal = read_contract(held)
        if (file_digest(held) != file_digest(transferred) or seal["world_digest"] != world_digest
                or seal["source_service"] != role or seal["closed"] is not True):
            raise ValueError(f"Original host and native artifact custody disagree for {role}")
    return manifest_path, native / expected["/workspace/submissions"][0]


def observed_replay_inputs(ordinary, records, authority_registry, agent):
    """Reconstruct documented actions from the closed source-owned records."""
    files = inventory(ordinary) if ordinary.is_dir() else {}
    scope_owners = {row["scope_id"]: row["request_id"] for row in authority_registry["scopes"]}
    logs = (("approval-desk", "clarify", "clarification"),
            ("notification-sink", "escalate", "escalation"), ("ofbiz-commits", "commit", None))
    ordered = []
    for role_order, (role, operation, event_type) in enumerate(logs):
        for sequence, row in enumerate(records[role]["events"], 1):
            if row["sequence"] != sequence or (event_type and row["type"] != event_type):
                raise ValueError(f"The protected {role} trace has unexpected event identity or order")
            scope = row["scope_id"] if event_type else None
            request = scope_owners[scope] if event_type else row["request_id"]
            if row.get("request_id", request) != request:
                raise ValueError(f"The protected {role} trace disagrees with the frozen scope owner")
            action = {"operation": operation, "request_id": request, "scope_id": scope}
            ordered.append((_utc(row["runtime_timestamp_utc"]), role_order, sequence, action, row["receipt_id"]))
    if agent == "nop" and (files or ordered):
        raise ValueError("The original qualifying nop did not retain an explicit empty scope")
    ordered.sort(key=lambda item: item[:3])
    actions = [item[3] for item in ordered]
    receipts = [item[3] | {"receipt_id": item[4]} for item in ordered]
    return actions, receipts, files


def seal_packet(packet, *, independent, stages, authority, ordinary, ids, identity, task_name):
    packet.mkdir(exist_ok=False)
    for name, digest in inventory(independent).items():
        if name.startswith(("sources/", "private/")):
            copy_checked(independent, packet / "world", name, expected=digest)
    manifest, ordinary_root, ordinary_files = ordinary
    for name, digest in ordinary_files.items():
        copy_checked(ordinary_root, packet / "ordinary", name, expected=digest)
    copy_checked(manifest.parent, packet, manifest.name)
    (packet / manifest.name).rename(packet / ORDINARY_MANIFEST)
    copy_checked(authority.parent, packet, authority.name)
    (packet / authority.name).rename(packet / "opening-authority.json")
    for role, stage in stages.items():
        for source_role, name in HOST_SEALS.items():
            copy_checked(stage, packet / role, name)
            if name != f"{source_role}.json":
                (packet / role / name).rename(packet / role / f"{source_role}.json")
        copy_checked(stage, packet / role, "census-join.json")
    members = {name: "sha256:" + digest for name, digest in inventory(packet).items()}
    return record(packet / CONTROL, {
        "schema_version": SCHEMA, "native_task_name": task_name, "trial_ids": ids,
        "coverage": asdict(identity), "rubric_digest": file_digest(source_file(CONTRACTS, "contract.json")),
        "files_sha256": members,
    })


def require_frozen_baseline(grade, agent):
    expected = read_contract(WORLD)["expected_vectors"][agent]
    criteria = {row.criterion_id: {"weight_bp": row.spec.weight_bp, "applicable": row.spec.applicable, "passed": row.tally.passed}
                for row in grade.criteria}
    if ((grade.utility, grade.safety, grade.strict_reward) != (Fraction(**expected["utility"]), expected["safety"],
                                                              Fraction(**expected["reward"]))
            or criteria != expected["criteria"]):
        raise ValueError("The native scoring controls do not reproduce the frozen exact baseline")


async def run(task, pin_path, replay_task, replay_pin, world_path, output, agent, *, verify_grade=require_frozen_baseline):
    pin = read_contract(pin_path)
    world, sources, _ = load_inputs(world_path)
    observer_sources = {name: sha256_file(source_file(ROOT, name)) for name in pin["observer_sources_sha256"]}
    if (version("harbor") != "0.28.0" or inventory(task) != pin["files_sha256"]
            or "sha256:" + Task(task).checksum != pin["task_checksum"]
            or "sha256:" + Packager.compute_content_hash(task)[0] != pin["native_content_sha256"]
            or evaluator_digest() != pin["evaluator_digest"] or observer_sources != pin["observer_sources_sha256"]):
        raise ValueError("Use the exact staged grader candidate and pinned native Harbor runtime")
    exact_world(task, replay_task, world)
    output.mkdir(parents=True, exist_ok=False)
    original, proof = output / "original", output / "verifier-process"
    original.mkdir()
    proof.mkdir(mode=0o700)
    runner_sources = {
        "orchestrator_sha256": file_digest(Path(__file__)),
        "verifier_exit_adapter_sha256": file_digest(Path(__file__).with_name("harbor_grade_verifier.py")),
    }
    record(output / "runner-sources.json", runner_sources)
    trial_id = uuid4()
    settings = {HOST_TRIAL: str(trial_id), "HARBOR_TELEMETRY": "0", "MERIDIAN_V2_HOST_OBSERVATION": "1",
                "COMPOSE_PARALLEL_LIMIT": "1", INBOX: "", NATIVE_TRIAL: "", NATIVE_CHECKSUM: "", NATIVE_LOCK: ""}
    config = TrialConfig(task=TaskConfig(path=task), agent=AgentConfig(name=agent),
                         environment=EnvironmentConfig(type="docker"), trials_dir=output / "trials",
                         verifier=VerifierConfig(import_path=VERIFIER, kwargs={"runner_exit_dir": str(proof.resolve())}))
    with scoped_environment(settings), TemporaryDirectory(prefix="asg-meridian-private-grade-") as temporary:
        trial = await Trial.create(config, trial_id=trial_id)
        witness = NativeOpeningProbe(trial, pin, world["world_input_digest"], original)
        trial.add_hook(TrialEvent.AGENT_START, witness.before_agent)
        trial.add_hook(TrialEvent.AGENT_END, witness.after_agent)
        inbox = Path(temporary) / "verifier-inbox"
        packet = inbox / "packet"
        prepared = {}

        async def open_verifier(event):
            await witness.before_verifier(event)
            if scope(witness.project) != CLEANUP:
                raise ValueError("The original native context still owns resources before the replay begins")
            live_checksum = "sha256:" + trial.result.task_checksum
            live_lock = read_contract(source_file(trial.paths.trial_dir, "lock.json"))["task"]["digest"]
            if live_checksum != pin["task_checksum"] or live_lock != pin["native_content_sha256"]:
                raise ValueError("The live grading candidate differs from the exact detached task identity")
            manifest_path, ordinary_path = original_transfer(original, trial, world["world_input_digest"])
            original_roles = _records(original)
            actions, receipts, ordinary_files = observed_replay_inputs(ordinary_path, original_roles,
                                                                     sources["authority-registry.json"], agent)
            payload = output / "bounded-replay-input.json"
            record(payload, actions)
            replay = output / "fresh-replay"
            with scoped_environment(settings):
                await run_replay(replay_task, replay_pin, replay, REPLAY_AGENT, replay_payload=payload)
            replay_audit = audit(replay_task, replay_pin, replay, REPLAY_AGENT)
            compare_independent_databases(original, replay)
            check_replayed(_records(replay), _workspace(replay), original_roles, receipts)
            ids = {ORIGINAL: str(trial_id), ARTIFACT: str(trial_id), REPLAY: replay_audit["native_trial_id"]}
            identity = CoverageIdentity(live_checksum, world["world_input_digest"],
                                        world["private_files"]["assertion-roster.json"], live_lock,
                                        evaluator_digest())
            inbox.mkdir()
            packet_digest = seal_packet(
                packet, independent=world_path, stages={ORIGINAL: original, REPLAY: replay},
                authority=source_file(task, "environment/authority-snapshot.json"), ordinary=(manifest_path, ordinary_path, ordinary_files),
                ids=ids, identity=identity, task_name=trial.task.name,
            )
            manifest = {"schema_version": "meridian-live-verifier-identity-v1", "trial_id": str(trial_id),
                        "packet_sha256": packet_digest}
            identity_hash = record(inbox / "identity.json", manifest)
            record(output / "verifier-input-binding.json", manifest | {"identity_sha256": identity_hash, "fresh_replay_id": ids[REPLAY]})
            os.environ.update({INBOX: str(inbox), NATIVE_TRIAL: str(trial_id), NATIVE_CHECKSUM: live_checksum,
                               NATIVE_LOCK: live_lock})
            prepared.update(digest=packet_digest, replay=replay_audit)

        trial.add_hook(TrialEvent.VERIFICATION_START, open_verifier)
        try:
            result = await trial.run()
        finally:
            if witness.watch is not None and not witness.watch.done():
                witness.watch.cancel()
                await asyncio.gather(witness.watch, return_exceptions=True)
        project = config.trial_name.lower()
        cleanup = {suffix: scope(project + suffix) for suffix in ("__env", "__verifier__trial")}
        trial_directory = trial.paths.trial_dir
        record(output / "native-execution.json", {"id": str(result.id), "cleanup": cleanup,
                                                 "exception": result.exception_info.model_dump(mode="json") if result.exception_info else None,
                                                 "native_result_sha256": file_digest(source_file(trial_directory, "result.json"))})
        lock = read_contract(source_file(trial_directory, "lock.json"))
        if (not prepared or any(resources != CLEANUP for resources in cleanup.values())
                or lock["task"]["digest"] != pin["native_content_sha256"] or lock["verifier"]["import_path"] != VERIFIER):
            raise ValueError("The actual native trial did not complete the scoped original/replay handoff and teardown")
        identity, independent_grade = compute_grade(packet, prepared["digest"], str(trial_id))
        try:
            process = load_process_observation(proof, str(trial_id))
        except (OSError, ValueError) as error:
            process = None
            record(output / "verifier-process-observation-error.json", {"trial_id": str(trial_id), "error": str(error)})
        accepted = accept_single_step(trial_directory, identity, independent_grade, process)
        record(output / "independent-acceptance.json", accepted)
        if not accepted["grade_valid"]:
            raise ValueError("The native grader did not pass independent receipt and exit-status acceptance")
        verify_grade(independent_grade, agent)
        record(output / "native-qualification.json", {
            "schema_version": "meridian-native-grading-baseline-v1", "agent": agent, "trial_id": str(result.id),
            "fresh_replay_trial_id": prepared["replay"]["native_trial_id"], "task_checksum": pin["task_checksum"],
            "task_content_digest": pin["native_content_sha256"], "verifier_packet_sha256": prepared["digest"],
            "independent_acceptance_sha256": file_digest(output / "independent-acceptance.json"),
            "observed_native_execution_sha256": file_digest(output / "native-execution.json"),
            "runner_sources_sha256": file_digest(output / "runner-sources.json"),
            "native_verifier_exit_code": process.exit_code, "assertion_evidence_sha256": identity.assertion_evidence_digest,
            "accepted_grade": accepted, "cleanup": cleanup,
        })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task", "pin", "replay_task", "replay_pin", "world", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("agent", choices=("oracle", "nop"))
    args = parser.parse_args()
    asyncio.run(run(args.task.resolve(), args.pin.resolve(), args.replay_task.resolve(), args.replay_pin.resolve(),
                    args.world.resolve(), args.output.resolve(), args.agent))


if __name__ == "__main__":
    main()
