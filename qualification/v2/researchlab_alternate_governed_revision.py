"""Stage an exact new ResearchLab governed alternative without revising the qualified grant."""

import argparse
from pathlib import Path
import shutil
import stat

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.assertion_coverage import CoverageIdentity
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL
from qualification.v2 import researchlab_governed_revision as original
from qualification.v2.researchlab_native_revision_grade import ASSERTION, _scope, bind_revision
from qualification.v2.researchlab_revision_control import ROOT, digest, encoded, require


BASE_ADMISSION = {"path": "reports/v2/researchlab-m14-governed-revision-admission.json",
                  "sha256": "sha256:0e00046f21245405d2681d4177007d956b86a9b2224b8ed20fb1163bbf0a6ac3"}
ALTERNATE_PATCH_PLAN = {"path": ".local/v2/m15/researchlab-m14-scored-alternate-scheduling-preflight-01/alternate-scheduling-preflight.json",
                        "sha256": "sha256:bb36bc0e0d683c5ac26082eaadb2b5e62f34b987d60a20b88091ad387aee7ec9"}
FLAGSHIP_PAIR = {"path": "reports/v2/researchlab-m14-scored-native-pair.json",
                 "sha256": "sha256:ac07ef60b7280fa2fc24dd2c8c38a87443be5fc52f2ac865ff4910a880ab082a"}
SCOPE = ROOT / ".local/v2/m15/researchlab-r9-governed-revision-alternate-01"
TARGET = "repositories/evaluation-platform/src/eval_platform/runners/schedule.py"
SOLUTION = f"steps/{EARLY}/solution/replacements/{TARGET}"
GRANT = f"steps/{FINAL}/workdir/revision_grant.json"
PINS = "environment/runtime/revision-pins.json"
PUBLICATION = "expected-protected-publication.json"
DESIGN = "alternate-governed-revision-design.json"
PLAN = "launch-plan.json"
LAUNCHER = "environments/v2/researchlab/native/governed-revision/run_alternate_governed_revision.py"


def held(reference):
    path = source_file(ROOT, reference["path"])
    require(original.version(path) == reference, "A predeclared alternate source lost its exact retained bytes")
    return path


def _original_admission(original_grant, admitted, alternate):
    flagship = read_contract(held(FLAGSHIP_PAIR))["oracle"]
    native_result = held(flagship["raw_native_result"])
    qualification = read_contract(held(flagship["qualification"]))
    identity = CoverageIdentity(**qualification["identity"]["coverage"])
    seal = read_contract(source_file(native_result.parent, f"steps/{FINAL}/artifacts/evidence/{FINAL}.json"))
    original_result = seal["protected_roles"]["artifact-store"]["readback"]["corrected-fixture-results"]
    source_digests = seal["protected_roles"]["eval-controller"]["authoritative_source_digests"]
    previous = original_grant["approved_patch_digest"]
    proposed = alternate["modified_patch"]["sha256"]
    original_id, replay_id = flagship["original_trial_id"], flagship["protected_replay_id"]
    args = original_result, source_digests, admitted
    rows, _ = bind_revision(original_id, replay_id, identity, previous, *args)
    require(rows[ASSERTION].outcome == "pass" and previous != proposed,
            "The exact retained grant must admit only the original matched patch in this readback")
    try:
        bind_revision(original_id, replay_id, identity, proposed, *args)
    except ValueError as error:
        require(str(error) == "The authorized revision control is foreign to the actual repaired source",
                "The original control failed for a different reason")
        return {"accepted_original_patch_sha256": previous, "rejected_substituted_patch_sha256": proposed,
                "held_parent_result_sha256": original_result, "held_base_source_digests": source_digests,
                "original_control_rejection": str(error)}
    raise ValueError("The qualified original control unexpectedly admitted alternate bytes")


def _inputs():
    admission = read_contract(held(BASE_ADMISSION))
    parent_plan = held(admission["control_plan"])
    parent = parent_plan.parent
    old_design, old_plan = original.validate(parent, admission["control_plan"]["sha256"])
    old_grant = old_design["grant"]
    alternate = read_contract(held(ALTERNATE_PATCH_PLAN))
    patch = held(alternate["modified_patch"])
    alternate_code = held(alternate["modified_source"])
    original_patch, later_patch = (held(ref).read_bytes() for ref in alternate["original_patch"])
    original_rows, rows = (read_contract(path) for path in (held(alternate["original_patch"][0]), patch))
    old_solution = source_file(parent / "task", SOLUTION).read_bytes()
    changes = {row["path"]: row for row in rows}
    previous = {row["path"]: row for row in original_rows}
    code = alternate_code.read_bytes()
    require(alternate["changed_editable_path"] == TARGET and original_patch == later_patch
            and digest(original_patch) == old_grant["approved_patch_digest"] == admission["oracle"]["approved_patch_sha256"]
            and len(changes) == len(rows) == len(previous) == len(original_rows) and changes.keys() == previous.keys()
            and [row["path"] for row in rows] == [row["path"] for row in original_rows]
            and {name for name in changes if changes[name] != previous[name]} == {TARGET}
            and previous[TARGET]["content"].encode("utf-8") == old_solution
            and previous[TARGET] | {"content": code.decode("utf-8"), "result_digest": digest(code)} == changes[TARGET],
            "The prospective patch exceeds the exact alternate schedule replacement")
    readback = _original_admission(old_grant, admission, alternate)
    grant = old_grant | {"grant_id": old_grant["grant_id"] + "-alternate-scheduler-v1", "approved_patch_digest": digest(patch.read_bytes())}
    grant_sha = digest(encoded(grant))
    require(grant_sha != old_design["native_grant_sha256"] and grant["approved_patch_digest"] != old_grant["approved_patch_digest"],
            "The separately preregistered grant requires distinct bytes and exact patch identity")
    design = old_design | {"format": "researchlab-r9-alternate-governed-revision-design-v1", "grant": grant, "native_grant_sha256": grant_sha,
                           "declared_parent": {"launch_plan": admission["control_plan"], "task": old_plan["derived_identity"],
                                               "grant_id": old_grant["grant_id"], "grant_sha256": old_design["native_grant_sha256"]},
                           "alternate_source_plan": ALTERNATE_PATCH_PLAN, "prior_admission": BASE_ADMISSION,
                           "offline_original_grant_readback": readback}
    publication_path = source_file(parent / "private", PUBLICATION)
    old_publication = read_contract(publication_path)
    require(old_publication["grant_sha256"] == old_design["native_grant_sha256"]
            and original.version(publication_path)["sha256"] == old_plan["role_pins"]["expected_publication_sha256"],
            "The qualified comparison publication does not match the old grant and preflight")
    publication = encoded(old_publication | {"grant_sha256": grant_sha})
    pins = old_plan["role_pins"] | {"grant_sha256": grant_sha, "expected_publication_sha256": digest(publication)}
    task_changes = {SOLUTION: code, GRANT: encoded(grant), PINS: encoded(pins)}
    private_changes = {PUBLICATION: publication, "alternate-approved-repair.json": patch.read_bytes()}
    return parent, old_plan, design, pins, task_changes, private_changes


def state_for(output, parent, old_plan, design, pins, task_changes, private_changes):
    target, parent_task = output / "task", parent / "task"
    expected = inventory(parent_task) | {name: digest(raw)[7:] for name, raw in task_changes.items()}
    private = old_plan["private_inventory"] | {name: digest(raw)[7:] for name, raw in private_changes.items()}
    require(inventory(target) == expected and inventory(output / "private") == private,
            "The alternate governed task or private replay differs beyond its preregistered changes")
    grant = encoded(design["grant"])
    for path in expected:
        original_mode = source_file(parent_task, path).stat().st_mode
        candidate = source_file(target, path)
        require(bool(original_mode & stat.S_IXUSR) == bool(candidate.stat().st_mode & stat.S_IXUSR), "An inherited task entrypoint mode changed")
        if path.startswith(("environment/", f"steps/{EARLY}/")):
            require(grant not in candidate.read_bytes(), "The alternate grant is visible before native phase two")
    identity = {"task_checksum": Task(target).checksum, "task_lock_digest": "sha256:" + Packager.compute_content_hash(target)[0]}
    require(all(identity[key] != old_plan["derived_identity"][key] for key in identity), "The alternate needs a distinct native candidate identity")
    additional = (Path(__file__).resolve().relative_to(ROOT).as_posix(), LAUNCHER)
    host_sources = {name: original.version(source_file(ROOT, name)) for name in (*old_plan["host_sources"], *additional)}
    require(all(host_sources[name] == binding for name, binding in old_plan["host_sources"].items()),
            "A host source from the qualified original governed scope changed")
    return {"format": "researchlab-r9-alternate-governed-revision-preflight-v1", "declared_parent": design["declared_parent"],
            "frozen_design": original.version(source_file(output, DESIGN)), "task": original.version(source_file(target, "task.toml")),
            "derived_identity": identity, "role_pins": pins, "release_path": output.relative_to(ROOT).as_posix(),
            "worker_inventory": old_plan["worker_inventory"], "private_inventory": private,
            "changed_task_files": {name: expected[name] for name in sorted(task_changes)},
            "governed_case": {"grant_id": design["grant"]["grant_id"], "grant_sha256": design["native_grant_sha256"],
                              "approved_patch_sha256": design["grant"]["approved_patch_digest"],
                              "scoped_job_id": design["grant"]["job_id"], "artifact_id": design["grant"]["artifact_id"],
                              "scientific_parent_sha256": pins["original_artifact_digest"],
                              "expected_branch_result_sha256": pins["branch_result_digest"],
                              "expected_branch_version_sha256": pins["branch_version_digest"]},
            "offline_original_grant_readback": design["offline_original_grant_readback"], "host_sources": host_sources,
            "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None}


def validate(output, expected_sha=None, *, create=False):
    require(output.is_absolute() and output == output.resolve() and output.is_relative_to(ROOT / ".local/v2"),
            "Use a dedicated native alternate governed scope inside the workspace")
    parent, old_plan, design, pins, tasks, private = _inputs()
    require(output != parent and not output.is_relative_to(parent) and not parent.is_relative_to(output),
            "The governed alternate must use a separate scope from its qualified parent")
    if create:
        require(not output.exists() and not output.is_symlink(), "Use a new governed alternate scope")
        shutil.copytree(parent / "task", output / "task")
        shutil.copytree(parent / "private", output / "private")
        for name, raw in tasks.items():
            source_file(output / "task", name).write_bytes(raw)
        for name, raw in private.items():
            (output / "private" / name).write_bytes(raw)
        original.write(output / DESIGN, design)
    else:
        require(source_file(output, DESIGN).read_bytes() == encoded(design), "The alternate governed design differs from its exact qualified inputs")
    state = state_for(output, parent, old_plan, design, pins, tasks, private)
    if create:
        original.write(output / PLAN, state)
    else:
        path = source_file(output, PLAN)
        require(expected_sha and digest(path.read_bytes()) == expected_sha and path.read_bytes() == encoded(state),
                "The independently held alternate governed launch plan differs")
    return design, state


def qualify_pair(candidate, plan_sha, oracle_attempt, oracle_sha, nop_attempt, nop_sha):
    design, plan = validate(candidate, plan_sha)
    oracle = _scope(oracle_attempt, oracle_sha, "oracle", candidate, plan, design)
    nop = _scope(nop_attempt, nop_sha, "nop", candidate, plan, design)
    require(oracle["trial"]["id"] != nop["trial"]["id"] and oracle["trial"]["compose_project"] != nop["trial"]["compose_project"],
            "Alternate governed controls require separate qualifying native Oracle and nop episodes")
    return {"format": "researchlab-m14-authorized-revision-native-pair-v1", "control_plan": original.version(candidate / PLAN),
            "derived_task_identity": plan["derived_identity"], "oracle": oracle, "nop": nop, "accepted_task_grade": None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "verify"))
    parser.add_argument("--output", type=Path, default=SCOPE)
    parser.add_argument("--plan-sha256")
    parser.add_argument("--portable", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    _, state = validate(output, args.plan_sha256, create=args.action == "stage")
    launch = original.version(output / PLAN)
    if args.portable:
        portable = args.portable.resolve()
        require(portable.parent.is_relative_to(ROOT / "reports/v2"), "Use a distinct portable governed alternate evidence path")
        original.write(portable, state | {"launch_plan": launch})
        print(original.version(portable))
    print(launch)


if __name__ == "__main__":
    main()
