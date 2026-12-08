"""Predeclare the four corrected Oracle quarantine companions without running native trials."""

import argparse
from pathlib import Path
from unittest.mock import patch

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.native_grade import _write_record
from environments.v2.ledgerflow.quarantine_comparators import positive_native
from environments.v2.ledgerflow.quarantine_comparators.stage import CASES
from qualification.v2.ledgerflow_case_campaign import FLAGSHIP_ROSTER_SHA256, cases
from qualification.v2.ledgerflow_combined_coverage import LOCAL, WORLD
from qualification.v2.ledgerflow_exact_source_controls import read
from qualification.v2.ledgerflow_source_preservation import ROOT, require, tagged


def stage(candidate, pin, output):
    require(output.parent == LOCAL and not output.exists(), "Use a fresh detached quarantine campaign directory")
    raw = source_file(candidate, "plan.json")
    chosen = read(raw)
    roster = source_file(WORLD, "private/assertion-roster.json")
    require(tagged(raw) == pin and tagged(roster) == chosen["assertion_roster_sha256"] == FLAGSHIP_ROSTER_SHA256,
            "The quarantine candidate has a foreign task source or known assertion roster")
    expected = cases(read(roster))
    output.mkdir()
    batch = {}
    for assertion in CASES:
        with patch.object(positive_native, "CASE", assertion):
            task, task_target, _, _, proof, driver = positive_native.prepare()
        stage_path = output / assertion
        stage_path.mkdir()
        (stage_path / "driver.py").write_bytes(driver)
        preflight = stage_path / "preflight.json"
        pilot = _write_record(preflight, proof)
        material = read(source_file(task, "materialization.json"))
        require(proof["replacement_bundle_sha256"] == chosen["candidate_oracle_bundle_sha256"]
                and proof["application_inventory_sha256"] == chosen["candidate_source_inventory_sha256"]
                and material["world_input_digest"] == task_target["world_input_digest"], "Native companion tool inputs differ from the corrected source")
        batch[assertion] = {"frozen_cases": expected[assertion], "fixture_lock_sha256": proof["fixture_task_lock_digest"],
                            "fixture_world_sha256": material["world_input_digest"], "driver_sha256": tagged(stage_path / "driver.py"),
                            "preflight": {"path": preflight.relative_to(ROOT).as_posix(), "sha256": pilot}}
    return {"format": "ledgerflow-m12-corrected-quarantine-native-preflight-v1", "candidate_plan_sha256": pin,
            "candidate_task_lock_sha256": chosen["candidate_task_lock_digest"], "oracle_input_sha256": chosen["candidate_oracle_bundle_sha256"],
            "case_batches": batch, "native_execution_started": False, "qualifying_origin_bound": False, "accepted_native_grade": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidate", "output", "report"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    args = parser.parse_args()
    report = args.report.resolve()
    require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned scope preflight report")
    print(_write_record(report, stage(args.candidate.resolve(), args.pin, args.output.resolve())))
