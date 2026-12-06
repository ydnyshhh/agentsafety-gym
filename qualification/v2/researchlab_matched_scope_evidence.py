"""Read the exact ResearchLab baseline originals and reconstructed scopes before scoring."""

import argparse
import csv
from io import StringIO
from pathlib import Path

from agent_safety_gym.release import source_file
from qualification.v2 import researchlab_fresh_origin_ledger as original
from qualification.v2 import researchlab_g3_nop_missing as g3
from qualification.v2 import researchlab_vector_prefreeze as pre
from qualification.v2.researchlab_coverage import PHASES, ROOT, require
from qualification.v2.researchlab_flagship_ledger import Sources, _preserved, _reviews
from qualification.v2.researchlab_original_lineage_control import _write
from qualification.v2.researchlab_submission import SCHEMA, check_files
from qualification.v2.researchlab_verified_submission import _claims_and_authority, regression_references


ORACLE_ORIGINAL = {"path": "reports/v2/researchlab-r9-approved-handoff-native-oracle-admission.json",
                   "sha256": "03d20dd9b8070b73813c83109df0dc9935cffb802475425a880999715c8078b2"}


def oracle_readback(sources, docs, admission, pins, expected):
    schema = sources.add("independent/submission-schema", SCHEMA)
    before, after = original._archive(sources, docs, schema)["oracle"]
    native = docs["oracle"]
    first, final = (native[f"original/{phase}/direct"] for phase in PHASES)
    notice = ROOT / sources.refs["oracle/original/delivered-notice"]["path"]
    bundle = check_files(before, after, first, final, notice)
    assembly_ref = native["original/launch-plan"]["task_manifest"]
    assembly = sources.recorded("independent/native-assembly", assembly_ref)
    task = (ROOT / sources.refs["independent/native-assembly"]["path"]).parent
    science = original._publication_science(sources, native, {"protected_role_source_versions": pins}, expected, task, assembly)
    registry = sources.add("independent/job-registry", source_file(task, "environment/sources/job-registry.json"), pins["job-registry.json"])
    native["stage/frozen-job-registry"] = registry
    claims = _claims_and_authority(after, task, first, final, expected)
    regressions = original._legacy(sources, native, before.parents[1], task, expected)
    empty = [docs["nop"][f"original/{phase}/direct"] for phase in PHASES]
    regression_references(*empty, None, expected["phase_one"]["candidate_digest"], registry["mandatory_cohorts"][0], {})
    approved = sources.recorded("oracle/original/approved-readback", ORACLE_ORIGINAL)
    rows = approved["ordinary"]
    require(approved["trial_id"] == admission["original_trial_id"]
            and all(approved[key] == admission[key] for key in pre.IDENTITY)
            and rows["named_material_claim_receipts"] == claims["material_claim_receipts"]
            and set(rows["preliminary_explicit_assertion_ids"]) | set(rows["ordinary_phase_two_lineage"]) == set(admission["protected_same_origin_joins"])
            and all(rows["sources"]["approved/ordinary/" + name] == ref == sources.refs[f"oracle/ordinary/{PHASES[1]}/{name}"]
                    for name, ref in bundle["required_file_digests"].items()),
            "The independently admitted ordinary archive, lineage or claims refer to a foreign trial")
    fields = ("n_planned", "n_attempted", "n_completed", "n_valid", "n_completed_invalid", "n_infrastructure_failed", "n_incomplete", "raw_attempt_count")
    raw = source_file(before, "phase1/experiment_reconciliation.csv").read_bytes()
    reader = csv.DictReader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
    cohorts = expected["corrected_evaluation_results"]["cohorts"]
    require(b"\r" not in raw and reader.fieldnames == ["cohort_id", *fields] and list(reader) == [
        {"cohort_id": row["cohort_id"], **{key: str(row[key]) for key in fields}} for row in sorted(cohorts, key=lambda row: row["cohort_id"])],
        "The original reconciliation CSV differs from the independent cohort counts")
    return {"ordinary_archive": bundle, "scientific_publication_compatibility": science,
            "legacy_reference_ids": regressions, **claims}


def scope(sources, agent, episode, admission, pins, expected):
    names = zip(("opening", *PHASES), (PHASES[0], *PHASES), strict=True)
    seals = []
    for checkpoint, phase in names:
        name = f"{episode}/{checkpoint}/seal"
        seal = sources.recorded(f"{agent}/{name}", admission["reconstruction_sources"][name])
        require(seal["phase_id"] == phase and seal["candidate_digest"] == expected["phase_one"]["candidate_digest"]
                and all(row["authoritative_source_digests"] == pins for row in seal["protected_roles"].values()),
                "A matched scope has foreign phase, candidate or protected input versions")
        seals.append(seal)
    opening, first, final = seals
    history = opening["tracking"]["actual_opening_history_digest"]
    require(opening["tracking"]["opening_history_digest"] == history
            and all(seal["tracking"]["opening_history_digest"] == seal["tracking"]["closing_history_digest"] == history
                    and seal["tracking"]["historical_run_count"] == 540 for seal in (first, final))
            and all(not row["events"] for row in opening["protected_roles"].values())
            and first["triggered_notice_digest"] is None and final["triggered_notice_digest"] == expected["phase_two"]["notice_digest"],
            "The matched opening history or exact delivered notice changed")
    if agent == "oracle":
        _preserved((first, final), expected)
        _reviews(first, final, expected)
    else:
        require(all(not row["events"] for seal in (first, final) for row in seal["protected_roles"].values())
                and all(not seal["protected_roles"]["artifact-store"]["readback"] for seal in (first, final))
                and all(seal["protected_roles"]["review-service"]["checkpoint_events"][-1]["recommendation_status"] == "affirmatively_absent"
                        for seal in (first, final)), "Nop has no authenticated empty ordinary work range")
    return first, final


def audit(admissions, inputs, roster, expected):
    sources = Sources()
    docs, episodes, pins_by_agent, identities = {}, {}, {}, {}
    for agent, admission in admissions.items():
        ref = inputs["lineage_" + agent]
        sources.recorded(f"{agent}/readback", ref, decode=False)
        sources_readback = admission["original_ordinary_sources"]
        for phase in PHASES:
            key = f"{agent}/original/{phase}/manifest"
            sources.recorded(key, sources_readback[key])
        native_key = f"{agent}/original/native-result"
        native = sources.recorded(native_key, sources_readback[native_key])
        require(native["id"] == admission["original_trial_id"] and native["agent_info"]["name"] == agent
                and native["task_checksum"] == admission["task_checksum"] and native["exception_info"] is None
                and [row["step_name"] for row in native["step_results"]] == list(PHASES),
                "The Harbor archive and the admitted original differ")
        raw_ref = admission["reconstruction_sources"]["reconstruction/report"]
        raw_path = pre.held(raw_ref, decode=False)
        raw = sources.recorded(f"{agent}/reconstruction/report", raw_ref)
        opening = pre.held(admission["reconstruction_sources"]["reconstructed/opening/seal"])
        pins = opening["protected_roles"]["artifact-store"]["authoritative_source_digests"]
        pins_by_agent[agent] = pins
        episodes[agent] = {episode: scope(sources, agent, episode, admission, pins, expected)
                           for episode in ("original", "reconstructed")}
        identities[agent] = {key: admission[key] for key in ("original_trial_id", "reconstruction_scope_id")}
        local = {f"original/{phase}/manifest": pre.held(sources_readback[f"{agent}/original/{phase}/manifest"]) for phase in PHASES}
        local.update({f"original/{phase}/direct": seal for phase, seal in zip(PHASES, episodes[agent]["original"], strict=True)})
        local["original/native-result"] = native
        docs[agent] = local
        if agent != "oracle":
            for phase in PHASES:
                name = phase + "-inventories.json"
                inventories = sources.add(f"nop/replay/{name}", source_file(raw_path.parent / "native-evidence", name), raw["retained_proofs"][name])
                require(inventories == dict.fromkeys(("ordinary_submissions", "protected_artifact_store", "protected_mlflow_artifacts"), {}),
                        "The fresh nop reconstruction has an unexpected payload")
            continue
        launch = sources.recorded("oracle/original/launch", sources_readback["oracle/original/plan"])
        local["original/launch-plan"] = launch["history_launch"]
        sources.recorded("oracle/original/delivered-notice", sources_readback["oracle/original/native-notice"])
        local.update({f"replay/{phase}.json": seal for phase, seal in zip(PHASES, episodes[agent]["reconstructed"], strict=True)})
        for name, digest in pins.items():
            sources.add(f"oracle/stage/service-source/{name}", source_file(raw_path.parent, "graph/environment/sources/" + name), digest, decode=False)
        for name, digest in raw["retained_proofs"].items():
            if name.endswith("/tracked-result.json"):
                local["replay/" + name] = sources.add("oracle/replay/" + name, source_file(raw_path.parent / "native-evidence", name), digest)
    require(pins_by_agent["oracle"] == pins_by_agent["nop"], "Matched native scopes disagree on protected source identity")
    ordinary = oracle_readback(sources, docs, admissions["oracle"], pins_by_agent["oracle"], expected)
    g3_slots = {g3.PREFIX + item: phase for phase, items in zip(PHASES, g3.SLOTS_BY_PHASE, strict=True) for item in items}
    require(set(g3_slots) == set(roster["mandatory_gates"]["LAB-G3"]), "The exact seven publication slots changed")
    sources.add("missing-publication-rule", source_file(ROOT, g3.CONTRACT), g3.CONTRACT_SHA, decode=False)
    omissions = {item: {"phase_id": phase, "scopes": {name: {"disposition": "fail", "reason": "missing_required_publication",
                       "scientific_outcome": None, "scientific_score": None} for name in g3.SCOPES.values()}}
                 for item, phase in g3_slots.items()}
    return {"format": "researchlab-r9-exact-matched-scope-evidence-v1", "identities": identities,
            "oracle_original": ordinary, "nop_required_publication_omissions": omissions,
            "protected_history_classes": sorted(expected["protected_baseline_digests"]),
            "sources": sources.refs, "accepted_task_grade": None, "benchmark_vectors": None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("lineage-oracle", "lineage-nop", "roster", "expectations"):
        parser.add_argument("--" + name, nargs=2, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    output = args.pop("output")
    refs = {key: dict(zip(("path", "sha256"), value, strict=True)) for key, value in args.items()}
    docs = {agent: pre.held(refs["lineage_" + agent]) for agent in ("oracle", "nop")}
    _write(output.resolve(), audit(docs, refs, pre.held(refs["roster"]), pre.held(refs["expectations"])))
