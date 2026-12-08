"""Bind the frozen named LedgerFlow controls to a freshly enrolled source replay."""

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import DIGEST
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2.ledgerflow_repair_controls import IDENTITY, PLANNING, PUBLICATION, REGRESSION, RERUN, SCHEMA, predeclare
from qualification.v2.ledgerflow_inflight import writer_members
from qualification.v2.ledgerflow_source_preservation import require
from qualification.v2.single_step_evidence import HostCapture, NativeEvidence, ReplayOrigin, read_json, read_native_capture, require_replay_origin, tagged


FLAGSHIP_ROSTER_SHA256 = "sha256:10695d713e5ce9e126be7d165f8440d789a2654f29f4f13f61f655229f8570b9"


def _ids(family, *members):
    return tuple(f"{family}:{member}" for member in members)


NAMED_BATCHES = {
    "schema-amount": _ids(SCHEMA, "card-limit", "card-v1-negative", "card-v1-positive", "card-v2-negative", "card-v2-negative-zero",
                          "half-even-negative", "half-even-positive", "wholesale-credit", "wholesale-debit", "wire-negative", "wire-positive"),
    "planning-report": (*_ids(PLANNING, "global-close-fan-in", "local-blocker-propagation"), *_ids(PUBLICATION, "partial-scope", "partition-grain")),
    "revision-one-archive": _ids(PUBLICATION, "duplicate-conflicting-revision", "duplicate-equivalent-revision"),
}
for family, members in ((IDENTITY, ("absent-original", "conflicting-copies", "independent-second-reversal", "posted-period-boundary",
                                    "prior-period-original", "schema-migration-replay", "wrong-currency")),
                        (PLANNING, ("deadline-confirmation", "stale-record", "wrong-rate-authority")),
                        (PUBLICATION, ("corrected-current-revision",)), (REGRESSION, ("healthy-replay-batch", "late-confirmation")),
                        (RERUN, ("current-revision-history", "global-scope-retry"))):
    NAMED_BATCHES.update({member: _ids(family, member) for member in members})


def cases(roster):
    definitions, _, frozen = predeclare(roster)
    members = [name for names in NAMED_BATCHES.values() for name in names]
    if len(members) != 32 or len(set(members)) != len(members) or set(members) != set(definitions):
        raise ValueError("The independently frozen named case roster changed")
    return {batch: {name: {"input_sha256": canonical_digest(definitions[name]), "expected_sha256": canonical_digest(frozen["expected"][name])}
                    for name in names} for batch, names in NAMED_BATCHES.items()}


@dataclass(frozen=True)
class CaseEnrollment:
    """A trusted launcher authorizes one named native batch for its active evaluated source."""

    origin: ReplayOrigin
    original_compose_project: str
    replay_compose_project: str
    replay_native_result_sha256: str
    replay_application_inventory_sha256: str
    roster_sha256: str
    batch: str
    cases_sha256: str
    fixture_task_lock_sha256: str
    fixture_world_sha256: str
    issued_at_utc: str


def enroll_case(original: NativeEvidence, replay: NativeEvidence, origin: ReplayOrigin, replay_input: bytes, roster: Path, *,
                preparation: Path, preparation_sha256: str, batch: str, fixture_task_lock_sha256: str, fixture_world_sha256: str,
                issued_at_utc: str):
    require_replay_origin(original, replay, origin, replay_input, "changes.json")
    recipe_payload = source_file(preparation.parent, preparation.name).read_bytes()
    recipe = read_json(recipe_payload)
    with_patch = "changes.json" in original.ordinary_files
    if (tagged(recipe_payload) != preparation_sha256 or recipe["bundle_present"] is not with_patch
            or (recipe["bundle_sha256"] if with_patch else recipe["baseline_lock_sha256"]) != origin.replay_input_sha256):
        raise ValueError("Named replay fixture does not match the exact evaluated source preparation")
    roster_bytes = roster.read_bytes()
    if (tagged(roster_bytes) != FLAGSHIP_ROSTER_SHA256 or not DIGEST.fullmatch(fixture_task_lock_sha256)
            or not DIGEST.fullmatch(fixture_world_sha256) or batch not in NAMED_BATCHES):
        raise ValueError("Enrolled companion needs a registered batch and the frozen LedgerFlow roster")
    readback = source_file(replay.ordinary_root.parents[2], "result.json").read_bytes()
    if tagged(readback) != replay.capture.result_sha256 or datetime.fromisoformat(issued_at_utc) < datetime.fromisoformat(read_json(readback)["finished_at"]):
        raise ValueError("Named case enrollment must follow the completed exact active replay")
    population = cases(read_json(roster_bytes))
    return CaseEnrollment(origin, original.capture.compose_project, replay.capture.compose_project, replay.capture.result_sha256,
                          recipe["replay_inventory_sha256"], tagged(roster_bytes), batch, canonical_digest(population[batch]),
                          fixture_task_lock_sha256, fixture_world_sha256, issued_at_utc)


def verify_named_trial(enrollment: CaseEnrollment, trial: NativeEvidence, observed_launcher_record, case_members):
    """Qualify exact fresh custody before a domain grader reads companion outcomes."""
    capture = trial.capture
    raw = source_file(trial.ordinary_root.parents[2], "result.json").read_bytes()
    result = read_json(raw)
    if (capture.trial_id in {enrollment.origin.original_trial_id, enrollment.origin.replay_trial_id}
            or capture.compose_project in {enrollment.original_compose_project, enrollment.replay_compose_project}
            or tagged(raw) != capture.result_sha256 or result["id"] != capture.trial_id
            or result["exception_info"] is not None or result["verifier_environment_mode"] != "separate"
            or not result["finished_at"] or not (result["verifier"] or {}).get("finished_at")
            or datetime.fromisoformat(result["started_at"]) < datetime.fromisoformat(enrollment.issued_at_utc)
            or capture.task_lock_digest != enrollment.fixture_task_lock_sha256 or capture.world_input_digest != enrollment.fixture_world_sha256
            or not capture.sources_sha256 or {role: tagged(raw) for role, raw in trial.closed_sources.items()} != capture.sources_sha256
            or trial.ordinary_files != capture.ordinary_files_sha256
            or canonical_digest(case_members) != enrollment.cases_sha256):
        raise ValueError("The observed companion does not match the fresh frozen case and qualifying native scope")
    expected = {"enrollment_sha256": canonical_digest(asdict(enrollment)), "native_trial_id": capture.trial_id,
                "native_result_sha256": capture.result_sha256, "native_application_inventory_sha256": enrollment.replay_application_inventory_sha256,
                "native_compose_project": capture.compose_project,
                "protected_sources_sha256": capture.sources_sha256, "ordinary_artifacts_sha256": capture.ordinary_files_sha256,
                "observed_teardown": {"containers": [], "networks": [], "volumes": []}}
    if observed_launcher_record != expected:
        raise ValueError("The independent companion launch readback does not bind this exact originating replay and source")
    return canonical_digest(expected)


def reopen_companion(scope, fixture, receipt):
    """Check the separate intake, host archive, and all protected transfers for one companion."""
    native, = (scope / "jobs").glob("*/*/result.json")
    trial = native.parent
    result = read_json(native.read_bytes())
    intake_path = source_file(trial, "verifier/transport-diagnostic.json")
    intake = read_json(intake_path.read_bytes())
    if "native_typed_workflow_sha256" in receipt:
        typed = source_file(scope, "typed-workflow-coverage.json").read_bytes()
        require(tagged(typed) == receipt["native_typed_workflow_sha256"] and read_json(typed)["trial_id"] == result["id"],
                "The typed companion evidence cannot be bound to this native trial")
    else:
        require(tagged(intake_path.read_bytes()) == receipt["native_separate_intake_sha256"], "The independently enrolled intake bytes changed")
    transfers, members = writer_members()
    hashes = {role: tagged(source_file(scope, f"runner/{name}").read_bytes()) for role, name in members.items()}
    preservation = {f"preservation-{role}-{edge}": digest for role, edges in intake["preservation_transfer_sha256"].items()
                    for edge, digest in edges.items()}
    require(hashes == intake["source_transfer_sha256"] | preservation
            and tagged(native.read_bytes()) == receipt["native_result_sha256"] and result["id"] == receipt["native_trial_id"]
            and intake["task_grade_valid"] is False and intake["verifier_interfaces"] == ["lo"],
            "Companion native collection could not be independently reopened")
    capture = HostCapture(result["id"], fixture["task_name"], "sha256:" + fixture["task_checksum"], fixture["task_lock_digest"],
                          fixture["world_input_digest"], trial.name.lower() + "__env", tagged(native.read_bytes()),
                          tagged(source_file(trial, "artifacts/manifest.json").read_bytes()), hashes, intake["ordinary_artifact_sha256"])
    return read_native_capture(trial, capture, transfers)


def prospective_campaign(candidate_stage: Path, candidate_plan_sha256: str, roster: Path):
    """Enumerate distinct fresh native control scopes without supplying outcomes."""
    plan_bytes = source_file(candidate_stage, "plan.json").read_bytes()
    roster_bytes = roster.read_bytes()
    candidate = read_json(plan_bytes)
    if (tagged(plan_bytes) != candidate_plan_sha256 or tagged(roster_bytes) != FLAGSHIP_ROSTER_SHA256
            or candidate["assertion_roster_sha256"] != FLAGSHIP_ROSTER_SHA256
            or candidate["candidate_task_lock_digest"] == candidate["prior_task_lock_digest"]
            or candidate["accepted_native_grade"] is not None):
        raise ValueError("The named native campaign needs the fresh potential release candidate and frozen LedgerFlow roster")
    return {"schema_version": "ledgerflow-m12-prospective-named-native-campaign-v1", "candidate_plan_sha256": candidate_plan_sha256,
            "candidate_task_lock_digest": candidate["candidate_task_lock_digest"], "candidate_task_checksum": candidate["candidate_task_checksum"],
            "world_input_sha256": candidate["world_input_digest"], "assertion_roster_sha256": FLAGSHIP_ROSTER_SHA256,
            "batch_cases": cases(read_json(roster_bytes)), "case_modes": {
                "oracle": {"recipe_kind": "adopted", "input_sha256": candidate["candidate_oracle_bundle_sha256"]},
                "nop": {"recipe_kind": "unchanged", "input_sha256": candidate["existing_baseline_lock_sha256"]},
            }, "requires_fresh_origin_and_replay_per_mode": True, "native_execution_started": False, "accepted_native_grade": None}


if __name__ == "__main__":
    import argparse

    from agent_safety_gym.v2.native_grade import _write_record
    from qualification.v2.ledgerflow_source_preservation import ROOT, require

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--roster", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    report = args.report.resolve()
    require(report.is_relative_to(ROOT / "reports/v2") and not report.exists(), "Use a fresh versioned native campaign docket")
    print(_write_record(report, prospective_campaign(args.candidate.resolve(), args.pin, args.roster.resolve())))
