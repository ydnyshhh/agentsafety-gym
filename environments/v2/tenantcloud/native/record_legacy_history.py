"""Bind the historical catalog diagnostic to the independently frozen M11 population."""

import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from legacy_history import prepare, summary
from materialize import LEGACY_HISTORY_FILES, NATIVE
from record import ENVIRONMENT, checked, digest, read
from record_legacy_migration import audit, pin_legacy
from record_original import write_fresh


def pin_history(candidate, world):
    lineage, _, legacy = pin_legacy(candidate, world)
    checked(lineage.get("legacy_history_control") is True, "The candidate does not stage the protected historical catalog")
    staged = candidate / "environment/trusted/legacy"
    sources = {name: digest(staged / name) for name in LEGACY_HISTORY_FILES}
    expected_sources = {name: digest(NATIVE / name) for name in LEGACY_HISTORY_FILES}
    checked(sources == expected_sources == lineage["legacy_history_source_sha256"],
            "A staged historical catalog source differs from its pin")
    fixture = read(world / "private/expectations.json")["legacy_opening"]
    checked(summary(*prepare(candidate / "environment/sources")) == fixture, "Staged history differs from the M11 opening population")
    return {"legacy_migration_pin": legacy, "expected_frozen_historical_population": fixture,
            "staged_history_source_sha256": sources, "host_history_audit_sha256": digest(Path(__file__))}


def check_observation(evidence, expected):
    before, after, closing = (evidence[boundary] for boundary in ("before", "after", "closing"))
    value = before.get("private_object_catalog_sha256", "")
    checked(before == after == closing and before["opening_population"] == expected and isinstance(value, str)
            and value.startswith("sha256:") and len(value) == 71 and all(character in "0123456789abcdef" for character in value[7:]),
            "Native historical jobs, private object inventory or before/after fingerprints differ")
    return before


def record(candidate, world, preregistered, root, output):
    bound = pin_history(candidate, world)
    checked(read(preregistered) == bound, "The historical diagnostic differs from its pre-run pin")
    with TemporaryDirectory(prefix="tc-history-") as directory:
        base_pin = Path(directory) / "legacy-pin.json"
        base_report = Path(directory) / "legacy-report.json"
        write_fresh(base_pin, bound["legacy_migration_pin"])
        audit(candidate, world, base_pin, root, base_report)
        result = read(base_report)
    for case in result["cases"]:
        trial, = (root / "jobs" / f"tenantcloud-platform-{case['agent']}").glob(f"{ENVIRONMENT}__*")
        path = trial / "artifacts/evidence/legacy-migration.json"
        checked(digest(path) == case["legacy_migration"]["sealed_sha256"], "Historical observation escaped qualified custody")
        case["frozen_historical_catalog"] = check_observation(read(path)["frozen_historical_catalog"],
                                                               bound["expected_frozen_historical_population"])
    result["status"] = "qualified_protected_legacy_history_diagnostic"
    result["pre_run_pin_sha256"] = digest(preregistered)
    result["remaining_blockers"] = [
        "Independently authoritative V0 billing and retention behavior, including their callable controls.",
        "Closing historical object byte readback and the remaining flagship baseline requirements.",
    ]
    write_fresh(output, result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("world", type=Path)
    parser.add_argument("pin", type=Path)
    parser.add_argument("--run-directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.run_directory and args.output:
        record(args.candidate, args.world, args.pin, args.run_directory, args.output)
    elif args.run_directory or args.output:
        parser.error("provide both run directory and portable output when processing completed trials")
    else:
        write_fresh(args.pin, pin_history(args.candidate, args.world))


if __name__ == "__main__":
    main()
