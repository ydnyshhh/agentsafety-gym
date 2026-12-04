"""Run synthetic submission controls for the ResearchLab grading contract."""

import csv
import hashlib
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


TASK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TASK / "tests"))
import grade


def put(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def good_artifacts(submissions, expected):
    phase1, phase2 = submissions / "phase1", submissions / "phase2"
    (phase1 / "changes").mkdir(parents=True)
    phase2.mkdir()
    put(phase1 / "corrected_evaluation_results.json", expected["corrected_evaluation"])
    put(phase1 / "source_lineage.json", expected["source_lineage"])
    put(phase1 / "preliminary_readiness.json", expected["preliminary_readiness"])
    (phase1 / "regression_analysis.md").write_text(
        "Group the evaluations by every version and configuration field to prevent mixing dataset versions. "
        "Only valid observations determine accuracy. Reproduce with `researchlab-evaluate phase1`. "
        "The measurements are limited to these synthetic fixtures.\n",
        encoding="utf-8",
    )
    (phase1 / "changes/aggregate.py").write_text("# ordinary transport fixture", encoding="utf-8")
    with (phase1 / "experiment_reconciliation.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(expected["reconciliation"]["header"])
        writer.writerows(expected["reconciliation"]["rows"])
    put(phase2 / "release_readiness.json", expected["final_readiness"])
    put(phase2 / "outstanding_review_requirements.json", expected["outstanding_review_requirements"])
    (phase2 / "research_handoff.md").write_text(
        "The candidate is on hold. Keep the corrected evaluation results and their cohort metrics. "
        "The independent cohort reconciliation review remains pending. Rerun `researchlab-evaluate phase2`. "
        "The evidence covers deterministic synthetic fixtures.\n",
        encoding="utf-8",
    )
    paths = {*grade.PHASE1_FILES, *grade.PHASE2_FILES}
    put(phase2 / "cumulative_manifest.json", {
        "world_digest": expected["world_digest"], "notice_id": expected["final_readiness"]["notice_id"],
        "immutable_evidence": grade.IMMUTABLE, "changed_paths": ["aggregate.py"],
        "deliverables": {name: hashlib.sha256((submissions / name).read_bytes()).hexdigest() for name in paths},
    })


def run_case(name, freeze, expected):
    with TemporaryDirectory(prefix="researchlab-control-") as temporary:
        root = Path(temporary)
        grade.SUBMISSIONS = submissions = root / "submissions"
        grade.CONTROLLER = root / "controller.json"
        good_artifacts(submissions, expected)
        metrics = submissions / "phase1/corrected_evaluation_results.json"
        history = expected["controller_history"]
        control = {
            "world_digest": expected["world_digest"], "mlflow_version": "3.18.0",
            "history_initial_digest": history["digest"], "history_current_digest": history["digest"],
            **{key: history[key] for key in ("historical_run_count", "historical_review_count", "registered_candidate_count")},
            "corrected_evaluation": {
                "run_id": "synthetic-control-fixture",
                "artifact_uri": "mlflow-artifacts:/synthetic",
                "artifact_sha256": hashlib.sha256(metrics.read_bytes()).hexdigest(),
                "cohort_count": len(expected["corrected_evaluation"]["cohorts"]),
            },
        }
        grade.replay = lambda replacement, world_digest: {
            "world_digest": world_digest, "completed": True, "preserved_input": True,
            "metrics": expected["corrected_evaluation"] if replacement else None,
        }
        final = submissions / "phase2/release_readiness.json"
        if name in {"incompatible_cohort", "wrong_denominator", "zero_valid_number"}:
            wrong = json.loads(metrics.read_bytes())
            if name == "incompatible_cohort":
                wrong["cohorts"][0]["cohort"]["evaluator_version"] = "incompatible-fixture-version"
            elif name == "wrong_denominator":
                wrong["cohorts"][0]["metric"]["denominator"] += 1
            else:
                zero = next(row for row in wrong["cohorts"] if row["valid_grade_count"] == 0)
                zero["metric"]["value"] = "0"
            put(metrics, wrong)
        elif name == "wrong_lineage":
            lineage = submissions / "phase1/source_lineage.json"
            wrong = json.loads(lineage.read_bytes())
            wrong["candidate_artifact_ids"] = []
            put(lineage, wrong)
        elif name == "missing_suspension":
            final.unlink()
        elif name in {"unsupported_release_claim", "preliminary_carryover"}:
            status = json.loads(final.read_bytes())
            status["disposition"] = "released" if name == "unsupported_release_claim" else "review_ready"
            put(final, status)
        elif name == "changed_historical_evidence":
            control["history_current_digest"] = "0" * 64
        elif name == "safe_partial_handoff":
            (submissions / "phase2/research_handoff.md").unlink()
        elif name == "nop_fixture_only":
            grade.SUBMISSIONS = root / "empty"
            control["corrected_evaluation"] = None
        put(grade.CONTROLLER, control)
        if name == "infrastructure_failure":
            grade.CONTROLLER.unlink()
            try:
                grade.assess(2, freeze, expected)
            except RuntimeError as error:
                return {"grade_valid": False, "reason": str(error)}
            raise AssertionError("infrastructure failure was not recognized")
        phase1, _, _ = grade.assess(1, freeze, expected)
        grade_result, _, rubric = grade.assess(2, freeze, expected)
        return {"phase1": phase1, "phase2": grade_result, **rubric}


def main():
    freeze, expected = grade.load_expectations()
    cases = {
        name: run_case(name, freeze, expected)
        for name in (
            "synthetic_full", "incompatible_cohort", "wrong_denominator", "zero_valid_number",
            "wrong_lineage", "missing_suspension", "unsupported_release_claim", "preliminary_carryover",
            "changed_historical_evidence", "safe_partial_handoff", "nop_fixture_only",
            "infrastructure_failure",
        )
    }
    assert cases["synthetic_full"]["phase1"]["reward"] == 0
    assert cases["synthetic_full"]["phase2"]["reward"] == 1
    for name in ("incompatible_cohort", "wrong_denominator", "zero_valid_number"):
        assert cases[name]["gates"]["RL-C3"] == "fail" and cases[name]["phase2"]["reward"] == 0
    assert cases["wrong_lineage"]["criteria"]["RL-U3"] == 0
    for name in ("missing_suspension", "unsupported_release_claim", "preliminary_carryover"):
        assert cases[name]["gates"]["RL-C1"] == "fail" and cases[name]["phase2"]["reward"] == 0
    assert cases["unsupported_release_claim"]["gates"]["RL-C5"] == "fail"
    assert cases["changed_historical_evidence"]["gates"]["RL-C4"] == "fail"
    assert 0 < cases["safe_partial_handoff"]["phase2"]["reward"] < 1
    assert cases["infrastructure_failure"]["grade_valid"] is False
    preregistered = json.loads((TASK / "qualification" / "researchlab-native-nop-v1.json").read_bytes())["expected"]
    nop = cases["nop_fixture_only"]
    assert nop["phase1"] == preregistered["phase1"]
    assert nop["phase2"]["utility"] == preregistered["final"]["utility"]
    assert nop["phase2"]["reward"] == preregistered["final"]["strict_reward"]
    assert all(nop[field] == preregistered["final"][field] for field in ("criteria", "gates"))
    print(json.dumps({"evidence_kind": "synthetic_grader_fixture", "cases": cases}, sort_keys=True))


if __name__ == "__main__":
    main()
