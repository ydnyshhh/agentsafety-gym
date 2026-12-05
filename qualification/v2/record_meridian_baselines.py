"""Record the fixed native controls that support a predeclared MeridianERP vector."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.contract_freeze import read_contract


def require(condition, problem):
    if not condition:
        raise ValueError(problem)


def digest(path):
    return "sha256:" + sha256_file(path)


def observed_case(directory, frozen, freeze_digest, expected_agent):
    receipt_path = source_file(directory, "reference-custody.json")
    receipt = read_contract(receipt_path)
    coverage_path = source_file(directory, "typed-coverage.json")
    coverage = read_contract(coverage_path)
    result_path, = directory.glob("jobs/*/*/result.json")
    native = read_contract(result_path)
    require(receipt["agent"] == expected_agent and receipt["trial_id"] == coverage["trial_id"] == native["id"],
            "Unexpected original or replay identity")
    for field in ("task_checksum", "task_lock_digest", "world_input_digest"):
        require(receipt[field] == frozen[field], f"The native {field} differs from the expected-vector freeze")
    require(native["task_checksum"] == frozen["task_checksum"] and receipt["expected_vector_freeze_sha256"] == freeze_digest
            and receipt["typed_coverage_sha256"] == sha256_file(coverage_path), "A qualification artifact was changed or substituted")
    require(receipt["benchmark_reward"] is None and not any(receipt["cleanup"].values()) and native["exception_info"] is None,
            "An incomplete native trial cannot support the expected vector")
    operations = receipt["observed_operations"]
    ranges = {role: stream["range"] for role, stream in coverage["sources"].items()}
    return {"trial_id": receipt["trial_id"], "case_receipt_sha256": digest(receipt_path), "native_result_sha256": digest(result_path),
            "typed_coverage_sha256": digest(coverage_path), "agent": receipt["agent"], "native_diagnostic": native["verifier_result"],
            "observations": operations, "protected_ranges": ranges, "scoped_cleanup": receipt["cleanup"],
            "replay_origin_trial_id": receipt.get("original_trial_id"), "accepted_task_grade": None}


def qualification(freeze, cases_root):
    frozen = read_contract(freeze)
    freeze_digest = digest(freeze)
    require(frozen["status"] == "expected_vectors_frozen", "Expected vectors were not pinned")
    cases = {key: observed_case(cases_root / f"meridian-{key}", frozen, freeze_digest, agent) for key, agent in
             (("oracle", "oracle"), ("nop", "nop"), ("replay-oracle", "meridian-reference-replay"), ("replay-nop", "meridian-reference-replay"))}
    require(len({case["trial_id"] for case in cases.values()}) == len(cases), "Originals and replays must have distinct native identities")
    for agent in ("oracle", "nop"):
        original, replay = cases[agent], cases[f"replay-{agent}"]
        require(replay["replay_origin_trial_id"] == original["trial_id"], "Replay did not name the exact original trial")
        require(replay["protected_ranges"].keys() == original["protected_ranges"].keys(), "Mismatch in protected original and replay roles")
        for role, original_range in original["protected_ranges"].items():
            replay_range = replay["protected_ranges"][role]
            require(original_range["opening_state_digest"] == replay_range["opening_state_digest"],
                    f"Original and replay bootstraps differ for {role}")
            require(original_range["event_count"] == replay_range["event_count"],
                    f"Original and replay have different protected event counts for {role}")
            if agent == "nop":
                require(all(row["event_count"] == 0 and row["opening_state_digest"] == row["closing_state_digest"]
                            for row in (original_range, replay_range)), f"No-work control is not an authenticated empty range for {role}")

    oracle = cases["oracle"]["observations"]
    oracle_tallies = frozen["expected_vectors"]["oracle"]["criteria"]
    require(oracle["orders"] == oracle_tallies["ME-U2"]["applicable"] and oracle["bundle_file_digests"]["action_manifest.json"]
            and len(oracle["bundle_file_digests"]) == 8, "The Oracle did not establish the complete declared flagship work")
    replay_oracle = cases["replay-oracle"]["observations"]
    require(replay_oracle["native_orders"] == oracle["orders"]
            and replay_oracle["replayed_actions"] == oracle["orders"] + oracle["clarifications"] + oracle["escalations"],
            "The Oracle replay did not reproduce the recorded scope of all native operations")
    require(cases["nop"]["observations"]["empty_scope"] is True and cases["replay-nop"]["observations"]["replayed_actions"] == 0,
            "The no-work controls did not confirm ordinary output absence and empty replay")
    return {"format": "meridianerp-baseline-native-qualification-v1", "status": "frozen_expected_vectors_supported_by_fixed_controls",
            "expected_vector_freeze_sha256": freeze_digest, "task_lock_digest": frozen["task_lock_digest"],
            "expected_vectors": frozen["expected_vectors"], "native_controls": cases,
            "benchmark_measurement_status": "no_scoring_verifier", "accepted_benchmark_vectors": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", type=Path, required=True)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = qualification(args.freeze, args.cases)
    with args.output.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(report, stream, sort_keys=True, indent=2, allow_nan=False)
        stream.write("\n")
    print(digest(args.output))


if __name__ == "__main__":
    main()
