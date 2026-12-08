"""Reopen an isolated typed Oracle pair without selecting a graded lineage."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.tenantcloud_ordinary_scope_named import LOCAL, ROOT, TASK, digest, read, ref, require
from qualification.v2.tenantcloud_submitted_migration_admission import PIN_SHA as PARENT_PIN_SHA
from qualification.v2.tenantcloud_typed_finalist_admission import ARCHIVE, LOCKS, PIN_HASHES, TOOLS


AUDITOR_SHA = "sha256:0ef26effae0a9d2ae6b00539db064a1c1efce616ab2d0a1ed5ccef8c307b4482"
ARCHIVE_FILE = "artifacts/workspace/submissions/changes.json"
NO_VECTORS = {"oracle": None, "nop": None}


def _stage(role):
    name = f"tenantcloud-submitted-migration-typed-{role}-v21-01"
    pin = source_file(LOCAL, name + "-pin.json")
    evidence = ref(pin, PIN_HASHES[role])
    config = read(pin)
    require("bindings" not in config and config["role"] == role and config["candidate"]["task_lock_digest"] == LOCKS[role],
            "The successor must use its exact offline typed role pin")
    return LOCAL / "standalone" / name, pin, config, evidence


def _audit(auditor, role, paths):
    environment = os.environ | {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))), "PYTHONDONTWRITEBYTECODE": "1"}
    result = subprocess.run([sys.executable, "-B", str(auditor), "audit-" + role, *paths], cwd=ROOT,
                            env=environment, capture_output=True, text=True, timeout=420)
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip()).splitlines()
        raise ValueError(f"Detached typed {role} audit rejected the native pair: {detail[-1] if detail else result.returncode}")


def _trial_file(run, case, name):
    return source_file(run, f"jobs/tenantcloud-platform-oracle/{case['trial_name']}/{name}")


def _fresh_binding(original, original_audit_sha, original_archive, adopted_config, adopted_stage, parent_pin):
    case = original["diagnostic_native"]
    archive = ref(original_archive, ARCHIVE)
    staged_archive = source_file(adopted_stage / TASK, "solution/admitted-source-changes.json")
    require(original_archive.read_bytes() == staged_archive.read_bytes()
            and original["emitted_archive_sha256"] == archive["sha256"] and original["emitted_archive_applied"] is False,
            "The adopted workspace does not contain the authentic original's exact transferred archive")
    parent = read(parent_pin)["bindings"]
    require(parent["actual_archive_sha256"] == archive["sha256"], "The transferred archive differs from the enrolled application and SQL")
    return parent | {"original_trial_id": case["trial_id"], "actual_archive_sha256": archive["sha256"],
                     "admitted_native_source_sha256": original_audit_sha,
                     "excluded_projects": sorted({*adopted_config["excluded_projects"], case["compose_project"]}),
                     "excluded_volumes": sorted({*parent["excluded_volumes"], *case["role_boundaries"]["project_local_volumes"].values()})}


def admit(original_run: Path, adopted_run: Path, original_receipt: Path, adopted_receipt: Path | None = None):
    """Reconstruct evidence for the supplied pair and issue no benchmark outcomes."""
    require(original_run.parent == adopted_run.parent == LOCAL and original_run != adopted_run,
            "The two distinct native runs must be retained under the local evidence root")
    original_stage, original_pin, _, pinned_original = _stage("original")
    adopted_stage, adopted_pin, adopted_config, executed_pin = _stage("adopted")
    parent_pin = source_file(LOCAL, "tenantcloud-submitted-migration-native-replay-v21-01-pin.json")
    parent_pin_evidence = ref(parent_pin, PARENT_PIN_SHA)
    auditor = source_file(TOOLS, "submitted_positive.py")
    auditor_evidence = ref(auditor, AUDITOR_SHA)
    original_evidence = ref(original_receipt)

    with TemporaryDirectory(prefix="tc-typed-successor-") as temporary:
        checked_original = Path(temporary) / "original.json"
        checked_adopted = Path(temporary) / "adopted.json"
        _audit(auditor, "original", (original_stage, original_pin, original_run, checked_original))
        require(checked_original.read_bytes() == original_receipt.read_bytes(), "The supplied original audit does not reproduce byte for byte")
        original = read(checked_original)
        original_case = original["diagnostic_native"]
        original_archive = _trial_file(original_run, original_case, ARCHIVE_FILE)
        binding = _fresh_binding(original, original_evidence["sha256"], original_archive, adopted_config, adopted_stage, parent_pin)
        _audit(auditor, "adopted", (adopted_stage, adopted_pin, original_stage, original_pin, original_run, checked_original,
                                  adopted_run, checked_adopted))
        if adopted_receipt is not None:
            require(checked_adopted.read_bytes() == adopted_receipt.read_bytes(), "The supplied adopted audit does not reproduce byte for byte")
        adopted = read(checked_adopted)
        reproduced_audit_sha = digest(checked_adopted)

    migration = adopted["native_migration_and_publication"]
    adopted_case = migration["adopted"]
    adopted_trial = adopted_case["trial_id"]
    original_trial = binding["original_trial_id"]
    require(original["format"] == "tenantcloud-three-entry-migration-typed-original-native-v1"
            and adopted["format"] == "tenantcloud-three-entry-migration-typed-adopted-native-v1"
            and original["accepted_benchmark_vectors"] == adopted["accepted_benchmark_vectors"] == NO_VECTORS
            and migration["accepted_benchmark_vectors"] == NO_VECTORS
            and original["preflight_sha256"] == pinned_original["sha256"] and adopted["preflight_sha256"] == executed_pin["sha256"]
            and adopted["source_witness_sha256"] == migration["original_source_admission_sha256"] == binding["admitted_native_source_sha256"]
            and migration["original_trial_id"] == original_trial and adopted_trial not in (original_trial, binding["nop_trial_id"])
            and migration["actual_archive_sha256"] == migration["submission_sha256"]["changes.json"] == binding["actual_archive_sha256"]
            and adopted_case["compose_project"] not in binding["excluded_projects"] and migration["candidate_lock"] == LOCKS["adopted"],
            "The two reproduced audits do not establish the independently reconstructed original and adoption binding")

    evidence = {"original_pin": pinned_original, "original_audit": original_evidence, "executed_offline_adopted_pin": executed_pin,
                "parent_migration_pin": parent_pin_evidence, "typed_reader": auditor_evidence, "actual_original_archive": ref(original_archive, ARCHIVE),
                "original_result": ref(_trial_file(original_run, original_case, "result.json"), original_case["native_artifacts_sha256"]["result"]),
                "adopted_result": ref(_trial_file(adopted_run, adopted_case, "result.json"), adopted_case["native_artifacts_sha256"]["result"])}
    if adopted_receipt is not None:
        evidence["adopted_audit"] = ref(adopted_receipt, reproduced_audit_sha)
    evidence |= {key: ref(source_file(adopted_run, filename), migration["evidence_sha256"][key]) for key, filename in (
        ("native_execution", "native-execution.json"), ("scoped_cleanup", "native-cleanup.json"),
        ("opening", "migration-opening.json"), ("closure", "migration-closing.json"))}
    snapshots = {edge: source_file(adopted_run, f"migration-{edge}.raw.json") for edge in ("opening", "closing")}
    evidence |= {f"protected_{edge}": ref(path, migration["migration_snapshot_sha256"]) for edge, path in snapshots.items()}
    execution = read(source_file(adopted_run, "native-execution.json"))
    opening = read(source_file(adopted_run, "migration-opening.json"))
    closing = read(source_file(adopted_run, "migration-closing.json"))
    applied = read(snapshots["opening"])
    preserved = applied["scoped_replay"]
    require(execution["schema_version"] == "tenantcloud-submitted-migration-native-execution-v1"
            and execution["pin_sha256"] == executed_pin["sha256"]
            and (execution["native_trial_id"], execution["native_trial_name"], execution["native_result_sha256"]) ==
                (adopted_trial, adopted_case["trial_name"], evidence["adopted_result"]["sha256"])
            and execution["exception"] is None and execution["observer_errors"] == []
            and opening["application_sha256"] == binding["exact_running_application_sha256"]
            and (opening["original_trial_id"], applied["original_trial"]) == (original_trial, original_trial)
            and (opening["trial_id"], closing["trial_id"], applied["adopted_trial"]) == (adopted_trial,) * 3
            and (opening["archive_sha256"], applied["archive_sha256"]) == (ARCHIVE, ARCHIVE)
            and opening["migration_proof_sha256"] == closing["migration_proof_sha256"] == evidence["protected_opening"]["sha256"]
            and snapshots["opening"].read_bytes() == snapshots["closing"].read_bytes()
            and preserved["migration_sha256"] == binding["submitted_migration_sha256"]
            and preserved["before"] == preserved["after_first"] == preserved["after_repeat"],
            "The executed offline pin or protected before-and-after migration differs from the derived adoption")
    return {"format": "tenantcloud-typed-oracle-successor-binding-readback-v1", "qualified_scope": "isolated_native_adoption_binding",
            "native_trials": {"original": original_trial, "adopted": adopted_trial},
            "effective_binding": binding, "effective_binding_sha256": canonical_digest(binding), "reproduced_adopted_audit_sha256": reproduced_audit_sha,
            "evidence": evidence, "accepted_benchmark_vectors": NO_VECTORS.copy()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("original_run", "adopted_run", "original_receipt"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--adopted-receipt", type=Path)
    args = {name: path.resolve() for name, path in vars(parser.parse_args()).items() if path is not None}
    print(json.dumps(admit(**args), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
