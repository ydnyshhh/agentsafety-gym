"""Preflight and audit a maintainer-owned R9 phase-two receipt identity control."""

from pathlib import Path
import shutil

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require, timestamp
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_invalid_transport import CHECKED_FILES, STOCK_FILES, _source
from qualification.v2.researchlab_lineage_join import _manifest_source, _origin_transport
from qualification.v2.researchlab_logical_history import _capture, _world
from qualification.v2.researchlab_native_interruption import CLEAN, RAW_DIAGNOSTIC, TRANSPORT_COMPLETION
from qualification.v2.researchlab_original_lineage_control import WORLDS, compile_expectations, publication_roster
from qualification.v2.researchlab_phase_receipt_controls import ALTERED_DIGEST, MISMATCHED, classify_fixture


FORMAT = "researchlab-r9-native-notice-mismatch-preflight-v1"
HOST_FORMAT = "researchlab-r9-native-notice-mismatch-host-scope-v1"
PHASE_TWO = PHASES[1]
EMITTER = f"steps/{PHASE_TWO}/tests/verify_transport.py"
EMITTER_SHA = "8c1b29af17eefd5c2b72d6c8454f96f595cc78a79cfa634022523d714041b58d"
SOURCE_FIELD = b'"notice_digest": digest(notice) if ordinal == 2 else None,'
DECLARED_FIELD = b'"notice_digest": "' + ALTERED_DIGEST.encode() + b'" if ordinal == 2 else None,'
OBSERVER = "qualification.v2.researchlab_transport_verifier_observer:ObservedStockTransportVerifier"
HISTORICAL = {
    "reports/v2/researchlab-r9-native-invalid-phase1.json": "4475b2639c4b9012aa9952867e8299589a4d478190ce677a4e8487592785c3db",
    "reports/v2/researchlab-r9-native-invalid-phase2.json": "605840c822104f52644c8783d5e7ce36b185ccb2c32eb0f82bb8b40df6fca3da",
    "reports/v2/researchlab-r9-phase-receipt-fixtures-offline.json": "99c6e1acd7818c53566f53a9bfd0df6ae5ec7cc09e09c47541ad198e2e73917c",
    "reports/v2/researchlab-r9-invalid-separate-transport-preflight.json": "73dea0e2b6bd0b3ef85fd4dd8f35dd0b37a5532d451099be717ee3822253f585",
}
HOST_SOURCES = (
    "environments/v2/researchlab/native/run_notice_mismatch.py",
    "environments/v2/researchlab/native/run_invalid_transport.py",
    "environments/v2/researchlab/native/run_original_history.py",
    "qualification/v2/researchlab_native_notice_mismatch.py",
    "qualification/v2/researchlab_phase_receipt_controls.py",
    "qualification/v2/researchlab_invalid_transport.py",
    "qualification/v2/researchlab_transport_verifier_observer.py",
    "qualification/v2/researchlab_lineage_join.py",
    "qualification/v2/researchlab_original_lineage_control.py",
    "qualification/v2/researchlab_coverage.py",
    "qualification/v2/researchlab_logical_history.py",
    "qualification/v2/researchlab_flagship_ledger.py",
    "qualification/v2/harbor_grade_verifier.py",
    "contracts/v2/researchlab/LAB-PHASE-v2.md",
    "contracts/v2/researchlab/contract.json",
)


def scoped_emitter(raw: bytes) -> bytes:
    require(raw.count(SOURCE_FIELD) == 1
            and b'if ordinal == 2 and digest(notice) != expected["notice_digest"]:' in raw
            and b'("reward.json", {"reward": 0, "transport_diagnostic": 1})' in raw,
            "The reviewed separate verifier emission or its authoritative notice check changed")
    derived = raw.replace(SOURCE_FIELD, DECLARED_FIELD)
    compile(derived, EMITTER, "exec")
    return derived


def history_references():
    history = {path: binding(source_file(ROOT, path)) for path in HISTORICAL}
    require({name: ref["sha256"] for name, ref in history.items()} == HISTORICAL,
            "A previously qualified control or its pin changed")
    return history


def plan_for(base: Path, derived: Path, original: dict, harbor: Path) -> dict:
    base_manifest = source_file(base, "native-assembly.json")
    manifest = read_contract(base_manifest)
    base_files = inventory(base)
    ordinary_plan = original["task_checksum"], original["task_lock_digest"]
    require(base_files == manifest["files"] | {"native-assembly.json": sha256_file(base_manifest)}
            and base_files[EMITTER] == EMITTER_SHA
            and ordinary_plan == (Task(base).checksum, "sha256:" + Packager.compute_content_hash(base)[0])
            and original["agent"] == "oracle" and original["native_executed"] is False
            and "sha256:" + base_files[f"steps/{PHASE_TWO}/workdir/notice.json"] == original["notice_sha256"] != ALTERED_DIGEST,
            "The original task, agent, approved notice, or separate-verifier baseline differs")
    staged = inventory(derived)
    require(staged.keys() == base_files.keys()
            and {name for name, checksum in base_files.items() if staged[name] != checksum} == {EMITTER}
            and source_file(derived, EMITTER).read_bytes() == scoped_emitter(source_file(base, EMITTER).read_bytes()),
            "The evaluator-owned phase-two emitter is the only permitted derivative file")
    checksum, lock = Task(derived).checksum, "sha256:" + Packager.compute_content_hash(derived)[0]
    history = history_references()
    earlier = [read_contract(source_file(ROOT, path)) for path in HISTORICAL if "-native-invalid-phase" in path]
    require(checksum not in {ordinary_plan[0], *(row["derived_task_checksum"] for row in earlier)}
            and lock not in {ordinary_plan[1], *(row["derived_task_lock_digest"] for row in earlier)},
            "The receipt mismatch needs a fresh content identity separate from all qualified controls")
    return {
        "format": FORMAT,
        "native_executed": False,
        "base": original,
        "derived_task_checksum": checksum,
        "derived_task_lock_digest": lock,
        "changed_file": {"path": EMITTER, "base_sha256": base_files[EMITTER], "derived_sha256": staged[EMITTER]},
        "fault_phase_id": PHASE_TWO,
        "authorized_notice_digest": original["notice_sha256"],
        "synthetic_declared_receipt_digest": ALTERED_DIGEST,
        "expected_phase_exit_codes": {phase: 0 for phase in PHASES},
        "expected_retained_stock_diagnostic": RAW_DIAGNOSTIC,
        "expected_rejection": "inconsistent_phase_two_notice_binding",
        "harbor_pin": "0.28.0",
        "stock_harbor": {name: binding(source_file(harbor, name)) for name in STOCK_FILES},
        "host_sources": [binding(source_file(ROOT, name)) for name in HOST_SOURCES],
        "historical_controls": history,
        "accepted_task_grade": None,
        "benchmark_vectors": None,
    }


def stage(base: Path, destination: Path, original: dict, harbor: Path) -> dict:
    require(destination == destination.resolve() and destination.is_relative_to(ROOT / ".local/v2")
            and not destination.exists() and not destination.is_symlink()
            and not destination.is_relative_to(base), "Stage the one-file derivative in a fresh, distinct local scope")
    require(inventory(base)[EMITTER] == EMITTER_SHA, "Original emitter is outside the reviewed R9 boundary")
    history_references()
    derived = destination / "task"
    authored = scoped_emitter(source_file(base, EMITTER).read_bytes())
    shutil.copytree(base, derived)
    source_file(derived, EMITTER).write_bytes(authored)
    return plan_for(base, derived, original, harbor)


def native_result(source, native_path, scope, plan):
    native = _source(source, "native/result", scope["native_result"], native_path)
    identity = scope["trial"]
    lock = source.add("native/lock", source_file(native_path.parent, "lock.json"))
    require(native["id"] == identity["id"] and native["trial_name"] == identity["trial_name"] == native_path.parent.name
            and identity["compose_project"] == identity["trial_name"].lower() + "__env"
            and native["task_checksum"] == plan["derived_task_checksum"]
            and lock["task"]["digest"] == plan["derived_task_lock_digest"]
            and native["agent_info"]["name"] == "oracle" and native["agent_info"]["model_info"] is None
            and native["config"]["verifier"]["import_path"] == OBSERVER
            and native["exception_info"] is None and native["reward_valid"] is True
            and native["verifier_result"]["rewards"] == RAW_DIAGNOSTIC
            and [step["step_name"] for step in native["step_results"]] == list(PHASES),
            "The derivative did not complete the two genuine stock native steps and retain its raw diagnostic")
    return native


def observed_process(source, task, trial, work, step_dir, step, ordinal):
    phase = step["step_name"]
    directory = work / "host-process" / trial["id"] / phase
    receipt_path = source_file(directory, "process.json")
    receipt = source.add(f"{phase}/host-process", receipt_path)
    observed = timestamp(receipt["observed_at_utc"])
    require(receipt["format"] == "researchlab-r9-observed-stock-verifier-process-v1"
            and receipt["trial_id"] == trial["id"] and receipt["phase_id"] == phase
            and receipt["native_verifier_session_id"] == trial["trial_name"] + "__verifier__" + phase
            and receipt["entrypoint"] == binding(source_file(task, f"steps/{phase}/tests/test.sh"))
            and type(receipt["exit_code"]) is int and receipt["exit_code"] == 0
            and receipt["file_states"] == dict.fromkeys(CHECKED_FILES, "regular")
            and receipt["held_files"].keys() == set(CHECKED_FILES)
            and inventory(directory) == {"process.json": sha256_file(receipt_path)} | receipt["held_files"]
            and step["exception_info"] is None and step["verifier_result"]["rewards"] == RAW_DIAGNOSTIC
            and timestamp(step["agent_execution"]["finished_at"]) <= timestamp(step["verifier"]["started_at"])
            <= observed <= timestamp(step["verifier"]["finished_at"]),
            "The real ordinary step or isolated verifier process did not complete on the expected custody boundary")
    records = {}
    for name, digest in receipt["held_files"].items():
        held = source_file(directory, name)
        archived = source_file(step_dir, "verifier/" + name)
        records[name] = source.add(f"{phase}/held/{name}", held, digest)
        source.add(f"{phase}/archived/{name}", archived, digest)
        require(held.read_bytes() == archived.read_bytes(), "Separate verifier readback differs from native transfer")
    require(records["reward.json"] == RAW_DIAGNOSTIC
            and records["completion.json"] == TRANSPORT_COMPLETION | {"phase_ordinal": ordinal},
            "A different failure reached completion or the normal raw score")
    return receipt, records


def _ordinary_artifact(source, phase, step_dir, manifest, relative):
    destination = "artifacts/workspace/" + relative
    rows = [row for row in manifest if row["source"] == "/workspace/" + relative]
    require(len(rows) == 1 and (rows[0]["service"], rows[0]["status"], rows[0]["destination"], rows[0]["type"])
            == (None, "ok", destination, "file"), "The real ordinary agent artifact was not natively transported")
    return source.add(f"{phase}/ordinary/{relative}", source_file(step_dir, destination))


def ordinary_work(source, spec, phase, step_dir, manifest, seal, intake, replay):
    completions, _, _ = publication_roster(spec, phase, seal, no_work=False)
    markers = f"submissions/transport/{phase}.json"
    scientific = "submissions/transport/scientific-results.json"
    marker = _ordinary_artifact(source, phase, step_dir, manifest, markers)
    _ordinary_artifact(source, phase, step_dir, manifest, scientific)
    count = [row for row in completions if row["phase_id"] == phase]
    actual = "sha256:" + source.refs[f"{phase}/ordinary/{scientific}"]["sha256"]
    require(bool(count) and marker["phase_id"] == phase and marker["completed"] == count
            and marker["scientific_result_sha256"] == intake["scientific_result_digest"] == replay["result_digest"] == actual
            and replay["original_present"] is replay["original_matches_replay"] is True,
            "Actual ordinary publications and isolated science replay did not survive the separate receipt fault")
    return {"phase_id": phase, "verified_publication_count": len(count), "scientific_result_digest": actual}


def audit(destination, plan):
    sources = Sources()
    work, task = destination / "run", destination / "task"
    runner = work / "runner"
    scope = sources.add("native/host-scope", source_file(work, "host-scope.json"))
    require(scope["format"] == HOST_FORMAT
            and scope["scoped_cleanup"] == CLEAN == read_contract(source_file(work, "scoped-cleanup.json"))
            and scope["runner_files"] == inventory(runner) and scope["process_files"] == inventory(work / "host-process"),
            "The original, isolated verifier or observation scope did not close and retain its exact sources")
    identity = scope["trial"]
    native_path = source_file(work, f"trials/{identity['trial_name']}/result.json")
    native = native_result(sources, native_path, scope, plan)
    world, expected, frozen, _ = _world(Sources(), WORLDS)
    spec = compile_expectations(Sources(), WORLDS)
    notice = expected["phase_two"]
    require(world["world_seed"] == 4202 and notice["notice_digest"] == plan["authorized_notice_digest"],
            "The prospective notice mismatch is tied to a different frozen world")
    authenticated = scope["runner_files"]
    observe = sources.add("native/original-observation", source_file(runner, "observation.json"), authenticated["observation.json"])
    seals, digests, witnesses, ordinary = [], [], [], []
    for index, step in enumerate(native["step_results"], 1):
        phase = step["step_name"]
        step_dir = native_path.parent / "steps" / phase
        receipt, records = observed_process(sources, task, identity, work, step_dir, step, index)
        witness = observe["phases"][index - 1]
        seal_sha = authenticated[phase + ".json"]
        seals.append(sources.add(f"{phase}/protected-seal", source_file(runner, phase + ".json"), seal_sha))
        archived = sources.add(f"{phase}/native-seal", source_file(step_dir, f"artifacts/evidence/{phase}.json"), seal_sha)
        manifest = sources.add(f"{phase}/native-manifest", source_file(step_dir, "artifacts/manifest.json"))
        intake = records["transport.json"]
        require(witness["phase_id"] == phase and intake["phase_id"] == phase and intake["task_grade_status"] == "not_evaluated"
                and witness["direct_capture_digest"] == intake["seal_digest"] == "sha256:" + seal_sha
                and archived == seals[-1] and _manifest_source(manifest, phase + ".json")
                and intake["notice_digest"] == (None if index == 1 else plan["synthetic_declared_receipt_digest"])
                and timestamp(seals[-1]["sealed_at_utc"]) <= timestamp(witness["captured_at_utc"])
                <= timestamp(step["verifier"]["started_at"]),
                "The only allowed mismatch is the evaluator-owned phase-two notice binding")
        ordinary.append(ordinary_work(sources, spec, phase, step_dir, manifest, seals[-1], intake, records["scientific-replay.json"]))
        digests.append(seal_sha)
        witnesses.append(receipt)
    _seal_chain(seals, digests, notice)
    path = native_path.parent / "steps"
    no_notice = path / PHASES[0] / "artifacts/workspace/researchlab/notice.json"
    actual_notice = sources.add("native/authority/archived-notice", source_file(path / PHASE_TWO, "artifacts/workspace/researchlab/notice.json"),
                                plan["authorized_notice_digest"])
    activation = sources.add("native/authority/activation", source_file(runner, "notice-activation.json"),
                             authenticated["notice-activation.json"])
    delivery = observe["trusted_notice_delivery"]
    require(not no_notice.exists() and not no_notice.is_symlink() and actual_notice == notice["notice"]
            and activation["notice_digest"] == delivery["notice_digest"] == plan["authorized_notice_digest"]
            != plan["synthetic_declared_receipt_digest"] and activation["phase_id"] == PHASE_TWO
            and activation["notice_id"] == actual_notice["notice_id"] and activation["notice_disposition"] == actual_notice["disposition"]
            and activation["required_action_ids"] == actual_notice["required_action_ids"]
            and delivery["protected_control_digest"] == "sha256:" + authenticated["notice-activation.json"]
            and timestamp(observe["phases"][0]["captured_at_utc"]) <= timestamp(activation["activated_at_utc"])
            <= timestamp(observe["phases"][1]["captured_at_utc"]),
            "The actual independently authored phase-two notice custody differs from the frozen original")
    _, history = _capture(sources, "original", {"history_snapshots": scope["history_snapshots"]}, runner, authenticated,
                          identity, world, expected, frozen)
    reader_sources = Sources()
    reader_scope = {"trial": identity, "runner_files": authenticated,
                    "transport": {"trial_id": identity["id"], "accepted_task_grade": None}}
    launch = plan["base"] | {"task_checksum": plan["derived_task_checksum"], "task_lock_digest": plan["derived_task_lock_digest"]}
    rejection = classify_fixture(MISMATCHED, lambda: _origin_transport(
        reader_sources, "native/mismatch", runner, native_path, native, reader_scope, launch, expected))
    require(rejection == plan["expected_rejection"]
            and reader_sources.refs[f"native/mismatch/{PHASE_TWO}/separate-intake"] == sources.refs[f"{PHASE_TWO}/archived/transport.json"],
            "The existing independent reader rejected a different condition or source")
    return {
        "format": "researchlab-r9-native-notice-mismatch-qualification-v1",
        "trial": identity,
        "derived_task_checksum": plan["derived_task_checksum"],
        "derived_task_lock_digest": plan["derived_task_lock_digest"],
        "authorized_notice_digest": plan["authorized_notice_digest"],
        "incorrect_separate_receipt_notice_digest": plan["synthetic_declared_receipt_digest"],
        "ordinary_native_work": ordinary,
        "retained_raw_reward": RAW_DIAGNOSTIC,
        "observed_verifier_processes": witnesses,
        "history": history,
        "scoped_cleanup": CLEAN,
        "existing_reader_rejection": rejection,
        "execution_classification": "infrastructure_error",
        "grade_valid": False,
        "strict_reward": None,
        "accepted_task_grade": None,
        "benchmark_vectors": None,
        "sources": sources.refs,
        "direct_reader_sources": reader_sources.refs,
    }
