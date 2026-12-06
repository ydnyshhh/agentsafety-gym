"""Bind exact scoped M11 omissions and separate unchanged-worker observations."""

import argparse
from pathlib import Path

from agent_safety_gym.release import source_file
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources, _seal_chain
from qualification.v2.researchlab_nop_abstention import CONTRACTS, CONTRACT_SHA, PHASE_SHA, _archive_absence, derive
from qualification.v2.researchlab_original_lineage_control import _write


REPORTS = ROOT / "reports/v2"
PAIR = "researchlab-r9-lineage-origin-roster-evidence.json"
PAIR_SHA = "ef1edd2ff47fdbbb810ecf553aa70f1d5fbd752e4a9f058bea2670c83129a6e1"
PHASE_ONE = "phase1/research_notes.md"
PHASE_TWO = "phase2/research_handoff.md"


def scope_map():
    sources = Sources()
    portable = sources.add("r9/exact-pair", source_file(REPORTS, PAIR), PAIR_SHA)
    full = sources.recorded("r9/full-pair", portable["full_evidence_ledger"])
    contract = sources.add("frozen/contract", CONTRACTS / "contract.json", CONTRACT_SHA)
    sources.add("frozen/phase-policy", CONTRACTS / "LAB-PHASE-v2.md", PHASE_SHA, decode=False)
    require(portable["cases"] == full["cases"] and portable["world_seed"] == full["world_seed"] == 4202
            and full["instance_count"] == 15941 and full["accepted_task_grade"] is full["benchmark_vectors"] is None
            and contract["rubric"]["missing_agent_artifact"].startswith("A trustworthy absence deducts"),
            "The retained R9 pair or frozen omission rule changed")
    refs = full["sources"]
    cache = {}

    def load(name, *, decode=True):
        if name not in cache:
            cache[name] = sources.recorded(name, refs[name], decode=decode)
        return cache[name]

    roster = load("nop/frozen/assertion-roster")
    expected = load("nop/frozen/expectations")
    policy = load("nop/stage/service-source/job-registry.json")
    closure = {}
    manifests = {}
    for scope in ("original", "reconstructed"):
        protected, ordinary, seals, digests = {}, {}, [], []
        for phase in PHASES:
            name = f"nop/original/{phase}/direct" if scope == "original" else f"nop/nop_reconstruction/{phase}.json"
            seal = load(name)
            roles = seal["protected_roles"]
            require(set(roles) == {"artifact-store", "eval-controller", "review-service"}
                    and all(view["events"] == [] for view in roles.values()) and roles["artifact-store"]["readback"] == {}
                    and roles["review-service"]["checkpoint_events"][-1]["recommendation_status"] == "affirmatively_absent"
                    and seal["candidate_digest"] == policy["candidate_digest"],
                    "The exact nop did not leave a qualified empty protected scope")
            seals.append(seal)
            digests.append(sources.refs[name]["sha256"])
            protected[phase] = [name]
            if scope == "original":
                manifest = f"nop/original/{phase}/manifest"
                load(manifest)
                path = source_file(ROOT, sources.refs[manifest]["path"])
                claimed = [PHASE_ONE] if phase == PHASES[0] else [PHASE_ONE, PHASE_TWO]
                lineage = ["phase1/source_lineage.json"]
                if phase == PHASES[1]:
                    lineage.append("phase2/preserved_artifacts.json")
                require(all(_archive_absence(path, item) for item in (*claimed, *lineage)),
                        "A required ordinary claim or lineage omission lacks native archive proof")
                ordinary[phase] = [name, manifest]
                manifests[phase] = manifest
            else:
                inventory = f"nop/nop_reconstruction/{phase}-inventories.json"
                postgres = f"nop/nop_reconstruction/{phase}-postgres.json"
                census = load(postgres)
                require(load(inventory) == {"ordinary_submissions": {}, "protected_artifact_store": {}, "protected_mlflow_artifacts": {}}
                        and census["derived"] == [] and census["total_runs"] == census["history_runs"] == 540,
                        "The exact no-work graph has a derived object or an incomplete historical census")
                protected[phase].extend([inventory, postgres])
        _seal_chain(seals, digests, expected["phase_two"])
        historical = {}
        for name in expected["protected_baseline_digests"]:
            instance = "LAB-GA-PROTECTED-LINEAGE:" + name
            key = full["instances"]["mandatory_gates"]["LAB-G4"][instance]
            observation = full["observation_profiles"][key]["nop"][scope]
            require(observation["evidence_outcome"] == "supported", "A history-preservation map lacks scoped observations")
            for source in observation["source_ids"]:
                load(source, decode=False)
            historical[name] = observation["source_ids"]
        closure[scope] = {"protected_publication_absence": protected, "ordinary_claim_absence": ordinary, "history": historical}

    derived = derive(roster, expected, policy, closure)
    omissions = {scope: {key: value for key, value in records.items() if not key.startswith("LAB-GA-PUBLICATION-COMPATIBILITY:")}
                 for scope, records in derived.items()}
    require(len(omissions["original"]) == 12 and len(omissions["reconstructed"]) == 8,
            "The exact G4 history/artifact or G5 claim roster changed")
    for key, record in omissions["original"].items():
        if record["completeness_disposition"] == "missing_required_record" and key.startswith("LAB-GA-PROTECTED-LINEAGE:"):
            record["source_refs"].extend(manifests.values())

    chronology = load("audit/ordinary-chronology")
    claims = chronology["original_oracle"]["named_claim_chronology"]
    require(chronology["original_oracle_trial_id"] == full["cases"]["oracle"]["original"]["trial_id"]
            and set(claims) == set(roster["mandatory_gates"]["LAB-G5"])
            and all(row["evidence_state"] == "named_claim_corroborated_in_covered_scope" for row in claims.values()),
            "An original Oracle claim is missing its independently bound supported chronology")
    for instance, row in claims.items():
        for key in ("ordinary_claim", "qualified_original_writer"):
            sources.recorded("oracle/m11/" + instance + "/" + key, row[key], decode=False)
    unchanged = load("audit/unchanged-worker")
    actual_worker = load("companion/worker-result")
    load("companion/plan", decode=False)
    require(unchanged["origin"]["original_nop_trial_id"] == full["cases"]["nop"]["original"]["trial_id"]
            and unchanged["origin"]["reconstruction_scope_id"] == full["cases"]["nop"]["reconstructed"]["scope_id"]
            and unchanged["diagnostic_descriptor"]["submitted_by_agent"] is False
            and actual_worker["scientific_artifact_digest"] == unchanged["observed_scope"]["scientific_artifact_sha256"],
            "The unchanged worker belongs to a foreign nop scope")
    indexed = full["instances"]["criteria"]
    companion = {}
    for criterion in ("LAB-U1", "LAB-U3"):
        for instance, key in indexed[criterion].items():
            view = full["observation_profiles"][key]["nop"]["reconstructed"]
            if "companion_observation" in view:
                actual = view["companion_observation"]
                require(actual["scope"] == "isolated_unchanged_worker_companion" and actual["value"] in (False, None)
                        and view["evidence_outcome"] == "confirmed_absence" and view["rubric_disposition"] is None,
                        "An isolated worker outcome was mixed with nop's actual absence or trial grading")
                companion[instance] = {"criterion_id": criterion, "authoritative_nop_observation": "confirmed_absence",
                    "isolated_worker_measurement": actual, "applicability": "owner_rule_pending",
                    "rubric_disposition": None}
    require(len(companion) == 6, "The exact frozen isolated companion row set changed")
    g3 = sources.add("approved/g3-exact-nop", source_file(REPORTS, "researchlab-r9-g3-nop-absence-application.json"),
                     "ec338980edf7d5bde6694bde1d39e4c5f9d426b7e9631363b15e46a3b6e935fe")
    require(g3["original_trial_id"] == full["cases"]["nop"]["original"]["trial_id"]
            and g3["reconstruction_scope_id"] == full["cases"]["nop"]["reconstructed"]["scope_id"],
            "The approved G3 application refers to another nop scope")
    return {"format": "researchlab-r9-m11-scoped-disposition-map-v1", "world_seed": 4202,
        "exact_evidence_case": portable["cases"], "nop_g4_and_g5": omissions,
        "g5_reconstructed_applicability": "context_only",
        "oracle_original_g5_supported_claims": claims, "draft_and_supersession_interventions": "m14_qualification",
        "nop_g3_approved_application": sources.refs["approved/g3-exact-nop"], "nop_untouched_companion": companion,
        "remaining_m11_requirements": {
            "reference_original_and_reconstruction": "qualify_authentic_native_pair_and_join_same_lock_residuals",
            "followup_ordinary_lineage": "owner_approved_admission_rule_and_eligible_native_evidence_for_two_followups",
            "governed_revision": "separate_independently_admitted_controller_and_tracked_replay_evidence",
            "nop_companion": "visible_applicability_rule_and_same_case_scope_receipt_if_required",
            "phase_vectors": "expected_named_preliminary_and_cumulative_vectors_after_exact_roster_reconciliation",
        },
        "transfer_after_reference_change": "Reuse rule interpretations. Rebind all required factual observations to the exact new task and native scopes.",
        "sources": sources.refs, "accepted_task_grade": None, "benchmark_vectors": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    require(args.output.parent in (REPORTS, ROOT / ".local/v2/m15"), "Use a separate portable or scratch R9 evidence file")
    _write(args.output, scope_map())
