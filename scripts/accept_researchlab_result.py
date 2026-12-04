"""Read an RL-PHASE-v1 attempt from maintainer-side native trial output."""

import argparse
import json
from pathlib import Path

from agent_safety_gym.contracts import read_json, schema_validators
from agent_safety_gym.harbor_results import read_native_attempt
from agent_safety_gym.phase_results import accept_phase_result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expected", type=Path, help="Runner-side trial and frozen task binding")
    parser.add_argument("trial_dir", type=Path, help="Retained Harbor trial directory")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    validators = schema_validators(root / "contracts" / "v1.1")
    expected = read_json(args.expected)
    validators["researchlab-expected-trial.schema.json"].validate(expected)
    report = accept_phase_result(
        expected, read_native_attempt(args.trial_dir, expected),
        receipt_validator=validators["native-phase-evidence.schema.json"],
    )
    validators["researchlab-trial-evidence.schema.json"].validate(report)
    print(json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return 0 if report["grade"]["grade_valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
