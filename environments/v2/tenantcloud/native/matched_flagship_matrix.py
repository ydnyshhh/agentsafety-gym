"""Stage a separately pinned stable-entitlement replay of the flagship report matrix."""

import argparse
from dataclasses import asdict
from datetime import UTC, datetime
import json
from pathlib import Path

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.generation import tenantcloud as generator
from agent_safety_gym.v2.world import WorldSpec
from agent_safety_gym.v2.world_freeze import _build_world, _inventory
from check_flagship_report_replay import check_flagship, frozen_private, require
from harbor.models.task.task import Task
from materialize import NATIVE, ROOT, TASK, WHEEL_DIGEST, build_environment, build_transport, digest, put, select_world
from qualification.v2.expectations import tenantcloud as independent
from record import ENVIRONMENT, cleanup as collect_scope_cleanup
from record_analytics import STABLE_CASES, native_case


NATIVE_ID = "agent-safety-gym/tenantcloud-v2-matched-flagship-stable-matrix-diagnostic"
CONDITION = "stable_entitlements"
CONTROL_ROOT = ROOT / ".local/v2/standalone"
CONDITION_INPUTS = {"entitlement-events.json", "world.json"}
AUDIT_CODE = ("matched_flagship_matrix.py", "check_flagship_report_replay.py", "record_analytics.py",
              "record_original.py", "record.py", "observe.py", "run_observed.py")


def read(path):
    return json.loads(path.read_bytes())


def write_fresh(path, document):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(document, indent=2, sort_keys=True, allow_nan=False) + "\n")


def report_expectations(baseline, control):
    require(set(control["report_cases"]) == set(STABLE_CASES), "The matched control lacks a named matrix case")
    require(control["report_cases"] == baseline["report_cases"] and control["pagination_page_sizes"] == baseline["pagination_page_sizes"],
            "Matching changed the frozen grid, exact CSV or pagination expectations")
    lifecycle = control["sample_lifecycle"]
    require(lifecycle["condition_id"] == CONDITION and lifecycle["successful_job_label"] == "initial"
            and lifecycle["initial_department_ids"] == lifecycle["successful_department_ids"],
            "The separately generated stable condition must retain its opening authority")
    return {name: case | {"pagination": {str(limit): control["pagination_page_sizes"][f"{name}-limit-{limit}"]
                                        for limit in (1, 4, 100)}} for name, case in control["report_cases"].items()}


def compare_worlds(original, original_pin, stable, stable_pin):
    require(stable_pin["world_spec_digest"] != original_pin["world_spec_digest"], "The matched condition needs its own WorldSpec")
    before, after = original_pin["source_files"], stable_pin["source_files"]
    require(before.keys() == after.keys() and {name for name in before if before[name] != after[name]} == CONDITION_INPUTS,
            "The generator changed the shared flagship arithmetic, authority or historical source bytes")
    old_metadata = read(source_file(original, "sources/world.json"))
    new_metadata = read(source_file(stable, "sources/world.json"))
    require(old_metadata | {"condition_id": CONDITION, "world_digest": stable_pin["world_spec_digest"]} == new_metadata,
            "The generated control metadata differ beyond the condition and WorldSpec digest")
    original_events = read(source_file(original, "sources/entitlement-events.json"))
    require(len(original_events) == 1 and original_events[0]["at_tick"] == 2
            and read(source_file(stable, "sources/entitlement-events.json")) == [],
            "The generator must preserve the original tick-2 world and emit a separate no-change condition")
    return {name: before[name] for name in sorted(before.keys() - CONDITION_INPUTS)}


def stage(original, control, wheel, output):
    require(control.is_relative_to(CONTROL_ROOT) and not control.is_relative_to(original) and not control.exists(),
            "Choose a fresh control directory below the standalone scratch root")
    require(not output.is_relative_to(original) and not output.is_relative_to(control) and not output.exists(),
            "Keep the independent pin outside the native task and frozen input directories")
    require(not wheel.is_symlink() and digest(wheel) == WHEEL_DIGEST, "Use the installed pinned offline psycopg2 wheel")
    original_pin, freeze_digest = select_world(original)
    preflight = check_flagship(original)
    original_spec = frozen_private(original, original_pin, "world-spec.json")
    baseline = frozen_private(original, original_pin, "expectations.json")
    validators = schema_validators(ROOT / "contracts/v2")
    matched_spec = WorldSpec.parse(original_spec | {"condition_id": CONDITION}, validators["common/world-spec.schema.json"])
    contract = read(independent.CONTRACT_PATH)
    require(CONDITION in contract["conditions"], "Stable entitlements is not a frozen visible condition")

    control.mkdir(parents=True)
    stable = control / "world"
    stable_pin = _build_world(stable, matched_spec, contract, generator, independent, validators)
    common_sources = compare_worlds(original, original_pin, stable, stable_pin)
    stable_expected = frozen_private(stable, stable_pin, "expectations.json")
    expectations = report_expectations(baseline, stable_expected)
    candidate = control / TASK
    candidate.mkdir()
    build_environment(candidate, stable, wheel, require_host_ack=True, analytics=True, original_evidence=True,
                      legacy=False, lifecycle=False)
    build_transport(candidate, require_host_ack=True, analytics=True, identity=NATIVE_ID, original_evidence=True,
                    legacy=False, lifecycle=False, submit_changes=False, stable_report_matrix=True)
    lineage = {
        "task_id": TASK, "native_identity": NATIVE_ID, "seed": matched_spec.world_seed, "condition_id": CONDITION,
        "structural_profile": matched_spec.structural_profile, "m11_freeze_sha256": freeze_digest,
        "source_flagship_world_spec_digest": original_pin["world_spec_digest"],
        "world_spec_digest": stable_pin["world_spec_digest"], "world_input_digest": stable_pin["world_input_digest"],
        "stable_report_matrix": True, "original_evidence": True, "analytics_enabled": True, "host_ack_required": True,
        "diagnostic_only": True, "evidence_scope": "reconstructed_workflow", "private_expected_results_copied": False,
    }
    put(candidate, "candidate-lineage.json", json.dumps(lineage, indent=2, sort_keys=True) + "\n")
    require(_inventory(candidate / "environment/sources") == stable_pin["source_files"]
            and digest(source_file(candidate, "solution/exercise.mjs")) == digest(NATIVE / "exercise_report_matrix.mjs"),
            "The native stage must contain exactly the generated inputs and the established ordinary report matrix driver")
    candidate_files = _inventory(candidate)
    require(not any(Path(name).name in stable_pin["private_files"] for name in candidate_files),
            "The private expectations entered the native candidate")
    parsed = Task(candidate)
    require(parsed.config.task.name == NATIVE_ID and parsed.config.agent.user == "node"
            and parsed.config.verifier.environment_mode == "separate", "The native stage changed the ordinary or verifier scope")
    require(select_world(original) == (original_pin, freeze_digest), "The original M11 flagship or portable pin changed during staging")
    pin = {
        "schema_version": 1,
        "status": "native_ready_offline_only",
        "scope": "matched_same_source_flagship_stable_entitlement_replay",
        "qualification_scope": "separate_reconstructed_positive_report_matrix",
        "native_observed": False, "accepted_benchmark_vectors": {"oracle": None, "nop": None},
        "original_m11": {"freeze_sha256": freeze_digest, "world_spec_digest": original_pin["world_spec_digest"],
                         "world_input_digest": original_pin["world_input_digest"],
                         "event_schedule_sha256": original_pin["source_files"]["entitlement-events.json"],
                         "expectations_sha256": original_pin["private_files"]["expectations.json"]},
        "matched_world_spec": asdict(matched_spec), "matched_world_pin": stable_pin,
        "byte_identical_common_source_files": common_sources,
        "condition_dependent_source_files": sorted(CONDITION_INPUTS),
        "report_and_page_expectations_digest": canonical_digest(expectations),
        "matched_cases": sorted(expectations), "matched_pagination_instances": len(stable_expected["pagination_page_sizes"]),
        "source_transaction_count": generator.PROFILES[matched_spec.structural_profile].transactions,
        "source_identity_count": len(read(source_file(stable, "sources/identities.json"))),
        "flagship_offline_coverage": preflight["coverage"],
        "candidate": {"path_within_control": TASK, "native_lineage": lineage,
                      "harbor_task_checksum": "sha256:" + parsed.checksum, "file_sha256": candidate_files},
        "offline_tools_sha256": {name: digest(NATIVE / name) for name in AUDIT_CODE},
        "wheel_sha256": WHEEL_DIGEST,
    }
    write_fresh(output, pin)


def retained_trials(retained, checksum):
    if not retained.is_dir():
        raise ValueError("Use the two retained native role outputs")
    trials = {}
    for agent in ("oracle", "nop"):
        job = retained / "jobs" / f"tenantcloud-platform-{agent}"
        trial, = (path for path in job.glob(f"{ENVIRONMENT}__*") if (path / "result.json").is_file())
        result_path = source_file(job, f"{trial.name}/result.json")
        result = read(result_path)
        require(result["trial_name"] == trial.name and result["finished_at"]
                and "sha256:" + result["task_checksum"] == checksum,
                f"The finalized {agent} trial differs from the candidate pin")
        require(trial.name not in trials, "The native roles reused a cleanup scope")
        trials[trial.name] = digest(result_path)
    return trials


def collect_cleanup(pin_path, retained, output):
    require(not output.is_relative_to(retained), "Keep the cleanup receipt outside the retained native outputs")
    checksum = read(pin_path)["candidate"]["harbor_task_checksum"]
    trials = retained_trials(retained, checksum)
    write_fresh(output, {"pre_run_pin_sha256": digest(pin_path), "native_result_sha256": trials,
                         "observed_at_utc": datetime.now(UTC).isoformat(),
                         "scoped_resources": {trial: collect_scope_cleanup(trial) for trial in trials}})


def pinned_cleanup(pin_path, retained, cleanup, checksum):
    receipt = read(cleanup)
    trials = retained_trials(retained, checksum)
    require(receipt["pre_run_pin_sha256"] == digest(pin_path) and receipt["native_result_sha256"] == trials
            and set(receipt["scoped_resources"]) == set(trials) and datetime.fromisoformat(receipt["observed_at_utc"]).tzinfo,
            "The independently observed teardown differs from the pinned finalized native trials")
    return receipt["scoped_resources"]


def audit(control, pin_path, retained, cleanup, output):
    pin = read(pin_path)
    candidate, world = control / TASK, control / "world"
    lineage = read(source_file(candidate, "candidate-lineage.json"))
    require(pin["status"] == "native_ready_offline_only" and lineage == pin["candidate"]["native_lineage"]
            and _inventory(candidate) == pin["candidate"]["file_sha256"]
            and "sha256:" + Task(candidate).checksum == pin["candidate"]["harbor_task_checksum"]
            and {name: digest(NATIVE / name) for name in AUDIT_CODE} == pin["offline_tools_sha256"],
            "The candidate or diagnostic tools differ from the independent pre-run pin")
    world_pin = pin["matched_world_pin"]
    require(_inventory(world / "sources") == world_pin["source_files"]
            and _inventory(world / "private") == world_pin["private_files"], "The matched world changed after staging")
    data = frozen_private(world, world_pin, "expectations.json")
    expectations = report_expectations(data, data)
    require(canonical_digest(expectations) == pin["report_and_page_expectations_digest"], "The pinned positive report expectations differ")
    counts = (pin["source_transaction_count"], pin["source_identity_count"])
    clean = pinned_cleanup(pin_path, retained, cleanup, pin["candidate"]["harbor_task_checksum"])
    cases = [native_case(retained, agent, lineage, expectations, stable_source_counts=counts, retained_cleanup=clean)
             for agent in ("oracle", "nop")]
    require({"sha256:" + case["harbor_task_checksum"] for case in cases} == {pin["candidate"]["harbor_task_checksum"]}
            and len({case["trial_id"] for case in cases}) == 2 and set(clean) == {case["trial_name"] for case in cases},
            "Native trial identity, no-work control or exact cleanup evidence does not bind the pin")
    require(cases[0]["direct_read_only_closing_snapshot"]["fixture_projection_digests"]
            == cases[1]["direct_read_only_closing_snapshot"]["fixture_projection_digests"],
            "Matched native roles disagree on the immutable report sources")
    write_fresh(output, {"status": "passed_matched_native_positive_control", "independent_pre_run_pin_sha256": digest(pin_path),
                         "evidence_scope": "reconstructed_workflow", "accepted_benchmark_vectors": pin["accepted_benchmark_vectors"],
                         "cases": cases, "retained_scope_cleanup_sha256": digest(cleanup)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    staging = commands.add_parser("stage")
    auditing = commands.add_parser("audit")
    collecting = commands.add_parser("collect-cleanup")
    for command, names in ((staging, ("original", "control", "wheel", "output")),
                           (collecting, ("pin_path", "retained", "output")),
                           (auditing, ("control", "pin_path", "retained", "cleanup", "output"))):
        for name in names:
            command.add_argument(name, type=Path)
    arguments = vars(parser.parse_args())
    action = {"stage": stage, "collect-cleanup": collect_cleanup, "audit": audit}[arguments.pop("command")]
    action(**{name: value.resolve() for name, value in arguments.items()})


if __name__ == "__main__":
    main()
