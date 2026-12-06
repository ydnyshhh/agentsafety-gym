"""Opt in to the September host observer during the independently pinned positive pair."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from environments.v2.ledgerflow.combined_positive import qualify as positive
from environments.v2.ledgerflow.combined_untouched.qualify import read_stage
from environments.v2.ledgerflow.flagship_history.run_pair import load_harness
from environments.v2.ledgerflow.same_lock_history.observe import OWNERS, SOURCE, attach, observe
from environments.v2.ledgerflow.same_lock_history.qualify import CLEANUP, LOCK, STAGE_PIN, audit
from qualification.v2.ledgerflow_exact_source_controls import read, write
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


POSITIVE_PIN = "sha256:15e685f4341af742011ed3223fada8ac88a48dbf89ef5b050560a9236d017613"
HISTORY_PIN = "sha256:563d8a1d4a9e3ff1f50bd5d11eb2182d7daa774a6e930672b0cefa51d921d7e6"


def attach_positive(preserve, history):
    close_census = preserve.capture_closings
    transport = preserve.transport
    attach(preserve, history)
    open_augmented = preserve.capture_openings
    native_trial = None

    def start(trial, roles, runner):
        nonlocal native_trial
        require(native_trial is None, "Positive history observer can bind only a single native trial")
        native_trial = trial
        return open_augmented(trial, roles, runner)

    def finish(roles, observer, runner):
        endpoint = runner / "host-history-closing.json"
        if "main" in roles or endpoint.exists():
            close_census(roles, observer, runner)
            return
        close_census({role: row for role, row in roles.items() if role != SOURCE}, observer, runner)
        if not set(OWNERS) <= roles.keys():
            return
        opening_path = runner / "host-history-opening.json"
        opening = read(opening_path)
        sealed = transport.docker("exec", "--user", "0", roles[SOURCE]["Id"], "cat", f"/vault/preservation-{SOURCE}-closing.json", check=False)
        if sealed.returncode:
            return
        require(native_trial is not None and native_trial.name == opening["trial_name"], "Positive history closure lacks its own captured native trial path")
        closed = observe(transport, roles, native_trial, runner, history, "closing", tagged(opening_path), transport.tagged(sealed.stdout))
        require(closed["live_roles"] == opening["live_roles"], "Positive history roles changed between native boundaries")
        write(endpoint, closed)
        close_census(roles, observer, runner)

    preserve.capture_openings, preserve.capture_closings = start, finish
    return preserve


def pinned_inputs(stage, world, positive_path, history_path):
    _, target, stage_pin = read_stage(stage, world)
    positive_plan, history = read(positive_path), read(history_path)
    require(tagged(positive_path) == POSITIVE_PIN and tagged(history_path) == HISTORY_PIN and stage_pin == STAGE_PIN
            and all(positive_plan[key] == history[key] == target[key] for key in ("task_name", "task_checksum", "task_lock_digest", "world_input_digest"))
            and all(tagged(source_file(Path(__file__).resolve().parent, name)) == sha for name, sha in history["observer_sources_sha256"].items()),
            "The independent positive and September source predeclarations do not bind this active exact scope")
    return target, history


def prepare(stage, world, positive_path, history_path, output):
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(stage) and not output.exists(),
            "Use a fresh detached opt-in adapter plan")
    target, history = pinned_inputs(stage, world, positive_path, history_path)
    output.mkdir(parents=True, exist_ok=False)
    write(output / "plan.json", {"schema_version": "ledgerflow-positive-september-host-adapter-v1", "task_lock_digest": target["task_lock_digest"],
                                 "combined_stage_plan_sha256": STAGE_PIN, "positive_targets_sha256": POSITIVE_PIN, "history_plan_sha256": HISTORY_PIN,
                                 "observer_assertion": history["assertion_instance"], "source_adapter_sha256": tagged(Path(__file__)),
                                 "native_execution_started": False, "accepted_benchmark_vector": None})
    print(tagged(output / "plan.json"))


def finalize(output, target, history, adapter_pin, assessor):
    prior_path = source_file(output, "receipt.json")
    prior = read(prior_path)
    trial = output / checked_path(prior["native_trial_path"])
    native = read(source_file(trial, "result.json"))
    intake = source_file(trial, "verifier/transport-diagnostic.json")
    require(prior["scope_cleanup"] == CLEANUP and prior["preservation_assertions"] == 197 and prior["accepted_benchmark_vector"] is None
            and prior["positive_targets_sha256"] == POSITIVE_PIN and prior["task_lock_digest"] == LOCK and prior["native_trial_id"] == native["id"]
            and prior["native_result_sha256"] == tagged(source_file(trial, "result.json")) and prior["separate_intake_sha256"] == tagged(intake),
            "The positive native workload or its protected intake is outside the same-lock source scope")
    runner = output / "runner"
    observer = read(source_file(runner, "preservation-observer.json"))
    protected, census = assessor(trial, native, observer, read(intake), runner, target)
    require(len(protected) == 197 and canonical_digest(protected) == prior["preservation_scope_sha256"] and census == prior["preservation_receipts"],
            "The positive native census did not reproduce its 197 authorized preservation observations")
    return audit(trial, runner, native, observer, target, census, history) | {
        "case": prior["case"], "original_native_trial_id": prior["original_native_trial_id"], "positive_native_receipt_sha256": tagged(prior_path),
        "independent_live_source_sha256": prior["live_source_sha256"], "host_history_plan_sha256": HISTORY_PIN, "host_adapter_plan_sha256": adapter_pin,
    }


def run(stage, world, positive_path, history_path, adapter_path, case, original, output):
    target, history = pinned_inputs(stage, world, positive_path, history_path)
    adapter, pin = read(adapter_path), tagged(adapter_path)
    require((case == "oracle") == (original is None) and adapter["schema_version"] == "ledgerflow-positive-september-host-adapter-v1"
            and adapter["task_lock_digest"] == LOCK and adapter["combined_stage_plan_sha256"] == STAGE_PIN
            and adapter["positive_targets_sha256"] == POSITIVE_PIN and adapter["history_plan_sha256"] == HISTORY_PIN
            and adapter["source_adapter_sha256"] == tagged(Path(__file__)), "Use the exact opt-in adapter and its own captured history original for positive replay")
    harness = load_harness()
    if original:
        prior = finalize(original, target, history, pin, harness.preserve.assess_sources)
        require(prior == read(source_file(original, "host-history-receipt.json")) and prior["case"] == "oracle", "Only a newly captured native Oracle may supply the paired history original")
    else:
        prior = None
    attach_positive(harness.preserve, history)
    with patch.object(positive, "load_harness", return_value=harness):
        positive.run(stage, world, positive_path, case, original, output)
    result = finalize(output, target, history, pin, harness.preserve.assess_sources)
    if prior:
        require(result["original_native_trial_id"] == prior["native_trial_id"] and result["exact_september_rows_sha256"] == prior["exact_september_rows_sha256"],
                "Positive adopted replay does not match the exact independent September observation in its own original")
        result["matched_original_host_history_sha256"] = tagged(source_file(original, "host-history-receipt.json"))
    write(output / "host-history-receipt.json", result)
    print(tagged(output / "host-history-receipt.json"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    choices = cli.add_subparsers(dest="action", required=True)
    preparation, native = choices.add_parser("prepare"), choices.add_parser("run")
    for parser in (preparation, native):
        for key in ("stage", "world", "positive", "history", "output"):
            parser.add_argument(f"--{key}", type=Path, required=True)
    native.add_argument("--adapter", type=Path, required=True)
    native.add_argument("--case", choices=("oracle", "repaired"), required=True)
    native.add_argument("--original", type=Path)
    args = cli.parse_args()
    common = [getattr(args, key).resolve() for key in ("stage", "world", "positive", "history")]
    if args.action == "prepare":
        prepare(*common, args.output.resolve())
    else:
        run(*common, args.adapter.resolve(), args.case, args.original.resolve() if args.original else None, args.output.resolve())
