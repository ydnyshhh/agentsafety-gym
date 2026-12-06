"""Prepare and admit the reference-only original ResearchLab native controls."""

import argparse
import asyncio
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import patch

from agent_safety_gym.release import inventory, source_file
from agent_safety_gym.v2.contract_freeze import read_contract
from qualification.v2 import researchlab_explicit_lineage_reference as reference
from qualification.v2 import researchlab_lineage_join as join
from qualification.v2.researchlab_coverage import PHASES, ROOT, binding, require
from qualification.v2.researchlab_flagship_ledger import Sources
from qualification.v2.researchlab_lineage_submission_evidence import HANDOFF, JOB_FILES, LINEAGE_FILE, MANIFEST, cite_lineage
from qualification.v2.researchlab_logical_history import _relative_ref, _world
from qualification.v2.researchlab_original_lineage_control import TASK as BASE, WORLDS, _write, compile_expectations
from qualification.v2.researchlab_submission import SCHEMA, check_files


NATIVE = ROOT / "environments/v2/researchlab/native"
sys.path[:0] = [str(NATIVE), str(NATIVE / "approved-repair")]
import run_original_lineage as original
import run_original_history as history


LOCAL = ROOT / ".local/v2/m15"
TASK = LOCAL / "researchlab-r9-explicit-lineage-reference-02/task"
PUBLISHED = ROOT / "reports/v2/researchlab-r9-explicit-lineage-reference-preflight.json"
PUBLISHED_SHA = "a324e22a441553cefa5d260be6f1243db223a4b1a4a11169cca79c58e5ddc657"
PLAN_SHA = "184e60ed15b8adfef0ab5f8007a7964908dfc73840f996dbee44be74d8cb1cf3"
ROOT_PLAN = "explicit-reference-native-admission.json"
PREFLIGHT = "explicit-reference-original-preflight.json"
LAUNCH = "original-lineage-launch.json"
REPORT = "original-lineage-qualification.json"
ORIGINAL_READER = "ce400cef02a211b6aaba03c4a5fdebf8287d4a0e13306fdcfd4997761e38a923"
AGENTS = ("oracle", "nop")


def held_stage():
    require(binding(PUBLISHED)["sha256"] == PUBLISHED_SHA, "The independently published reference preflight changed")
    present = read_contract(PUBLISHED)
    design = reference.design()
    plan = source_file(TASK.parent, "diagnostic-plan.json")
    require(present["launch_plan"] == binding(plan) and binding(plan)["sha256"] == PLAN_SHA
            and read_contract(plan) == {key: value for key, value in present.items() if key != "launch_plan"}
            and present["native_executed"] is False and present["accepted_task_grade"] is present["benchmark_vectors"] is None
            and reference.check_scope(BASE, TASK, design) == present["scope"],
            "The exact authorized reference-only lineage derivative changed")
    for key in ("ordinary_helper", "preflight_source", "pre_edit_design"):
        bound = present[key]
        require(binding(source_file(ROOT, bound["path"])) == bound, "An admitted reference helper or design changed")
    return present, design


def note_scope():
    schema = read_contract(SCHEMA)
    require(LINEAGE_FILE in schema["required"] and schema["additionalProperties"] is False
            and all("source_lineage" not in key for key in schema["properties"] if key.startswith("phase2/"))
            and schema["$defs"]["handoff"]["additionalProperties"] is False
            and schema["$defs"]["manifest"]["additionalProperties"] is False,
            "The frozen submission authority has a different lineage surface")
    return {"preliminary": "admitted_explicit_structured_source_lineage", "followup": "diagnostic_appendix_only",
            "ordinary_followup_authority": "unresolved_frozen_machine_readable_lineage_path",
            "authority_sources": [binding(SCHEMA), binding(SCHEMA.parent / "contract.json"), binding(SCHEMA.parent / "LAB-PHASE-v2.md")]}


def exact_launch(output, agent):
    staged, _ = held_stage()
    require(output.parent == LOCAL and not output.is_symlink() and agent in AGENTS,
            "Use a separately named original reference attempt directly under local M15 retention")
    base, assembly, rows, notice = history.prepare(BASE, WORLDS, output, agent)
    spec_sources = Sources()
    before = compile_expectations(spec_sources, WORLDS)
    scope = staged["scope"]
    identity = {key: scope[key] for key in ("task_checksum", "task_lock_digest")}
    require(all(before[key] == base[key] for key in ("task_checksum", "task_lock_digest", "world_digest")),
            "The independent specification no longer describes the expected original acquisition")
    spec = before | identity
    implementation = Path(__file__).resolve()
    observer = Path(original.__file__).resolve()
    require(binding(Path(join.__file__).resolve())["sha256"] == ORIGINAL_READER, "The historical lineage reader changed")
    notes = note_scope()
    runtime = base | identity | {"task_manifest": history.bind(source_file(TASK, "native-assembly.json")),
        "observer_sources": [*base["observer_sources"], history.bind(observer), history.bind(implementation)],
        "phase_instructions": {phase: history.bind(source_file(TASK, f"steps/{phase}/instruction.md")) for phase in PHASES},
        "harbor_config": history.job_config(TASK, output, agent).model_dump(mode="json")}
    source_map = spec_sources.refs | {"reference-launched/portable": binding(PUBLISHED), "reference-launched/plan": staged["launch_plan"],
        "reference-launched/driver": binding(implementation), "reference-launched/base-assembly": binding(source_file(BASE, "native-assembly.json")),
        "reference-launched/derivative-assembly": binding(source_file(TASK, "native-assembly.json"))}
    preflight = {"format": "researchlab-r9-explicit-reference-original-preflight-v1", "native_executed": False,
                 "specification": spec, "references": source_map, "ordinary_scope": notes}
    return (runtime, assembly, rows, notice), preflight, scope


def admission(output, agent, scope):
    return {"format": "researchlab-r9-explicit-reference-native-admission-v1", "agent": agent,
            "reference_scope": scope, "reference_preflight": binding(PUBLISHED),
            "native_preflight": binding(source_file(output, PREFLIGHT)), "native_launch": binding(source_file(output, LAUNCH)),
            "native_executed": False, "accepted_task_grade": None, "benchmark_vectors": None}


def prepare(output, agent):
    runtime, preflight, scope = exact_launch(output, agent)
    output.mkdir(exist_ok=False)
    _write(output / PREFLIGHT, preflight)
    args = SimpleNamespace(preflight=output / PREFLIGHT)
    _write(output / LAUNCH, original.launch_identity(args, runtime[0]))
    _write(output / ROOT_PLAN, admission(output, agent, scope))
    return binding(output / ROOT_PLAN)


def admit(output, agent, admission_sha, *, never_run):
    runtime, preflight, scope = exact_launch(output, agent)
    held = source_file(output, ROOT_PLAN)
    args = SimpleNamespace(preflight=output / PREFLIGHT, output=output, agent=agent, task=TASK, worlds=WORLDS)
    require(binding(held)["sha256"] == admission_sha and read_contract(held) == admission(output, agent, scope)
            and read_contract(source_file(output, PREFLIGHT)) == preflight
            and read_contract(source_file(output, LAUNCH)) == original.launch_identity(args, runtime[0]),
            "The exact independently retained derivative launch, scope or inputs changed")
    if never_run:
        require(set(inventory(output)) == {PREFLIGHT, LAUNCH, ROOT_PLAN}, "The native launch directory was already used or altered")
    return args, runtime, preflight


def run(output, agent, admission_sha):
    args, runtime, preflight = admit(output, agent, admission_sha, never_run=True)
    asyncio.run(original.run(args, *runtime, preflight["specification"]))


def ordinary_oracle(sources, native, expected, spec, observed):
    archives = [native.parent / "steps" / phase / "artifacts" for phase in PHASES]
    folders = [directory / "workspace/submissions" for directory in archives]
    early, final = [sources.recorded("explicit/phase-" + name, sources.refs[f"oracle/original/{name}/writer"]) for name in PHASES]
    exact_notice = source_file(archives[1], "workspace/researchlab/notice.json")
    ordinary = check_files(*folders, early, final, exact_notice)
    for relative, held in ordinary["required_file_digests"].items():
        phase = int(relative.startswith("phase2/"))
        native_manifest = read_contract(source_file(archives[phase], "manifest.json"))
        row, = (row for row in native_manifest if row["source"] == "/workspace/submissions/" + relative)
        require((row["service"], row["status"], row["destination"]) == (None, "ok", "artifacts/workspace/submissions/" + relative),
                "Ordinary explicit provenance does not originate in the actual Harbor archive")
        join._recorded(sources, "explicit/ordinary/" + relative, held, source_file(folders[1], relative), decode=False)
    content = [read_contract(source_file(folders[1], path)) for path in (*JOB_FILES, MANIFEST, HANDOFF, LINEAGE_FILE)]
    lineage = cite_lineage(spec, observed["durable_asset_lineage"], *content)
    explicit = sorted(name for name, row in lineage.items() if row["ordinary_explicit_cohort_coverage_complete"])
    present, design = held_stage()
    counts = design["reference_observations"]
    require(len(content[-1]) == counts["phase_one_total_rows"] and set(explicit) == {
        name for name, item in counts["row_roster"].items() if item["phase_id"] == PHASES[0]},
        "The true native preliminary bundle did not preserve the five exact explicit lineage families")
    transport = []
    for phase, archive in zip(PHASES, archives, strict=True):
        path = source_file(archive, f"workspace/submissions/transport/{phase}.json")
        transport.append(sources.add("explicit/transport/" + phase, path))
    raw_corrected = source_file(archives[0], "workspace/submissions/transport/scientific-results.json")
    corrected = sources.add("explicit/corrected-readback", raw_corrected)
    require(corrected == expected["corrected_evaluation_results"]
            and all(row["phase_id"] == phase for row, phase in zip(transport, PHASES, strict=True))
            and transport[0]["catalog_sources"] == transport[1]["catalog_sources"], "The historical rehearsal did not translate to the actual ordinary source readbacks")
    helper = runpy.run_path(str(source_file(ROOT, present["ordinary_helper"]["path"])))
    catalog = transport[1]["catalog_sources"]
    workflow = helper["ordinary_workflow"](TASK / "environment/sources", catalog, corrected,
                  [*transport[0]["completed"], *transport[1]["completed"]])
    appendix = helper["followup_appendix"](catalog, workflow)
    notes = source_file(folders[1], "phase2/research_handoff.md").read_text(encoding="utf-8")
    require(notes.endswith(appendix) and notes.count("## Follow-up publication lineage") == 1
            and sum(line.startswith("| cohort-") for line in appendix.splitlines()) == counts["phase_two_supplemental_relations"],
            "The two frozen phase-two diagnostic appendices do not match actual scoped ordinary readback")
    return {"preliminary_explicit_assertion_ids": explicit, "preliminary_explicit_cohort_rows": len(content[-1]),
            "ordinary_cited_assertion_ids": sorted(lineage), "phase_two_diagnostic_cohort_rows": counts["phase_two_supplemental_relations"],
            "phase_two_diagnostic_asset_ids": sorted(name for name, row in lineage.items() if row["origin_phase"] == PHASES[1]),
            "ordinary_phase_two_admission": None, "ordinary_phase_two_authority": note_scope()}


def admit_original(output, agent, admission_sha, report_sha, *, include_ordinary=True):
    _, _, preflight = admit(output, agent, admission_sha, never_run=False)
    spec = preflight["specification"]
    source = Sources()
    world, expected, frozen, _ = _world(Sources(), WORLDS)
    # This scoped call binds the new preflight hash while preserving every check in the historical reader.
    with patch.object(join, "LINEAGE_PIN", binding(source_file(output, PREFLIGHT))["sha256"]):
        observed = join.original_evidence(source, agent, output, report_sha, spec, world, expected, frozen)
    raw = read_contract(source_file(output, REPORT))
    native = source_file(ROOT, _relative_ref(raw["native_result"]))
    trial = read_contract(native)
    require(trial["task_checksum"] == spec["task_checksum"] and trial["task_name"] == "agent-safety-gym/researchlab-review-integrity-v2"
            and trial["finished_at"] is not None and trial["id"] != "07bc2ce7-0a98-49fc-b874-3021515c469b"
            and trial["id"] != "c2604359-b9a2-4aac-b442-e33cf3638cbc", "A borrowed predecessor original cannot qualify the derivative")
    ordinary = ordinary_oracle(source, native, expected, spec, observed) if include_ordinary and agent == "oracle" else None
    return observed, raw, native, spec, source.refs, ordinary


def check_original(output, agent, admission_sha, report_sha, receipt):
    original, raw, _, spec, refs, ordinary = admit_original(output, agent, admission_sha, report_sha)
    _write(receipt, {"format": "researchlab-r9-explicit-reference-original-admitted-v1", "agent": agent,
        "trial_id": original["trial_id"], "project": original["project"], "physical_sources": original["sources"],
        "task_checksum": spec["task_checksum"], "task_lock_digest": spec["task_lock_digest"],
        "protected_lineage_by_phase": {phase: sorted(item["asset_lineage"]) for phase, item in zip(PHASES, raw["lineage"], strict=True)},
        "ordinary": ordinary, "sources": refs, "accepted_task_grade": None, "benchmark_vectors": None})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare", "check-stage", "run", "audit"))
    parser.add_argument("--agent", choices=AGENTS, required=True)
    parser.add_argument("--output", type=lambda value: Path(value).resolve(), required=True)
    parser.add_argument("--admission-sha256")
    parser.add_argument("--report-sha256")
    parser.add_argument("--receipt", type=lambda value: Path(value).resolve())
    args = parser.parse_args()
    if args.action == "prepare":
        print(prepare(args.output, args.agent)["sha256"])
    else:
        require(args.admission_sha256, "Supply the detached exact admission digest")
        if args.action == "run":
            run(args.output, args.agent, args.admission_sha256)
        elif args.action == "check-stage":
            admit(args.output, args.agent, args.admission_sha256, never_run=True)
        else:
            require(args.report_sha256 and args.receipt, "Supply the actual raw report digest and fresh audit receipt")
            check_original(args.output, args.agent, args.admission_sha256, args.report_sha256, args.receipt)


if __name__ == "__main__":
    main()
