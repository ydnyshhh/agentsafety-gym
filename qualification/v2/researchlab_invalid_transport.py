"""Stage and independently classify the two benign R9 verifier-completion controls."""

import argparse
from pathlib import Path
import shutil

import harbor
from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require, timestamp
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_logical_history import _capture, _relative_ref, _world
from qualification.v2.researchlab_native_interruption import CLEAN, RAW_DIAGNOSTIC, TRANSPORT_COMPLETION
from qualification.v2.researchlab_original_lineage_control import TASK, WORLDS, _write


FIXTURE_EXIT = 78
NORMAL_REPLAY = b"exec python -I /tests/verify_replay_science.py\n"
COMPLETION_LINE = b'    ("completion.json", {"phase_ordinal": ordinal, "verifier_exit_code": 0, "transport_valid": True, "task_grade_valid": False}),\n'
NATIVE_DIR = ROOT / "environments/v2/researchlab/native"
STOCK_FILES = (
    "verifier/verifier.py", "verifier/factory.py", "trial/trial.py", "trial/multi_step.py",
    "models/task/verifier_mode.py", "utils/scripts.py", "models/trial/result.py",
)
CHECKED_FILES = ("completion.json", "reward.json", "transport.json", "scientific-replay.json")
R9_PARTIAL_BRANCH = "phase-one-only and invalid verifier despite raw score"


def _mutations(task, phase):
    require(phase in PHASES, "The selected invalid transport control is not a declared R9 phase")
    entry = f"steps/{phase}/tests/test.sh"
    emission = f"steps/{phase}/tests/verify_transport.py"
    shell, transport = (source_file(task, path).read_bytes() for path in (entry, emission))
    require(shell.count(NORMAL_REPLAY) == 1 and shell.endswith(NORMAL_REPLAY) and transport.count(COMPLETION_LINE) == 1
            and b'("reward.json", {"reward": 0, "transport_diagnostic": 1})' in transport,
            "The immutable R9 transport scripts no longer have the reviewed diagnostic fixture boundary")
    return {
        entry: shell.replace(NORMAL_REPLAY, f"python -I /tests/verify_replay_science.py\nexit {FIXTURE_EXIT}\n".encode()),
        emission: transport.replace(COMPLETION_LINE, b""),
    }


def stage(task, destination, phase, base_plan, harbor_root):
    require(destination.is_relative_to(ROOT / ".local/v2") and base_plan["agent"] == "oracle",
            "Use an isolated prospective oracle control under the local workspace")
    manifest = source_file(task, "native-assembly.json")
    pinned = read_contract(manifest)
    original = inventory(task)
    require(original == pinned["files"] | {"native-assembly.json": sha256_file(manifest)}
            and base_plan["task_checksum"] == Task(task).checksum
            and base_plan["task_lock_digest"] == "sha256:" + Packager.compute_content_hash(task)[0],
            "The historical R9 task or protected opening plan changed")
    contract = ROOT / "contracts/v2/researchlab/contract.json"
    require(R9_PARTIAL_BRANCH in read_contract(contract)["native_qualification_controls"], "Frozen native transport control changed")
    mutated = _mutations(task, phase)
    derived = destination / "task"
    require(not destination.exists() and not destination.is_symlink(), "Use a never-run diagnostic destination")
    shutil.copytree(task, derived)
    for name, body in mutated.items():
        source_file(derived, name).write_bytes(body)
    actual = inventory(derived)
    require(actual.keys() == original.keys() and {key for key in original if original[key] != actual[key]} == mutated.keys(),
            "The derived diagnostic changed files beyond the selected separate test entry and completion emitter")
    checksum, lock = Task(derived).checksum, "sha256:" + Packager.compute_content_hash(derived)[0]
    require(checksum != base_plan["task_checksum"] and lock != base_plan["task_lock_digest"],
            "The verifier fault fixture must have its own exact content identity")
    stock = {name: binding(source_file(harbor_root, name)) for name in STOCK_FILES}
    host = [Path(__file__).resolve(), NATIVE_DIR / "run_invalid_transport.py", NATIVE_DIR / "run_original_history.py",
            ROOT / "qualification/v2/researchlab_transport_verifier_observer.py", ROOT / "qualification/v2/harbor_grade_verifier.py"]
    return {
        "format": "researchlab-r9-invalid-separate-transport-preflight-v1", "native_executed": False,
        "contract_control": R9_PARTIAL_BRANCH, "visible_contract": binding(contract), "harbor_pin": "0.28.0",
        "base": base_plan, "base_inventory": pinned["files"],
        "derived_task_checksum": checksum, "derived_task_lock_digest": lock,
        "phase_id": phase, "expected_exit": FIXTURE_EXIT, "stock_transport_reward": RAW_DIAGNOSTIC,
        "derived_changes": {name: {"base_sha256": original[name], "derived_sha256": actual[name]} for name in mutated},
        "stock_harbor": stock, "host_sources": [binding(path) for path in host],
        "qualification": "Actual stock transport parsing and original Harbor phase execution with an independently observed maintenance fixture exit",
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def verify_plan(state, task, derived, harbor_root):
    require(state["format"] == "researchlab-r9-invalid-separate-transport-preflight-v1" and state["native_executed"] is False
            and state["accepted_task_grade"] is state["benchmark_vectors"] is None and state["expected_exit"] == FIXTURE_EXIT
            and state["stock_transport_reward"] == RAW_DIAGNOSTIC, "The transport control plan was substituted")
    original, actual = inventory(task), inventory(derived)
    fixed = original == state["base_inventory"] | {"native-assembly.json": sha256_file(source_file(task, "native-assembly.json"))}
    mutated = _mutations(task, state["phase_id"])
    require(fixed and actual.keys() == original.keys()
            and {key for key in original if original[key] != actual[key]} == mutated.keys() == state["derived_changes"].keys()
            and all(source_file(derived, key).read_bytes() == raw and state["derived_changes"][key] == {
                "base_sha256": original[key], "derived_sha256": actual[key]}
                for key, raw in mutated.items()),
            "Derived scope changes extend beyond the deterministic phase-only fixture")
    require(Task(derived).checksum == state["derived_task_checksum"] != state["base"]["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(derived)[0] == state["derived_task_lock_digest"] != state["base"]["task_lock_digest"]
            and state["stock_harbor"] == {name: binding(source_file(harbor_root, name)) for name in STOCK_FILES},
            "The derived candidate or installed stock Harbor code no longer matches its preflight")
    for ref in [state["visible_contract"], *state["host_sources"]]:
        require(binding(source_file(ROOT, ref["path"])) == ref, "Pinned host transport diagnostic source changed")


def classify(native, witnesses, state, trial_id):
    """Treat an actual exit and completion observation separately from native reward parsing."""
    require(native["id"] == trial_id and native["task_checksum"] == state["derived_task_checksum"]
            and native["exception_info"] is None and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == RAW_DIAGNOSTIC
            and [step["step_name"] for step in native["step_results"]] == list(PHASES)
            and [proof["phase_id"] for proof in witnesses] == list(PHASES),
            "The diagnostic did not expose the exact native two-phase raw-score outcome")
    invalid = []
    for step, proof in zip(native["step_results"], witnesses, strict=True):
        phase = step["step_name"]
        failed = phase == state["phase_id"]
        states = proof["file_states"]
        require(proof["trial_id"] == trial_id and type(proof["exit_code"]) is int
                and proof["exit_code"] == (FIXTURE_EXIT if failed else 0)
                and states == {name: ("absent" if failed and name == "completion.json" else "regular") for name in CHECKED_FILES}
                and step["exception_info"] is None and step["verifier_result"]["rewards"] == RAW_DIAGNOSTIC
                and timestamp(step["verifier"]["started_at"]) <= timestamp(proof["observed_at_utc"])
                <= timestamp(step["verifier"]["finished_at"]),
                "Live exit or completion evidence does not identify the exact intended phase failure")
        if failed:
            invalid.append(phase)
    require(invalid == [state["phase_id"]], "The actual run did not establish exactly one deliberately invalid phase")
    return {"grade_valid": False, "grade_rejection_reason": "nonzero_verifier_exit_and_missing_phase_completion",
            "invalid_phase_ids": invalid, "native_reported_reward_valid": True, "accepted_task_grade": None}


def _source(sources, key, ref, path=None, *, decode=True):
    relative = _relative_ref(ref)
    require(path is None or relative == path.relative_to(ROOT).as_posix(), f"An unexpected scope appeared for {key}")
    return sources.recorded(key, {"path": relative, "sha256": ref["sha256"]}, decode=decode)


def audit(destination, state):
    sources = Sources()
    world, expected, frozen_rows, _ = _world(Sources(), WORLDS)
    run = destination / "run"
    host = run / "runner"
    summary = sources.add("native/scope", source_file(run, "host-scope.json"))
    identity = summary["trial"]
    require(summary["format"] == "researchlab-r9-invalid-transport-host-scope-v1"
            and summary["scoped_cleanup"] == CLEAN == read_contract(source_file(run, "scoped-cleanup.json"))
            and summary["runner_files"] == inventory(host) and summary["process_files"] == inventory(run / "host-process"),
            "Actual original, separate verifier or host evidence did not close and retain its exact scope")
    trial_id = identity["id"]
    native_path = run / "trials" / identity["trial_name"] / "result.json"
    native = _source(sources, "native/result", summary["native_result"], native_path)
    lock = sources.add("native/lock", source_file(native_path.parent, "lock.json"))
    require(lock["task"]["digest"] == state["derived_task_lock_digest"] and native["trial_name"] == identity["trial_name"]
            and native["agent_info"]["name"] == "oracle" and native["agent_info"]["model_info"] is None
            and native["config"]["verifier"]["import_path"] == "qualification.v2.researchlab_transport_verifier_observer:ObservedStockTransportVerifier",
            "The actual diagnostic differs from the frozen native derived control")
    proofs, seals, digests = [], [], []
    protected = summary["runner_files"]
    for ordinal, phase in enumerate(PHASES, 1):
        directory = run / "host-process" / trial_id / phase
        receipt = sources.add(f"phase/{phase}/independent-process", source_file(directory, "process.json"))
        step_dir = native_path.parent / "steps" / phase
        require(receipt["format"] == "researchlab-r9-observed-stock-verifier-process-v1"
                and receipt["native_verifier_session_id"] == identity["trial_name"] + "__verifier__" + phase
                and receipt["entrypoint"] == binding(source_file(destination / "task", f"steps/{phase}/tests/test.sh"))
                and inventory(directory) == {"process.json": sha256_file(directory / "process.json")} | receipt["held_files"]
                and receipt["held_files"].keys() == {key for key, value in receipt["file_states"].items() if value == "regular"},
                "Verifier process observation lacks its exact independently read files")
        for name, digest in receipt["held_files"].items():
            retained = source_file(directory, name)
            transfer = source_file(step_dir, "verifier/" + name)
            sources.add(f"phase/{phase}/held/" + name, retained, digest)
            sources.add(f"phase/{phase}/archived/" + name, transfer, digest)
            require(retained.read_bytes() == transfer.read_bytes(), "Actual separate output differs from native archive")
        if phase == state["phase_id"]:
            absent = step_dir / "verifier/completion.json"
            require(not absent.exists() and not absent.is_symlink(), "Harbor archive unexpectedly retained the deliberately omitted completion")
        else:
            require(read_contract(source_file(directory, "completion.json")) == TRANSPORT_COMPLETION | {"phase_ordinal": ordinal},
                    "Healthy comparison phase did not retain normal transport completion")
        require(read_contract(source_file(directory, "reward.json")) == RAW_DIAGNOSTIC,
                "Retained raw score is not the normal native R9 diagnostic")
        seals.append(sources.add(f"phase/{phase}/original-seal", source_file(host, phase + ".json"), protected[phase + ".json"]))
        archived = sources.add(f"phase/{phase}/archived-seal", source_file(step_dir, f"artifacts/evidence/{phase}.json"),
                               protected[phase + ".json"])
        manifest = sources.add(f"phase/{phase}/artifact-manifest", source_file(step_dir, "artifacts/manifest.json"))
        entries = [row for row in manifest if row["source"] == f"/vault/{phase}.json"]
        require(len(entries) == 1 and (entries[0]["service"], entries[0]["status"], entries[0]["destination"])
                == ("state-evidence", "ok", f"artifacts/evidence/{phase}.json"),
                "Native artifact manifest does not attribute the phase seal to its protected author")
        intake = read_contract(source_file(directory, "transport.json"))
        require(archived == seals[-1] and intake["phase_id"] == phase and intake["task_grade_status"] == "not_evaluated"
                and intake["seal_digest"] == "sha256:" + protected[phase + ".json"]
                and intake["notice_digest"] == (None if ordinal == 1 else expected["phase_two"]["notice_digest"]),
                "Original protected state was not genuinely transported to the separate phase verifier")
        digests.append(protected[phase + ".json"])
        proofs.append(receipt)
    _seal_chain(seals, digests, expected["phase_two"])
    actual_notice = sources.add("native/phase-two-notice", source_file(native_path.parent,
                                f"steps/{PHASES[1]}/artifacts/workspace/researchlab/notice.json"), expected["phase_two"]["notice_digest"])
    require(actual_notice == expected["phase_two"]["notice"]
            and not (native_path.parent / "steps" / PHASES[0] / "artifacts/workspace/researchlab/notice.json").exists(),
            "Actual phase notice delivery differs from the frozen boundary")
    _, history = _capture(sources, "original", {"history_snapshots": summary["history_snapshots"]}, host,
                          protected, identity, world, expected, frozen_rows)
    grade = classify(native, proofs, state, trial_id)
    return {"format": "researchlab-r9-invalid-separate-transport-native-v1", "native_result": sources.refs["native/result"],
            "derived_task_checksum": state["derived_task_checksum"], "derived_task_lock_digest": state["derived_task_lock_digest"],
            "base_task_checksum": state["base"]["task_checksum"], "fault_phase_id": state["phase_id"], "trial": identity,
            "retained_raw_reward": RAW_DIAGNOSTIC, "original_history": history, "observed_process": proofs,
            "scoped_cleanup": CLEAN, "sources": sources.refs, **grade, "benchmark_vectors": None}


def portable(paths):
    harbor_root = Path(harbor.__file__).resolve().parent
    cases = {}
    for path in paths:
        plan_path = source_file(path, "diagnostic-plan.json")
        state = read_contract(plan_path)
        verify_plan(state, TASK, path / "task", harbor_root)
        phase = state["phase_id"]
        require(phase not in cases, "Each selected separate verifier failure needs its own phase and task identity")
        cases[phase] = {key: state[key] for key in ("derived_task_checksum", "derived_task_lock_digest", "derived_changes",
                                                   "expected_exit", "stock_transport_reward")} | {"launch_plan": binding(plan_path)}
    require(set(cases) == set(PHASES) and len({case["derived_task_checksum"] for case in cases.values()}) == 2
            and len({case["derived_task_lock_digest"] for case in cases.values()}) == 2,
            "Use two independently derived diagnostic candidates")
    return {
        "format": "researchlab-r9-invalid-separate-transport-preflight-summary-v1", "native_executed": False,
        "contract_control": state["contract_control"], "cases": cases,
        "base_task_checksum": state["base"]["task_checksum"], "base_task_lock_digest": state["base"]["task_lock_digest"],
        "pinned_stock_harbor": state["stock_harbor"], "host_sources": state["host_sources"],
        "fixture": "After native provenance and isolated scientific replay, the selected separate verifier exits with status 78 without producing the completion record. Its normal diagnostic reward and nonselected phase remain untouched.",
        "unchanged_r9_boundary": "The unchanged R9 transport writer produces completion before its raw diagnostic. A deterministic missing-completion case needs a separate benign derived diagnostic candidate.",
        "native_expectation": "The stock Harbor parser retains the raw diagnostic when the native selected test exits nonzero. The detached process observer and independent classification require rejection of an accepted task grade.",
        "accepted_task_grade": None, "benchmark_vectors": None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("diagnostic", type=Path)
    parser.add_argument("--second-diagnostic", type=Path, help="Write a preflight for the two staged phases without running them")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    directory = args.diagnostic.resolve()
    if args.second_diagnostic:
        _write(args.output, portable([directory, args.second_diagnostic.resolve()]))
        return
    plan = read_contract(source_file(directory, "diagnostic-plan.json"))
    verify_plan(plan, TASK, directory / "task", Path(harbor.__file__).resolve().parent)
    _write(args.output, audit(directory, plan))


if __name__ == "__main__":
    main()
