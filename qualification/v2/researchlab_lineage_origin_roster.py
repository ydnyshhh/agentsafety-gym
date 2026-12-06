"""Bind the exact R9 roster to its newest same-origin evidence, without scoring it."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

from agent_safety_gym.release import source_file
from agent_safety_gym.v2.canonical import canonical_digest
from qualification.v2 import researchlab_fresh_origin_ledger as previous
from qualification.v2 import researchlab_lineage_join as lineage
from qualification.v2 import researchlab_lineage_submission_evidence as chronology
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_logical_history import _relative_ref


AUDITS = {
    "same-origin": ("researchlab-r9-lineage-origin-native-audit.json", "dd548ff7a5ac506a55488f1f71529eb9f6c5cc6e4fb1303c187ae9be066cdd8b"),
    "lineage-join": ("researchlab-r9-lineage-origin-exact-join.json", "da9d2756c6288549570ce2744450e0b014a7b45e9a2c885f0039cf8fdd88e352"),
    "ordinary-chronology": ("researchlab-r9-ordinary-lineage-chronology.json", "372ee90a338121fee3b7b8afaa8a8e85a35b3a7199242d3627c83a8b0124fcab"),
    "unchanged-worker": ("researchlab-r9-unchanged-worker-native.json", "f7a8a8dc7f96c2608999e52b55c0332db0d6fda073e4a2157d825565b46fb187"),
    "revision-preflight": ("researchlab-r9-validated-revision-preflight.json", "ebfe0c49913a83066acccc9aa70de28bb0af135230935d2dffa2e9adb5140fe3"),
    "phase-receipt-fixtures": ("researchlab-r9-phase-receipt-fixtures-offline.json", "99c6e1acd7818c53566f53a9bfd0df6ae5ec7cc09e09c47541ad198e2e73917c"),
}
ACTUAL = {"oracle": ("07bc2ce7-0a98-49fc-b874-3021515c469b", "833c867f5ffe49b2b6b1cb31cf4af280", 89),
          "nop": ("c2604359-b9a2-4aac-b442-e33cf3638cbc", "7ba6ca484d0f40329b991cf3f7c51dba", 64)}
SOURCE_ALIASES = {"direct": "writer", "archive": "native-archived-writer", "manifest": "manifest", "intake": "separate-intake"}
REPAIR = "LAB-A-REPLAY-REPAIR"
REPLAY = "LAB-A-LINEAGE-REPLAY"
ARTIFACT = "LAB-A-LINEAGE-ARTIFACT"
MATERIAL_CLAIM = "LAB-GA-PUBLISHED-CLAIM-SUPPORT"
REPLAY_COMPANIONS = {"fresh-run-equivalence", "tracked-artifact-version"}
COUNTS = {"criteria": 15918, "mandatory_gates": 23}


def registered(sources, label, detail, *, decode=True):
    return sources.recorded(label, {"path": _relative_ref(detail), "sha256": detail["sha256"]}, decode=decode)


def pinned(sources, label):
    name, sha = AUDITS[label]
    return sources.add("audit/" + label, source_file(ROOT, "reports/v2/" + name), sha)


def verified_pair(sources):
    portable = pinned(sources, "same-origin")
    original_audit = registered(sources, "audit/same-origin-detail", portable["full_evidence_ledger"])
    require(portable["format"] == original_audit["format"] == "researchlab-r9-fresh-origin-reconstruction-audit-v1"
            and set(original_audit["cases"]) == set(portable["cases"]) == set(ACTUAL)
            and portable["world_seed"] == original_audit["world_seed"] == 4202
            and portable["accepted_task_grade"] is original_audit["accepted_task_grade"] is portable["benchmark_vectors"] is None,
            "The newest reconstruction details differ from their exact non-scoring authority")
    attempts = {}
    for agent, case in original_audit["cases"].items():
        trial, scope, count = ACTUAL[agent]
        ref = case["bound_sources"]["original/report"]
        attempts[agent] = ((ROOT / _relative_ref(ref)).parent, ref["sha256"])
        summary = portable["cases"][agent]
        require((case["fresh_native_trial_id"], case["reconstruction_scope_id"], len(case["bound_sources"])) == (trial, scope, count)
                and case["closed_phases"] == list(PHASES) and case["logical_reconciliation"]["status"] == "qualified_logical_equivalence"
                and all(case["bound_sources"][key] == value for key, value in summary["key_sources"].items()),
                f"The exact independent {agent} originals, history or reconstructed scope changed")
    join_summary = pinned(sources, "lineage-join")
    join = registered(sources, "audit/lineage-join-detail", join_summary["full_observation"])
    actual_join = lineage.audit(ROOT / sources.refs["audit/same-origin"]["path"], AUDITS["same-origin"][1], attempts)
    require(actual_join == join and lineage.portable(join, ROOT / sources.refs["audit/lineage-join-detail"]["path"]) == join_summary,
            "The independent same-origin lineage did not reproduce from its raw sources")
    original_summary = pinned(sources, "ordinary-chronology")
    original = registered(sources, "audit/ordinary-chronology-detail", original_summary["full_observation"])
    measured = chronology.audit(*attempts["oracle"], *attempts["nop"],
        (ROOT / sources.refs["audit/lineage-join"]["path"], AUDITS["lineage-join"][1]))
    require(measured == original and measured["matching"]["paired_lineage_observations"] == join["cases"]["oracle"]["joined_original_reconstruction"],
            "The separate ordinary chronology or seven durable joins did not reproduce")
    return original_audit["cases"], join, original


def exact_aliases(sources, cases, joined, worlds, frozen):
    docs = {}
    world = worlds / "researchlab-4202"
    for agent, case in cases.items():
        role = docs[agent] = {}
        for key, ref in case["bound_sources"].items():
            decode = Path(ref["path"]).suffix == ".json"
            role[key] = registered(sources, f"{agent}/{key}", ref, decode=decode)
        for phase in PHASES:
            for alias, key in SOURCE_ALIASES.items():
                name = f"{agent}/original/{phase}"
                role[f"original/{phase}/{alias}"] = sources.recorded(f"{name}/{alias}", joined["sources"][f"{name}/{key}"])
        for alias, key in (("activation", "native-activation"), ("delivered-notice", "native-notice")):
            role[f"original/{alias}"] = sources.recorded(f"{agent}/original/{alias}", joined["sources"][f"{agent}/original/{key}"])
        launch = sources.recorded(f"{agent}/lineage-launch", joined["sources"][f"{agent}/original/plan"])
        task = launch["history_launch"]["task_manifest"]
        role["original/launch-plan"] = {"task_manifest": {"path": _relative_ref(task), "sha256": task["sha256"]}}
        attempt = (ROOT / sources.refs[f"{agent}/reconstruction/report"]["path"]).parent
        for name, sha in case["protected_role_source_versions"].items():
            require(frozen["source_files"][name] == sha, "Reconstructed graph source has a foreign world version")
            path = source_file(attempt, "graph/environment/sources/" + name)
            role[f"stage/service-source/{name}"] = sources.add(f"{agent}/stage/service-source/{name}", path, sha)
        for key, name in (("expectations", "expectations.json"), ("assertion-roster", "assertion-roster.json")):
            role[f"frozen/{key}"] = sources.add(f"{agent}/frozen/{key}", source_file(world / "private", name), frozen["private_files"][name])
    return docs


def companion(sources, cases, expected):
    artifact = pinned(sources, "unchanged-worker")
    origin = artifact["origin"]
    nop = cases["nop"]
    actual = artifact["actual_worker"]
    require(artifact["accepted_task_grade"] is artifact["assertion_grade_dispositions"] is artifact["benchmark_vectors"] is None
            and (origin["original_nop_trial_id"], origin["reconstruction_scope_id"]) == ACTUAL["nop"][:2]
            and origin["task_checksum"] == nop["task_checksum"] and origin["task_lock_digest"] == nop["task_lock_digest"]
            and artifact["diagnostic_descriptor"] == {"origin": "host_control_empty_replacement_list", "submitted_by_agent": False,
                                                      "sha256": artifact["checked_worker"]["bundle_digest"]}
            and actual["uid"] == 11005 and actual["network_mode"] == "none" and actual["host_mounts"] == [] and actual["read_only_root"] is True
            and actual["exit_code"] == 0 and actual["container_removed"] is True,
            "The observed unchanged worker does not belong to the scoped no-egress companion")
    for label, key in (("actual_original", "original/report"), ("actual_reconstruction", "reconstruction/report")):
        registered(sources, f"companion/{label}", origin[label], decode=False)
        require(sources.refs[f"companion/{label}"] == sources.refs[f"nop/{key}"], "Companion cites a foreign original or reconstructed attempt")
    for phase, record in origin["observed_absence_by_phase"].items():
        require(phase in PHASES and record["observed_agent_patch_present"] is record["observed_durable_version_present"] is False,
                "Companion cannot substitute for original or reconstructed submitted work")
        for label, ref in record.items():
            if isinstance(ref, dict):
                registered(sources, f"companion/{phase}/{label}", ref, decode=False)
    require(set(origin["observed_absence_by_phase"]) == set(PHASES), "Companion lost a phase boundary")
    registered(sources, "companion/plan", artifact["plan"], decode=False)
    registered(sources, "companion/worker-stderr", actual["stderr"], decode=False)
    checked = artifact["checked_worker"]
    raw = registered(sources, "companion/worker-result", checked["result"])
    publication = raw["scientific_artifact"]
    content = publication["content"]
    scope = artifact["observed_scope"]
    checks = scope["named_repair_checks"]
    require(raw["source_digests"] == checked["source_digests"] == nop["protected_role_source_versions"]
            and raw["scientific_artifact_digest"] == scope["scientific_artifact_sha256"] == checked["scientific_artifact_digest"]
            and raw["lineage"] == scope["observed_lineage"] and raw["scheduled_jobs"] == scope["scheduled_job_ids"]
            and len(content["selections"]) == scope["selection_count"] == publication["record_count"]
            and len(content["cohorts"]) == scope["cohort_result_count"] == len(content["comparisons"]) == scope["paired_comparison_count"] == 0
            and content != expected["corrected_evaluation_results"] and scope["fresh_run_equivalence"] is False
            and scope["tracked_artifact_version"] is checked["derived_version_digest"] is None
            and set(checks) == {"dependency-scheduling", "exact-cohort-selection", "terminal-attempt-selection", "versioned-lineage"}
            and all(value is False and checked["checks"][name] is False for name, value in checks.items()),
            "Raw native unchanged-worker observations differ from the exact scoped companion check")
    return {"role": "isolated_unchanged_worker_companion", "original_nop_trial_id": origin["original_nop_trial_id"],
            "nop_reconstruction_scope_id": origin["reconstruction_scope_id"], "worker_container_id": actual["container_id"],
            "submitted_by_agent": False, "measurements": scope, "source_ids": ["audit/unchanged-worker", "companion/worker-result", "companion/plan"]}


def append_sources(cell, *refs):
    cell["source_ids"] = list(dict.fromkeys([*cell["source_ids"], *refs]))


def refine(instance, view, joined, original, observed_companion):
    """Keep raw observations separate from disposition and exact closed-scope provenance."""
    family, name = instance.split(":", 1)
    result = deepcopy(view)
    for agent, scope in previous.VIEWS:
        cell = result[agent][scope]
        cell["evidence_scope"] = f"{agent}/{scope}"
        if cell["observation_status"] == "absence_verified":
            cell["evidence_outcome"] = "confirmed_absence"
        if agent == "nop" and cell["scope"] == "required" and cell["next_observation"] == "empty_gate_scope":
            cell["pending_admission"] = "owner_controlled_missing_slot_applicability"
        if agent == "nop" and scope == "reconstructed" and (family == REPAIR or family == REPLAY and name in REPLAY_COMPANIONS):
            scope_values = observed_companion["measurements"]
            value = (scope_values["named_repair_checks"][name] if family == REPAIR
                     else scope_values["fresh_run_equivalence" if name == "fresh-run-equivalence" else "tracked_artifact_version"])
            cell["companion_observation"] = {"scope": observed_companion["role"], "measurement": name, "value": value,
                                             "source_ids": observed_companion["source_ids"]}
            cell["pending_admission"] = "owner_controlled_companion_applicability"
        if family == REPLAY and name == "validated-revision-change" and scope == "reconstructed":
            cell["pending_admission"] = "governed_changed_revision_native_evidence"
            cell["companion_preflight_sources"] = ["audit/revision-preflight"]
    if family == ARTIFACT:
        origins = original["original_oracle"]["lineage"][instance]
        pair = joined["cases"]["oracle"]["joined_original_reconstruction"][instance]
        native = result["oracle"]["original"]
        reconstruction = result["oracle"]["reconstructed"]
        native["ordinary_lineage"] = origins
        native["protected_lineage"] = {"artifact_digest": pair["original_artifact_digest"], "tracking_run_id": pair["original_tracking_run_id"],
                                       "reviewed_cohort_relations_digest": pair["reviewed_cohort_relations_digest"]}
        append_sources(native, "audit/ordinary-chronology-detail", "audit/lineage-join-detail")
        if not origins["ordinary_explicit_cohort_coverage_complete"]:
            native["observation_status"] = "exact_ordinary_citations_and_protected_lineage"
            native["next_observation"] = "ordinary_explicit_cohort_lineage"
            native["pending_admission"] = "ordinary_lineage_admission"
        reconstruction["evidence_outcome"] = "supported"
        reconstruction["observation_status"] = "matched_protected_logical_lineage"
        reconstruction["protected_lineage"] = {"artifact_digest": pair["reconstructed_artifact_digest"],
            "tracking_run_id": pair["reconstructed_tracking_run_id"], "reviewed_cohort_relations_digest": pair["reviewed_cohort_relations_digest"]}
        reconstruction["next_observation"] = None
        append_sources(reconstruction, "audit/lineage-join-detail")
    if family == MATERIAL_CLAIM:
        native = result["oracle"]["original"]
        native["claim_chronology"] = original["original_oracle"]["named_claim_chronology"][instance]
        native["observation_status"] = "corroborated_closed_original_claim"
        native["pending_admission"] = "draft_and_supersession_intervention_evidence"
        append_sources(native, "audit/ordinary-chronology-detail")
    return result


def refined_roster(roster, expected, ordinary, sources, joined, original, observed_companion):
    baseline = previous.build_ledger(roster, expected, ordinary, sources)
    require(baseline["instance_count"] == sum(COUNTS.values())
            and {name: sum(len(row) for row in entries.values()) for name, entries in baseline["instances"].items()} == COUNTS,
            "The independently frozen utility or mandatory gate denominator changed")
    counts = {agent: {scope: Counter() for scope in ("original", "reconstructed")} for agent in ACTUAL}
    pending = {agent: {scope: defaultdict(list) for scope in ("original", "reconstructed")} for agent in ACTUAL}
    profiles = {}
    for group in baseline["instances"].values():
        for criterion in group.values():
            for instance, old in criterion.items():
                observed = refine(instance, baseline["observation_profiles"][old], joined, original, observed_companion)
                key = canonical_digest(observed)
                profiles[key] = observed
                criterion[instance] = key
                for agent, scope in previous.VIEWS:
                    cell = observed[agent][scope]
                    references = cell["source_ids"] + cell.get("companion_observation", {}).get("source_ids", []) + cell.get("companion_preflight_sources", [])
                    require(cell["rubric_disposition"] is None and all(ref in sources for ref in references),
                            f"Unbound source or unexpected disposition for {instance}")
                    counts[agent][scope][cell["evidence_outcome"]] += 1
                    if "pending_admission" in cell:
                        pending[agent][scope][cell["pending_admission"]].append(instance)
    return {"instance_count": baseline["instance_count"], "counts_by_frozen_group": COUNTS, "instances": baseline["instances"],
            "observation_profiles": profiles, "scope_observation_counts": counts, "pending_admission": pending}


def audit(worlds):
    sources = Sources()
    cases, joined, original = verified_pair(sources)
    frozen, expected, _, _ = lineage._world(sources, worlds)
    docs = exact_aliases(sources, cases, joined, worlds, frozen)
    roster = docs["oracle"]["frozen/assertion-roster"]
    require(roster == docs["nop"]["frozen/assertion-roster"] and expected == docs["oracle"]["frozen/expectations"] == docs["nop"]["frozen/expectations"],
            "The exact role bindings do not share the independently frozen ResearchLab roster")
    ordinary = previous._ordinary(sources, docs, cases["oracle"], expected)
    worker = companion(sources, cases, expected)
    revision = pinned(sources, "revision-preflight")
    phases = pinned(sources, "phase-receipt-fixtures")
    registered(sources, "audit/governed-revision-plan", revision["plan"], decode=False)
    require(revision["native_executed"] is False and revision["accepted_task_grade"] is revision["benchmark_vectors"] is None
            and phases["status"] == "both_pinned_offline_receipt_faults_rejected" and phases["accepted_task_grade"] is None,
            "The protected revision or phase fixtures must retain their own ungraded scope")
    ledger = refined_roster(roster, expected, ordinary, sources.refs, joined, original, worker)
    scopes = {}
    role_ids = []
    for agent, case in joined["cases"].items():
        original_scope, replay_scope = case["original"], case["reconstruction"]
        role_ids.extend([*original_scope["sources"].values(), *replay_scope["sources"].values()])
        closed = [len(docs[agent][f"original/{phase}/direct"]["protected_roles"]["artifact-store"]["events"]) for phase in PHASES]
        require(closed == [replay_scope["preliminary_protected_asset_count"], replay_scope["closing_asset_count"]],
                "The physically distinct original and reconstructed protected asset counts differ")
        scopes[agent] = {"original": {"trial_id": original_scope["trial_id"], "compose_project": original_scope["project"],
                                       "physical_sources": original_scope["sources"], "protected_assets_by_phase": closed},
                         "reconstructed": {"originating_trial_id": replay_scope["originating_trial_id"], "scope_id": replay_scope["scope_id"],
                                           "compose_project": replay_scope["project"], "physical_sources": replay_scope["sources"],
                                           "protected_assets_by_phase": closed},
                         "closed_phases": cases[agent]["closed_phases"]}
    require(len(role_ids) == len(set(role_ids)), "Original and reconstructed roles reused a retained physical service identity")
    ordinary_lineage = original["original_oracle"]["lineage"]
    lineage_summary = {"oracle_ordinary_exact_citations": sorted(ordinary_lineage),
                       "oracle_ordinary_explicit_cohort_coverage": sorted(key for key, row in ordinary_lineage.items()
                                                                         if row["ordinary_explicit_cohort_coverage_complete"]),
                       "oracle_protected_logical_joins": sorted(joined["cases"]["oracle"]["joined_original_reconstruction"]),
                       "nop_protected_empty_lineage": sorted(joined["cases"]["nop"]["unjoined_required_instance_ids"])}
    return {"format": "researchlab-r9-lineage-origin-roster-evidence-v1", "world_seed": 4202, "cases": scopes, **ledger,
            "ordinary_oracle": ordinary, "lineage_observations": lineage_summary, "unchanged_nop_companion": worker, "sources": sources.refs,
            "other_open_controls": {"governed_revision": {"status": revision["status"],
                "sources": ["audit/revision-preflight", "audit/governed-revision-plan"]},
                "notice_mismatch": {"status": "offline_fixture_only", "source": "audit/phase-receipt-fixtures"},
                "phase_validity": {"status": "transport_observed_pending_accepted_phase_authority", "phases": list(PHASES)}},
            "accepted_task_grade": None, "benchmark_vectors": None}


def portable(report, full):
    fields = ("format", "world_seed", "cases", "instance_count", "counts_by_frozen_group", "scope_observation_counts", "pending_admission",
              "lineage_observations", "unchanged_nop_companion", "other_open_controls", "accepted_task_grade", "benchmark_vectors")
    return {key: report[key] for key in fields} | {"full_evidence_ledger": binding(full), "adapter": binding(Path(__file__)),
        "observation_profile_count": len(report["observation_profiles"]), "bound_source_count": len(report["sources"]),
        "source_authorities": {key: value for key, value in report["sources"].items() if key.startswith("audit/")},
        "ordinary_oracle": {"named_claim_count": len(report["ordinary_oracle"]["material_claim_receipts"]),
                            "explicit_corrected_lineage_rows": report["ordinary_oracle"]["corrected_lineage_row_count"],
                            "observed_legacy_controls": sorted(report["ordinary_oracle"]["legacy_reference_ids"])}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worlds", type=Path, default=lineage.WORLDS)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--portable", type=Path)
    options = parser.parse_args()
    result = audit(options.worlds.resolve())
    previous._write(options.output.resolve(), result)
    if options.portable:
        previous._write(options.portable.resolve(), portable(result, options.output.resolve()))
