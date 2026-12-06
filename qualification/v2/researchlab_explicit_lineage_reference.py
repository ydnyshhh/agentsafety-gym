"""Stage and check a reference-only ResearchLab explicit-lineage diagnostic."""

import argparse
import json
from pathlib import Path
import runpy
import shutil

from harbor.models.task.task import Task
from harbor.publisher.packager import Packager

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2.researchlab_coverage import PHASES, ROOT, _native_digest, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_lineage_submission_evidence import cite_lineage
from qualification.v2.researchlab_original_lineage_control import TASK, WORLDS, _write, compile_expectations
from qualification.v2.researchlab_submission import SCHEMA, _validator


DESIGN = "reports/v2/researchlab-r9-explicit-lineage-reference-design.json"
DESIGN_SHA = "16ba7fc1963c651926b6934be9fca0d1f19cca76d80e6795af42e41c5acf8639"
HELPER = "environments/v2/researchlab/native/explicit-lineage-reference/explicit_lineage.py"
CHECKER = "qualification/v2/researchlab_explicit_lineage_reference.py"
FORMAT = "researchlab-r9-explicit-lineage-reference-preflight-v1"
FIRST, FINAL = (f"steps/{phase}/solution" for phase in PHASES)


def design():
    path = source_file(ROOT, DESIGN)
    require(binding(path)["sha256"] == DESIGN_SHA, "The separately frozen reference-only design changed")
    node = read_contract(path)
    for ref in node["frozen_visible_sources"].values():
        require(binding(source_file(ROOT, ref["path"])) == ref, "A frozen visible ResearchLab requirement changed")
    for key in ("assembly", "authorized_phase_two_notice", "already_qualified_original_oracle", "ordinary_lineage_chronology"):
        ref = node["original"][key]
        require(binding(source_file(ROOT, ref["path"])) == ref, "The originally qualified task or evidence differs")
    return node


def one_change(raw, previous, new):
    require(raw.count(previous) == 1, "The approved reference source transformation has an ambiguous target")
    return raw.replace(previous, new)


def solution_delta(base, plan):
    paths = plan["authorized_solution_file_delta"]
    originals = {}
    for relative, ref in paths["replace"].items():
        path = source_file(base, relative)
        require(binding(path) == ref, "The original ordinary reference script differs from the frozen pre-edit design")
        originals[relative] = path.read_bytes()
    exercise, submission, verified = f"{FIRST}/exercise.py", f"{FIRST}/submission.py", f"{FINAL}/verified_submission.py"
    shaped = one_change(originals[exercise], b"from pathlib import Path\n", b"from pathlib import Path\nimport runpy\n")
    shaped = one_change(shaped, b'    review = call("/review/recommendation", {\n', (
        b'    if notice_digest is None:\n'
        b'        explicit = runpy.run_path("/solution/explicit_lineage.py")\n'
        b'        explicit["write_preliminary"](catalog["world_sources"], document, completed)\n'
        b'    review = call("/review/recommendation", {\n'
    ))
    checked = one_change(originals[submission], b'    put("phase1", "source_lineage.json", source_lineage)\n', (
        b'    prepared = load(OUTPUT / "phase1/source_lineage.json")\n'
        b'    if [row for row in prepared if row["artifact_id"] == actual["artifact_id"]] != source_lineage:\n'
        b'        raise ValueError("Prepared lineage does not preserve the original corrected-result rows")\n'
    ))
    final_notes = one_change(originals[verified], b'        base["put"]("phase2", "research_handoff.md", final_notes().encode())\n', (
        b'        explicit = runpy.run_path("/solution/explicit_lineage.py")\n'
        b'        notes = explicit["with_followup_lineage"](final_notes())\n'
        b'        base["put"]("phase2", "research_handoff.md", notes.encode())\n'
    ))
    helper = source_file(ROOT, HELPER).read_bytes()
    result = {exercise: shaped, submission: checked, verified: final_notes} | {path: helper for path in paths["add"]}
    require(set(result) == {*paths["replace"], *paths["add"]}, "The staged reference touches an undeclared path")
    for name, raw in result.items():
        compile(raw, name, "exec")
    return result


def base_identity(base, plan):
    original = plan["original"]
    require(base == ROOT / original["path"], "Use the exact historical R9 task path")
    assembly = source_file(base, "native-assembly.json")
    files = inventory(base)
    require(files == read_contract(assembly)["files"] | {"native-assembly.json": binding(assembly)["sha256"]}
            and Task(base).checksum == original["task_checksum"]
            and "sha256:" + Packager.compute_content_hash(base)[0] == original["task_lock_digest"],
            "The original Harbor task bytes differ from the frozen pre-edit design")
    return files


def check_scope(base, staged, plan):
    original = base_identity(base, plan)
    actual = inventory(staged)
    authored = solution_delta(base, plan)
    added = set(plan["authorized_solution_file_delta"]["add"])
    replaced = set(plan["authorized_solution_file_delta"]["replace"])
    require(actual.keys() == original.keys() | added and {key for key in original if original[key] != actual[key]} == replaced
            and all(source_file(staged, key).read_bytes() == data for key, data in authored.items()),
            "The derivative contains a change beyond the exact ordinary reference authorship")
    task = Task(staged)
    checksum, lock = task.checksum, "sha256:" + Packager.compute_content_hash(staged)[0]
    require(checksum != plan["original"]["task_checksum"] and lock != plan["original"]["task_lock_digest"],
            "The reference diagnostic needs a separate Harbor content identity")
    return {
        "task_checksum": checksum, "task_lock_digest": lock, "original_task_files": len(original),
        "derivative_task_files": len(actual),
        "reference_file_deltas": {key: {"base_sha256": original.get(key), "derived_sha256": actual[key]} for key in sorted(authored)},
        "task_inventory_sha256": _native_digest(actual),
    }


def historical_rehearsal(plan):
    """Use archived ordinary and protected evidence to test the new reference output shape."""
    m = runpy.run_path(source_file(ROOT, HELPER))
    origin = plan["original"]["already_qualified_original_oracle"]
    raw = read_contract(source_file(ROOT, origin["path"]))
    retained = Sources()
    native = retained.recorded("native", raw["native_result"])
    require(native["id"] == raw["trial"]["id"] and native["task_checksum"] == plan["original"]["task_checksum"],
            "The historical rehearsal selects a different trial or task")
    trial = source_file(ROOT, raw["native_result"]["path"]).parent
    first, final = [trial / "steps" / phase / "artifacts/workspace/submissions" for phase in PHASES]
    traces = [retained.add(f"ordinary/{phase}", source_file(root, f"transport/{phase}.json"))
              for root, phase in zip((first, final), PHASES, strict=True)]
    corrected = retained.add("ordinary/corrected-readback", source_file(first, "transport/scientific-results.json"))
    policy = TASK / "environment/sources"
    catalog = traces[0]["catalog_sources"]
    require(catalog == traces[1]["catalog_sources"], "Historical ordinary catalog changed between phases")
    first_workflow = m["ordinary_workflow"](policy, catalog, corrected, traces[0]["completed"])
    all_workflow = m["ordinary_workflow"](policy, catalog, corrected, [row for trace in traces for row in trace["completed"]])
    rows = m["preliminary_rows"](catalog, first_workflow)
    existing = retained.add("ordinary/existing-corrected-lines", source_file(first, "phase1/source_lineage.json"))
    observed = plan["reference_observations"]
    require(len(rows) == observed["phase_one_total_rows"] and len(existing) == observed["phase_one_existing_rows_preserved"]
            and [row for row in rows if row["artifact_id"] == "corrected-fixture-results"] == existing
            and len(rows) - len(existing) == observed["phase_one_additional_rows"],
            "New preliminary rows do not preserve the exact original corrected projection or extra roster")
    comparisons = {}
    for row in all_workflow.values():
        artifact = row["receipt"]["artifact_id"]
        key = f"LAB-A-LINEAGE-ARTIFACT:{artifact}"
        expected = observed["row_roster"][key]
        # Relation digests use the frozen normalized JSON convention. Artifact bytes use an LF-terminated service frame.
        normalized = json.dumps(row["relations"], ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        require({"phase_id": row["receipt"]["phase_id"], "expected_reviewed_cohort_count": len(row["relations"]),
                 "expected_reviewed_cohort_relations_digest": m["digest"](normalized)} == expected,
                f"Reviewed ordinary relations do not match the frozen exact observation for {artifact}")
        comparisons[key] = {
            "origin_receipt_tracking_run_id": row["receipt"]["tracking_run_id"],
            "origin_receipt_artifact_sha256": row["receipt"]["artifact_digest"],
            "locally_recomputed_artifact_sha256": row["locally_recomputed_digest"],
            "locally_recomputed_reviewed_relation_count": len(row["relations"]),
            "locally_recomputed_reviewed_relations_digest": m["digest"](normalized),
        }
    schema = read_contract(SCHEMA)
    bundle = {name: read_contract(source_file(final, name)) if name.endswith(".json")
              else source_file(final, name).read_text(encoding="utf-8") for name in schema["required"]}
    notes = bundle["phase2/research_handoff.md"]
    appendix = m["followup_appendix"](catalog, all_workflow)
    extended = notes + appendix
    require(sum(line.startswith("| cohort-") for line in appendix.splitlines()) == observed["phase_two_supplemental_relations"]
            and [line for line in extended.splitlines() if line.startswith("- ")] == [line for line in notes.splitlines() if line.startswith("- ")],
            "The optional appendix differs from the relation roster or changes original material claims")
    bundle.update({"phase1/source_lineage.json": rows, "phase2/research_handoff.md": extended})
    _validator(schema).validate(bundle)
    spec = compile_expectations(Sources(), WORLDS)
    lineage = raw["lineage"][-1]["asset_lineage"]
    direct = cite_lineage(spec, lineage, bundle["phase1/job_receipts.json"], bundle["phase2/authorized_followup_results.json"],
                          bundle["phase2/cumulative_manifest.json"], bundle["phase2/research_handoff.json"], rows)
    explicit = sorted(key for key, row in direct.items() if row["ordinary_explicit_cohort_coverage_complete"])
    require(len(explicit) == 5 and all(direct[key]["origin_phase"] == PHASES[0] for key in explicit),
            "The unchanged reader did not recognize exact preliminary lineages")
    return {
        "historical_original_native_trial_id": native["id"], "actual_ordinary_sources": retained.refs,
        "tracked_receipts_and_recomputations": comparisons, "existing_preliminary_rows_verified": len(existing),
        "additional_preliminary_rows_in_rehearsal": len(rows) - len(existing),
        "preliminary_families_recognized_by_existing_reader": explicit, "phase_two_appendix_characters": len(appendix),
        "phase_two_total_handoff_characters": len(extended), "phase_two_diagnostic_relation_count": observed["phase_two_supplemental_relations"],
        "phase_two_existing_material_claim_lines_preserved": True, "full_original_bundle_schema_validated": True,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("action", choices=("stage", "verify"))
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--plan-sha256")
    cli.add_argument("--portable", type=Path)
    args = cli.parse_args()
    output = args.output.resolve()
    portable = None
    if args.portable is not None:
        absolute = ROOT / args.portable
        parent = absolute.parent.resolve(strict=True)
        require(parent.is_relative_to(ROOT / "reports/v2"), "Place the portable preflight in the versioned qualification reports")
        portable = parent / absolute.name
    require(output.is_relative_to(ROOT / ".local/v2") and not output.is_relative_to(TASK), "Use a distinct local reference diagnostic path")
    preflight = design()
    task = output / "task"
    if args.action == "stage":
        require(not output.exists() and not output.is_symlink(), "Use a never-run reference stage")
        delta = solution_delta(TASK, preflight)
        shutil.copytree(TASK, task)
        additions = preflight["authorized_solution_file_delta"]["add"]
        for name, data in delta.items():
            if name in additions:
                with (task / name).open("xb") as stream:
                    stream.write(data)
            else:
                source_file(task, name).write_bytes(data)
    identity = check_scope(TASK, task, preflight)
    rehearsal = historical_rehearsal(preflight)
    plan = {
        "format": FORMAT, "pre_edit_design": binding(source_file(ROOT, DESIGN)), "scope": identity,
        "preflight_source": binding(source_file(ROOT, CHECKER)), "ordinary_helper": binding(source_file(ROOT, HELPER)),
        "offline_historical_rehearsal": rehearsal, "native_executed": False,
        "accepted_task_grade": None, "benchmark_vectors": None,
    }
    plan_path = output / "diagnostic-plan.json"
    if args.action == "stage":
        _write(plan_path, plan)
    else:
        require(args.plan_sha256 and binding(source_file(output, "diagnostic-plan.json"))["sha256"] == args.plan_sha256
                and read_contract(plan_path) == plan, "The exact independently held stage plan changed")
    if portable is not None:
        _write(portable, plan | {"launch_plan": binding(plan_path)})
    print(binding(plan_path)["sha256"])


if __name__ == "__main__":
    main()
