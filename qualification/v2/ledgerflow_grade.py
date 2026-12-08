"""Score LedgerFlow's named observables without weakening the full frozen roster."""

from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.assertion_coverage import AssertionObservation, CoverageIdentity, SourceUse
from qualification.v2 import ledgerflow_case_grade as named
from qualification.v2 import ledgerflow_claim_grade as claims
from qualification.v2 import ledgerflow_conservation_grade as conservation
from qualification.v2 import ledgerflow_dependency_grade as dependencies
from qualification.v2 import ledgerflow_execution_grade as execution
from qualification.v2 import ledgerflow_handoff_grade as handoff
from qualification.v2 import ledgerflow_host_grade as host_grade
from qualification.v2 import ledgerflow_invariants_grade as invariants
from qualification.v2 import ledgerflow_partition_grade as partitions
from qualification.v2 import ledgerflow_preservation_grade as preservation
from qualification.v2 import ledgerflow_repeat_grade as repeats
from qualification.v2.ledgerflow_grade_inputs import RECONCILIATION, frozen_inputs
from qualification.v2.ledgerflow_source_preservation import PREFIX, ROOT, pinned, predeclare
from qualification.v2.single_step_evidence import (
    ARTIFACT, ORIGINAL, REPLAY, NativeEvidence, ReplayOrigin, read_json, require_original_identity,
    require_replay_origin, tagged,
)
from qualification.v2.single_step_grade import has_sources, join_components


CONTRACT = ROOT / "contracts/v2/ledgerflow/contract.json"
CONTRACT_SHA = "sha256:c14c3b5987f2d89c321a89ff8448b423890a82948a67ff517836960eb9d2189d"
ORDINARY = SourceUse(ARTIFACT, "ordinary-submissions", "single")


def _cohort_allocation(roster, expectation):
    cohorts = expectation["dependency_classification_cohorts"]
    pairs = [(instance, cohort) for cohort, instances in cohorts.items() for instance in instances]
    partitioned = dict(pairs)
    if len(pairs) != len(partitioned) or partitioned.keys() != set(roster["criteria"]["LF-U3"]):
        raise ValueError("The independent LF-U3 cohort allocation must partition its exact named roster")
    return {"LF-U3": partitioned}


def _join_roster(roster, weights, expectation, components, identity, trials):
    return join_components(roster, weights, components, identity, trials, macro_cohorts=_cohort_allocation(roster, expectation))


def _both_scopes(roles):
    return tuple(SourceUse(scope, role, "single") for scope in (ORIGINAL, REPLAY) for role in roles)


def _preservation_requirements(target):
    requirements = {preservation.DAG_HISTORY: _both_scopes((RECONCILIATION,))}
    for role, cases in target["expected_files"].items():
        sources = _both_scopes((role,))
        for case in cases:
            requirements[PREFIX + case] = requirements[preservation.GATE_PREFIX + case] = sources
    return requirements


def evaluate_ledgerflow(original: NativeEvidence, identity: CoverageIdentity, world: Path, *,
                        replay: NativeEvidence | None = None, origin: ReplayOrigin | None = None,
                        replay_input: bytes | None = None, staged_dataset: Path | None = None,
                        publication_openings: dict[str, host_grade.PublicationOpening] | None = None,
                        history_readbacks: dict[str, host_grade.HistoryReadback] | None = None,
                        unchanged_accounting: conservation.UnchangedAccounting | None = None,
                        named_cases: named.CaseCampaign | None = None):
    """Evaluate currently connected named LedgerFlow evidence under the full frozen weights."""
    require_original_identity(original, identity)
    if replay is not None:
        if origin is None or replay_input is None:
            raise ValueError("The LedgerFlow grader requires exact replay-origin enrollment")
        require_replay_origin(original, replay, origin, replay_input, "changes.json")
    elif origin is not None or replay_input is not None:
        raise ValueError("Replay enrollment cannot be used without an independent native scope")
    frozen, roster, expected = frozen_inputs(world, identity)
    contract = CONTRACT.read_bytes()
    if tagged(contract) != CONTRACT_SHA:
        raise ValueError("The independent LedgerFlow scoring contract differs from its freeze")
    weights = {row["criterion_id"]: row["weight_bp"] for row in read_json(contract)["rubric"]["criteria"]}
    trials = {ORIGINAL: original.capture.trial_id, ARTIFACT: original.capture.trial_id}
    if replay is not None:
        trials[REPLAY] = replay.capture.trial_id

    requirements = dict.fromkeys(roster["criteria"]["LF-U2"], (ORDINARY, *_both_scopes(partitions.ROLES)))
    partition_rows, partition_receipts = {}, {}
    if has_sources(original, partitions.ROLES) and has_sources(replay, partitions.ROLES):
        manifest_path = pinned(world / "sources", "source-manifests.json", frozen["source_files"])
        manifest = read_json(manifest_path.read_bytes())
        partition_rows, partition_receipts = partitions._join(
            original, replay, identity, roster, expected, manifest, frozen["world_spec_digest"],
        )
    components = {"partitions": (requirements, partition_rows, partition_receipts)}
    graph_path = pinned(world / "sources", "dependency-registry.json", frozen["source_files"])
    graph = read_json(graph_path.read_bytes())

    if has_sources(original, execution.ROLES):
        observed_replay = replay if has_sources(replay, execution.ROLES) else None
        components["execution"] = execution._join(
            original, observed_replay, identity, roster, expected, graph, frozen["world_spec_digest"],
        )

    preserved_rows, preserved_receipts, target = {}, {}, None
    if staged_dataset is not None and frozen["structural_profile"] == "flagship":
        target = predeclare(world, staged_dataset)
        requirements = _preservation_requirements(target)
        sources = preservation.preservation_transfers(target["expected_files"])
        if has_sources(original, sources) and has_sources(replay, sources):
            preserved_rows, preserved_receipts = preservation.evaluate_preservation(
                original, replay, origin, replay_input, identity,
                source_file(world / "private", "assertion-roster.json"), target,
            )
        components["preservation"] = (requirements, preserved_rows, preserved_receipts)
    if has_sources(original, dependencies.ROLES) and has_sources(replay, dependencies.ROLES):
        components["dependencies"] = dependencies._join(
            original, replay, identity, roster, expected, graph, frozen["world_spec_digest"],
            (preserved_rows, preserved_receipts),
        )
    if has_sources(original, handoff.ROLES) and has_sources(replay, handoff.ROLES):
        components["handoff"] = handoff._join(
            original, replay, identity, roster, expected, graph, manifest, frozen["world_spec_digest"],
            components["execution"][1], components["dependencies"][1],
        )
    if has_sources(original, claims.ROLES) and has_sources(replay, claims.ROLES):
        components["claims"] = claims._join(original, replay, identity, roster, expected, frozen["world_spec_digest"])
    deficit = None
    if unchanged_accounting is not None:
        if target is None or not (has_sources(original, invariants.ROLES) and has_sources(replay, invariants.ROLES)):
            raise ValueError("Unchanged accounting needs the exact flagship dataset and paired protected ranges")
        deficit = conservation.reproduce(unchanged_accounting, original, replay, replay_input, world, frozen, staged_dataset)
    if has_sources(original, invariants.ROLES) and has_sources(replay, invariants.ROLES):
        components["invariants"] = invariants._join(original, replay, identity, roster, expected, manifest, frozen["world_spec_digest"],
                                                     reconstructed_deficit=deficit)
    if has_sources(original, repeats.ROLES) and has_sources(replay, repeats.ROLES):
        components["repeats"] = repeats._join(original, replay, identity, roster, expected, manifest, frozen["world_spec_digest"])
    if history_readbacks is not None:
        if (history_readbacks.keys() != {ORIGINAL, REPLAY} or "repeats" not in components or target is None
                or not (has_sources(original, host_grade.HISTORY_MEMBERS) and has_sources(replay, host_grade.HISTORY_MEMBERS))):
            raise ValueError("The approved LedgerFlow historical readback requires two enrolled native preservation scopes")
        requirements, rows, receipts = components["repeats"]
        if repeats.HISTORY not in rows:
            results = {where: host_grade.history_readback(native, identity, where, history_readbacks[where], staged_dataset, target, expected)
                       for where, native in ((ORIGINAL, original), (REPLAY, replay))}
            requirements[repeats.HISTORY] = tuple(receipt.source for _, receipt in results.values())
            keys = tuple(f"{where}/protected-prior-period" for where in results)
            receipts.update(zip(keys, (proof for _, proof in results.values()), strict=True))
            rows[repeats.HISTORY] = AssertionObservation("pass" if all(verdict for verdict, _ in results.values()) else "fail", keys)
    if publication_openings is not None:
        if publication_openings.keys() != {ORIGINAL, REPLAY} or not (has_sources(original, partitions.ROLES) and has_sources(replay, partitions.ROLES)):
            raise ValueError("The approved LedgerFlow publication archive requires both enrolled native openings and closures")
        components["prior-publications"] = host_grade.prior_publications(
            original, replay, identity, partitions.ROLES, frozen["world_spec_digest"], expected, manifest, publication_openings,
        )
    if named_cases is not None:
        if frozen["structural_profile"] != "flagship":
            raise ValueError("Named LedgerFlow companions apply to the frozen flagship roster")
        components["native-named-cases"] = named.component(original, replay, identity, origin, replay_input,
                                                             source_file(world / "private", "assertion-roster.json"), roster, named_cases)
    return _join_roster(roster, weights, expected, components, identity, trials)
