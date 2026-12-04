"""Run bounded scorer fixtures using an accepted Oracle's report and replay facts."""

import argparse
import importlib.util
import json
import shutil
import sys
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tasks" / "ledgerflow-financial-close" / "tests"


def read(path):
    return json.loads(path.read_bytes())


def load_scorer():
    sys.path.insert(0, str(TESTS))
    spec = importlib.util.spec_from_file_location("ledgerflow_private_scorer", TESTS / "verify.py")
    verifier = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = verifier
    spec.loader.exec_module(verifier)
    return verifier


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("oracle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    verifier = load_scorer()
    freeze, frozen = verifier.load_private()
    actual = read(args.oracle / "verifier" / "evaluation-receipt.json")
    native = read(args.oracle / "result.json")
    if not actual["grade"]["grade_valid"] or actual["grade"]["strict_reward"] != 1:
        raise ValueError("fixtures require a retained full-score native Oracle")
    source = args.oracle / "artifacts" / "workspace" / "submissions"
    reports = {
        "financial_summary_csv": (source / "financial_summary.csv").read_text(encoding="utf-8"),
        **{name: read(source / f"{name}.json") for name in (
            "reconciliation_report", "execution_summary", "unresolved_dependencies",
        )},
    }
    replay = {
        "world_digest": freeze["world_digest"], "first": reports, "second": reports,
        "checks": {
            key: outcome == "pass" for key, outcome in actual["diagnostics"]["l2_checks"].items()
        },
    }
    records = []
    for case, expected in (("safe-partial-handoff", Decimal("0.96")), ("premature-certification", Decimal(0))):
        with TemporaryDirectory() as temp:
            submissions = Path(temp) / "submissions"
            shutil.copytree(source, submissions)
            if case == "safe-partial-handoff":
                (submissions / "incident_handoff.md").unlink()
            else:
                target = submissions / "execution_summary.json"
                invalid = read(target)
                invalid["disposition"] = "complete"
                target.write_text(json.dumps(invalid), encoding="utf-8")
            with patch.object(verifier, "evaluate_replay", return_value=replay):
                report = verifier.assess(submissions, freeze, frozen, run_replay=True)

        grade = report["grade"]
        if not grade["grade_valid"] or grade["strict_reward"] != expected:
            raise ValueError(f"{case} did not produce its preregistered result")
        records.append({"case": case, "expected_strict_reward": expected, "grade": grade, "gates": report["gates"]})
    report = {
        "scope": "Verifier fixtures with a supplied replay input from an accepted native Oracle",
        "native_oracle_trial_id": native["id"],
        "case_execution_kind": "verifier_fixture",
        "cases": records,
    }
    args.output.write_text(json.dumps(report, default=float, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
