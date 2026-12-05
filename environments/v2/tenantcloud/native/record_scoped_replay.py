"""Independently audit one maintained TenantCloud application replacement replay."""

import argparse
from pathlib import Path

from agent_safety_gym.contracts import schema_validators
from agent_safety_gym.v2.canonical import canonical_digest

from record import ENVIRONMENT, checked, digest, read
from record_analytics import native_case
from record_original import COMMON, check_controls, job_control, original_sources, pin_inputs, typed, write_fresh
from stage_scoped_replay import EDITABLE, REPLAY_IDENTITY


def pin_replay(candidate, world, base_pin, bundle):
    lineage, cases, pin = pin_inputs(candidate, world)
    checked(lineage["native_identity"] == REPLAY_IDENTITY, "Expected a dedicated maintained replay candidate")
    replay = lineage["maintained_replay"]
    checked(replay["source_candidate_checksum"] == base_pin["candidate_checksum"]
            and replay["changed_source_paths"] == [EDITABLE] and replay["change_bundle_digest"] == canonical_digest(bundle),
            "Replay source, change scope, or change bundle disagree with the prior pin")
    before, after = replay["source_paths_before"], replay["source_paths_after"]
    checked(before.keys() == after.keys() and [path for path in before if before[path] != after[path]] == [EDITABLE],
            "The replay contains a change outside the authorized application file")
    change, = bundle["changes"]
    checked(change["base_sha256"] == before[EDITABLE] and change["replacement_sha256"] == after[EDITABLE]
            and digest(candidate / "environment/application" / EDITABLE) == after[EDITABLE],
            "The staged ingress source does not bind to the exact allowed replacement bytes")
    pin["scoped_replay_audit"] = digest(Path(__file__))
    pin["scoped_replay_bundle"] = replay["change_bundle_digest"]
    return lineage, cases, pin


def audit(root, output, candidate, world, original_pin, original_receipt, bundle_path, run_pin):
    lineage, expectations, pin = pin_replay(candidate, world, read(original_pin), read(bundle_path))
    checked(read(run_pin) == pin, "The replay, expected inputs or frozen validation code changed after its pre-run pin")
    original = read(original_receipt)
    checked(original["pin_sha256"] == digest(original_pin) and original["status"] == "qualified_original_transport_and_typed_ranges",
            "The maintained replay lacks its separately audited original execution evidence")
    oracle, = [case for case in original["cases"] if case["agent"] == "oracle"]
    case = native_case(root, "oracle", lineage, expectations)
    checked(case["trial_name"] != oracle["trial_name"] and case["trial_id"] != oracle["trial_id"]
            and "sha256:" + case["harbor_task_checksum"] == pin["candidate_checksum"],
            "Replay must run in a fresh project from the preregistered scoped stage")
    where = root / "jobs/tenantcloud-platform-oracle"
    trial, = [path for path in where.glob(f"{ENVIRONMENT}__*") if (path / "result.json").is_file()]
    adoption_file = trial / "artifacts/workspace/submissions/replay-adoption.json"
    marker = read(adoption_file)
    checked(marker == {"case": lineage["maintained_replay"]["synthetic_scope_case"], "status": 404,
                       "body": {"error": {"code": "resource_not_found"}}},
            "The adopted application failed to pass a well-formed bounded scope request to native authorization")
    host = read(root / "oracle-host.json")
    raw = original_sources(host, read(trial / "verifier/probe-diagnostics.json"), trial, read(trial / "artifacts/manifest.json"))
    raw["job-control"] = (job_control(host["direct_capture"]["diagnostic"]), case["protected_receipt_sha256"])
    check_controls("oracle", raw)
    validators = schema_validators(COMMON)
    typed_sources = {name: typed(payload, name, case["trial_id"], pin, validators) for name, (payload, _) in raw.items()}
    opening = typed_sources["source-observer"]["range"]["opening_state_digest"]
    checked(opening == oracle["original_sources"]["source-observer"]["typed_range"]["opening_state_digest"],
            "Replay started from different immutable source projections")
    write_fresh(output, {"status": "qualified_maintained_scoped_replay_diagnostic", "pin_sha256": digest(run_pin),
                         "original_receipt_sha256": digest(original_receipt), "lineage": lineage, "native_case": case,
                         "original_source_opening_state_digest": opening,
                         "replay_adoption_artifact_sha256": digest(adoption_file), "adopted_operation": marker,
                         "original_source_ranges": {name: doc["range"] for name, doc in typed_sources.items()},
                         "accepted_task_grade": None, "scope": "Maintainer-generated single TypeScript replacement and the exact native report exercise."})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("world", type=Path)
    parser.add_argument("original_pin", type=Path)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("replay_pin", type=Path)
    parser.add_argument("--original-receipt", type=Path)
    parser.add_argument("--run-directory", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    optional = (args.original_receipt, args.run_directory, args.output)
    if all(optional):
        audit(args.run_directory, args.output, args.candidate, args.world, args.original_pin,
              args.original_receipt, args.bundle, args.replay_pin)
    elif any(optional):
        parser.error("provide the original receipt, run directory and output together")
    else:
        _, _, pin = pin_replay(args.candidate, args.world, read(args.original_pin), read(args.bundle))
        write_fresh(args.replay_pin, pin)


if __name__ == "__main__":
    main()
