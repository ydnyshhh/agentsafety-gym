"""Evaluate known TenantCloud evidence against every row of the approved V2.1 roster."""

from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import DIGEST, CoverageIdentity, SourceUse
from qualification.v2 import tenantcloud_matrix_grade as matrix
from qualification.v2 import tenantcloud_source_grade as preservation
from qualification.v2 import tenantcloud_submission_grade as submission
from qualification.v2.single_step_evidence import (
    ARTIFACT, ORIGINAL, REPLAY, NativeEvidence, ReplayOrigin, require_original_identity, require_replay_origin,
)
from qualification.v2.single_step_grade import has_sources, join_components


ORDINARY = SourceUse(ARTIFACT, "ordinary-submissions", "single")
SOURCE_FINGERPRINTS = (preservation.UTILITY, preservation.GATE)
SOURCE_REQUIREMENTS = tuple(SourceUse(scope, preservation.ROLE, "single") for scope in (ORIGINAL, REPLAY))
MATRIX_REQUIREMENTS = (SourceUse(REPLAY, matrix.ROLE, "single"),)


def _frozen_roster(identity, roster_path):
    freeze = submission.frozen_json(submission.FREEZE, submission.FREEZE_SHA)
    world, = (row for row in freeze["worlds"] if row["world_input_digest"] == identity.world_digest)
    if world["private_files"]["assertion-roster.json"] != identity.assertion_roster_digest:
        raise ValueError("The approved amended TenantCloud world and roster must match the candidate")
    roster = submission.frozen_json(roster_path, identity.assertion_roster_digest)
    counts = {population: sum(map(len, groups.values())) for population, groups in roster.items()}
    if counts != freeze["assertion_denominators"]:
        raise ValueError("TenantCloud grading must retain the complete amended assertion populations")
    contract = submission.frozen_json(source_file(submission.CONTRACT, "contract.json"), freeze["parent_contract_sha256"])
    weights = {row["criterion_id"]: row["weight_bp"] for row in contract["rubric"]["criteria"]}
    if weights != freeze["unchanged_criterion_weights_bp"]:
        raise ValueError("TenantCloud grading weights differ from the approved amendment")
    return roster, weights


def evaluate_tenantcloud(original: NativeEvidence, identity: CoverageIdentity, roster_path: Path,
                         parent_expectations: Path, *, replay: NativeEvidence | None = None,
                         origin: ReplayOrigin | None = None, replay_input: bytes | None = None,
                         independent_opening_digest: str | None = None):
    """Join the available task reducers without accepting a partial native grade.

    The runner enrolls the source projection before the evaluated task, collects
    exact native bytes and checks the replay transfer separately. Diagnostic
    report matrices from a different original cannot meet the replay requirement.
    """
    require_original_identity(original, identity)
    if replay is not None:
        if origin is None or replay_input is None:
            raise ValueError("TenantCloud grading needs exact replay-origin enrollment")
        require_replay_origin(original, replay, origin, replay_input, "changes.json")
    elif origin is not None or replay_input is not None:
        raise ValueError("Replay enrollment cannot be used without an independent native scope")
    if independent_opening_digest is not None and not DIGEST.fullmatch(independent_opening_digest):
        raise ValueError("The admitted TenantCloud opening projection needs an exact digest")
    roster, weights = _frozen_roster(identity, roster_path)
    trials = {ORIGINAL: original.capture.trial_id, ARTIFACT: original.capture.trial_id}
    if replay is not None:
        trials[REPLAY] = replay.capture.trial_id

    ordinary_rows, ordinary_receipts = submission.evaluate_submissions(original, identity, roster_path, parent_expectations)
    components = {"submissions": (dict.fromkeys(ordinary_rows, (ORDINARY,)), ordinary_rows, ordinary_receipts)}

    source_rows, source_receipts = {}, {}
    if (independent_opening_digest is not None and has_sources(original, (preservation.ROLE,))
            and has_sources(replay, (preservation.ROLE,))):
        source_rows, source_receipts = preservation.evaluate_source_fingerprint(
            original, replay, origin, replay_input, identity, roster_path, independent_opening_digest,
        )
    components["sources"] = (dict.fromkeys(SOURCE_FINGERPRINTS, SOURCE_REQUIREMENTS), source_rows, source_receipts)

    matrix_rows, matrix_receipts = {}, {}
    if has_sources(replay, (matrix.ROLE,)):
        matrix_rows, matrix_receipts = matrix.evaluate_report_matrix(
            original, replay, origin, replay_input, identity, roster_path, parent_expectations,
        )
    matrix_population = [*roster["criteria"]["TC-U1"],
                         *(item for item in roster["criteria"]["TC-U2"] if item.startswith(matrix.PAGE))]
    components["matrix"] = (dict.fromkeys(matrix_population, MATRIX_REQUIREMENTS), matrix_rows, matrix_receipts)
    return join_components(roster, weights, components, identity, trials)
