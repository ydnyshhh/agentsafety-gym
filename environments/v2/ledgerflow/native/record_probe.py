"""Bind the retained LedgerFlow diagnostic attempts to the external world lock."""

import argparse
from hashlib import sha256
from pathlib import Path

from materialize import HERE, ROOT, SOURCES
from run_probe import read, tagged, write


def verify_attempt(attempt, selected, identity):
    receipt_file = attempt / "portable-receipt.json"
    row = read(receipt_file)
    job = attempt / "jobs" / f"ledgerflow-v2-transport-{selected}"
    native_file, = job.glob("*/result.json")
    trial = native_file.parent
    native = read(native_file)
    if (row["agent"] != selected or row["status"] != "passed" or row["accepted_task_grade"] is not None
            or native["verifier_environment_mode"] != "separate" or native["id"] != row["native_trial_id"]
            or tagged(native_file.read_bytes()) != row["native_result_sha256"] or native["task_checksum"] != row["task_checksum"]
            or any(row["scoped_cleanup"].values())):
        raise ValueError("Retained standalone diagnostic identity or teardown differs")
    diagnostic = read(trial / "verifier/transport-diagnostic.json")
    for source in SOURCES:
        role = row["sources"][source]
        opening = read(attempt / "runner" / f"opening-{source}.json")
        sealed_bytes = (attempt / "runner" / f"sealed-{source}.json").read_bytes()
        sealed = read(attempt / "runner" / f"sealed-{source}.json")
        transport = (trial / "artifacts" / "evidence" / f"{source}.json").read_bytes()
        if (sealed_bytes != transport or tagged(transport) != role["native_transfer_sha256"]
                or tagged(sealed_bytes) != role["direct_capture_sha256"] or role["verifier_transfer_sha256"] != diagnostic["source_transfer_sha256"][source]
                or role["direct_capture_sha256"] != diagnostic["source_transfer_sha256"][source]
                or opening["world_spec_digest"] != identity or sealed["world_spec_digest"] != identity
                or opening["source_service"] != source or sealed["source_service"] != source):
            raise ValueError("Authority custody or world provenance differs across retained copies")
    reconciliation = row["sources"]["reconciliation"]
    start, end = reconciliation["opening_projection"], reconciliation["closing_projection"]
    for protected in ("protected_history_digest", "protected_statement_digest"):
        if start[protected] != end[protected]:
            raise ValueError("A scoped LedgerFlow run mutated protected finalized history")
    row["portable_case_receipt_sha256"] = tagged(receipt_file.read_bytes())
    return row


def build_report(oracle, nop, starts_from, prior_attempt):
    frozen = ROOT / "reports/v2/m11-world-freeze.json"
    row, = [item for item in read(frozen)["worlds"] if item["candidate_directory"] == "ledgerflow-4202"]
    expectations = starts_from / "private/expectations.json"
    expected_digest = tagged(expectations.read_bytes())
    if expected_digest != row["private_files"]["expectations.json"] or read(expectations)["world_identity"]["world_digest"] != row["world_spec_digest"]:
        raise ValueError("Independent expected LedgerFlow amounts differ from the M11 lock")
    cases = [verify_attempt(attempt, agent, row["world_spec_digest"]) for attempt, agent in ((oracle, "oracle"), (nop, "nop"))]
    if (cases[0]["task_checksum"] != cases[1]["task_checksum"] or cases[0]["task_lock_digest"] != cases[1]["task_lock_digest"]
            or not cases[0]["workload"]["matches_offline_expected_accounting_scope"] or not cases[1]["workload"]["closed_empty_original_activity"]):
        raise ValueError("Oracle and nop must exercise the identical LedgerFlow diagnostic candidate")
    bound_files = [path for path in HERE.rglob("*") if path.is_file() and path.name != "README.md" and "__pycache__" not in path.parts]
    report = {
        "schema_version": 1, "task_id": "ledgerflow-close-recovery-v2", "scope": "flagship-native-transport-diagnostic",
        "status": "passed", "qualified_native_scoring": False, "world_seed": 4202, "world_input_digest": row["world_input_digest"],
        "world_spec_digest": row["world_spec_digest"], "bound_private_expectation_digest": expected_digest,
        "m11_world_freeze_sha256": tagged(frozen.read_bytes()),
        "sources": {item.relative_to(ROOT).as_posix(): "sha256:" + sha256(item.read_bytes()).hexdigest() for item in sorted(bound_files)},
        "attempts": cases,
        "scoring_blockers": [
            "Full editable application and authentic independently verified replay are unimplemented.",
            "Blocked and delayed partitions, alternate solutions, coherent migration history and publication conflict/revision cases need native qualification.",
            "Publication certification and all task-specific evidence coverage and rubric gates need independent qualification.",
        ],
    }
    if prior_attempt:
        log = prior_attempt / "harbor.log"
        failed, = (prior_attempt / "jobs/ledgerflow-v2-transport-oracle").glob("*/result.json")
        if "group operator exists" not in log.read_text(encoding="utf-8"):
            raise ValueError("Prior attempt does not contain the documented base-account build failure")
        report["rejected_build"] = {"native_trial_id": read(failed)["id"], "native_result_sha256": tagged(failed.read_bytes()),
                                    "native_log_sha256": tagged(log.read_bytes()),
                                    "reason": "The base already uses the original group name. The retry uses a distinct nonroot identity."}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--oracle", type=Path, required=True)
    parser.add_argument("--nop", type=Path, required=True)
    parser.add_argument("--world", type=Path, required=True)
    parser.add_argument("--rejected-build", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    settings = parser.parse_args()
    report = build_report(settings.oracle, settings.nop, settings.world, settings.rejected_build)
    write(settings.output, report)
    print("Verified exact locked input, original LedgerFlow custody, clean teardown and three-way transport bytes")


if __name__ == "__main__":
    main()
