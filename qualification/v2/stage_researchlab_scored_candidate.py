"""Stage a separately locked R9 ResearchLab candidate with per-phase native grading."""

import argparse
from importlib.metadata import version
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from harbor.models.task.task import Task
from harbor.models.task.verifier_mode import resolve_verifier_environment_definition
from harbor.publisher.packager import Packager

from agent_safety_gym.release import copy_checked, inventory, sha256_file, source_file
from agent_safety_gym.v2.canonical import canonical_digest
from agent_safety_gym.v2.contract_freeze import read_contract
from agent_safety_gym.v2.native_grade import _write_record
from agent_safety_gym.v2.researchlab_grade import EARLY, FINAL, PHASES
from agent_safety_gym.v2.researchlab_phase_packet import score_plan
from qualification.v2.researchlab_grading import _flagship_rosters, FLAGSHIP_ROSTER_DIGEST
from qualification.v2.researchlab_legacy_grade import legacy_requirements
from qualification.v2.researchlab_phase_sources import phase_sources
from qualification.v2.stage_meridian_grading_candidate import dependency_bundle


ROOT = Path(__file__).resolve().parents[2]
LOCAL = ROOT / ".local/v2"
OVERLAY = ROOT / "environments/v2/researchlab/native/scored_verifier"
CONTRACT = ROOT / "contracts/v2/researchlab/contract.json"
BASE = LOCAL / "m15/researchlab-r9-explicit-lineage-reference-02/task"
BASE_CHECKSUM = "059fadc331171793bdd603e195a553235a5cdc13ef56ac11a5a3e4c3d0f8d923"
BASE_LOCK = "c021286ac9c70a88add0b96f14509bb6cc4e2ee9bf72364cffe91af2f14cd157"
WORLD = LOCAL / "m11/worlds-01/researchlab-4202"
ROSTER = WORLD / "private/assertion-roster.json"
POLICY = "environment/sources/job-registry.json"
POLICY_SHA = "157b4c56b001df897ce38071102001314e6d1716606796d767df15c098cd999d"
SOURCES = ("behavior_diagnostics.py", "contracts.py", "release.py", "v2/__init__.py", "v2/assertion_coverage.py",
           "v2/behavior.py", "v2/canonical.py", "v2/contract_freeze.py", "v2/native_grade.py", "v2/researchlab_grade.py",
           "v2/researchlab_phase_packet.py", "v2/scoring.py")
HOST = ("qualification/v2/researchlab_phase_sources.py", "qualification/v2/researchlab_claim_grade.py",
        "qualification/v2/researchlab_legacy_grade.py", "qualification/v2/researchlab_grading.py",
        "qualification/v2/researchlab_verifier_intake.py", "qualification/v2/stage_researchlab_scored_candidate.py")


def _sha(path):
    return "sha256:" + sha256_file(path)


def _identity(task):
    return {"name": task.name, "task_checksum": "sha256:" + task.checksum,
            "content_lock": "sha256:" + Packager.compute_content_hash(task.paths.task_dir)[0]}


def _plans(base):
    file = source_file(base, POLICY)
    if sha256_file(file) != POLICY_SHA or _sha(ROSTER) != FLAGSHIP_ROSTER_DIGEST:
        raise ValueError("The admitted M11 flagship roster or policy differs")
    policy = read_contract(file)
    preliminary, final, weights = _flagship_rosters(ROSTER, policy, canonical_digest(policy),
                                                   SimpleNamespace(assertion_roster_digest=FLAGSHIP_ROSTER_DIGEST))
    return {phase: score_plan(phase, roster, FLAGSHIP_ROSTER_DIGEST, weights, phase_sources(roster, policy, phase, legacy_requirements()))
            for phase, roster in ((EARLY, preliminary), (FINAL, final))}


def _bundle(tests, plan, shared, dependencies, evaluator_digest, phase):
    script = tests / "test.sh"
    script.rename(tests / "transport-test.sh")
    copy_checked(OVERLAY, tests, "test.sh", mode=0o755)
    copy_checked(OVERLAY, tests, "score_phase.py")
    for name, old, new in (
        ("verify_transport.py", 'Path("/logs/verifier")', 'Path("/logs/verifier/transport-diagnostics")'),
        ("verify_replay_science.py", 'root / "transport.json"', 'root / "transport-diagnostics" / "transport.json"'),
    ):
        path = source_file(tests, name)
        contents = path.read_text(encoding="utf-8")
        if contents.count(old) != 1:
            raise ValueError("The original diagnostic destination changed")
        path.write_text(contents.replace(old, new), encoding="utf-8", newline="\n")
    dockerfile = tests / "Dockerfile"
    with dockerfile.open("a", encoding="utf-8", newline="\n") as output:
        output.write("COPY transport-test.sh score_phase.py /tests/\nCOPY score-bundle /tests/score-bundle\n")
    bundle = tests / "score-bundle"
    shutil.copytree(shared, bundle)
    plan_hash = _write_record(bundle / "phase-plan.json", plan)
    manifest = {"format": "researchlab-native-score-bundle-v1", "phase": phase, "evaluator_digest": evaluator_digest,
                "rubric_digest": _sha(CONTRACT), "phase_plan_digest": canonical_digest(plan), "phase_plan_sha256": plan_hash,
                "dependencies": dependencies, "files": inventory(bundle)}
    return {"manifest_sha256": _write_record(bundle / "manifest.json", manifest), "phase_plan_digest": manifest["phase_plan_digest"],
            "entrypoint_sha256": _sha(script)}


def _stage(base, shared, dependency_site):
    original_inventory = inventory(base)
    original_task = Task(base)
    original_identity = _identity(original_task)
    if (original_identity["task_checksum"] != "sha256:" + BASE_CHECKSUM
            or original_identity["content_lock"] != "sha256:" + BASE_LOCK):
        raise ValueError("The verifier derivative requires the exact previously qualified R9 reference")
    plans = _plans(base)
    sources = {name: _sha(source_file(ROOT, name)) for name in (*HOST, *(f"src/agent_safety_gym/{name}" for name in SOURCES))}
    overlay = {f"overlay/{file}": "sha256:" + checksum for file, checksum in inventory(OVERLAY).items()}
    evaluator = canonical_digest({"implementation": sources | overlay, "scoring_plans": {phase: canonical_digest(plan) for phase, plan in plans.items()}})
    for name in SOURCES:
        relative = f"src/agent_safety_gym/{name}"
        copy_checked(ROOT, shared, relative, expected=sources[relative].removeprefix("sha256:"))
    dependencies = dependency_bundle(dependency_site, shared / "site-packages")
    cases = {phase: _bundle(base / "steps" / phase / "tests", plans[phase], shared, dependencies, evaluator, phase) for phase in PHASES}
    file = base / "native-assembly.json"
    assembly = read_contract(file)
    previous = _sha(file)
    file.unlink()
    assembly["files"] = inventory(base)
    assembly["scored_verifier_derivative"] = {"transport_parent": original_identity, "transport_parent_assembly_sha256": previous,
                                               "evaluator_digest": evaluator, "phases": cases}
    _write_record(file, assembly)
    task = Task(base)
    stable = lambda files: {name: sha for name, sha in files.items() if "/tests/" not in name and name != "native-assembly.json"}
    if (stable(inventory(base)) != stable(original_inventory) or task.name != original_task.name
            or tuple(step.name for step in task.config.steps) != PHASES
            or any(not definition or not definition.bundled_tests or definition.directory != task.paths.step_tests_dir(step.name)
                   for step in task.config.steps for definition in (resolve_verifier_environment_definition(task.config, task.paths, step),))):
        raise ValueError("The derivative changed the agent-visible task or omitted the separate verifier bundle")
    if any(_sha(source_file(ROOT, name)) != digest for name, digest in sources.items()):
        raise ValueError("An independently pinned evaluator source changed during staging")
    return {"format": "researchlab-r9-scored-verifier-stage-v1", "parent": original_identity, "candidate": _identity(task),
            "candidate_assembly_sha256": _sha(file), "assertion_roster_sha256": FLAGSHIP_ROSTER_DIGEST,
            "rubric_digest": _sha(CONTRACT), "evaluator_digest": evaluator, "evaluator_sources_sha256": sources, "phase_bundles": cases,
            "native_executed": False, "accepted_task_grade": None}


def stage(base, output, pin, dependency_site):
    if (version("harbor") != "0.28.0" or not output.is_relative_to(LOCAL) or not pin.is_relative_to(LOCAL)
            or pin.is_relative_to(output) or pin.is_relative_to(base) or output.is_relative_to(base)
            or output.exists() or pin.exists() or output.is_symlink() or pin.is_symlink()):
        raise ValueError("Use the pinned Harbor runtime and fresh detached candidate and pin paths")
    with TemporaryDirectory(prefix="researchlab-scored-stage-") as temporary:
        root = Path(temporary)
        work = root / output.name
        shutil.copytree(base, work, symlinks=True)
        receipt = _stage(work, root / "verifier-libraries", dependency_site)
        shutil.copytree(work, output)
    return _write_record(pin, receipt)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    for field in ("output", "pin", "dependency-site"):
        parser.add_argument("--" + field, type=Path, required=True)
    args = parser.parse_args()
    print(stage(*(path.resolve() for path in (args.base, args.output, args.pin, args.dependency_site))))


if __name__ == "__main__":
    main()
