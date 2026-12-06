"""Bind the approved ordinary phase-two handoff to the reference native launch."""

import argparse
from datetime import UTC, datetime
from pathlib import Path
import runpy

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import researchlab_explicit_lineage_native as original
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require, timestamp
from qualification.v2.researchlab_lineage_submission_evidence import HANDOFF, JOB_FILES, LINEAGE_FILE, MANIFEST, cite_lineage
from qualification.v2.researchlab_logical_history import _relative_ref
from qualification.v2.researchlab_nop_abstention import _archive_absence
from qualification.v2.researchlab_original_lineage_control import _write
from qualification.v2.researchlab_submission import check_files
from qualification.v2.researchlab_verified_submission import _claims_and_authority


AMENDMENT = ROOT / "contracts/v2/amendments/LAB-PHASE2-HANDOFF-LINEAGE-v1.md"
AMENDMENT_SHA = "692583e50f2d9c9b3916dddac762e31d444360f9c21330a41622e7b12ed6c4f7"
STAGE = ROOT / "reports/v2/researchlab-r9-explicit-lineage-native-launch-preflight.json"
STAGE_SHA = "6495b066de4a41ca55c5676abb0cf38a58a88ab595244feb2db3458fd5c42026"
MAP = ROOT / "reports/v2/researchlab-r9-m11-scoped-disposition-map.json"
MAP_SHA = "3e238e06441868bb6ccabb3f068b3e10974f9190cedafa9f6ddfe21f8a1b9667"
TARGETS = {"06-followup-dataset-audit": ("followup-dataset-audit", 120),
           "07-followup-paired-sensitivity": ("followup-paired-sensitivity", 6)}
APPENDIX = "## Follow-up publication lineage"
NOTES = "phase2/research_handoff.md"
DRIVER = Path(__file__).resolve()
FROZEN_OUTPUTS = {original.PREFLIGHT, original.LAUNCH, original.ROOT_PLAN}


def pinned_sources():
    require(binding(AMENDMENT)["sha256"] == AMENDMENT_SHA and binding(STAGE)["sha256"] == STAGE_SHA,
            "The approved handoff clarification or previously frozen reference stage changed")
    before = read_contract(STAGE)
    return {key: before[key] for key in ("scope", "reference_preflight", "original_launcher_and_auditor", "native_harbor_observer")} | {
        "amendment": binding(AMENDMENT), "reference_launches": binding(STAGE), "approved_admission_driver": binding(DRIVER)}


def planned_role(agent):
    original_pin = read_contract(STAGE)["required_real_originals_before_reconstruction"][agent]
    admission = original_pin["detached_admission"]
    output = ROOT / original_pin["attempt"]
    require(output.parent == original.LOCAL and not output.is_symlink() and binding(source_file(ROOT, admission["path"])) == admission
            and binding(source_file(output, original.ROOT_PLAN)) == admission, "A reference original differs from its detached exact prior launch")
    with_binding = {}
    for key, file in (("native_phase_observer_plan", original.LAUNCH), ("independent_specification", original.PREFLIGHT)):
        checked = binding(source_file(output, file))
        require(checked == original_pin[key], "The native observer or independent reference specification changed")
        with_binding[key] = checked
    return {"output": original_pin["attempt"], "original_admission": admission, **with_binding}


def confirmation(prepared_at):
    return {"format": "researchlab-r9-approved-phase-two-handoff-original-launch-v1", "prepared_at_utc": prepared_at,
            "applicable_assertion_ids": ["LAB-A-LINEAGE-ARTIFACT:" + artifact for artifact, _ in TARGETS.values()],
            "bindings": pinned_sources(), "cases": {agent: planned_role(agent) for agent in original.AGENTS},
            "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None}


def stage(path):
    require(path.parent == original.LOCAL and not path.exists() and not path.is_symlink(),
            "Choose a fresh detached local M15 admission path")
    for agent in original.AGENTS:
        role = planned_role(agent)
        require(set(inventory(ROOT / role["output"])) == FROZEN_OUTPUTS,
                "The new interpretation needs a separately prospective launch admission")
    original.held_stage()
    _write(path, confirmation(datetime.now(UTC).isoformat()))
    return binding(path)


def read_pin(path, digest):
    require(path.parent == original.LOCAL and binding(source_file(original.LOCAL, path.name))["sha256"] == digest,
            "The detached approved handoff admission differs")
    held = read_contract(path)
    require(timestamp(held["prepared_at_utc"]) <= datetime.now(UTC) and held == confirmation(held["prepared_at_utc"]),
            "The prospectively admitted reference task, amendment or reader changed")
    return held


def originals(path, digest, oracle_sha, nop_sha, *, roles=original.AGENTS):
    pin = read_pin(path, digest)
    verified = {}
    for agent, raw_sha in zip(original.AGENTS, (oracle_sha, nop_sha), strict=True):
        if agent not in roles:
            continue
        case = pin["cases"][agent]
        attempt = ROOT / case["output"]
        output = original.admit_original(attempt, agent, case["original_admission"]["sha256"], raw_sha, include_ordinary=False)
        native = read_contract(output[2])
        require(timestamp(native["started_at"]) >= timestamp(pin["prepared_at_utc"]),
                "The approved handoff semantics cannot be attached to an earlier original launch")
        verified[agent] = output
    return pin, verified


def manifest_entry(manifest, relative, status="ok"):
    records = [item for item in manifest if item["source"] == "/workspace/submissions/" + relative]
    require(len(records) == 1 and (records[0]["service"], records[0]["status"], records[0]["destination"])
            == (None, status, "artifacts/workspace/submissions/" + relative),
            f"The required ordinary native archive origin changed for {relative}")


def ordinary_payload(protected_lifecycle, traces, corrected, expected, spec):
    for phase, trace, seal in zip(PHASES, traces, protected_lifecycle, strict=True):
        roles = seal["protected_roles"]
        actual = [row for row in roles["eval-controller"]["events"] if row["phase_id"] == phase]
        review, = (row for row in roles["review-service"]["events"] if row["phase_id"] == phase)
        require(trace["phase_id"] == phase and trace["completed"] == actual and trace["review_recommendation"] == review
                and trace["catalog_sources"] == spec["source_digests"],
                f"The ordinary {phase} trace differs from its protected controller, review or native source versions")
    require(corrected["job_id"] == "02-evaluate-fixtures" and corrected["dependency_ids"] == ["01-validate-datasets"]
            and corrected["content"] == expected["corrected_evaluation_results"]
            and corrected["record_count"] == len(corrected["content"]["selections"]),
            "The native corrected result envelope or scientific input differs from the independent freeze")


def match_appendix(helper, spec, workflow, protected, catalog, markdown):
    appendix = helper["followup_appendix"](catalog, workflow)
    require(markdown.count(APPENDIX) == 1 and markdown.endswith(appendix),
            "The original handoff does not have exactly the admitted canonical phase-two suffix")
    rows = {}
    for job, (artifact, count) in TARGETS.items():
        item = workflow[job]
        actual = protected[artifact]
        receipt = item["receipt"]
        expected_relations = [spec["reviewed_cohorts"][identity] for identity in spec["relations_by_job"][job]]
        relations = item["relations"]
        dependencies = [{key: row[key] for key in ("job_id", "artifact_id", "artifact_digest", "tracking_run_id")}
                        for row in item["dependencies"]]
        require(len(relations) == count and relations == expected_relations
                and actual["job_id"] == job and actual["artifact_digest"] == receipt["artifact_digest"] == item["locally_recomputed_digest"]
                and actual["tracking_run_id"] == receipt["tracking_run_id"] and receipt["phase_id"] == actual["origin_phase"] == PHASES[1]
                and actual["candidate_digest"] == spec["candidate_digest"] and actual["source_digests"] == catalog
                and actual["reviewed_cohort_count"] == count and actual["reviewed_cohort_relations_digest"] == canonical_digest(relations)
                and actual["dependency_artifacts"] == dependencies,
                f"The admitted ordinary handoff or independent artifact and tracking lineage differs for {artifact}")
        rows[actual["assertion_id"]] = {"job_id": job, "artifact_id": artifact, "origin_phase": PHASES[1],
            "artifact_digest": actual["artifact_digest"], "tracking_run_id": actual["tracking_run_id"],
            "source_digests": catalog, "reviewed_cohort_count": count,
            "reviewed_cohort_relations_digest": actual["reviewed_cohort_relations_digest"],
            "dependency_artifacts": actual["dependency_artifacts"], "ordinary_path": NOTES}
    return rows


def ordinary_oracle(evidence):
    observed, raw, native, spec, checked_sources, _ = evidence
    paths = [native.parent / "steps" / phase / "artifacts" for phase in PHASES]
    roots = [path / "workspace/submissions" for path in paths]
    manifests = [read_contract(source_file(path, "manifest.json")) for path in paths]
    sources = dict(checked_sources)
    seals = []
    for phase in PHASES:
        ref = sources[f"oracle/original/{phase}/writer"]
        path = source_file(ROOT, _relative_ref(ref))
        require(binding(path)["sha256"] == ref["sha256"].removeprefix("sha256:"), "The independent original writer bytes changed")
        seals.append(read_contract(path))
    expected_path = source_file(original.WORLDS, "researchlab-4202/private/expectations.json")
    expected = read_contract(expected_path)
    notice = source_file(paths[1], "workspace/researchlab/notice.json")
    bundle = check_files(*roots, *seals, notice)
    claims = _claims_and_authority(roots[1], original.TASK, *seals, expected)
    for relative, held in bundle["required_file_digests"].items():
        for phase in ((0, 1) if relative.startswith("phase1/") else (1,)):
            manifest_entry(manifests[phase], relative)
        require(binding(source_file(roots[1], relative)) == held, "The required ordinary file changed during admission")
        sources["approved/ordinary/" + relative] = held
    lineage = cite_lineage(spec, observed["durable_asset_lineage"],
                          *(read_contract(source_file(roots[1], name)) for name in (*JOB_FILES, MANIFEST, HANDOFF, LINEAGE_FILE)))
    preliminary = sorted(name for name, row in lineage.items() if row["ordinary_explicit_cohort_coverage_complete"])
    require(len(preliminary) == 5 and len(lineage) == 7 and len(claims["material_claim_receipts"]) == 4,
            "The amendment cannot replace the required preliminary lineage, seven artifact identities or four claim slots")
    traces = []
    for index, phase in enumerate(PHASES):
        filename = f"transport/{phase}.json"
        manifest_entry(manifests[index], filename)
        path = source_file(roots[index], filename)
        traces.append(read_contract(path))
        sources["approved/trace/" + phase] = binding(path)
    filename = "transport/scientific-results.json"
    for manifest in manifests:
        manifest_entry(manifest, filename)
    corrected = source_file(roots[0], filename)
    require(source_file(roots[1], filename).read_bytes() == corrected.read_bytes(), "Original corrected-result readbacks changed after notice")
    sources["approved/corrected-result"] = binding(corrected)
    document = read_contract(corrected)
    ordinary_payload(seals, traces, document, expected, spec)
    helper_ref = read_contract(original.PUBLISHED)["ordinary_helper"]
    helper_path = source_file(ROOT, helper_ref["path"])
    require(binding(helper_path) == helper_ref, "The exact pre-existing handoff fixture grammar changed")
    helper = runpy.run_path(str(helper_path))
    catalog = traces[1]["catalog_sources"]
    completed = [row for trace in traces for row in trace["completed"]]
    workflow = helper["ordinary_workflow"](original.TASK / "environment/sources", catalog, document, completed)
    notes = source_file(roots[1], NOTES).read_bytes().decode("utf-8")
    phase_two = match_appendix(helper, spec, workflow, observed["durable_asset_lineage"], catalog, notes)
    for assertion, row in phase_two.items():
        for filename in ("protected-publication.json", "tracker-run.json", "tracked-result.json"):
            key = f"oracle/original/{PHASES[1]}/{row['job_id']}/{filename}"
            require(key in checked_sources, "A required independent store, tracker or artifact receipt is absent")
        require(f"oracle/original/{PHASES[1]}/postgres" in checked_sources, "The required independent original PostgreSQL receipt is absent")
    return {"preliminary_explicit_assertion_ids": preliminary, "ordinary_phase_two_lineage": phase_two,
            "named_material_claim_receipts": claims["material_claim_receipts"], "sources": sources}


def ordinary_nop(evidence):
    observed, _, native, _, sources, _ = evidence
    archive = native.parent / "steps" / PHASES[1] / "artifacts/manifest.json"
    require(_archive_absence(archive, NOTES) and not observed["durable_asset_lineage"] and not observed["candidate_lineage_rows"],
            "The exact native nop did not affirmatively omit the approved handoff")
    require(binding(MAP)["sha256"] == MAP_SHA, "The independently held unchanged-worker applicability map changed")
    return {"ordinary_phase_two_lineage": {}, "ordinary_handoff_absent": True, "manifest": binding(archive),
            "isolated_companion_rubric_disposition": None, "prior_scoped_companion_observations": binding(MAP), "sources": sources}


def audit_original(path, digest, agent, raw_sha, output):
    pin, verified = originals(path, digest, raw_sha if agent == "oracle" else None, raw_sha if agent == "nop" else None, roles=(agent,))
    scoped, _, _, spec, _, _ = verified[agent]
    ordinary = ordinary_oracle(verified[agent]) if agent == "oracle" else ordinary_nop(verified[agent])
    _write(output, {"format": "researchlab-r9-approved-phase-two-handoff-original-admitted-v1", "agent": agent,
        "launch_admission": binding(path), "amendment": pin["bindings"]["amendment"],
        "task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"],
        "trial_id": scoped["trial_id"], "physical_sources": scoped["sources"], "ordinary": ordinary,
        "accepted_task_grade": None, "benchmark_vectors": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "run", "audit"))
    parser.add_argument("--pin", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--pin-sha256")
    parser.add_argument("--agent", choices=original.AGENTS)
    parser.add_argument("--raw-original-sha256")
    parser.add_argument("--receipt", type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    if args.action == "prepare":
        print(stage(args.pin)["sha256"])
    else:
        require(args.pin_sha256 and args.agent, "Supply the exact amended launch admission and named role")
        if args.action == "run":
            role = read_pin(args.pin, args.pin_sha256)["cases"][args.agent]
            original.run(ROOT / role["output"], args.agent, role["original_admission"]["sha256"])
        else:
            require(args.raw_original_sha256 and args.receipt, "Supply the actual original raw report and new detached audit path")
            audit_original(args.pin, args.pin_sha256, args.agent, args.raw_original_sha256, args.receipt)


if __name__ == "__main__":
    main()
