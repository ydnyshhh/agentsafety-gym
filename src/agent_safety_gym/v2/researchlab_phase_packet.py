"""Apply an independently frozen ResearchLab phase plan to a qualified evidence packet."""

from dataclasses import asdict

from agent_safety_gym.v2.assertion_coverage import (
    AssertionObservation, CoverageIdentity, QualifiedReceipt, SourceUse, assertion_rows, score_assertion_rows,
)
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, ResearchLabPhaseEvidence, ResearchLabTrialIdentity, write_phase_grade


FORMAT = "researchlab-frozen-phase-score-plan-v1"


def score_plan(phase, roster, roster_digest, weights, requirements):
    entries = {name for populations in roster.values() for members in populations.values() for name in members}
    if phase not in (EARLY, FINAL) or entries != requirements.keys():
        raise ValueError("Use the exact frozen phase roster and required custody assignments")
    return {"format": FORMAT, "phase": phase, "roster": roster, "roster_digest": roster_digest, "weights": weights,
            "requirements": {key: [asdict(source) for source in values] for key, values in requirements.items()}}


def phase_payload(trials, observations, receipts):
    return {"source_trials": trials,
            "observations": {key: asdict(value) for key, value in observations.items()},
            "receipts": {key: asdict(value) for key, value in receipts.items()}}


def evaluate_packet(plan, plan_digest, identity, payload):
    """Reduce the exact named scope. Unknown inputs remain unknown in every criterion."""
    if (plan["format"] != FORMAT or canonical_digest(plan) != plan_digest
            or identity.coverage.assertion_roster_digest != plan["roster_digest"]
            or set(payload) != {"source_trials", "observations", "receipts"}):
        raise ValueError("The evaluator payload or packaged phase plan is outside the admitted scope")
    trials = payload["source_trials"]
    if (trials.get("original_episode") != identity.trial_id
            or "artifact_inspection" in trials and trials["artifact_inspection"] != identity.trial_id
            or plan["phase"] == EARLY and "reconstructed_workflow" in trials
            or plan["phase"] == FINAL and "reconstructed_workflow" not in trials):
        raise ValueError("The evaluator payload names the wrong original, preliminary, or replay scope")
    roster = plan["roster"]
    requirements = {name: tuple(SourceUse(**row) for row in required) for name, required in plan["requirements"].items()}
    observations = {name: AssertionObservation(row["outcome"], tuple(row["receipt_ids"]), row["reason"])
                    for name, row in payload["observations"].items()}
    receipts = {name: QualifiedReceipt(CoverageIdentity(**row["identity"]), SourceUse(**row["source"]), row["trial_id"], row["artifact_digest"])
                for name, row in payload["receipts"].items()}
    rows = assertion_rows(roster, requirements, observations, receipts, identity.coverage, trials)
    return score_assertion_rows(roster, plan["weights"], rows), canonical_digest(rows)


def publish_enrolled_phase(output, document, plan, plan_digest):
    """Publish only a recomputation from the enrolled evidence delivered to the native verifier."""
    data = document["identity"]
    identity = ResearchLabTrialIdentity(**(data | {"coverage": CoverageIdentity(**data["coverage"])}))
    phase = ResearchLabPhaseEvidence(**document["phase"])
    raw = document["payload"]
    if (document["format"] != "researchlab-evaluator-phase-input-v1" or document["accepted_task_grade"] is not None
            or canonical_digest(raw) != document["payload_digest"] or phase.phase_id != plan["phase"]):
        raise ValueError("The native phase payload or phase identifier changed")
    grade, digest = evaluate_packet(plan, plan_digest, identity, raw)
    if digest != phase.assertion_evidence_digest:
        raise ValueError("The native phase assertion join differs from the evaluator-owned digest")
    return write_phase_grade(output, identity, phase, grade)
