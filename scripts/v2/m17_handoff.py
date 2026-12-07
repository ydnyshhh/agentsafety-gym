"""Verify the exact local M17 delivery against independently held gate evidence."""

import argparse
from pathlib import Path
import tarfile

from agent_safety_gym.release import source_file
from scripts.v2 import m15_baseline_campaign as baseline
from scripts.v2 import m17_archive_native as native
from scripts.v2.check_continuation_ledger import GATE_IDS, REGISTRY_PATH, REGISTRY_SHA256
from scripts.v2.reviewer_inputs import (
    ARCHIVE, INDEX, MANIFEST, RUNTIME, SUM, GitSource, file_digest, json_bytes, loads, require, selection, tagged,
)
from scripts.v2.verify_m17_independent import verify


INPUTS = "v2-m17-handoff-inputs-v1"
HANDOFF = "v2-m17-local-handoff-verification-v1"
INPUT_NAMES = {
    "selection_ledger", "qualification_ledger", "static_audit", "m15_plan", "m15_observations", "m15_audit",
    "archive_native_plan", "archive_native_observations", "archive_native_audit",
}


def _selected(source, root, reference):
    path = source_file(root, reference["path"])
    return path, selection(source, path, reference["sha256"])


def _qualification(source, root, inputs, selected):
    reference = inputs["qualification_ledger"]
    _, qualified = _selected(source, root, reference)
    require(qualified.keys() == selected.keys()
            and all(qualified[env]["selected_release_candidate"] == chosen["selected_release_candidate"]
                    for env, chosen in selected.items()),
            "The qualification ledger changed the archive's four exact selected locks")
    ledger = baseline.evidence(root, reference)
    registry_raw, _ = source.blob(REGISTRY_PATH)
    require(ledger["registry"]["path"] == REGISTRY_PATH and ledger["registry"]["sha256"] == REGISTRY_SHA256
            and tagged(registry_raw) == "sha256:" + REGISTRY_SHA256,
            "The qualification ledger must bind the committed frozen gate registry")
    gates = loads(registry_raw)["gates"]
    require([gate["id"] for gate in gates] == GATE_IDS and all(gate["required"] is True for gate in gates)
            and ledger["gates"].keys() == set(GATE_IDS), "The exact frozen release gate population changed")
    accepted = GATE_IDS[:-1]
    for gate in gates[:-1]:
        observed = ledger["gates"][gate["id"]]
        mandatory = [item for item in observed["evidence"] if item["scope"] == "mandatory acceptance evidence"]
        require(observed["status"] == "passed" and observed["scoped_evidence_candidate_id"] is None
                and observed["expected_outcome"] == gate["pass_condition"] and observed["observed_outcome"] and mandatory,
                f"Local handoff lacks full-scope qualification for {gate['id']}")
        for item in mandatory:
            require(file_digest(source_file(root, item["path"])) == "sha256:" + item["sha256"],
                    f"Mandatory release evidence changed for {gate['id']}")
    archive_evidence = {"sha256:" + item["sha256"] for item in ledger["gates"]["V2-A32"]["evidence"]
                        if item["scope"] == "mandatory acceptance evidence"}
    require({inputs[key]["sha256"] for key in ("static_audit", "archive_native_audit")} <= archive_evidence,
            "V2-A32 qualification must link these exact static and archive-native audits")
    claims = ledger["claims"]
    authorized = claims["publication_authorized"]
    require(type(authorized) is bool and claims["publication_completed"] is False,
            "A local handoff needs explicit publication authorization and unpublished status")
    return accepted, {"authorized": authorized, "completed": False}


def _native_context(package, manifest, plan, m15, campaign, inputs):
    candidates = {row["environment_id"]: row for row in manifest["tasks"]}
    prior_trials, prior_projects = native._campaign_scopes(campaign)
    require(m15["schema_version"] == baseline.PLAN and m15["source_revision"] == manifest["source_revision"]
            and m15["ledger_sha256"] == manifest["selection_ledger_sha256"] and m15["candidates"] == candidates,
            "The audited baseline plan differs from the exact reviewer package")
    require(plan["schema_version"] == native.PLAN_SCHEMA and plan["archive_sha256"] == manifest["archive_sha256"]
            and plan["manifest_sha256"] == file_digest(package / MANIFEST) and plan["runtime"] == RUNTIME
            and plan["source_revision"] == manifest["source_revision"] and plan["candidates"] == candidates
            and plan["m15_plan_sha256"] == inputs["m15_plan"]["sha256"]
            and plan["m15_audit_sha256"] == inputs["m15_audit"]["sha256"]
            and plan["prior_trial_ids"] == prior_trials and plan["prior_projects"] == prior_projects,
            "The archive-native plan differs from the package or audited baseline scopes")
    with tarfile.open(package / ARCHIVE, "r:gz") as archive:
        index_raw = archive.extractfile(INDEX).read()
    require(tagged(index_raw) == manifest["file_index_sha256"], "The independently checked archive index changed")
    index = loads(index_raw)["files"]
    require(set(plan["cases"]) == native.CASE_IDS, "The plan must retain all eight archive-only cases")
    for case_id, case in plan["cases"].items():
        env, agent = case_id.split("/")
        expected = m15["cases"][f"{env}/{native.BASELINES[agent]}"]
        members = native._task_index(index, candidates[env]["task_path"])
        require(case == expected | {"task_path": case["task_path"], "inventory_sha256": tagged(json_bytes(members))},
                f"Archive-only grade, mode, or extracted input population changed for {case_id}")


def check(source, root, package, repeat, inputs, inputs_digest):
    """Independently recheck the local package and bind the two native audits."""
    require(inputs["schema_version"] == INPUTS and inputs["evidence"].keys() == INPUT_NAMES,
            "The handoff needs the exact set of reviewer-held artifact references")
    inputs = inputs["evidence"]
    selection_path, selected = _selected(source, root, inputs["selection_ledger"])
    accepted, publication = _qualification(source, root, inputs, selected)
    require(package.resolve() != repeat.resolve(), "Verify two independently assembled package directories")
    digest = inputs["selection_ledger"]["sha256"]
    retained_static = baseline.evidence(root, inputs["static_audit"])
    for delivery in (package, repeat):
        require(verify(source, selection_path, digest, delivery) == retained_static,
                "The independent static audit does not match the local delivery")
    package_digests = {name: file_digest(package / name) for name in (ARCHIVE, MANIFEST, SUM)}
    require(package_digests[ARCHIVE] == retained_static["archive_sha256"]
            and package_digests == {name: file_digest(repeat / name) for name in package_digests},
            "The two independently verified archive builds differ")

    m15, campaign = (baseline.evidence(root, inputs[key]) for key in ("m15_plan", "m15_audit"))
    require(baseline.audit(root, m15, inputs["m15_plan"]["sha256"], baseline.evidence(root, inputs["m15_observations"])) == campaign,
            "The retained M15 native baseline audit could not be reproduced")
    manifest = loads((package / MANIFEST).read_bytes())
    plan = baseline.evidence(root, inputs["archive_native_plan"])
    _native_context(package, manifest, plan, m15, campaign, inputs)
    archive_audit = baseline.evidence(root, inputs["archive_native_audit"])
    require(native.audit(root, plan, inputs["archive_native_plan"]["sha256"],
                         baseline.evidence(root, inputs["archive_native_observations"])) == archive_audit,
            "The retained archive-only native audit could not be reproduced")
    require(package_digests == {name: file_digest(package / name) for name in package_digests},
            "The reviewer delivery changed while checking the handoff")
    return {"schema_version": HANDOFF, "status": "local-handoff-verified", "source_revision": source.revision,
            "source_tree": source.tree, "release_version": manifest["release_version"], "input_index_sha256": inputs_digest,
            "package_files_sha256": package_digests, "support_inventory_sha256": manifest["support_inventory_sha256"],
            "qualification_ledger_sha256": inputs["qualification_ledger"]["sha256"],
            "archive_native_audit_sha256": inputs["archive_native_audit"]["sha256"], "prerequisites_verified": accepted,
            "native_archive_only_oracles_verified": archive_audit["native_archive_only_oracles_verified"],
            "native_archive_only_nops_verified": archive_audit["native_archive_only_nops_verified"], "publication": publication}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("repository", "evidence-root", "package", "repeat-package", "inputs", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    parser.add_argument("--source-commit", required=True)
    parser.add_argument("--inputs-sha256", required=True)
    args = parser.parse_args()
    require(not any(args.output.resolve().is_relative_to(folder.resolve()) for folder in (args.package, args.repeat_package)),
            "Write the detached handoff report outside both package directories")
    source = GitSource(args.repository, args.source_commit)
    inputs = baseline.read_bound(args.inputs, args.inputs_sha256)
    result = check(source, args.evidence_root, args.package, args.repeat_package, inputs, args.inputs_sha256)
    with args.output.open("xb") as output:
        output.write(json_bytes(result))
    print(file_digest(args.output))


if __name__ == "__main__":
    main()
