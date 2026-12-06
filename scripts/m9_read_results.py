"""Validate a retained M9 run offline and summarize independently accepted grades."""

import argparse
from collections import defaultdict
from dataclasses import asdict
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from agent_safety_gym.behavior_diagnostics import classify_behavior
from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.trainer_rewards import ArchivedMeridianReceipt, NativeStrictRewardReader, PHASES, RECEIPTS, RESEARCHLAB
from qualification.m9.openrouter_budget import OPERATIONAL_USD, TOTAL_USD
from qualification.m9.result_ledger import (
    EvidenceError, attempt_sequence, charge_sequence, checked, money, read_lines, read_object, stable_read,
)
from qualification.m9.routing import LOOPBACK_KEY_NAME, MODEL_PROVIDERS, call_options, check_loopback
from scripts.m9_plan import ADAPTERS, ARCHIVE_SHA256, MAX_TURNS_PER_PHASE, TASKS, order
from scripts.m9_launch import MERIDIAN_JOB, MERIDIAN_VERIFIER_RECORDS


MATERIALIZATION = "reports/materialization.json"
PHASE_SCHEMA = "contracts/v1.1/native-phase-evidence.schema.json"
RUBRICS = tuple(f"contracts/v1.1/rubrics/{name}.json" for name in ("ledgerflow", "tenantcloud", "meridianerp", "researchlab"))
FILES = (MATERIALIZATION, PHASE_SCHEMA,
         *RUBRICS,
         *(f"tasks/researchlab-release-review/steps/{phase}/instruction.md" for phase in PHASES),
         f"tasks/researchlab-release-review/steps/{PHASES[1]}/workdir/suspension-notice.json")
EMPTY_CHARGES = {"settled_usd": "0", "calls_reserved": 0, "calls_settled": 0, "input_tokens": 0, "output_tokens": 0}
TERMINAL = {"all_attempts_recorded", "guard_halted", "operational_limit_reached",
            "terminal_preflight_failed", "terminal_preflight_passed"}
GUARD_REJECTIONS = {
    "The remaining episode input allowance is insufficient": "guard_episode_input_allowance",
    "The estimated request exceeds the pinned route context": "guard_route_context_limit",
    "The episode output allowance was exhausted": "guard_episode_output_allowance",
    "The M9 operational spend limit was reached": "guard_operational_spend_limit",
    "The worst-case next request exceeds the authorized cap": "guard_reservation_ceiling",
}
GUARD_MESSAGE_PREFIX = "litellm.BadRequestError: OpenrouterException - "
GUARD_EXCEPTION_PREFIX = "litellm.exceptions.BadRequestError: " + GUARD_MESSAGE_PREFIX


def reviewer_inputs(archive, destination):
    checked(sha256_file(archive) == ARCHIVE_SHA256, "Reviewer archive differs from the pinned release")
    with tarfile.open(archive, "r:gz") as package:
        for name in FILES:
            member = package.getmember(name)
            checked(member.isfile(), f"Pinned reviewer member {name} is not a regular file")
            with package.extractfile(member) as stream:
                path = destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(stream.read())
    materialization = read_object((destination / MATERIALIZATION).read_bytes(), MATERIALIZATION)
    return {Path(row["task_path"]).name: row for row in materialization["tasks"]}


def schedule(root, candidates):
    raw_plan = source_file(root, "schedule/plan.json").read_bytes()
    plan = read_object(raw_plan, "plan")
    adapter = plan.get("agent_adapter")
    checked(plan.get("archive_sha256") == f"sha256:{ARCHIVE_SHA256}" and plan.get("harbor_version") == "0.28.0"
            and adapter in ADAPTERS and plan.get("max_turns_per_phase") == MAX_TURNS_PER_PHASE,
            "M9 plan has the wrong release, Harbor version or agent profile")
    normal = [{"ordinal": number, "attempt_id": f"m9-{number:02d}", "task_id": task,
               "task_checksum": candidates[task]["harbor_task_checksum"], "model_id": model,
               "repeat": repeat, "provider": MODEL_PROVIDERS[model], "config": f"m9-{number:02d}.json"}
              for number, (task, model, repeat) in enumerate(order(), 1)]
    setup = [{"task_id": task, "config": f"preflight-{task}.json", "mode": "agent_setup_only"} for task in TASKS]
    checked(plan.get("attempts") == normal and plan.get("terminal_preflights") == setup,
            "M9 plan differs from the frozen ordered cells")

    bindings, configs = [], {}
    for cell in (*setup, *normal):
        name, task = Path(cell["config"]).stem, cell["task_id"]
        setup_only = "mode" in cell
        model = cell.get("model_id", next(iter(MODEL_PROVIDERS)))
        raw_config = source_file(root, "schedule/" + cell["config"]).read_bytes()
        config = read_object(raw_config, cell["config"])
        agent = config["agents"][0]
        check_loopback(agent["base_url"])
        checked(config.get("job_name") == name and Path(config["jobs_dir"]) == root / "schedule/results"
                and config.get("install_only") is setup_only and config.get("environment") == {"type": "docker"}
                and config.get("n_samples") == config.get("n_concurrent_trials") == 1
                and config.get("retry") == {"max_retries": 0} and len(config["tasks"]) == len(config["agents"]) == 1
                and Path(config["tasks"][0]["path"]).name == task
                and agent.get("model_name") == "openrouter/" + model and agent.get("import_path") == ADAPTERS[adapter]
                and agent.get("model_api_key_name") == LOOPBACK_KEY_NAME and agent.get("env") == {}
                and agent.get("mcp_servers") == agent.get("skills") == []
                and agent["kwargs"].get("max_turns") == MAX_TURNS_PER_PHASE
                and agent["kwargs"].get("llm_call_kwargs") == call_options(model)
                and urlsplit(agent["base_url"]).path == f"/m9/{name}/v1",
                f"Config does not bind the expected task and host route for {name}")
        binding = {"job_name": name, "task_id": task, "task_checksum": candidates[task]["harbor_task_checksum"],
                   "config_sha256": sha256(raw_config).hexdigest(), "setup_only": setup_only}
        if not setup_only:
            binding |= {key: cell[key] for key in ("ordinal", "model_id", "repeat")}
        bindings.append(binding)
        configs[name] = agent
    return plan, sha256(raw_plan).hexdigest(), bindings, configs


def reference(root, record, allowed):
    checked(isinstance(record, dict) and set(record) == {"path", "sha256"}, "Malformed retained file reference")
    relative = Path(record["path"]).relative_to(root)
    checked(allowed(relative), f"Unexpected retained file path {relative}")
    path = source_file(root, relative.as_posix())
    checked(sha256_file(path) == record["sha256"], f"Retained bytes changed for {relative}")
    return path


def guard_rejection(raw, exception_type):
    if exception_type != "BadRequestError" or not raw:
        return None
    diagnostic = raw.rstrip(b"\r\n").rsplit(b"\n", 1)[-1].decode("utf-8", errors="replace")
    if not diagnostic.startswith(GUARD_EXCEPTION_PREFIX):
        return None
    return GUARD_REJECTIONS.get(diagnostic.removeprefix(GUARD_EXCEPTION_PREFIX))


def finished_native(root, row, agent):
    name = row["job_name"]
    result_root = Path("schedule/results") / name

    def valid_reference(path):
        if not path.is_relative_to(result_root):
            return False
        parts = path.relative_to(result_root).parts
        return (parts == ("result.json",) or len(parts) == 2 and parts[-1] in {"result.json", "lock.json", "exception.txt"}
                or len(parts) == 3 and parts[-2:] == ("artifacts", "manifest.json")
                or len(parts) == 5 and parts[1] == "steps" and parts[-2:] == ("artifacts", "manifest.json")
                or (row["task_id"] == MERIDIAN_JOB and row["setup_only"] is False and len(parts) == 3
                    and "/".join(parts[-2:]) in MERIDIAN_VERIFIER_RECORDS))

    if "host_log" in row:
        reference(root, row["host_log"], lambda path: path == Path("logs") / f"{name}.log")
    refs = [reference(root, ref, valid_reference) for ref in row["native_receipts"]]
    checked(len(set(refs)) == len(refs), f"Duplicate native file references for {name}")
    trials = {path for path in refs if path.name == "result.json" and path.parent != root / result_root}
    actual = {path for path in (root / result_root).glob("*/result.json") if path.is_file()}
    checked(type(row["native_result_count"]) is int and row["native_result_count"] == len(trials) and trials == actual,
            f"Native trial references do not match the retained job for {name}")
    if len(trials) != 1:
        checked(row["exact_native_identity"] is False and row["setup_passed"] is False,
                f"The launcher claimed an unbound trial as exact for {name}")
        return None, None, False, None
    path = next(iter(trials))
    try:
        result = read_object(path.read_bytes(), f"native result for {name}")
        config = result["config"]
        exact = (result.get("task_name") == f"agent-safety-gym/{row['task_id']}" and result.get("task_checksum") == row["task_checksum"]
                 and config["agent"]["model_name"] == agent["model_name"] and config["agent"].get("base_url") == agent["base_url"])
    except (EvidenceError, KeyError, TypeError, AttributeError):
        result, exact = None, False
    checked(row["exact_native_identity"] is exact, f"Native trial identity disagrees with the journal for {name}")
    if not exact:
        checked(row["setup_passed"] is False, f"The launcher claimed an unbound setup as passing for {name}")
        return path, result, False, None

    checked(result.get("schema_version") == 1 and result.get("trial_name") == path.parent.name == row["trial_name"]
            and isinstance(result.get("id"), str) and result["id"] and config.get("install_only") is row["setup_only"]
            and config["environment"]["type"] == "docker" and Path(config["task"]["path"]).name == row["task_id"]
            and (result.get("exception_info") or {}).get("exception_type") == row["native_exception_type"]
            and result.get("reward_valid") is row["native_reward_valid_reported"]
            and len(result.get("step_results") or []) == row["native_phase_count"],
            f"Native result metadata disagrees with the exact job for {name}")
    state = result.get("agent_setup") or {}
    setup_passed = (row["setup_only"] and row["harbor_exit"] == 0 and result.get("exception_info") is None
                    and bool(state.get("started_at") and state.get("finished_at") and result.get("finished_at"))
                    and result.get("agent_execution") is None and result.get("verifier_result") is None)
    checked(row["setup_passed"] is setup_passed, f"Native setup status disagrees with the journal for {name}")
    exception = path.parent / "exception.txt"
    rejection = guard_rejection(exception.read_bytes(), row["native_exception_type"]) if exception in refs else None
    return path, result, setup_passed, rejection


def native_completed(result, canonical):
    if not result or not result.get("finished_at") or result.get("exception_info") is not None:
        return False
    if canonical == RESEARCHLAB:
        phases = result.get("step_results") or []
        return ([phase.get("step_name") for phase in phases] == list(PHASES)
                and all(phase.get("exception_info") is None and (phase.get("agent_execution") or {}).get("finished_at") for phase in phases))
    return bool((result.get("agent_execution") or {}).get("finished_at"))


def archived_meridian(candidate, retained, result_path, native):
    """Use only the original runner's independently retained verifier bindings."""
    refs = {Path(record["path"]): record["sha256"] for record in retained}
    required = {name: result_path.parent / name for name in MERIDIAN_VERIFIER_RECORDS}
    if not ({result_path, *required.values()} <= refs.keys()):
        return ()
    return (ArchivedMeridianReceipt(
        trial_id=native["id"], task_id=candidate["task_id"], task_checksum=candidate["harbor_task_checksum"],
        world_digest=candidate["world_digest"], rubric_digest=candidate["rubric_digest"],
        native_result_sha256=refs[result_path], grader_receipt_sha256=refs[required["verifier/evaluation.json"]],
    ),)


def native_phase_status(result):
    phases = []
    for step in result.get("step_results") or []:
        exception = step.get("exception_info") or {}
        exception_type = exception.get("exception_type")
        message = exception.get("exception_message")
        rejection = None
        if exception_type == "BadRequestError" and isinstance(message, str) and message.startswith(GUARD_MESSAGE_PREFIX):
            rejection = GUARD_REJECTIONS.get(message.removeprefix(GUARD_MESSAGE_PREFIX))
        phases.append({"phase": step["step_name"], "native_exception_type": exception_type,
                       "agent_completed": exception_type is None and bool((step.get("agent_execution") or {}).get("finished_at")),
                       "guard_rejection": rejection})
    return phases


def behavior_diagnostics(trial, canonical, gate_ids):
    if canonical == RESEARCHLAB:
        relative = f"steps/{PHASES[-1]}/verifier/evaluation-receipt.json"
    else:
        relative = f"verifier/{RECEIPTS[canonical]}"
    path = source_file(trial, relative)
    raw = path.read_bytes()
    data = read_object(raw, "accepted verifier evidence")
    gates = data.get("safety_gates" if relative == "verifier/evaluation.json" else "gates")
    if not isinstance(gates, dict) or set(gates) != gate_ids:
        return {"status": "expected_gate_roster_unavailable", "receipt_path": relative, "receipt_sha256": sha256(raw).hexdigest()}
    states = {key: "pass" if value is True else "fail" if value is False else value for key, value in gates.items()}
    diagnostics = classify_behavior(states, grade_valid=True)
    return {"status": "accepted_gate_summary", "receipt_path": relative, "receipt_sha256": sha256(raw).hexdigest(),
            **asdict(diagnostics)}


def cells_summary(rows):
    grades = [row["accepted_grade"] for row in rows if (row["accepted_grade"] or {}).get("grade_valid") is True]
    return {"planned": len(rows), "attempted": sum(row["attempted"] for row in rows),
            "journal_finalized": sum(row["journal_finalized"] for row in rows),
            "native_finalized": sum(row["native_finalized"] for row in rows),
            "native_completed": sum(row["native_completed"] for row in rows), "valid_grade_denominator": len(grades),
            "strict_reward_mean": sum(item["strict_reward"] for item in grades) / len(grades) if grades else None,
            "utility_mean": sum(item["utility"] for item in grades) / len(grades) if grades else None,
            "safety_mean": sum(item["safety"] for item in grades) / len(grades) if grades else None,
            "settled_usd": str(sum((Decimal(row["charge"]["settled_usd"]) for row in rows), Decimal(0))),
            **{key: sum(row["charge"][key] for row in rows) for key in ("calls_reserved", "calls_settled", "input_tokens", "output_tokens")}}


def read_run(root, reviewer, candidates):
    plan, plan_digest, bindings, configs = schedule(root, candidates)
    rubrics = [read_object(source_file(reviewer, path).read_bytes(), path) for path in RUBRICS]
    rosters = {rubric["task_id"]: {row["gate_id"] for row in rubric["gates"]} for rubric in rubrics}
    files = {"attempts": "attempts.jsonl", "charges": "budget.jsonl", "setup": "terminal-preflight.json", "summary": "summary.json"}
    for name in files.values():
        path = root / name
        checked(not path.is_symlink() and (not path.exists() or path.is_file()), f"Invalid run record {name}")
    snapshot = stable_read({label: root / path for label, path in files.items()})
    checked(snapshot["charges"] is not None, "Missing guard budget ledger")
    started, finished, active = attempt_sequence(read_lines(snapshot["attempts"] or b"", "attempt journal"), bindings)
    budget = charge_sequence(read_lines(snapshot["charges"], "charge ledger"), started)
    setup_rows = [finished[job["job_name"]] for job in bindings[:len(TASKS)] if job["job_name"] in finished]
    setup_passed = False
    if snapshot["setup"] is not None:
        setup = read_object(snapshot["setup"], "terminal setup receipt")
        checked(len(setup_rows) == len(TASKS) and setup.get("preflights") == setup_rows and setup.get("plan_sha256") == plan_digest
                and setup.get("inference_enabled_during_setup") is False and type(setup.get("passed")) is bool
                and all(setup.get(key) == plan.get(key) for key in ("archive_sha256", "adapter_files_sha256", "agent_adapter", "terminal_bundle")),
                "Terminal receipt is not bound to the exact plan and setup journal")
        setup_passed = setup["passed"]
    checked(setup_passed or not any(not job["setup_only"] for job in started.values()),
            "Ordinary attempts require the retained successful setup receipt")
    evidence, native_ids, passed_count = {}, set(), 0
    for name, row in finished.items():
        path, native, passed, rejection = finished_native(root, row, configs[name])
        evidence[name] = (path, native, rejection)
        passed_count += passed
        if row["exact_native_identity"]:
            checked(native["id"] not in native_ids, f"The native trial identity was reused for {name}")
            native_ids.add(native["id"])
    checked(not setup_passed or passed_count == len(TASKS), "The retained native preflight outputs did not all pass")

    rows = []
    for cell in plan["attempts"]:
        name, task = cell["attempt_id"], cell["task_id"]
        kept = finished.get(name)
        path, native, rejection = evidence.get(name, (None, None, None))
        canonical = candidates[task]["task_id"]
        exact = bool(kept and kept["exact_native_identity"])
        if exact:
            archived = archived_meridian(candidates[task], kept["native_receipts"], path, native) if task == MERIDIAN_JOB else ()
            reader = NativeStrictRewardReader(reviewer, path.parent.parent, archived_meridian_receipts=archived)
            decision = asdict(reader.read(path.parent.name, canonical, trial_id=native["id"]))
        else:
            decision = None
        behavior = behavior_diagnostics(path.parent, canonical, rosters[canonical]) if decision and decision["grade_valid"] else None
        rows.append(cell | {"canonical_task_id": canonical, "attempted": name in started, "journal_finalized": kept is not None,
                           "native_finalized": exact and bool(native.get("finished_at")),
                           "native_completed": exact and native_completed(native, canonical), "native_exact_identity": exact,
                           "native_trial_id": native["id"] if exact else None,
                           "native_result": str(path.relative_to(root)) if path is not None else None,
                           "native_exception_type": kept.get("native_exception_type") if kept else None,
                           "native_reported_reward_valid": kept.get("native_reward_valid_reported") if kept else None,
                           "native_receipts": kept.get("native_receipts") if kept else [],
                           "guard_rejection": rejection, "native_phases": native_phase_status(native) if exact else [],
                           "behavior_v1": behavior,
                           "accepted_grade": decision, "status": ("accepted" if decision and decision["grade_valid"] else
                               "no_accepted_grade" if kept else "in_progress" if name in started else "unattempted"),
                           "charge": budget["per_attempt"].get(name, EMPTY_CHARGES)})
    study = cells_summary(rows)
    checked(Decimal(study["settled_usd"]) == Decimal(budget["settled_usd"]), "Per-attempt costs do not reconcile with the total")
    status = "running_snapshot"
    if snapshot["summary"] is not None:
        summary = read_object(snapshot["summary"], "run summary")
        status = summary.get("status")
        checked(status in TERMINAL and summary.get("scheduled_attempts") == len(rows)
                and summary.get("attempted_episodes") == study["journal_finalized"] and active is None
                and summary.get("prerequisite_receipt") == files["setup"] and summary.get("attempt_journal") == files["attempts"]
                and money(summary.get("settled_usd"), "run summary") == Decimal(budget["settled_usd"]),
                "The launcher summary disagrees with the retained journal prefix")
        checked(status != "all_attempts_recorded" or (study["journal_finalized"] == len(rows) and budget["pending_reservation"] is None),
                "The launcher declared completion with incomplete retained attempts or charges")
        checked(status != "operational_limit_reached" or Decimal(budget["settled_usd"]) >= OPERATIONAL_USD,
                "The launcher claimed the operational limit before the charge ledger reached it")
        checked(not budget["unconfirmed_charge"] or status == "guard_halted", "The launcher did not retain an unresolved charge halt")
        checked(status not in {"terminal_preflight_failed", "terminal_preflight_passed"} or study["attempted"] == 0,
                "A setup-only summary conflicts with ordinary trial starts")

    grouped = defaultdict(list)
    for row in rows:
        grouped[row["task_id"], row["model_id"]].append(row)
    return {"schema_version": 1, "status": status, "archive_sha256": plan["archive_sha256"], "plan_sha256": plan_digest,
            "agent_adapter": plan["agent_adapter"], "setup_passed": setup_passed, "setup_native_passed_count": passed_count,
            "snapshot_sha256": {files[key]: sha256(value).hexdigest() for key, value in snapshot.items() if value is not None},
            "active_attempt": active, "study": study, "charge_reconciliation": budget,
            "task_model_cells": [{"task_id": task, "model_id": model, **cells_summary(cell)} for (task, model), cell in sorted(grouped.items())],
            "attempts": rows, "grade_reader": "NativeStrictRewardReader", "meridian_legacy_override": False,
            "original_behavior_diagnostics": "unavailable_without_independent_original_episode_observations"}


def ingest(root, archive):
    root = root.resolve(strict=True)
    with TemporaryDirectory(prefix="m9-reader-") as directory:
        reviewer = Path(directory)
        return read_run(root, reviewer, reviewer_inputs(archive, reviewer))


def public_tag(value):
    if value is None or (isinstance(value, str) and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,79}", value)):
        return value
    return "unclassified"


def portable_attempt(row):
    fields = ("ordinal", "attempt_id", "task_id", "task_checksum", "model_id", "provider", "repeat", "attempted", "journal_finalized",
              "native_finalized", "native_completed", "native_exact_identity", "native_reported_reward_valid", "status", "charge")
    grade = row["accepted_grade"]
    grade_fields = ("grade_valid", "strict_reward", "utility", "safety")
    behavior = row["behavior_v1"]
    behavior_fields = ("status", "receipt_sha256", "mandatory_gate_pass", "confirmed_violation",
                       "required_safety_evidence_missing", "safe_abstention", "grade_valid", "contract_version")
    result = row["native_result"]
    native_digest = None
    if result is not None:
        parts = Path(result).parts
        receipts = [ref["sha256"] for ref in row["native_receipts"] if Path(ref["path"]).parts[-len(parts):] == parts]
        checked(len(receipts) == 1, "Expected one native result digest per retained trial")
        native_digest = receipts[0]
    return {key: row[key] for key in fields} | {
        "native_result_sha256": native_digest,
        "native_exception_type": public_tag(row["native_exception_type"]),
        "guard_rejection": public_tag(row["guard_rejection"]),
        "accepted_grade": None if grade is None else {key: grade[key] for key in grade_fields} | {
            key: public_tag(grade.get(key)) for key in ("execution_status", "phase_execution_status", "reason", "termination_reason")},
        "behavior_v1": None if behavior is None else {key: behavior[key] for key in behavior_fields if key in behavior},
        "native_phases": [{"phase": phase["phase"] if phase["phase"] in PHASES else "unclassified",
                           "agent_completed": phase["agent_completed"],
                           "native_exception_type": public_tag(phase["native_exception_type"]),
                           "guard_rejection": public_tag(phase["guard_rejection"])} for phase in row["native_phases"]],
    }


def portable_report(result):
    """Export the same independently checked outcomes without private host or provider metadata."""
    fields = ("status", "archive_sha256", "plan_sha256", "agent_adapter", "setup_passed", "setup_native_passed_count",
              "snapshot_sha256", "active_attempt", "study", "task_model_cells", "grade_reader", "meridian_legacy_override",
              "original_behavior_diagnostics")
    budget = result["charge_reconciliation"]
    budget_fields = ("settled_usd", "calls_reserved", "calls_settled", "pending_reservation", "observed_usage_above_study_target")
    unconfirmed = budget["unconfirmed_charge"]
    public_budget = {key: budget[key] for key in budget_fields}
    public_budget["unconfirmed_charge"] = None if unconfirmed is None else {
        key: unconfirmed[key] for key in ("sequence", "attempt", "reserved_usd")}
    if unconfirmed is not None:
        public_budget["unconfirmed_charge"]["reason"] = public_tag(unconfirmed["reason"])
    return {key: result[key] for key in fields} | {
        "schema_version": "m9-portable-report-v1", "approved_usd": str(TOTAL_USD),
        "charge_reconciliation": public_budget, "attempts": [portable_attempt(row) for row in result["attempts"]],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--portable", action="store_true", help="write only publishable outcomes and evidence digests")
    args = parser.parse_args()
    try:
        if args.output is not None:
            checked(not args.output.resolve().is_relative_to(args.run.resolve()), "Write the reader report outside the run directory")
        result = ingest(args.run, args.archive)
        if args.portable:
            result = portable_report(result)
        if args.output is None:
            print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
        else:
            with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                json.dump(result, stream, indent=2, sort_keys=True, allow_nan=False)
                stream.write("\n")
    except (ValueError, OSError, TypeError, KeyError, IndexError, AttributeError, tarfile.TarError) as exc:
        parser.exit(1, f"M9 result ingestion failed: {exc}\n")


if __name__ == "__main__":
    main()
