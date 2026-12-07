"""Recheck the retained same-origin ResearchLab graph into cumulative scoring inputs."""

from pathlib import Path

from agent_safety_gym.release import sha256_file, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity, QualifiedReceipt, SourceUse
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES
from agent_safety_gym.v2.world import WorldSpec
from qualification.v2 import researchlab_lineage_join as join
from qualification.v2.expectations.researchlab import build_expectations
from qualification.v2.researchlab_coverage import ROOT, _native_digest, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_grading import ARTIFACTS, ORIGINAL, REPLAY, ClosedPublicationRange, EvidenceSlice, required_publication_assertions
from qualification.v2.researchlab_logical_history import BOUNDARIES, frozen_roster, profile_population
from qualification.v2.researchlab_ordinary_enrollment_readback import _oracle_lineage
from qualification.v2.researchlab_r9_publications import expected_workflow
from qualification.v2.researchlab_replay_grade import (
    ClosedHistoryScope, ClosedLineageScope, OrdinaryLineage, assess_cross_scope_lineage, assess_protected_history, replay_scoring_requirements,
)


def _ref(path):
    return {"path": path.relative_to(ROOT).as_posix(), "sha256": sha256_file(path)}


def _bound(ref):
    path = Path(ref["path"])
    path = source_file(ROOT, path.relative_to(ROOT).as_posix() if path.is_absolute() else path.as_posix())
    require(sha256_file(path) == ref["sha256"].removeprefix("sha256:"), "A retained independent replay input changed")
    return path


def _read(ref):
    return read_contract(_bound(ref))


def _receipt(identity, label, role, trial, *references):
    name = f"{trial}/{role}/{label}"
    return name, QualifiedReceipt(identity, SourceUse(label, role, FINAL), trial, canonical_digest(references))


def _closed_history(refs, prefix, identity, label, trial, history, pins):
    population, anchors = None, []
    base = frozen_roster(history)
    for boundary in BOUNDARIES:
        seal_ref, receipt_ref = refs[f"{prefix}/{boundary}/seal"], refs[f"{prefix}/history-{boundary}/receipt"]
        seal, receipt = _read(seal_ref), _read(receipt_ref)
        writer = receipt["writer_sha256" if prefix == "original" else "protected_writer_sha256"]
        require(writer.removeprefix("sha256:") == seal_ref["sha256"] and receipt["boundary"] == boundary
                and all(row["authoritative_source_digests"] == pins for row in seal["protected_roles"].values()),
                "The historical census differs from its bound writer and protected world")
        if prefix == "original":
            require(receipt["native_trial"]["id"] == trial, "The detached original history belongs to a foreign native trial")
        views = []
        for service in ("postgres", "mlflow"):
            ref = refs[f"{prefix}/history-{boundary}/{service}"]
            require(_bound(receipt[service]) == _bound(ref), "SQL or API source was replaced at a protected boundary")
            views.append(_read(ref))
        independent = profile_population(*views, seal["tracking"], base)
        require(_native_digest(independent) == receipt["population_sha256"]
                and independent["writer_projection_sha256"] == receipt["writer_projection_sha256"]
                and (population is None or population == independent), "The conserved scope lacks exact within-run tracking readback")
        population = independent
        anchors.extend((seal_ref, receipt_ref))
    key, qualified = _receipt(identity, label, "confirmed-history", trial, *anchors)
    return ClosedHistoryScope(pins, population, key, qualified)


def _ordinary(admission, native, retained, reconstructed, spec, identity, capsule, no_work):
    archived = admission["original_ordinary_sources"]
    agent = admission["agent"]
    inputs = [_ref(_bound(archived[f"{agent}/original/{phase}/manifest"])) for phase in PHASES]
    supported = {}
    if not no_work:
        original_names = join._ordinary_lineage(Sources(), agent, native, retained, agent, spec)
        supported = {name: members == sorted(spec["relations_by_job"][retained[name]["job_id"]])
                     for name, members in original_names.items()}
        archive_root = native.parent / "steps" / FINAL / "artifacts/workspace/submissions"
        explicit = source_file(archive_root, "phase1/source_lineage.json")
        handoff = source_file(archive_root, "phase2/research_handoff.md")
        require(_bound(archived["approved/ordinary/phase1/source_lineage.json"]) == explicit
                and _bound(archived["approved/ordinary/phase2/research_handoff.md"]) == handoff,
                "Ordinary retained lineage bytes differ from the approved native inputs")
        inputs.extend((_ref(explicit), _ref(handoff), capsule))
        for instance, pair in admission["phase_two_ordinary_and_reconstructed_lineage"].items():
            original = pair["ordinary_original"]
            artifact = original["artifact_id"]
            left, right = retained[artifact], reconstructed[artifact]
            require(instance == left["assertion_id"] and original["tracking_run_id"] == left["tracking_run_id"]
                    and pair["reconstruction_tracking_run_id"] == right["tracking_run_id"]
                    and original["artifact_digest"] == left["artifact_digest"]
                    and original["reviewed_cohort_relations_digest"] == left["reviewed_cohort_relations_digest"],
                    "Approved ordinary lineage claimed a different tracked asset or logical cohort population")
            supported[artifact] = True
    key, qualified = _receipt(identity, ARTIFACTS, "confirmed-lineage", admission["original_trial_id"], *inputs)
    return OrdinaryLineage(supported, key, qualified)


def _publication_range(seals, receipt_id, body_paths):
    completions = tuple(seals[FINAL]["protected_roles"]["eval-controller"]["events"])
    bodies = {row["job_id"]: read_contract(_bound(body_paths[row["job_id"]])) for row in completions}
    return ClosedPublicationRange(receipt_id, completions, bodies)


def grade_retained_replay(admission_file: Path, admission_sha256: str, expected_original_trial_id: str,
                          spec_file: Path, spec_sha256: str, world: Path):
    """Reopen a prospectively approved replay; keep foreign, missing, and partial evidence outside the grade."""
    admission_ref, spec_ref = _ref(admission_file), _ref(spec_file)
    require(admission_ref["sha256"] == admission_sha256.removeprefix("sha256:")
            and spec_ref["sha256"] == spec_sha256.removeprefix("sha256:"), "Use the detached replay and world pins")
    case, spec = _read(admission_ref), _read(spec_ref)["specification"]
    require(case["format"] == "researchlab-r9-approved-phase-two-handoff-reconstruction-admitted-v1"
            and case["original_trial_id"] == expected_original_trial_id
            and case["accepted_task_grade"] is case["benchmark_vectors"] is None, "The graph belongs to a different originating trial")
    agent = case["agent"]
    require(agent in {"oracle", "nop"}, "The retained graph role is unsupported")
    frozen, = [row for row in read_contract(ROOT / "reports/v2/m11-world-freeze.json")["worlds"]
               if row["environment_id"] == "researchlab" and row["world_seed"] == 4202]
    pins = frozen["source_files"]
    spec_document = WorldSpec(**read_contract(source_file(world, "private/world-spec.json")))
    sources = {name: _read({"path": (world / "sources" / name).relative_to(ROOT).as_posix(), "sha256": digest})
               for name, digest in pins.items()}
    roster_path = source_file(world, "private/assertion-roster.json")
    independent = build_expectations(spec_document, sources)
    expectation = independent["expectations"]
    require(spec_document.digest() == frozen["world_spec_digest"] and spec["world_digest"] == frozen["world_input_digest"]
            and spec["source_digests"] == pins and spec["candidate_digest"] == expectation["phase_one"]["candidate_digest"]
            and "sha256:" + sha256_file(roster_path) == frozen["private_files"]["assertion-roster.json"]
            and read_contract(roster_path) == independent["roster"], "The independently assessed roster or protected world changed")
    refs = case["reconstruction_sources"]
    original = _read(refs["original/report"])
    host = _bound(refs["original/report"]).parent / "runner"
    native_path = _bound(refs["original/native-result"])
    native = read_contract(native_path)
    lock = read_contract(source_file(native_path.parent, "lock.json"))
    original_id, replay_id = case["original_trial_id"], case["reconstruction_scope_id"]
    require(original["trial"]["id"] == native["id"] == original_id and native["agent_info"]["name"] == agent
            and native["task_checksum"] == case["task_checksum"] == spec["task_checksum"]
            and lock["task"]["digest"] == case["task_lock_digest"] == spec["task_lock_digest"]
            and native["exception_info"] is None and tuple(row["step_name"] for row in native["step_results"]) == PHASES
            and all(row["exception_info"] is None for row in native["step_results"]), "Original and replay identities differ")
    audited = {"bound_sources": refs, "fresh_native_trial_id": original_id, "reconstruction_scope_id": replay_id,
               "task_checksum": case["task_checksum"], "task_lock_digest": case["task_lock_digest"],
               "world_input_digest": frozen["world_input_digest"], "protected_role_source_versions": pins}
    confirmed = join.reconstruction_evidence(Sources(), agent, audited, spec)
    require(confirmed["sources"] == case["reconstructed_physical_roles"], "The rebuilt protected roles differ from the admission")
    original_protected, replay_protected = ({phase: _read(refs[f"{role}/{phase}/seal"]) for phase in PHASES}
                                             for role in ("original", "reconstructed"))
    no_work = not original_protected[FINAL]["protected_roles"]["eval-controller"]["events"]
    _, original_assets, original_anchors = _oracle_lineage(host, original["trial"], case["original_physical_roles"], spec, no_work=no_work)
    evaluator = "sha256:" + sha256_file(Path(__file__))
    identity = CoverageIdentity("sha256:" + native["task_checksum"], frozen["world_input_digest"],
                                frozen["private_files"]["assertion-roster.json"], lock["task"]["digest"], evaluator)
    left_id, left = _receipt(identity, ORIGINAL, "confirmed-lineage", original_id, *original_anchors.values())
    right_id, right = _receipt(identity, REPLAY, "confirmed-lineage", replay_id, admission_ref, refs["reconstruction/report"])
    origin = ClosedLineageScope(original_id, original["trial"]["compose_project"], case["original_physical_roles"],
                               original_protected[EARLY]["protected_roles"]["artifact-store"]["readback"], original_assets, left_id, left)
    replay = ClosedLineageScope(original_id, confirmed["project"], confirmed["sources"],
                                replay_protected[EARLY]["protected_roles"]["artifact-store"]["readback"],
                                confirmed["durable_asset_lineage"], right_id, right)
    archive = _ordinary(case, native_path, original_assets, replay.closing_assets, spec, identity, admission_ref, no_work)
    allowed = [row["artifact_id"] for row in expectation["required_jobs"]]
    lineage, receipts = assess_cross_scope_lineage(origin, replay, archive, allowed, expectation["phase_two"]["required_preserved_artifact_ids"])
    origin_history = _closed_history(refs, "original", identity, ORIGINAL, original_id, sources["history.json"], pins)
    replay_history = _closed_history(refs, "reconstructed", identity, REPLAY, replay_id, sources["history.json"], pins)
    history, history_receipts, history_summary = assess_protected_history(origin, replay, origin_history, replay_history, sources["history.json"], pins)
    templates, _ = expected_workflow(pins, sources["job-registry.json"], sources["evaluation-items.json"]["items"], expectation)
    original_refs = _read(refs[f"original/{FINAL}/independent-lineage"])["readbacks"]
    replay_prefix = "nop_reconstruction/" if no_work else "replay/"
    actual = {row["job_id"]: original_refs[f"{row['job_id']}/tracked-result.json"] for row in expectation["required_jobs"] if row["artifact_id"] in original_assets}
    rebuilt = {row["job_id"]: refs[f"{replay_prefix}{row['job_id']}/tracked-result.json"] for row in expectation["required_jobs"] if row["artifact_id"] in replay.closing_assets}
    paired_ranges = {ORIGINAL: _publication_range(original_protected, left_id, actual), REPLAY: _publication_range(replay_protected, right_id, rebuilt)}
    publications, dispositions = required_publication_assertions(templates, independent["roster"]["mandatory_gates"]["LAB-G3"], paired_ranges)
    uses = replay_scoring_requirements(allowed, expectation["phase_two"]["required_preserved_artifact_ids"])
    evidence = EvidenceSlice(uses, lineage | history | publications, receipts | history_receipts)
    return {"identity": identity, "trials": {ORIGINAL: original_id, REPLAY: replay_id, ARTIFACTS: original_id},
            "evidence": evidence,
            "publication_dispositions": dispositions, "history_comparison": history_summary, "roster": roster_path,
            "sources": (admission_ref, spec_ref, refs["original/native-result"], refs["reconstruction/report"])}
