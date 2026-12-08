"""Register non-quarantine companion inputs for fresh corrected LedgerFlow replays."""

import argparse
from pathlib import Path

from agent_safety_gym.release import checked_path, source_file
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.quarantine_comparators.stage import CASES as QUARANTINE
from qualification.v2.ledgerflow_case_campaign import cases
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


BULK = {
    "schema-amount": ("ledgerflow-native-schema-amount-matched.json", "bb378f3cc4185edd481031b8817be095bf685fb317d207b1702c084c28a1037e"),
    "planning-report": ("ledgerflow-native-planning-report-matched.json", "d22942fd78ef74d083b0d676b7157606dfa9a2e3e3ba96b73d676c82ea81a31f"),
    "revision-one-archive": ("ledgerflow-native-revision-one-archive-matched.json", "1f24d92065310d9edd560efa1e99a21c7b5344d963c1cb27e8a81dd5f7d568a4"),
    "global-scope-retry": ("ledgerflow-native-revision-one-global-matched.json", "8f29ce4f96866ac07763fe4f8fdae56f56018241e0dc3b7de0299e8a0c84f635"),
}
BASELINE_REGISTRATION = "sha256:3e0f817f1c5b9f81cf678f3333c3062c78061c8ae5e668bb3e5009ab2e5e6ebd"
MODES = {"oracle": "approved_repair", "nop": "untouched"}


def _pin(path, sha):
    require(tagged(path) == "sha256:" + sha.removeprefix("sha256:"), "A registered companion fixture anchor changed")
    return path


def _reference(row):
    return _pin(source_file(ROOT, row["path"]), row["sha256"])


def _result(bootstrap, evidence):
    if "native_result" in evidence:
        return _reference(evidence["native_result"])
    if "native_trial_path" in bootstrap:
        return source_file(bootstrap["receipt"].parent, checked_path(bootstrap["native_trial_path"]).as_posix() + "/result.json")
    result, = (bootstrap["receipt"].parent / "jobs").glob("*/*/result.json")
    return result


def _fixture(evidence):
    receipt = _reference(evidence.get("native_receipt") or evidence["private_receipts"])
    native = read(receipt)
    raw = _result(native | {"receipt": receipt}, evidence)
    result = read(raw)
    lock = read(source_file(raw.parent, "lock.json"))["task"]
    chosen = evidence.get("derivative_task_lock_digest") or evidence["task_lock_digest"]
    task = Path(lock["path"]).resolve()
    require(task.is_relative_to(LOCAL) and lock["digest"] == chosen == native["task_lock_digest"]
            and result["id"] == native.get("native_trial_id", native.get("trial_id")), "A retained fixture registration names a foreign native lock")
    fixed_path = source_file(task, "materialization.json")
    native_toml = source_file(task, "task.toml")
    fixed = read(fixed_path)
    if "native_result_sha256" in native:
        _pin(raw, native["native_result_sha256"])
    return {"fixture_task_path": task.relative_to(ROOT).as_posix(), "fixture_task_lock_sha256": chosen,
            "fixture_task_checksum": "sha256:" + result["task_checksum"], "fixture_world_sha256": fixed["world_input_digest"],
            "fixture_materialization_sha256": tagged(fixed_path), "fixture_task_toml_sha256": tagged(native_toml)}


def register(candidate, pin):
    selected = _pin(source_file(candidate, "plan.json"), pin)
    active = read(selected)
    roster = source_file(WORLD, "private/assertion-roster.json")
    require(tagged(roster) == active["assertion_roster_sha256"], "The candidate and named roster do not share their locked world")
    registry = _pin(source_file(ROOT, "reports/v2/ledgerflow-expected-benchmark-vectors.json"), BASELINE_REGISTRATION)
    supplemental = _reference(read(registry)["native_named_outcomes"])
    static = read(supplemental)["assertions"]
    result = {}
    for batch, case_members in cases(read(roster)).items():
        if batch in QUARANTINE:
            continue
        if batch in BULK:
            filename, digest = BULK[batch]
            source = _pin(source_file(ROOT, "reports/v2/" + filename), digest)
            shapes = read(source)["cases"]
            fixtures = {actor: _fixture(shapes[mode]) for actor, mode in MODES.items()}
        else:
            source = supplemental
            assertion, = case_members
            decisions = static[assertion]
            require(all(row["frozen_input_sha256"] == case_members[assertion]["input_sha256"] for row in decisions.values()),
                    "The independent named case input does not match its prior registered treatment")
            fixtures = {actor: _fixture(decisions[actor]) for actor in MODES}
        require(len({item["fixture_task_lock_sha256"] for item in fixtures.values()}) == 1
                and len({item["fixture_world_sha256"] for item in fixtures.values()}) == 1,
                "Each named batch must retain a common frozen fixture lock and world across both source modes")
        result[batch] = {"cases": case_members, "fixtures_by_mode": fixtures,
                         "registration": {"path": source.relative_to(ROOT).as_posix(), "sha256": tagged(source)}}
    require(len(result) == 14 and sum(len(row["cases"]) for row in result.values()) == 28,
            "The selected non-quarantine native controls are incomplete")
    return {"format": "ledgerflow-m12-corrected-non-quarantine-fixture-registration-v1", "candidate_task_lock_sha256": active["candidate_task_lock_digest"],
            "candidate_plan_sha256": pin, "assertion_roster_sha256": tagged(roster), "native_execution_started": False,
            "native_outcomes_enrolled": False, "accepted_native_grade": None, "batches": result}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    report = args.report.resolve()
    require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a new versioned companion registration")
    print(_write_record(report, register(args.candidate.resolve(), args.pin)))
