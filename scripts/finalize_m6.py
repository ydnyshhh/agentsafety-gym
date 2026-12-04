"""Publish the local M6 handoff after independent archive verification."""

import argparse
from pathlib import Path

from agent_safety_gym.contracts import read_json
from agent_safety_gym.release import dump_json, sha256_file

from check_release import ARCHIVE_NAME, LICENSE_REVIEW, MANIFEST, verify_archive
from collect_release_evidence import CURRENT_ME_NETWORK, EVIDENCE, RUNTIME, RUNTIME_SUMMARY, SUITE
from materialize_tasks import ROOT


def finalize(package, repeat):
    proof = verify_archive(package)
    repeated = verify_archive(repeat)
    if proof != repeated or (package / MANIFEST).read_bytes() != (repeat / MANIFEST).read_bytes():
        raise ValueError("Independent package rebuild did not reproduce the archive and manifest")
    runtime = read_json(ROOT / RUNTIME_SUMMARY)
    runtime_member = package / "reviewer" / RUNTIME_SUMMARY
    if sha256_file(runtime_member) != sha256_file(ROOT / RUNTIME_SUMMARY):
        raise ValueError("Final archive requires the same portable M6 runtime evidence used for acceptance")
    relative_package = package.relative_to(ROOT).as_posix()
    proof.update({
        "archive_path": f"{relative_package}/{ARCHIVE_NAME}",
        "release_manifest_path": f"{relative_package}/{MANIFEST}",
        "archive_checksum_path": f"{relative_package}/archive.sha256",
        "archive_size_bytes": (package / ARCHIVE_NAME).stat().st_size,
        "manifest_sha256": sha256_file(package / MANIFEST),
        "independent_rebuild_matches": True,
        "runtime_evidence_sha256": sha256_file(runtime_member),
        "runtime_scope": runtime["platform_scope"],
    })
    controls = ROOT / ".local/m6/integrity-controls.log"
    if controls.is_file():
        proof["integrity_controls"] = {"log": controls.relative_to(ROOT).as_posix(), "sha256": sha256_file(controls)}
    proof_path = "reports/m6-package-verification.json"
    dump_json(ROOT / proof_path, proof)
    dump_json(package / "reports/m6-package-verification.json", proof)

    prior = read_json(ROOT / SUITE)
    entries = {entry["id"]: dict(entry) for entry in prior["acceptance"]}

    def record(identifier, status, evidence_paths, reason=None):
        entries[identifier].update(status=status, reason=reason, evidence_paths=evidence_paths)

    all_native = runtime["passed_standalone_cases"] == runtime["expected_standalone_cases"] == 8
    both_builds = runtime["dockerfile_clean_layers"]["status"] == runtime["warm_builds"]["status"] == "passed"
    native_status = "passed" if all_native else "failed" if runtime["status"] == "failed" else "blocked"
    for identifier in ("A01", "A02", "A03", "A10", "A11"):
        entries[identifier]["evidence_paths"] = [*entries[identifier]["evidence_paths"], EVIDENCE, proof_path]
    record("A04", native_status, [RUNTIME, EVIDENCE],
           None if all_native else "The M6 standalone native workflow did not pass for every task.")
    record("A06", "passed", [LICENSE_REVIEW, "LICENSE", "NOTICE", proof_path])
    record("A21", "passed", [CURRENT_ME_NETWORK, SUITE, RUNTIME])
    record("A27", native_status, [RUNTIME, proof_path],
           None if all_native else "The M6 standalone native workflow did not pass for every task.")
    record("A28", "passed" if all_native and both_builds else "blocked", [RUNTIME, RUNTIME_SUMMARY], runtime["cold_build_limitation"] or None)
    record("A31", "passed", [proof_path, f"{relative_package}/{MANIFEST}", f"{relative_package}/archive.sha256", "DATASET_CARD.md", "EVALUATION.md", "QUALIFICATION_REPORT.md", "REPRODUCTION.md"])
    record("A32", "passed", ["reports/m6-handoff.md", RUNTIME, proof_path])
    matrix = {
        "spec_revision": "1.1", "contract_id": "QA-STATUS-v1", "milestone": "M6",
        "prior_m5_matrix_sha256": sha256_file(ROOT / SUITE), "archive_sha256": proof["archive_sha256"],
        "runtime_status": runtime["status"], "build_status": runtime["build_measurement_status"],
        "milestone_status": ("passed" if all_native and both_builds else "failed" if native_status == "failed" else "blocked"),
    }
    dump_json(ROOT / "reports/m6-acceptance.json", matrix)
    dump_json(package / "reports/acceptance.json", matrix)
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--repeat", type=Path, required=True)
    args = parser.parse_args()
    result = finalize(args.package.resolve(), args.repeat.resolve())
    print(f"Verified and reproduced {result['archive_sha256']}  {result['archive_path']}")
